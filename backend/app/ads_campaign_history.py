"""Historial de campañas GMV Max: qué campañas se hicieron, de qué fecha a qué fecha, cómo rindieron, para qué
producto y qué cambios tuvieron.

Los módulos devuelven códigos y cifras; el texto lo arma el front con t(). Las partes puras (`state_of`, `diff_states`,
`build_history`) no tocan red ni base y tienen pruebas; `campaign_history` y `capture_snapshots` las conectan con
TikTok y con la base.

"Qué se hizo" sale de tres fuentes: las fechas que entrega TikTok (creada / última modificación), la bitácora de
la app (ops.ads_action_log: lo que se hizo desde aquí) y las fotos de configuración (ops.ads_campaign_snapshot,
que el sync de TikTok Ads guarda cuando algo cambia: presupuesto, ROAS objetivo, productos, estado...). Los cambios
hechos en TikTok Ads Manager antes de existir las fotos no se pueden recuperar: TikTok no guarda ese historial.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from datetime import UTC, date, datetime
from itertools import pairwise
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.tiktok_ads import TikTokAdsClient
from app.connectors.tiktok_ads_campaigns import (
    RawCampaigns,
    campaign_info,
    fetch_raw,
    list_campaigns,
)
from app.models import AdsActionLog, AdsCampaignSnapshot, TikTokShopProduct

CACHE_SECONDS = 300
_cache: dict[str, tuple[float, RawCampaigns]] = {}

# Campos vigilados: lo que cambia el comportamiento de la campaña. No incluye modify_time (cambia con cualquier cosa).
SCALARS = (
    "name",
    "status",
    "budget",
    "roas_bid",
    "bid_type",
    "product_scope",
    "roi_protection",
    "auto_budget",
    "promotion_days",
    "schedule_end",
)
ENDLESS_YEARS = 2030  # TikTok usa 2036 cuando la campaña no tiene fecha de fin


def _num(value: Any) -> float | None:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _day(value: Any) -> str | None:
    text = str(value or "")[:10]
    try:
        date.fromisoformat(text)
    except ValueError:
        return None
    return text


def _schedule_end(info: dict[str, Any]) -> str | None:
    """Fecha de fin del calendario; None si es indefinida (TikTok pone una fecha lejana)."""
    day = _day(info.get("schedule_end_time"))
    return day if day and int(day[:4]) < ENDLESS_YEARS else None


def state_of(campaign: dict[str, Any], info: dict[str, Any]) -> dict[str, Any]:
    """Estado vigilado de una campaña, en forma comparable y serializable."""
    auto_budget = info.get("auto_budget") or {}
    return {
        "name": info.get("campaign_name") or campaign.get("campaign_name"),
        "status": info.get("operation_status") or campaign.get("operation_status"),
        "budget": _num(info.get("budget")),
        "roas_bid": _num(info.get("roas_bid")),
        "bid_type": info.get("deep_bid_type"),
        "product_scope": info.get("product_specific_type"),
        "item_group_ids": sorted(str(i) for i in info.get("item_group_ids") or []),
        "roi_protection": info.get("roi_protection_enabled"),
        "auto_budget": bool(
            auto_budget.get("auto_budget_enabled") or info.get("auto_budget_enabled")
        ),
        "promotion_days": bool((info.get("promotion_days") or {}).get("is_enabled")),
        "schedule_end": _schedule_end(info),
        "modify_time": campaign.get("modify_time"),
    }


def diff_states(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Cambios entre dos estados: {field, old, new}; los productos salen como added / removed."""
    out: list[dict[str, Any]] = []
    for key in SCALARS:
        if old.get(key) != new.get(key):
            out.append({"field": key, "old": old.get(key), "new": new.get(key)})
    before, after = (
        set(old.get("item_group_ids") or []),
        set(new.get("item_group_ids") or []),
    )
    if before != after:
        out.append(
            {
                "field": "products",
                "added": sorted(after - before),
                "removed": sorted(before - after),
            }
        )
    return out


def _iso(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
    return str(value)[:19].replace("T", " ")


def _events(
    campaign: dict[str, Any],
    snapshots: list[AdsCampaignSnapshot],
    actions: list[AdsActionLog],
    first_day: str | None,
    last_day: str | None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    created, modified = (
        _iso(campaign.get("create_time")),
        _iso(campaign.get("modify_time")),
    )
    if created:
        events.append({"at": created, "kind": "created"})
    if first_day:
        events.append({"at": f"{first_day} 00:00:00", "kind": "first_spend"})
    if modified and modified != created:
        events.append(
            {
                "at": modified,
                "kind": "modified",
                "status": campaign.get("operation_status"),
            }
        )
    if last_day and campaign.get("operation_status") != "ENABLE":
        events.append({"at": f"{last_day} 23:59:59", "kind": "last_spend"})
    ordered = sorted(snapshots, key=lambda s: s.captured_at)
    if ordered:
        events.append({"at": _iso(ordered[0].captured_at), "kind": "tracking_started"})
    for prev, cur in pairwise(ordered):
        for change in diff_states(prev.state or {}, cur.state or {}):
            events.append({"at": _iso(cur.captured_at), "kind": "change", **change})
    for a in actions:
        request = {
            k: v
            for k, v in (a.request or {}).items()
            if k in ("operation", "budget", "name", "status")
        }
        events.append(
            {
                "at": _iso(a.created_at),
                "kind": "app_action",
                "action": a.action,
                "status": a.status,
                "user": a.user_email,
                "source": a.source,
                "request": request,
            }
        )
    events.sort(key=lambda e: (e["at"] or "", e["kind"]))
    return events


def _f(value: Any) -> float:
    return _num(value) or 0.0


def build_history(
    raw: RawCampaigns,
    products: dict[str, dict[str, Any]],
    actions: list[AdsActionLog],
    snapshots: list[AdsCampaignSnapshot],
) -> dict[str, Any]:
    daily: dict[str, list[list[Any]]] = defaultdict(list)
    for row in raw.daily:
        cid, day = (
            str(row["dimensions"]["campaign_id"]),
            str(row["dimensions"]["stat_time_day"])[:10],
        )
        m = row["metrics"]
        if _f(m.get("cost")) > 0 or _f(m.get("orders")) > 0:
            daily[cid].append(
                [
                    day,
                    _f(m.get("cost")),
                    int(_f(m.get("orders"))),
                    _f(m.get("gross_revenue")),
                ]
            )
    snaps: dict[str, list[AdsCampaignSnapshot]] = defaultdict(list)
    for s in snapshots:
        snaps[s.campaign_id].append(s)
    acts: dict[str, list[AdsActionLog]] = defaultdict(list)
    for a in actions:
        for target in a.target_ids or []:
            acts[str(target)].append(a)

    rows: list[dict[str, Any]] = []
    for c in raw.campaigns:
        cid = str(c["campaign_id"])
        info = raw.infos.get(cid, {})
        state = state_of(c, info)
        days = sorted(daily.get(cid, []))
        first_day, last_day = (days[0][0], days[-1][0]) if days else (None, None)
        enabled = state["status"] == "ENABLE"
        t = raw.totals.get(cid, {})
        spend, orders, revenue = (
            _f(t.get("cost")),
            int(_f(t.get("orders"))),
            _f(t.get("gross_revenue")),
        )
        item_rows = {
            str(i["dimensions"]["item_group_id"]): i["metrics"]
            for i in raw.items.get(cid, [])
        }
        listed = [str(i) for i in info.get("item_group_ids") or []]
        prods = []
        for pid in dict.fromkeys([*item_rows, *listed]):
            m = item_rows.get(pid, {})
            meta = products.get(pid, {})
            prods.append(
                {
                    "product_id": pid,
                    "title": meta.get("title"),
                    "thumb": meta.get("thumb"),
                    "spend": _f(m.get("cost")),
                    "orders": int(_f(m.get("orders"))),
                    "revenue": _f(m.get("gross_revenue")),
                    "selected": pid in listed,
                }
            )
        prods.sort(key=lambda p: -p["spend"])
        is_live = info.get("shopping_ads_type") == "LIVE" or str(
            state["name"] or ""
        ).upper().startswith("LIVE")
        rows.append(
            {
                "campaign_id": cid,
                "name": state["name"],
                "kind": "live" if is_live else "product",
                "status": state["status"],
                "created": _iso(c.get("create_time")),
                "modified": _iso(c.get("modify_time")),
                "start": first_day,
                "end": None if enabled else last_day,
                "active_days": len(days),
                "spend": spend,
                "orders": orders,
                "revenue": revenue,
                "roas": round(revenue / spend, 2) if spend else None,
                "cpa": round(spend / orders, 2) if orders else None,
                "budget": state["budget"],
                "roas_target": state["roas_bid"],
                "bid_type": state["bid_type"],
                "product_scope": state["product_scope"],
                "schedule_start": _day(info.get("schedule_start_time")),
                "schedule_end": state["schedule_end"],
                "products": prods,
                "daily": days,
                "events": _events(
                    c, snaps.get(cid, []), acts.get(cid, []), first_day, last_day
                ),
            }
        )
    rows.sort(key=lambda r: r["created"] or "", reverse=True)
    spend = sum(r["spend"] for r in rows)
    revenue = sum(r["revenue"] for r in rows)
    starts = [r["start"] for r in rows if r["start"]]
    return {
        "campaigns": rows,
        "totals": {
            "campaigns": len(rows),
            "active": sum(1 for r in rows if r["status"] == "ENABLE"),
            "spend": round(spend, 2),
            "orders": sum(r["orders"] for r in rows),
            "revenue": round(revenue, 2),
            "roas": round(revenue / spend, 2) if spend else None,
            "first_day": min(starts) if starts else None,
        },
        "tracking_since": _iso(min((s.captured_at for s in snapshots), default=None)),
        "problems": raw.problems,
    }


async def _read_raw(
    client: TikTokAdsClient, advertiser_id: str, refresh: bool
) -> RawCampaigns:
    hit = _cache.get(advertiser_id)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    raw = await asyncio.to_thread(fetch_raw, client, advertiser_id, date.today())
    _cache[advertiser_id] = (time.monotonic(), raw)
    return raw


async def _snapshots(
    session: AsyncSession, advertiser_id: str, problems: list[str]
) -> list[AdsCampaignSnapshot]:
    try:
        async with session.begin_nested():
            res = await session.scalars(
                select(AdsCampaignSnapshot).where(
                    AdsCampaignSnapshot.advertiser_id == advertiser_id
                )
            )
            return list(res)
    except Exception:  # noqa: BLE001 - sin la migración la pantalla sigue funcionando, solo sin cambios detectados
        problems.append("snapshots_table")
        return []


async def campaign_history(
    session: AsyncSession,
    client: TikTokAdsClient,
    advertiser_id: str,
    refresh: bool = False,
) -> dict[str, Any]:
    raw = await _read_raw(client, advertiser_id, refresh)
    ids = {
        str(i["dimensions"]["item_group_id"])
        for rows in raw.items.values()
        for i in rows
    }
    ids |= {
        str(i) for info in raw.infos.values() for i in info.get("item_group_ids") or []
    }
    products: dict[str, dict[str, Any]] = {}
    if ids:
        for p in await session.scalars(
            select(TikTokShopProduct).where(TikTokShopProduct.product_id.in_(ids))
        ):
            products[p.product_id] = {"title": p.title, "thumb": p.thumb_url}
    actions = list(
        await session.scalars(
            select(AdsActionLog).where(
                AdsActionLog.advertiser_id == advertiser_id, AdsActionLog.status == "ok"
            )
        )
    )
    problems: list[str] = []
    snapshots = await _snapshots(session, advertiser_id, problems)
    out = build_history(raw, products, actions, snapshots)
    out["problems"] = [*out["problems"], *problems]
    out["advertiser_id"] = advertiser_id
    return out


async def capture_snapshots(
    session: AsyncSession, client: TikTokAdsClient, advertiser_id: str
) -> tuple[int, str | None]:
    """Guarda una foto por cada campaña cuya configuración cambió desde la última (o que aún no tiene).

    Devuelve (fotos nuevas, problema). Si la tabla no existe se avisa sin tumbar el sync del gasto. No hace commit."""
    campaigns = await asyncio.to_thread(list_campaigns, client, advertiser_id)
    try:
        async with session.begin_nested():
            last: dict[str, AdsCampaignSnapshot] = {}
            for s in await session.scalars(
                select(AdsCampaignSnapshot)
                .where(AdsCampaignSnapshot.advertiser_id == advertiser_id)
                .order_by(AdsCampaignSnapshot.captured_at)
            ):
                last[s.campaign_id] = s
            saved = 0
            for c in campaigns:
                cid = str(c["campaign_id"])
                prev = last.get(cid)
                # Una campaña apagada y sin cambio de modify_time no necesita volver a pedir su configuración.
                if (
                    prev
                    and prev.state.get("modify_time") == c.get("modify_time")
                    and c.get("operation_status") != "ENABLE"
                ):
                    continue
                info = await asyncio.to_thread(
                    campaign_info, client, advertiser_id, cid
                )
                state = state_of(c, info)
                if prev is None or diff_states(prev.state or {}, state):
                    session.add(
                        AdsCampaignSnapshot(
                            advertiser_id=advertiser_id, campaign_id=cid, state=state
                        )
                    )
                    saved += 1
            return saved, None
    except Exception as exc:  # noqa: BLE001
        return 0, (
            f"no se pudieron guardar las fotos de campañas ({type(exc).__name__}); "
            "¿está aplicada la migración ads_campaign_snapshot?"
        )
