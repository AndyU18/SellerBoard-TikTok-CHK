"""Retorno por creador: lo que se paga (comisión y muestras) contra lo que vende, y dónde se pierde el embudo.

Complementa `creator_profit` (utilidad por creador, video y LIVE) y `creators` (a quién repetirle muestra) con dos
cosas que ninguno mide:

  1. RETORNO DE LO PAGADO: comisión + costo de muestras contra las ventas atribuidas.
       tasa efectiva     = comisión / ventas atribuidas
       ventas por $1     = ventas atribuidas / comisión
       retorno (ROI)     = utilidad / (comisión + costo de muestras)
     La utilidad ya viene descontando comisión, muestras, promo, envío, reembolsos y costo del producto
     (`creator_profit`), así que ROI >= 0 significa que el creador cubrió lo que costó y ROI < 0 que se perdió dinero.

  2. EMBUDO DEL CREADOR con `sales.video_performance`: videos -> vistas -> clics (vistas x CTR) -> órdenes -> GMV.
       CTR = clics / vistas, clic a orden = órdenes / clics, GMV por 1.000 vistas.
     Dice DÓNDE falla: poco alcance, el video no genera clics o el clic no compra.

Reglas:
  - El embudo sale de la ventana sincronizada de videos (máx. 60 días) y el dinero del rango pedido: no son el
    mismo periodo, y la pantalla lo avisa. No se mezclan en ninguna razón.
  - El CTR se acota a 1 (TikTok reporta valores imposibles en videos de pocas vistas).
  - Los umbrales se comparan contra la MEDIANA de los creadores con volumen, no contra un número fijo: el CTR
    de un video de TikTok no tiene una referencia universal.
  - Una alerta necesita volumen (`MIN_VIEWS`, `MIN_CLICKS`, `MIN_ORDERS`) para no señalar a quien tiene 3 vistas.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.creator_profit import creator_profit_report
from app.models import VideoPerformance

MIN_VIEWS = 5000
MIN_CLICKS = 100
MIN_ORDERS = 5
LOW_FACTOR = 0.5  # CTR o clic-a-orden bajo la mitad de la mediana
EXPENSIVE_FACTOR = 1.5  # tasa efectiva 1.5 veces la del conjunto
LOSS_MIN_ORDERS = 3


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _ratio(num: float, den: float) -> float | None:
    return num / den if den > 0 else None


def _r(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def build_creator_return(
    profit_rows: list[dict[str, Any]], videos: list[dict[str, Any]]
) -> dict[str, Any]:
    """Una fila por creador con retorno y embudo, más el resumen. Función pura.

    profit_rows: filas de `creator_profit_report(level="creator")`; videos: {username, views, ctr, orders, gmv}.
    """
    funnel: dict[str, dict[str, float]] = defaultdict(
        lambda: {"videos": 0, "views": 0.0, "clicks": 0.0, "orders": 0.0, "gmv": 0.0}
    )
    for v in videos:
        name = (v["username"] or "").strip().lower()
        if not name:
            continue
        f = funnel[name]
        views = _f(v["views"])
        f["videos"] += 1
        f["views"] += views
        f["clicks"] += views * min(max(_f(v["ctr"]), 0.0), 1.0)
        f["orders"] += _f(v["orders"])
        f["gmv"] += _f(v["gmv"])

    money: dict[str, dict[str, Any]] = {}
    for r in profit_rows:
        name = (r["creator"] or r["key"] or "").strip()
        if name:
            money[name.lower()] = {**r, "_name": name}

    names = set(money) | {n for n, f in funnel.items() if f["views"] > 0}
    total_sales = sum(_f(m["sales"]) for m in money.values())
    total_commission = sum(_f(m["commission"]) for m in money.values())
    overall_rate = _ratio(total_commission, total_sales)

    # medianas de referencia: solo creadores con volumen suficiente
    ctrs = [
        f["clicks"] / f["views"] for f in funnel.values() if f["views"] >= MIN_VIEWS
    ]
    conv = [
        f["orders"] / f["clicks"] for f in funnel.values() if f["clicks"] >= MIN_CLICKS
    ]
    median_ctr, median_conv = _median(ctrs), _median(conv)
    median_views = _median(
        [f["views"] for f in funnel.values() if f["views"] >= MIN_VIEWS]
    )

    rows = []
    for name in names:
        m, f = money.get(name), funnel.get(name)
        sales = _f(m["sales"]) if m else 0.0
        commission = _f(m["commission"]) if m else 0.0
        samples = _f(m["sample_cost"]) if m else 0.0
        profit = _f(m["profit"]) if m else 0.0
        orders = int(m["orders"]) if m else 0
        cost = commission + samples
        roi = _ratio(profit, cost)
        rate = _ratio(commission, sales)
        views = f["views"] if f else 0.0
        clicks = f["clicks"] if f else 0.0
        ctr = _ratio(clicks, views)
        click_to_order = _ratio(f["orders"], clicks) if f else None
        flags: list[str] = []
        if f and views >= MIN_VIEWS and f["orders"] == 0:
            flags.append("no_conversion")
        elif (
            f
            and median_ctr
            and ctr is not None
            and views >= MIN_VIEWS
            and ctr < median_ctr * LOW_FACTOR
        ):
            flags.append("low_ctr")
        elif (
            f
            and median_conv
            and click_to_order is not None
            and clicks >= MIN_CLICKS
            and click_to_order < median_conv * LOW_FACTOR
        ):
            flags.append("low_conversion")
        if (
            overall_rate
            and rate is not None
            and orders >= MIN_ORDERS
            and rate > overall_rate * EXPENSIVE_FACTOR
        ):
            flags.append("expensive")
        if m and orders >= LOSS_MIN_ORDERS and profit < 0:
            flags.append("loses_money")
        # Escalar: rinde lo pagado y tiene poco alcance medido. Con una fuga de embudo, una comisión cara o pérdidas,
        # pedir más alcance no arregla nada; sin videos medidos no se sabe si el alcance es poco.
        if (
            m
            and not flags
            and orders >= MIN_ORDERS
            and cost > 0
            and profit >= cost
            and median_views
            and 0 < views < median_views
        ):
            flags.append("scale")
        rows.append(
            {
                "creator": m["_name"] if m else name,
                "orders": orders,
                "units": int(m["units"]) if m else 0,
                "sales": _r(sales, 2),
                "commission": _r(commission, 2),
                "commission_rate": _r(rate),
                "sales_per_dollar": _r(_ratio(sales, commission), 2),
                "sample_cost": _r(samples, 2),
                "profit": _r(profit, 2),
                "roi": _r(roi, 3),
                "videos": int(f["videos"]) if f else 0,
                "views": int(views),
                "clicks": int(clicks),
                "video_orders": int(f["orders"]) if f else 0,
                "video_gmv": _r(f["gmv"], 2) if f else 0.0,
                "ctr": _r(ctr),
                "click_to_order": _r(click_to_order),
                "gmv_per_1k_views": _r(_ratio(f["gmv"] * 1000, views), 2)
                if f
                else None,
                "flags": flags,
            }
        )
    rows.sort(key=lambda r: (-(r["sales"] or 0), -r["views"], r["creator"]))

    top5 = sorted((_f(m["commission"]) for m in money.values()), reverse=True)[:5]
    paid = [m for m in money.values() if _f(m["commission"]) > 0]
    all_views = sum(f["views"] for f in funnel.values())
    all_clicks = sum(f["clicks"] for f in funnel.values())
    all_orders = sum(f["orders"] for f in funnel.values())
    total_samples = sum(_f(m["sample_cost"]) for m in money.values())
    total_profit = sum(_f(m["profit"]) for m in money.values())
    return {
        "summary": {
            "creators": len(rows),
            "paid_creators": len(paid),
            "sales": _r(total_sales, 2),
            "commission": _r(total_commission, 2),
            "commission_rate": _r(overall_rate),
            "sales_per_dollar": _r(_ratio(total_sales, total_commission), 2),
            "sample_cost": _r(total_samples, 2),
            "profit": _r(total_profit, 2),
            "roi": _r(_ratio(total_profit, total_commission + total_samples), 3),
            "profitable": sum(1 for m in paid if _f(m["profit"]) > 0),
            "losing": sum(1 for r in rows if "loses_money" in r["flags"]),
            "top5_commission_share": _r(_ratio(sum(top5), total_commission)),
            "videos": int(sum(f["videos"] for f in funnel.values())),
            "views": int(all_views),
            "clicks": int(all_clicks),
            "video_orders": int(all_orders),
            "ctr": _r(_ratio(all_clicks, all_views)),
            "click_to_order": _r(_ratio(all_orders, all_clicks)),
            "median_ctr": _r(median_ctr),
            "median_click_to_order": _r(median_conv),
            "flagged": sum(1 for r in rows if r["flags"]),
            "min_views": MIN_VIEWS,
            "min_clicks": MIN_CLICKS,
            "min_orders": MIN_ORDERS,
            "low_factor": LOW_FACTOR,
            "expensive_factor": EXPENSIVE_FACTOR,
        },
        "creators": rows,
    }


async def creator_return_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    limit: int = 300,
) -> dict[str, Any]:
    """Une la utilidad por creador con el rendimiento de sus videos y arma el informe. Solo lectura."""
    profit = await creator_profit_report(
        session, start=start, end=end, level="creator", limit=100_000
    )
    q = select(
        VideoPerformance.username,
        VideoPerformance.views,
        VideoPerformance.click_through_rate,
        VideoPerformance.orders,
        VideoPerformance.gmv,
    )
    if start:
        q = q.where(
            VideoPerformance.posted_at.is_(None)
            | (VideoPerformance.posted_at >= datetime.combine(start, time.min, UTC))
        )
    if end:
        q = q.where(
            VideoPerformance.posted_at.is_(None)
            | (VideoPerformance.posted_at <= datetime.combine(end, time.max, UTC))
        )
    videos = [
        {"username": u, "views": v, "ctr": c, "orders": o, "gmv": g}
        for u, v, c, o, g in (await session.execute(q)).all()
    ]
    out = build_creator_return(profit["rows"], videos)
    out["creators"] = out["creators"][:limit]
    out["summary"]["affiliate_sales"] = _r(_f(profit["summary"]["affiliate_sales"]), 2)
    out["summary"]["affiliate_share_of_sales"] = _r(
        profit["summary"]["affiliate_share_of_sales"]
    )
    return out
