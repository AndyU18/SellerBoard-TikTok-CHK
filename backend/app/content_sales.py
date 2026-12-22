"""Contenido -> ventas: qué videos y LIVE mueven unidades, de qué SKU y cuántos días después de publicar.

Fuentes (solo lectura):
  * `AffiliateOrder` (órdenes atribuidas a un video o LIVE de creador): fecha, SKU maestro, unidades y base de comisión
    (que aquí hace de "venta atribuida"). Enlaza con `VideoPerformance.video_id` / `LiveSession.external_id`.
  * `VideoPerformance` / `LiveSession`: fecha de publicación o inicio, vistas, creador y título.
  * `TrafficDaily`: GMV diario por origen (VIDEO, LIVE, PRODUCT_CARD, ALL) de TODA la tienda, incluido el contenido propio.

Lo que NO se puede saber: el contenido propio (cuenta orgánica) no trae órdenes enlazadas, solo vistas; por eso la
mezcla diaria sale de `TrafficDaily` y el desfase y el ranking, solo del contenido de creadores.

Desfase = días entre publicar (o iniciar el LIVE) y la fecha de la orden. Las zonas horarias pueden mover una orden un
día, así que -1 se trata como 0 y lo anterior se descarta. Todas las funciones de cálculo son puras.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AffiliateOrder, LiveSession, TrafficDaily, VideoPerformance

CONTENT_TYPES: Final = ("VIDEO", "LIVE")
DEFAULT_DAYS: Final = 30
TOP_CONTENT: Final = 60  # contenidos que salen en el ranking
TOP_SKUS_PER_CONTENT: Final = 3
# (clave, desde, hasta) en días desde la publicación; `None` = sin tope
LAG_BUCKETS: Final[tuple[tuple[str, int, int | None], ...]] = (
    ("0", 0, 0),
    ("1", 1, 1),
    ("2", 2, 2),
    ("3-7", 3, 7),
    ("8-14", 8, 14),
    ("15-30", 15, 30),
    ("31+", 31, None),
)
CONCENTRATED_SHARE: Final = (
    0.5  # el 10 % de contenidos que pasa de esto de las ventas = dependencia
)
FAST_SHARE: Final = 0.7  # porción de unidades vendidas en los primeros 3 días desde la cual el contenido "se agota rápido"
SLOW_MEDIAN_DAYS: Final = 7
UNLINKED_ALERT: Final = 0.10
MIN_LAG_UNITS: Final = 20  # con menos unidades el desfase es anécdota, no una lectura


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _day(value: datetime | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC).date() if value.tzinfo else value.date()
    return value


def lag_days(order_day: date, started: datetime | date | None) -> int | None:
    """Días entre publicar y la orden; `None` si no hay fecha de publicación o la orden es muy anterior a ella."""
    base = _day(started)
    if base is None:
        return None
    days = (order_day - base).days
    if days < -1:
        return None
    return max(days, 0)


def weighted_median(pairs: list[tuple[int, float]]) -> float | None:
    """Mediana de `valor` ponderada por peso (unidades)."""
    data = sorted((v, w) for v, w in pairs if w > 0)
    total = sum(w for _, w in data)
    if total <= 0:
        return None
    acc = 0.0
    for value, weight in data:
        acc += weight
        if acc >= total / 2:
            return float(value)
    return float(data[-1][0])


def lag_distribution(pairs: list[tuple[int, float]]) -> dict[str, Any]:
    """Unidades por tramo de días desde publicar, con su porción acumulada y la mediana."""
    total = sum(w for _, w in pairs)
    rows: list[dict[str, Any]] = []
    cumulative = 0.0
    for key, lo, hi in LAG_BUCKETS:
        units = sum(w for d, w in pairs if d >= lo and (hi is None or d <= hi))
        cumulative += units
        rows.append(
            {
                "bucket": key,
                "units": round(units),
                "share": round(units / total, 4) if total else 0.0,
                "cumulative": round(cumulative / total, 4) if total else 0.0,
            }
        )
    return {
        "units": round(total),
        "median_days": weighted_median(pairs),
        "buckets": rows,
    }


def _meta_for(
    order: dict[str, Any],
    videos: dict[str, dict[str, Any]],
    lives: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    return (videos if order["content_type"] == "VIDEO" else lives).get(
        order["content_id"]
    )


def build_content(
    orders: list[dict[str, Any]],
    videos: dict[str, dict[str, Any]],
    lives: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Una fila por video o LIVE con ventas, unidades, SKU, vistas y desfase. Las órdenes sin contenido conocido se omiten."""
    acc: dict[tuple[str, str], dict[str, Any]] = {}
    for o in orders:
        meta = _meta_for(o, videos, lives)
        if meta is None:
            continue
        key = (o["content_type"], o["content_id"])
        row = acc.get(key)
        if row is None:
            row = acc[key] = {
                "type": o["content_type"],
                "id": o["content_id"],
                "creator": meta.get("username") or o["creator"],
                "title": meta.get("title"),
                "started_at": meta.get("started_at"),
                "views": meta.get("views"),
                "units": 0,
                "sales": 0.0,
                "orders": set(),
                "skus": Counter(),
                "lags": [],
            }
        row["units"] += o["units"]
        row["sales"] += o["sales"]
        row["orders"].add(o["order_id"])
        row["skus"][o["sku"]] += o["units"]
        lag = lag_days(o["order_day"], meta.get("started_at"))
        if lag is not None:
            row["lags"].append((lag, float(o["units"])))
    out: list[dict[str, Any]] = []
    for row in acc.values():
        views = row["views"]
        started = row["started_at"]
        out.append(
            {
                "type": row["type"],
                "id": row["id"],
                "creator": row["creator"],
                "title": row["title"],
                "started_at": started.isoformat() if started else None,
                "views": views,
                "units": row["units"],
                "orders": len(row["orders"]),
                "sales": round(row["sales"], 2),
                "sales_per_1k_views": round(row["sales"] / views * 1000, 2)
                if views
                else None,
                "median_lag_days": weighted_median(row["lags"]),
                "skus": [
                    {"sku": s, "units": u}
                    for s, u in row["skus"].most_common(TOP_SKUS_PER_CONTENT)
                ],
            }
        )
    out.sort(key=lambda r: (-r["sales"], -r["units"], r["id"]))
    return out


def build_skus(
    orders: list[dict[str, Any]],
    videos: dict[str, dict[str, Any]],
    lives: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Por SKU: unidades y ventas por video y por LIVE, cuántos contenidos y creadores lo mueven y cuánto depende del mejor."""
    per: dict[str, dict[str, Any]] = {}
    for o in orders:
        meta = _meta_for(o, videos, lives)
        if meta is None:
            continue
        row = per.setdefault(
            o["sku"],
            {
                "video_units": 0,
                "live_units": 0,
                "sales": 0.0,
                "by_content": defaultdict(float),
                "creators": set(),
                "lags": [],
            },
        )
        row["video_units" if o["content_type"] == "VIDEO" else "live_units"] += o[
            "units"
        ]
        row["sales"] += o["sales"]
        row["by_content"][(o["content_type"], o["content_id"])] += o["sales"]
        if o["creator"]:
            row["creators"].add(o["creator"])
        lag = lag_days(o["order_day"], meta.get("started_at"))
        if lag is not None:
            row["lags"].append((lag, float(o["units"])))
    out: list[dict[str, Any]] = []
    for sku, row in per.items():
        top = max(row["by_content"].values(), default=0.0)
        out.append(
            {
                "sku": sku,
                "video_units": row["video_units"],
                "live_units": row["live_units"],
                "units": row["video_units"] + row["live_units"],
                "sales": round(row["sales"], 2),
                "contents": len(row["by_content"]),
                "creators": len(row["creators"]),
                "top_content_share": round(top / row["sales"], 4)
                if row["sales"]
                else None,
                "median_lag_days": weighted_median(row["lags"]),
            }
        )
    out.sort(key=lambda r: (-r["sales"], r["sku"]))
    return out


def daily_sources(traffic: list[tuple[date, str, float | None]]) -> dict[str, Any]:
    """GMV diario por origen (video, LIVE, tarjeta de producto y otros) y su peso sobre el total."""
    by_day: dict[date, dict[str, float]] = defaultdict(dict)
    for day, source, gmv in traffic:
        by_day[day][source] = _f(gmv)
    days: list[dict[str, Any]] = []
    totals = dict.fromkeys(("video", "live", "product_card", "other"), 0.0)
    for day in sorted(by_day):
        d = by_day[day]
        video, live, card = (
            d.get("VIDEO", 0.0),
            d.get("LIVE", 0.0),
            d.get("PRODUCT_CARD", 0.0),
        )
        other = max(d.get("ALL", 0.0) - video - live - card, 0.0)
        parts = {"video": video, "live": live, "product_card": card, "other": other}
        for k, v in parts.items():
            totals[k] += v
        days.append(
            {
                "day": day.isoformat(),
                **{k: round(v, 2) for k, v in parts.items()},
                "total": round(sum(parts.values()), 2),
            }
        )
    grand = sum(totals.values())
    return {
        "days": days,
        "totals": {k: round(v, 2) for k, v in totals.items()},
        "shares": {k: round(v / grand, 4) if grand else 0.0 for k, v in totals.items()},
        "total": round(grand, 2),
    }


def concentration(contents: list[dict[str, Any]]) -> dict[str, Any]:
    """Qué parte de las ventas atribuidas se lleva el 10 % de contenidos con más ventas."""
    sales = sorted((c["sales"] for c in contents), reverse=True)
    total = sum(sales)
    top_n = max(1, round(len(sales) * 0.1)) if sales else 0
    return {
        "contents": len(sales),
        "top_n": top_n,
        "top_share": round(sum(sales[:top_n]) / total, 4) if total else None,
    }


def findings_for(
    *,
    sources: dict[str, Any],
    conc: dict[str, Any],
    lag: dict[str, dict[str, Any]],
    unlinked_share: float,
) -> list[dict[str, Any]]:
    """Lecturas clave en códigos con cifras (el texto lo arma el cliente en el idioma de la pantalla)."""
    out: list[dict[str, Any]] = []
    if sources["total"] > 0:
        shares = sources["shares"]
        out.append(
            {
                "code": "content_share",
                "share": round(shares["video"] + shares["live"], 4),
                "video": shares["video"],
                "live": shares["live"],
            }
        )
    if (
        conc["top_share"] is not None
        and conc["contents"] >= 10
        and conc["top_share"] >= CONCENTRATED_SHARE
    ):
        out.append(
            {
                "code": "concentrated",
                "share": conc["top_share"],
                "top_n": conc["top_n"],
                "contents": conc["contents"],
            }
        )
    for kind in ("video", "live"):
        dist = lag.get(kind)
        if not dist or dist["units"] < MIN_LAG_UNITS or dist["median_days"] is None:
            continue
        early = next(
            (b["cumulative"] for b in dist["buckets"] if b["bucket"] == "2"), 0
        )
        if early >= FAST_SHARE:
            out.append({"code": "fast_decay", "kind": kind, "share": early})
        elif dist["median_days"] >= SLOW_MEDIAN_DAYS:
            out.append(
                {"code": "slow_burn", "kind": kind, "median_days": dist["median_days"]}
            )
    if unlinked_share >= UNLINKED_ALERT:
        out.append({"code": "unlinked", "share": round(unlinked_share, 4)})
    return out


async def _load_orders(
    session: AsyncSession, start: date, end: date
) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(
            AffiliateOrder.external_order_id,
            AffiliateOrder.order_date,
            AffiliateOrder.creator_username,
            AffiliateOrder.content_type,
            AffiliateOrder.content_id,
            AffiliateOrder.sku,
            AffiliateOrder.units,
            AffiliateOrder.commission_base,
        ).where(
            AffiliateOrder.order_date >= start,
            AffiliateOrder.order_date <= end,
            AffiliateOrder.content_type.in_(CONTENT_TYPES),
            AffiliateOrder.content_id.is_not(None),
            AffiliateOrder.sku.is_not(None),
        )
    )
    return [
        {
            "order_id": oid,
            "order_day": day,
            "creator": creator,
            "content_type": ctype,
            "content_id": cid,
            "sku": sku,
            "units": int(units or 0),
            "sales": _f(base),
        }
        for oid, day, creator, ctype, cid, sku, units, base in rows.all()
    ]


async def _load_meta(
    session: AsyncSession, orders: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    video_ids = {o["content_id"] for o in orders if o["content_type"] == "VIDEO"}
    live_ids = {o["content_id"] for o in orders if o["content_type"] == "LIVE"}
    videos: dict[str, dict[str, Any]] = {}
    if video_ids:
        # un video puede tener varias ventanas de medición: se queda con la más reciente
        newest: dict[str, date] = {}
        for v in (
            await session.scalars(
                select(VideoPerformance).where(VideoPerformance.video_id.in_(video_ids))
            )
        ).all():
            window = v.window_end or date.min
            if v.video_id in newest and window <= newest[v.video_id]:
                continue
            newest[v.video_id] = window
            videos[v.video_id] = {
                "username": v.username,
                "title": v.title,
                "started_at": v.posted_at,
                "views": v.views,
            }
    lives: dict[str, dict[str, Any]] = {}
    if live_ids:
        for s in (
            await session.scalars(
                select(LiveSession).where(LiveSession.external_id.in_(live_ids))
            )
        ).all():
            lives[s.external_id] = {
                "username": s.username,
                "title": s.title,
                "started_at": s.start_at,
                "views": None,
            }
    return videos, lives


async def content_sales_report(
    session: AsyncSession, *, start: date | None = None, end: date | None = None
) -> dict[str, Any]:
    """Informe completo de contenido -> ventas para el rango (por defecto, los últimos 30 días)."""
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
    orders = await _load_orders(session, start, end)
    videos, lives = await _load_meta(session, orders)

    traffic = (
        await session.execute(
            select(TrafficDaily.day, TrafficDaily.source, TrafficDaily.gmv).where(
                TrafficDaily.day >= start, TrafficDaily.day <= end
            )
        )
    ).all()
    sources = daily_sources([(d, s, g) for d, s, g in traffic])

    contents = build_content(orders, videos, lives)
    skus = build_skus(orders, videos, lives)
    lag_pairs: dict[str, list[tuple[int, float]]] = {"video": [], "live": []}
    linked: list[dict[str, Any]] = []
    for o in orders:
        meta = _meta_for(o, videos, lives)
        if meta is None:
            continue
        linked.append(o)
        lag = lag_days(o["order_day"], meta.get("started_at"))
        if lag is not None:
            lag_pairs[o["content_type"].lower()].append((lag, float(o["units"])))
    lag = {k: lag_distribution(v) for k, v in lag_pairs.items()}

    unlinked_share = 1 - len(linked) / len(orders) if orders else 0.0
    conc = concentration(contents)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "summary": {
            "orders": len(orders),
            "linked_orders": len(linked),
            "unlinked_share": round(unlinked_share, 4),
            "units": sum(o["units"] for o in linked),
            "sales": round(sum(o["sales"] for o in linked), 2),
            "contents": len(contents),
            "video_units": sum(
                o["units"] for o in linked if o["content_type"] == "VIDEO"
            ),
            "live_units": sum(
                o["units"] for o in linked if o["content_type"] == "LIVE"
            ),
            "top_share": conc["top_share"],
            "top_n": conc["top_n"],
            "median_lag_video": lag["video"]["median_days"],
            "median_lag_live": lag["live"]["median_days"],
        },
        "sources": sources,
        "lag": lag,
        "contents": contents[:TOP_CONTENT],
        "skus": skus,
        "findings": findings_for(
            sources=sources, conc=conc, lag=lag, unlinked_share=unlinked_share
        ),
    }
