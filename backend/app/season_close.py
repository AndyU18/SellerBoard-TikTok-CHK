"""Cierre de temporada (XMAS): qué porcentaje se vendió por SKU, cuándo conviene liquidar y cuánto capital queda inmovilizado.

Una temporada es una ventana de fechas (por defecto 1 de octubre a 25 de diciembre del año en curso). Por SKU:

  * vendido        unidades y venta bruta de la ventana, hasta hoy (todos los canales).
  * % vendido      vendido / (vendido + existencias de hoy en canales y bodega): cuánto de lo disponible ya salió.
  * por llegar     tránsito y producción que llegan antes del cierre suman a lo vendible; lo que llega después ya es
                   sobrante (la temporada no lo alcanza).
  * proyección     al ritmo actual (mezcla 7/30 días del Planificador) y los días que faltan: cuánto se vende y cuánto
                   sobra al cierre. El sobrante a costo es el capital inmovilizado.
  * cobertura      ventas proyectadas / unidades vendibles hasta el cierre. Decide el estado:
                     >= 1              `on_track` (o `sells_out` si se agota con más de `EARLY_DAYS` de margen)
                     entre 0.7 y 1     `markdown_soon`: empezar a rebajar `markdown_days` antes del cierre
                     < 0.7             `liquidate_now`: no alcanza al ritmo actual; conviene liquidar ya
                   Cerrada la temporada: `leftover` si sobra, `sold_out` si no. Sin ventas recientes y con stock: `no_sales`.

No estima cuánto sube la venta al rebajar el precio ni a qué precio liquidar: señala SKU y fechas; el precio sale de
Precios → Recomendaciones. Solo lectura.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OrderLine, Product
from app.planner import Params, PlannerData, build_report, load_planner_data

DEFAULT_START = (10, 1)
DEFAULT_END = (12, 25)
DEFAULT_MARKDOWN_DAYS = 14
EARLY_DAYS = 7  # se agota con más de esto de margen antes del cierre
TIGHT_COVERAGE = 0.7
STATUS_ORDER = ("liquidate_now", "leftover", "markdown_soon", "no_sales", "on_track", "sells_out", "sold_out")


def default_window(today: date) -> tuple[date, date]:
    """1-oct → 25-dic del año en curso (pasado el 25-dic, la temporada que acaba de cerrar)."""
    return date(today.year, *DEFAULT_START), date(today.year, *DEFAULT_END)


def classify_sku(
    *, stock: int, inbound_in_time: int, inbound_late: int, daily: float, days_left: int, sold: int
) -> dict[str, Any]:
    """Estado y números de cierre de un SKU (pura: recibe todo ya calculado)."""
    sellable = stock + inbound_in_time
    projected = min(float(sellable), daily * days_left)
    leftover = max(0.0, sellable - daily * days_left) + inbound_late
    coverage = (daily * days_left) / sellable if sellable > 0 else None
    markdown_from: int | None = None  # días desde hoy

    if stock + inbound_in_time + inbound_late <= 0:
        status = "sold_out"
    elif days_left <= 0:
        status = "leftover" if leftover > 0 else "sold_out"
    elif daily <= 0:
        status = "no_sales"
    elif coverage is None:  # nada vendible hasta el cierre y todo llega tarde
        status = "leftover"
    elif coverage >= 1:
        status = "sells_out" if stock / daily < days_left - EARLY_DAYS and not inbound_in_time else "on_track"
    elif coverage >= TIGHT_COVERAGE:
        status = "markdown_soon"
    else:
        status = "liquidate_now"
        markdown_from = 0
    return {
        "status": status,
        "sell_through": sold / (sold + stock) if sold + stock > 0 else None,
        "projected_sales": projected,
        "leftover_units": leftover,
        "coverage": coverage,
        "markdown_from_days": markdown_from,
    }


async def _season_sales(session: AsyncSession, start: date, end: date) -> dict[str, tuple[int, float]]:
    rows = await session.execute(
        select(Product.sku, func.sum(OrderLine.units), func.sum(OrderLine.gross_sales))
        .join(Product, OrderLine.product_id == Product.id)
        .where(OrderLine.order_date >= start, OrderLine.order_date <= end)
        .group_by(Product.sku)
    )
    return {sku: (int(u or 0), float(g or 0)) for sku, u, g in rows.all()}


def _matches(sku: str, name: str | None, words: list[str]) -> bool:
    text = f"{sku} {name or ''}".lower()
    return not words or any(w in text for w in words)


def build_close(
    data: PlannerData, report: dict[str, Any], sales: dict[str, tuple[int, float]], *, start: date, end: date, today: date,
    markdown_days: int, match: list[str],
) -> dict[str, Any]:
    days_left = max(0, (end - today).days)
    plan = {r["sku"]: r for r in report["rows"]}
    rows: list[dict[str, Any]] = []
    for sku in sorted(set(plan) | set(sales)):
        p = plan.get(sku)
        if not _matches(sku, p["product_name"] if p else None, match):
            continue
        sold, revenue = sales.get(sku, (0, 0.0))
        stock = int(p["sellable"] + p["warehouse"]) if p else 0
        inp = data.inputs.get(sku)
        pipeline = inp.pipeline if inp else []
        inbound_in_time = sum(q for q, d in pipeline if d is not None and max(d, today) <= end)
        inbound_late = sum(q for q, d in pipeline if d is None or max(d, today) > end)
        if sold == 0 and stock + inbound_in_time + inbound_late == 0:
            continue
        daily = p["daily_units"] if p else 0.0
        unit_cost = p["unit_cost"] if p else 0.0
        c = classify_sku(
            stock=stock, inbound_in_time=inbound_in_time, inbound_late=inbound_late, daily=daily, days_left=days_left, sold=sold
        )
        if c["status"] == "markdown_soon":
            c["markdown_from_days"] = max(0, days_left - markdown_days)
        rows.append({
            "sku": sku, "product_name": p["product_name"] if p else None, "units_sold": sold, "revenue": revenue,
            "stock": stock, "inbound_in_time": inbound_in_time, "inbound_late": inbound_late, "daily_units": daily,
            "unit_cost": unit_cost, "has_cost": unit_cost > 0,
            "capital_stuck": c["leftover_units"] * unit_cost,
            "stock_value": (stock + inbound_in_time + inbound_late) * unit_cost,
            "markdown_from": (today + timedelta(days=c["markdown_from_days"])).isoformat() if c["markdown_from_days"] is not None else None,
            **c,
        })
    rows.sort(key=lambda r: (STATUS_ORDER.index(r["status"]), -r["capital_stuck"], r["sku"]))
    sold_total = sum(r["units_sold"] for r in rows)
    available = sold_total + sum(r["stock"] for r in rows)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat(), "days_left": days_left, "closed": today > end},
        "params": {"markdown_days": markdown_days, "match": match},
        "summary": {
            "skus": len(rows),
            "units_sold": sold_total,
            "revenue": sum(r["revenue"] for r in rows),
            "sell_through": sold_total / available if available else None,
            "leftover_units": sum(r["leftover_units"] for r in rows),
            "capital_stuck": sum(r["capital_stuck"] for r in rows),
            "stock_value": sum(r["stock_value"] for r in rows),
            "without_cost": sum(1 for r in rows if not r["has_cost"] and r["leftover_units"] > 0),
            **{s: sum(1 for r in rows if r["status"] == s) for s in STATUS_ORDER},
        },
        "rows": rows,
    }


async def season_close_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    markdown_days: int = DEFAULT_MARKDOWN_DAYS,
    match: list[str] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    d_start, d_end = default_window(today)
    start, end = start or d_start, end or d_end
    data = await load_planner_data(session, today)
    report = build_report(data, Params())
    sales = await _season_sales(session, start, min(today, end))
    return build_close(
        data, report, sales, start=start, end=end, today=today, markdown_days=markdown_days,
        match=[w.strip().lower() for w in (match or []) if w.strip()],
    )
