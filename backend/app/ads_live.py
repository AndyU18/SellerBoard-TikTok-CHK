"""Campañas GMV Max en vivo: las encendidas (y las que gastaron hoy) con todos sus datos de hoy, por hora, de los
últimos días y de toda su vida, más su configuración completa.

TikTok actualiza el reporte GMV Max por hora, así que "en vivo" es lo más reciente que entrega (con algo de retraso).
Las partes puras (`build_live`) no tocan red ni base y tienen pruebas; `campaign_live` las conecta con TikTok.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ads_campaign_history import _day, _f, _iso, state_of
from app.connectors.tiktok_ads import TikTokAdsClient
from app.connectors.tiktok_ads_campaigns import RawLive, fetch_live
from app.models import TikTokShopProduct

CACHE_SECONDS = 30
_cache: dict[str, tuple[float, RawLive]] = {}
# Identificadores internos que no aportan al usuario y no deben salir de la API.
HIDDEN_SETTINGS = {
    "advertiser_id",
    "identity_list",
    "store_authorized_bc_id",
    "store_id",
    "campaign_id",
}


def _stats(m: dict[str, Any] | None) -> dict[str, Any]:
    m = m or {}
    spend, orders, revenue = (
        _f(m.get("cost")),
        int(_f(m.get("orders"))),
        _f(m.get("gross_revenue")),
    )
    return {
        "spend": spend,
        "net_cost": _f(m.get("net_cost")),
        "orders": orders,
        "revenue": revenue,
        "roas": round(revenue / spend, 2) if spend else None,
        "cpa": round(spend / orders, 2) if orders else None,
        "live_views": int(_f(m.get("live_views"))),
        "live_follows": int(_f(m.get("live_follows"))),
        "live_views_10s": int(_f(m.get("10_second_live_views"))),
    }


def _series(rows: list[dict[str, Any]], dim: str) -> dict[str, list[list[Any]]]:
    """[[momento, gasto, pedidos, ingresos]] por campaña; el momento es 'YYYY-MM-DDTHH' (hora) o 'YYYY-MM-DD' (día)."""
    out: dict[str, list[list[Any]]] = defaultdict(list)
    for r in rows:
        m = r["metrics"]
        raw_when = str(r["dimensions"][dim])
        when = (
            raw_when[:13].replace(" ", "T")
            if dim == "stat_time_hour"
            else raw_when[:10]
        )
        out[str(r["dimensions"]["campaign_id"])].append(
            [
                when,
                _f(m.get("cost")),
                int(_f(m.get("orders"))),
                _f(m.get("gross_revenue")),
            ]
        )
    for v in out.values():
        v.sort()
    return out


def _products(
    today: list[dict[str, Any]],
    life: list[dict[str, Any]],
    listed: list[str],
    meta: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    t = {str(r["dimensions"]["item_group_id"]): r["metrics"] for r in today}
    lf = {str(r["dimensions"]["item_group_id"]): r["metrics"] for r in life}
    out = []
    for pid in dict.fromkeys([*t, *lf, *listed]):
        m = meta.get(pid, {})
        out.append(
            {
                "product_id": pid,
                "title": m.get("title"),
                "thumb": m.get("thumb"),
                "selected": pid in listed,
                "today": _stats(t.get(pid)),
                "life": _stats(lf.get(pid)),
            }
        )
    out.sort(key=lambda p: (-p["today"]["spend"], -p["life"]["spend"]))
    return out


def build_live(raw: RawLive, products: dict[str, dict[str, Any]]) -> dict[str, Any]:
    hourly, recent = (
        _series(raw.hourly, "stat_time_hour"),
        _series(raw.recent, "stat_time_day"),
    )
    rows: list[dict[str, Any]] = []
    for c in raw.campaigns:
        cid = str(c["campaign_id"])
        info = raw.infos.get(cid)
        if info is None:  # apagada y sin gasto hoy: no es "en vivo"
            continue
        today = _stats(raw.today.get(cid))
        state = state_of(c, info)
        budget = state["budget"]
        is_live = info.get("shopping_ads_type") == "LIVE" or str(
            state["name"] or ""
        ).upper().startswith("LIVE")
        rows.append(
            {
                "campaign_id": cid,
                "name": state["name"],
                "kind": "live" if is_live else "product",
                "status": state["status"],
                "secondary_status": c.get("secondary_status"),
                "running": c.get("operation_status") == "ENABLE",
                "created": _iso(c.get("create_time")),
                "modified": _iso(c.get("modify_time")),
                "budget": budget,
                "budget_used": round(today["spend"] / budget, 3) if budget else None,
                "roas_target": state["roas_bid"],
                "bid_type": state["bid_type"],
                "product_scope": state["product_scope"],
                "schedule_start": _day(info.get("schedule_start_time")),
                "schedule_end": state["schedule_end"],
                "today": today,
                "life": _stats(raw.lifetime.get(cid)),
                "hourly": hourly.get(cid, []),
                "recent": recent.get(cid, []),
                "products": _products(
                    raw.items_today.get(cid, []),
                    raw.items_life.get(cid, []),
                    [str(i) for i in info.get("item_group_ids") or []],
                    products,
                ),
                "settings": {k: v for k, v in info.items() if k not in HIDDEN_SETTINGS},
            }
        )
    rows.sort(key=lambda r: (not r["running"], -r["today"]["spend"]))
    running = [r for r in rows if r["running"]]
    spend = sum(r["today"]["spend"] for r in rows)
    revenue = sum(r["today"]["revenue"] for r in rows)
    budget = sum(r["budget"] or 0 for r in running)
    return {
        "campaigns": rows,
        "totals": {
            "running": len(running),
            "spent_today": sum(1 for r in rows if r["today"]["spend"] > 0),
            "spend": round(spend, 2),
            "orders": sum(r["today"]["orders"] for r in rows),
            "revenue": round(revenue, 2),
            "roas": round(revenue / spend, 2) if spend else None,
            "budget": round(budget, 2),
            "budget_used": round(sum(r["today"]["spend"] for r in running) / budget, 3)
            if budget
            else None,
        },
        "day": raw.day.isoformat(),
        "timezone": raw.timezone,
        "as_of": raw.as_of,
        "problems": raw.problems,
    }


async def campaign_live(
    session: AsyncSession,
    client: TikTokAdsClient,
    advertiser_id: str,
    refresh: bool = False,
) -> dict[str, Any]:
    hit = _cache.get(advertiser_id)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        raw = hit[1]
    else:
        raw = await asyncio.to_thread(fetch_live, client, advertiser_id)
        _cache[advertiser_id] = (time.monotonic(), raw)
    item_rows = (*raw.items_today.values(), *raw.items_life.values())
    ids = {str(i["dimensions"]["item_group_id"]) for rows in item_rows for i in rows}
    ids |= {
        str(i) for info in raw.infos.values() for i in info.get("item_group_ids") or []
    }
    products: dict[str, dict[str, Any]] = {}
    if ids:
        for p in await session.scalars(
            select(TikTokShopProduct).where(TikTokShopProduct.product_id.in_(ids))
        ):
            products[p.product_id] = {"title": p.title, "thumb": p.thumb_url}
    out = build_live(raw, products)
    out["advertiser_id"] = advertiser_id
    return out
