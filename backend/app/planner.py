"""Planificador de inventario unificado: qué hay, dónde, cuánto dura, cuándo pedir y cómo repartir la bodega.

Por SKU maestro junta cuatro fuentes:

    existencias en los canales   `listing_stock` (FBA de Amazon, TikTok Shop, Walmart), por canal
    bodega                       `warehouse_stock` (descarga de NetSuite, menos lo comprometido)
    en tránsito y en producción  `supply_line` (embarques y órdenes de compra, con su fecha de llegada)
    ritmo de venta               `order_line`: últimos 7 y 30 días por canal, mezclados con un peso configurable

y calcula (las funciones puras no tocan la base, para poder probarlas con números a mano):

    días de inventario    de lo vendible hoy y de toda la red (canales + bodega)
    fecha de agotamiento  cuándo se acaba todo lo que hay; si la próxima llegada es posterior, hay un hueco sin stock
    cuándo y cuánto pedir mismo criterio que `reorder` (entrega + colchón + días a cubrir) pero descontando bodega,
                          tránsito y producción, que `reorder` no ve
    reparto de la bodega  unidades a mover a cada canal para que todos queden con los mismos días de cobertura

Solo recomienda: nada se escribe en los marketplaces.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import load_cost_history
from app.models import (
    Account,
    ListingStock,
    OrderLine,
    Product,
    SalesHistoryDaily,
    SkuAlias,
    SupplyLine,
    WarehouseStock,
)
from app.reorder import (
    DEFAULT_COVER_DAYS,
    DEFAULT_LEAD_TIME_DAYS,
    DEFAULT_SAFETY_DAYS,
    OVERSTOCK_DAYS,
    STATUS_ORDER,
    classify,
)

CHANNELS = ("amazon", "tiktok_shop", "walmart")
DEFAULT_RECENT_WEIGHT = 0.5  # peso de los últimos 7 días frente a los 30 (0 = solo 30 días, 1 = solo 7)
LONG_WINDOW = 30
SHORT_WINDOW = 7


@dataclass(frozen=True)
class Params:
    lead: int = DEFAULT_LEAD_TIME_DAYS
    safety: int = DEFAULT_SAFETY_DAYS
    cover: int = DEFAULT_COVER_DAYS
    multiplier: float = 1.0
    recent_weight: float = DEFAULT_RECENT_WEIGHT


@dataclass
class SkuInput:
    sku: str
    name: str | None = None
    stock: dict[str, int] = field(default_factory=dict)  # vendible por canal
    wh: int = 0  # bodega disponible (en mano menos comprometido)
    transit: int = 0
    production: int = 0
    units7: dict[str, int] = field(default_factory=dict)
    units30: dict[str, int] = field(default_factory=dict)
    pipeline: list[tuple[int, date | None]] = field(default_factory=list)  # (unidades, llegada) de tránsito y producción
    unit_cost: float = 0.0


# ---------------------------------------------------------------------------------------------- funciones puras


def blend_daily(units7: int, units30: int, recent_weight: float = DEFAULT_RECENT_WEIGHT, multiplier: float = 1.0) -> float:
    """Unidades por día: mezcla del ritmo de la última semana con el del último mes (x multiplicador de temporada)."""
    w = min(1.0, max(0.0, recent_weight))
    return (w * units7 / SHORT_WINDOW + (1 - w) * units30 / LONG_WINDOW) * multiplier


def allocate_warehouse(wh_units: int, daily: dict[str, float], stock: dict[str, int], max_cover_days: float) -> dict[str, int]:
    """Reparte la bodega para que cada canal con ventas quede con los mismos días de cobertura.

    Busca el nivel de cobertura T (en días) tal que sum(max(0, ritmo_c x T - stock_c)) = bodega, sin pasar de
    `max_cover_days`; los canales sin ventas no reciben nada y lo que no se reparte se queda en bodega.
    Las fracciones se asignan por mayor residuo para que el total sea exacto.
    """
    active = {c: d for c, d in daily.items() if d > 0}
    if wh_units <= 0 or not active:
        return {}

    def needed(t: float) -> float:
        return sum(max(0.0, d * t - stock.get(c, 0)) for c, d in active.items())

    if needed(max_cover_days) <= wh_units:
        t = max_cover_days
    else:
        lo, hi = 0.0, max_cover_days
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if needed(mid) > wh_units else (mid, hi)
        t = lo
    raw = {c: max(0.0, d * t - stock.get(c, 0)) for c, d in active.items()}
    out = {c: math.floor(v) for c, v in raw.items()}
    leftover = min(wh_units, round(sum(raw.values()))) - sum(out.values())
    for c in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True):
        if leftover <= 0:
            break
        if raw[c] - out[c] > 0:
            out[c] += 1
            leftover -= 1
    return {c: u for c, u in out.items() if u > 0}


def next_arrival(pipeline: list[tuple[int, date | None]], today: date) -> date | None:
    """La llegada más próxima con fecha conocida (una fecha ya pasada cuenta como «hoy»)."""
    dates = [max(d, today) for qty, d in pipeline if qty > 0 and d is not None]
    return min(dates) if dates else None


def plan_sku(inp: SkuInput, params: Params, today: date) -> dict[str, Any]:
    stock = {c: inp.stock.get(c, 0) for c in CHANNELS}
    sellable = sum(inp.stock.values())
    daily_by = {
        c: blend_daily(inp.units7.get(c, 0), inp.units30.get(c, 0), params.recent_weight, params.multiplier)
        for c in set(CHANNELS) | set(inp.units7) | set(inp.units30)
    }
    daily = sum(daily_by.values())
    units_sold = sum(inp.units30.values())
    supply_total = sellable + inp.wh + inp.transit + inp.production
    status = classify(supply_total, daily, params.lead, params.safety, units_sold, OVERSTOCK_DAYS)

    def days_of(units: float) -> float | None:
        return units / daily if daily > 0 else None

    sellable_days = days_of(sellable)
    network_days = days_of(sellable + inp.wh)
    total_days = days_of(supply_total)
    stockout = today + timedelta(days=int(network_days)) if network_days is not None else None
    arrival = next_arrival(inp.pipeline, today)
    gap_days = 0
    if stockout is not None and arrival is not None and arrival > stockout:
        gap_days = (arrival - stockout).days
    # Sin nada en camino y con menos cobertura que el plazo de entrega: no hay de dónde salga el próximo lote.
    uncovered = daily > 0 and not inp.pipeline and network_days is not None and network_days < params.lead

    target = daily * (params.lead + params.safety + params.cover)
    order_qty = max(0, math.ceil(target - supply_total)) if daily > 0 else 0
    order_by = today + timedelta(days=int(total_days - params.lead)) if total_days is not None else None
    moves = allocate_warehouse(inp.wh, daily_by, inp.stock, max(params.cover, params.lead))
    excess = max(0.0, supply_total - target) if daily > 0 else float(supply_total)
    return {
        "sku": inp.sku,
        "product_name": inp.name,
        "status": status,
        "stock": stock,
        "sellable": sellable,
        "warehouse": inp.wh,
        "transit": inp.transit,
        "production": inp.production,
        "supply_total": supply_total,
        "daily_by_channel": {c: round(daily_by.get(c, 0.0), 3) for c in CHANNELS},
        "daily_units": daily,
        "sellable_days": sellable_days,
        "network_days": network_days,
        "stockout_date": stockout.isoformat() if stockout else None,
        "next_arrival": arrival.isoformat() if arrival else None,
        "gap_days": gap_days,
        "uncovered": uncovered,
        "order_qty": order_qty,
        "order_by": order_by.isoformat() if order_by else None,
        "days_late": max(0, math.ceil(params.lead - total_days)) if total_days is not None and status == "late" else 0,
        "moves": moves,
        "units_to_move": sum(moves.values()),
        "unit_cost": inp.unit_cost,
        "has_cost": inp.unit_cost > 0,
        "stock_value": (sellable + inp.wh) * inp.unit_cost,
        "order_cost": order_qty * inp.unit_cost,
        "excess_value": excess * inp.unit_cost if status in ("overstock", "dead") else 0.0,
    }


# ---------------------------------------------------------------------------------------------- carga de datos


@dataclass
class PlannerData:
    """Todo lo que el plan y el control leen de la base, ya resuelto a SKU maestro."""

    today: date
    inputs: dict[str, SkuInput]
    names: dict[str, str | None]
    unmatched: list[dict[str, Any]]  # SKU de bodega / tránsito / producción / canales que no existen como producto
    wh_rows: list[WarehouseStock]
    supply_rows: list[SupplyLine]
    snapshots: dict[str, dict[str, Any]]  # warehouse | production | transit → {rows, imported_at}


def _resolver(products: list[tuple[int, str]], aliases: list[tuple[str, int]]) -> dict[str, str]:
    """SKU escrito de cualquier forma (mayúsculas, alias) → SKU del producto maestro."""
    by_id = {pid: sku for pid, sku in products}
    out = {sku.upper(): sku for sku in by_id.values()}
    for alias, pid in aliases:
        if pid in by_id:
            out.setdefault(alias.strip().upper(), by_id[pid])
    return out


async def load_planner_data(session: AsyncSession, today: date | None = None) -> PlannerData:
    today = today or datetime.now(UTC).date()
    products = [(pid, sku) for pid, sku in (await session.execute(select(Product.id, Product.sku))).all()]
    aliases = [(a, pid) for a, pid in (await session.execute(select(SkuAlias.alias, SkuAlias.product_id))).all()]
    resolve = _resolver(products, aliases)
    names = {sku: name for sku, name in (await session.execute(select(Product.sku, Product.name))).all()}
    inputs: dict[str, SkuInput] = {}
    unmatched: list[dict[str, Any]] = []

    def slot(sku: str) -> SkuInput:
        if sku not in inputs:
            inputs[sku] = SkuInput(sku=sku, name=names.get(sku))
        return inputs[sku]

    # existencias en los canales
    stock_q = select(ListingStock.sku, ListingStock.avail_to_sell, Account.channel_code).join(
        Account, ListingStock.account_id == Account.id
    )
    for sku, avail, channel in (await session.execute(stock_q)).all():
        master = resolve.get((sku or "").strip().upper())
        if master is None:
            if (avail or 0) > 0:
                unmatched.append({"sku": sku, "where": "channel", "qty": int(avail)})
            continue
        inp = slot(master)
        inp.stock[channel] = inp.stock.get(channel, 0) + int(avail or 0)

    # ritmo de venta
    since30 = today - timedelta(days=LONG_WINDOW)
    since7 = today - timedelta(days=SHORT_WINDOW)
    sold_q = (
        select(
            Product.sku,
            Account.channel_code,
            func.sum(case((OrderLine.order_date > since7, OrderLine.units), else_=0)),
            func.sum(OrderLine.units),
        )
        .join(Product, OrderLine.product_id == Product.id)
        .join(Account, OrderLine.account_id == Account.id)
        .where(OrderLine.order_date > since30)
        .group_by(Product.sku, Account.channel_code)
    )
    for sku, channel, u7, u30 in (await session.execute(sold_q)).all():
        inp = slot(sku)
        inp.units7[channel] = int(u7 or 0)
        inp.units30[channel] = int(u30 or 0)

    # Amazon no pasa por las órdenes: su ritmo sale del historial diario (lo mantiene al día `amazon_sales`)
    amazon_q = (
        select(
            SalesHistoryDaily.sku,
            func.sum(case((SalesHistoryDaily.day > since7, SalesHistoryDaily.units), else_=0)),
            func.sum(SalesHistoryDaily.units),
        )
        .where(SalesHistoryDaily.channel == "amazon", SalesHistoryDaily.day > since30, SalesHistoryDaily.day <= today)
        .group_by(SalesHistoryDaily.sku)
    )
    for sku, u7, u30 in (await session.execute(amazon_q)).all():
        master = resolve.get((sku or "").strip().upper())
        if master is None:
            continue
        inp = slot(master)
        if inp.units30.get("amazon"):  # si algún día Amazon trae órdenes propias, mandan ellas (no se suman dos veces)
            continue
        inp.units7["amazon"] = int(u7 or 0)
        inp.units30["amazon"] = int(u30 or 0)

    # bodega
    wh_rows = list((await session.scalars(select(WarehouseStock))).all())
    for r in wh_rows:
        master = resolve.get(r.sku.strip().upper())
        free = max(0, int(r.on_hand - r.committed))
        if master is None:
            if r.on_hand > 0:
                unmatched.append({"sku": r.sku, "where": "warehouse", "qty": int(r.on_hand)})
            continue
        slot(master).wh += free

    # tránsito y producción
    supply_rows = list((await session.scalars(select(SupplyLine))).all())
    for s in supply_rows:
        master = resolve.get(s.sku.strip().upper())
        if master is None:
            unmatched.append({"sku": s.sku, "where": s.kind, "qty": s.qty})
            continue
        inp = slot(master)
        if s.kind == "transit":
            inp.transit += s.qty
        else:
            inp.production += s.qty
        inp.pipeline.append((s.qty, s.eta_fba or s.eta_warehouse))

    # costo unitario vigente
    costs = await load_cost_history(session)
    pid_by_sku = {sku: pid for pid, sku in products}
    for sku, inp in inputs.items():
        pid = pid_by_sku.get(sku)
        inp.unit_cost = float(costs.unit_cost(pid, today)) if pid is not None else 0.0

    snapshots: dict[str, dict[str, Any]] = {}
    if wh_rows:
        snapshots["warehouse"] = {"rows": len(wh_rows), "imported_at": max(r.imported_at for r in wh_rows)}
    for kind in ("production", "transit"):
        rows = [s for s in supply_rows if s.kind == kind]
        if rows:
            snapshots[kind] = {"rows": len(rows), "imported_at": max(s.imported_at for s in rows)}
    return PlannerData(today, inputs, names, unmatched, wh_rows, supply_rows, snapshots)


# ---------------------------------------------------------------------------------------------- reporte


def build_report(data: PlannerData, params: Params) -> dict[str, Any]:
    rows = []
    for inp in data.inputs.values():
        if not (inp.stock or inp.wh or inp.transit or inp.production or inp.units30):
            continue
        rows.append(plan_sku(inp, params, data.today))
    rows.sort(
        key=lambda r: (
            STATUS_ORDER.index(r["status"]),
            r["network_days"] if r["network_days"] is not None else 1e9,
            -r["stock_value"],
        )
    )
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUS_ORDER}
    to_order = [r for r in rows if r["status"] in ("late", "order_now") and r["order_qty"] > 0]
    return {
        "params": {
            "lead_time_days": params.lead,
            "safety_days": params.safety,
            "cover_days": params.cover,
            "demand_multiplier": params.multiplier,
            "recent_weight": params.recent_weight,
        },
        "summary": {
            "skus": len(rows),
            **counts,
            "with_gap": sum(1 for r in rows if r["gap_days"] > 0),
            "uncovered": sum(1 for r in rows if r["uncovered"]),
            "units_to_order": sum(r["order_qty"] for r in to_order),
            "order_cost": sum(r["order_cost"] for r in to_order),
            "units_to_move": sum(r["units_to_move"] for r in rows),
            "capital_in_stock": sum(r["stock_value"] for r in rows),
            "capital_excess": sum(r["excess_value"] for r in rows),
            "units_in_pipeline": sum(r["transit"] + r["production"] for r in rows),
            "without_cost": sum(1 for r in rows if not r["has_cost"] and (r["sellable"] or r["warehouse"])),
        },
        "snapshots": {
            k: {"rows": v["rows"], "imported_at": v["imported_at"].isoformat()} for k, v in data.snapshots.items()
        },
        "unmatched": len(data.unmatched),
        "rows": rows,
    }


async def planner_report(session: AsyncSession, params: Params, today: date | None = None) -> dict[str, Any]:
    return build_report(await load_planner_data(session, today), params)
