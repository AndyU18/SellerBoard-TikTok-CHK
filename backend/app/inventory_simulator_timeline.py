"""Línea de tiempo de inventario por SKU: día a día cuándo entra stock, cuánto queda, cuándo se agota y cuánto se pierde.

Usa las mismas trayectorias simuladas y el mismo plan de lotes que el plan escalonado (inventory_simulator_supply.py):
un lote llega al inicio de su día, cada día se vende lo que haya y lo que falta se pierde. Aquí se guarda el detalle por día
(stock al cierre con su rango, probabilidad de quedarse sin stock, unidades y dinero perdidos) y se resumen las ventanas de
quiebre (rachas de días en que lo más probable es no tener producto). Una simulación por SKU y vista (canal o suma de canales).

Definiciones (iguales en ambos idiomas):
  quiebre del día    = ese día la demanda superó al stock disponible (se perdió al menos una venta)
  probabilidad       = parte de las simulaciones en que hubo quiebre ese día
  ventana de quiebre = racha de días seguidos con probabilidad de quiebre de al menos `WINDOW_P` (50 %)
  dinero perdido     = ventas que no se hicieron por falta de stock, netas de devoluciones y comisiones
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date
from functools import partial
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    SimParams,
    _events,
    quantile,
    season_year_for,
    stats,
    thanksgiving,
)
from app.inventory_simulator_channels import prepare_run
from app.inventory_simulator_events import events_to_json
from app.inventory_simulator_lab import _deadline, _runner
from app.inventory_simulator_supply import (
    MULTI_STAGED_SIMS,
    STAGED_SIMS,
    _sims,
    plan_lots,
)

WINDOW_P = (
    0.5  # probabilidad de quiebre a partir de la cual un día cuenta para una ventana
)


def _date_at(days: list[date], idx: float) -> str:
    return days[min(max(round(idx), 0), len(days) - 1)].isoformat()


def windows(
    rows: list[dict[str, Any]], threshold: float = WINDOW_P
) -> list[dict[str, Any]]:
    """Rachas de días seguidos con probabilidad de quiebre >= `threshold`, con lo que se pierde en cada una."""
    out: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for row in [*rows, None]:
        if row is not None and row["p_out"] >= threshold:
            current.append(row)
            continue
        if current:
            out.append(
                {
                    "start": current[0]["date"],
                    "end": current[-1]["date"],
                    "days": len(current),
                    "lost_units": sum(r["lost_mean"] for r in current),
                    "lost_revenue": sum(r["lost_revenue_mean"] for r in current),
                }
            )
            current = []
    return out


def daily_timeline(
    run: dict[str, Any],
    p: SimParams,
    lots: list[tuple[int, int]],
    deadline: date,
) -> dict[str, Any]:
    """Detalle por día y resumen del plan de lotes `lots` = [(índice de día de llegada, unidades)] sobre `run`."""
    days = run["days"]
    n_days = len(days)
    arrivals: dict[int, int] = defaultdict(int)
    for idx, units in lots:
        arrivals[min(max(idx, 0), n_days - 1)] += units
    net = run.get("net")
    if net is None:
        net = (1 - p.refund_rate) * (1 - p.fee_rate)
    prices = run.get("display_prices", run["prices"])

    n_sims = len(run["cums"])
    inv_cols: list[list[float]] = [[] for _ in range(n_days)]
    sold_sum = [0.0] * n_days
    lost_sum = [0.0] * n_days
    money_sum = [0.0] * n_days
    out_flags = [0] * n_days
    first_out: list[int] = []
    out_days: list[float] = []
    lost_total: list[float] = []
    lost_money: list[float] = []

    for cum, val in zip(run["cums"], run["vals"], strict=True):
        inv = 0.0
        first = -1
        days_out = 0
        sim_lost = sim_money = 0.0
        for i in range(n_days):
            inv += arrivals.get(i, 0)
            demand = cum[i + 1] - cum[i]
            served = min(demand, inv)
            lost = demand - served
            money = (val[i + 1] - val[i]) * (lost / demand) * net if demand > 0 else 0.0
            if lost > 0:
                out_flags[i] += 1
                days_out += 1
                if first < 0:
                    first = i
            inv -= served
            inv_cols[i].append(inv)
            sold_sum[i] += served
            lost_sum[i] += lost
            money_sum[i] += money
            sim_lost += lost
            sim_money += money
        if first >= 0:
            first_out.append(first)
        out_days.append(days_out)
        lost_total.append(sim_lost)
        lost_money.append(sim_money)

    rows = [
        {
            "date": d.isoformat(),
            "arrivals": arrivals.get(i, 0),
            "demand": run["mu"][i],
            "sold_mean": sold_sum[i] / n_sims,
            "lost_mean": lost_sum[i] / n_sims,
            "lost_revenue_mean": money_sum[i] / n_sims,
            "inv_p10": quantile(inv_cols[i], 0.10),
            "inv_p50": quantile(inv_cols[i], 0.50),
            "inv_p90": quantile(inv_cols[i], 0.90),
            "p_out": out_flags[i] / n_sims,
            "price": prices[i],
        }
        for i, d in enumerate(days)
    ]

    firsts = [float(x) for x in first_out]
    dl_idx = min(max((deadline - days[0]).days, 0), n_days - 1)
    return {
        "rows": rows,
        "summary": {
            "units": sum(arrivals.values()),
            "p_stockout": len(first_out) / n_sims,
            "first_stockout": {
                "p10": _date_at(days, quantile(firsts, 0.10)),
                "p50": _date_at(days, quantile(firsts, 0.50)),
                "p90": _date_at(days, quantile(firsts, 0.90)),
            }
            if firsts
            else None,
            "days_out": stats(out_days),
            "lost_units": stats(lost_total),
            "lost_revenue": stats(lost_money),
            "windows": windows(rows),
            "peak_stock": max((r["inv_p50"] for r in rows), default=0.0),
            "stock_at_deadline": rows[dl_idx]["inv_p50"],
        },
    }


def timeline_plan(
    cal: dict[str, Any],
    p: SimParams,
    restocks: list[tuple[date, int]],
    *,
    delay_days: int = 0,
    initial_delay_days: int = 0,
) -> dict[str, Any]:
    """Línea de tiempo del lote inicial `p.units` y las reposiciones (fecha de llegada, unidades)."""
    q = _sims(p, STAGED_SIMS, MULTI_STAGED_SIMS)
    run = _runner(q)(cal, q, cal["price_ref"])
    days = run["days"]
    deadline = _deadline(q)
    _, lots, shown, warnings = plan_lots(
        days, p.units, restocks, delay_days, initial_delay_days
    )
    out = daily_timeline(run, q, lots, deadline)
    t = thanksgiving(season_year_for(p.start))
    custom = [
        {
            "date": e.start.isoformat(),
            "key": "custom",
            "name": e.name,
            "end": e.end.isoformat(),
        }
        for e in p.events
    ]
    return {
        "params": {
            "start": days[0].isoformat(),
            "end": days[-1].isoformat(),
            "deadline": deadline.isoformat(),
            "initial_units": p.units,
            "total_units": sum(u for _, u in lots),
            "n_sims": q.n_sims,
            "delay_days": delay_days,
            "initial_delay_days": initial_delay_days,
        },
        "lots": shown,
        "warnings": warnings,
        "events": [*_events(cal, t), *custom],
        "configured_events": events_to_json(p.events),
        **out,
    }


async def timeline_for(
    session: AsyncSession,
    *,
    restocks: list[tuple[date, int]],
    delay_days: int = 0,
    initial_delay_days: int = 0,
    **run: Any,
) -> dict[str, Any]:
    """Carga la historia del SKU/canal y arma la línea de tiempo (el cálculo corre fuera del bucle de eventos)."""
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(
        partial(
            timeline_plan,
            cal,
            p,
            restocks,
            delay_days=delay_days,
            initial_delay_days=initial_delay_days,
        )
    )
    return {**out, "scope": run["sku"], "channel": run["channel"]}
