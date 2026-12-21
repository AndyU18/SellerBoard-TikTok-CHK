"""Del lote del simulador al pedido: cuánto hay que pedir de verdad, y para cuándo, según lo que ya tiene el planificador.

El simulador dice qué lote conviene tener al empezar la temporada; el planificador (`planner.py`) sabe qué hay hoy en los
canales, en la bodega, en tránsito y en producción. El pedido es la diferencia:

    existencias al inicio   lo que hay y viene en camino, menos lo que se vende hasta la fecha de inicio (ritmo de hoy)
    pedido neto             lote - existencias al inicio (nunca negativo; si sobra, se informa el excedente)
    pedir antes del         fecha de inicio - plazo de entrega: si ya pasó, el pedido llega tarde

Solo recomienda: no escribe nada ni crea órdenes (igual que el planificador). `order_plan` es pura y se prueba a mano.
"""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import landed_unit_cost
from app.inventory_simulator_channels import ALL, prepare_run
from app.inventory_simulator_lab import optimize
from app.planner import Params, load_planner_data, plan_sku


def order_plan(
    *,
    lot: int,
    supply_total: float,
    daily: float,
    start: date,
    today: date,
    lead_days: int,
    unit_cost: float,
) -> dict[str, Any]:
    """Pedido neto, fecha límite y costo para tener `lot` unidades al `start`, dada la oferta actual."""
    days_to_start = max(0, (start - today).days)
    stock_at_start = max(0.0, supply_total - daily * days_to_start)
    net = max(0, math.ceil(lot - stock_at_start))
    order_by = start - timedelta(days=lead_days)
    late = net > 0 and order_by < today
    return {
        "lot": lot,
        "start": start.isoformat(),
        "days_to_start": days_to_start,
        "stock_at_start": stock_at_start,
        "net_to_order": net,
        "surplus": max(0, math.floor(stock_at_start - lot)),
        "order_by": order_by.isoformat(),
        "late": late,
        "days_late": (today - order_by).days if late else 0,
        "order_cost": net * unit_cost,
    }


async def order_plan_for(
    session: AsyncSession,
    *,
    use_optimum: bool,
    objective: str,
    max_p_loss: float,
    min_p_deadline: float,
    lead_time_days: int,
    today: date | None = None,
    **run: Any,
) -> dict[str, Any]:
    """Lote (el óptimo o el del plan) contra las existencias del planificador. Con un error de calibración lo devuelve tal cual."""
    today = today or datetime.now(UTC).date()
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    lot = p.units
    if use_optimum:
        optimum = await asyncio.to_thread(
            optimize,
            cal,
            p,
            objective=objective,
            max_p_loss=max_p_loss,
            min_p_deadline=min_p_deadline,
        )
        lot = int(optimum["best"]["units"])
    data = await load_planner_data(session, today)
    wanted = run["sku"].strip().upper()
    inp = next((i for sku, i in data.inputs.items() if sku.upper() == wanted), None)
    out: dict[str, Any] = {
        "scope": run["sku"],
        "channel": run["channel"],
        "source": "optimum" if use_optimum else "plan",
        "lot": lot,
        "plan_lot": p.units,
        "landed_unit_cost": landed_unit_cost(p),
        "found": inp is not None,
        "warnings": [],
    }
    if run["channel"] not in (None, ALL):
        out["warnings"].append({"code": "single_channel"})
    if inp is None:
        out["warnings"].append({"code": "no_planner_data"})
        return out
    planner = plan_sku(inp, Params(lead=lead_time_days), today)
    out["planner"] = {
        k: planner[k]
        for k in (
            "status",
            "sellable",
            "warehouse",
            "transit",
            "production",
            "supply_total",
            "daily_units",
            "network_days",
            "stockout_date",
            "next_arrival",
            "gap_days",
            "order_qty",
            "order_by",
            "order_cost",
        )
    }
    out["order"] = order_plan(
        lot=lot,
        supply_total=planner["supply_total"],
        daily=planner["daily_units"],
        start=p.start,
        today=today,
        lead_days=lead_time_days,
        unit_cost=out["landed_unit_cost"],
    )
    arrival = planner["next_arrival"]
    if arrival and date.fromisoformat(arrival) > p.start:
        out["warnings"].append({"code": "pipeline_after_start", "date": arrival})
    if planner["daily_units"] <= 0:
        out["warnings"].append({"code": "no_recent_sales"})
    return out
