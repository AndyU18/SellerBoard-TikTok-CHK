"""Abastecimiento del simulador de inventario: reposiciones escalonadas y metas que sugieren el lote.

Se apoya en el motor (inventory_simulator.py) y en las vistas por canal (inventory_simulator_channels.py), así que
funciona igual para la mezcla, un canal o la suma de canales. Solo lectura; devuelve códigos y números (los textos los
arma el cliente en ES/EN).

  * `staged_plan`  un lote inicial y hasta 6 reposiciones con fecha de llegada. Se simula día a día: lo que llega se
                   vende, la demanda sin inventario se pierde (no se acumula), cada lote paga su costo fijo y el
                   almacenaje sigue el inventario real. Se compara contra traer TODO junto al inicio.
  * `goal_seek`    metas (nivel de servicio, cumplimiento de la demanda, utilidad mínima, escenario malo mínimo, tope de
                   probabilidad de pérdida, agotarse a tiempo) y el lote más chico que las cumple todas, más el lote que
                   exige cada meta por separado. Reutiliza las mismas trayectorias para todos los tamaños de lote.

Definiciones (iguales en ambos idiomas):
  nivel de servicio = probabilidad de NO agotarse durante toda la temporada simulada (1 - p_sold_out)
  cumplimiento      = demanda atendida / (demanda atendida + demanda perdida), con los promedios de la simulación
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import replace
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    SimParams,
    evaluate,
    landed_unit_cost,
    quantile,
    stats,
)
from app.inventory_simulator_channels import prepare_run
from app.inventory_simulator_lab import _deadline, _runner

STAGED_SIMS = 1000  # el recorrido día a día es más caro que el de un solo lote
MULTI_STAGED_SIMS = 500
GOAL_SIMS = 1000
MULTI_GOAL_SIMS = 400
GRID_POINTS = 70
GRID_LOW = 0.05  # de qué fracción del lote de referencia arranca la rejilla
GRID_HIGH = 4.0
REFINE_STEPS = 10
MAX_RESTOCKS = 6
GOAL_KEYS = (
    "service_level",
    "fill_rate",
    "min_profit",
    "min_profit_p10",
    "max_loss_prob",
    "min_deadline_prob",
)


# ------------------------------------------------------------------------------------------ escalonado
def evaluate_staged(
    run: dict[str, Any],
    p: SimParams,
    lots: list[tuple[int, int]],
    deadline: date,
    *,
    curve: bool = False,
) -> dict[str, Any]:
    """Resultados de un plan de lotes `lots` = [(índice de día de llegada, unidades)] sobre las trayectorias de `run`.

    Un lote llega al inicio de su día. Cada día se vende lo que haya (hasta la demanda del día); lo que falta se pierde.
    Los anuncios corren solo los días con inventario (como en el lote único, que los detiene al agotarse).
    """
    days = run["days"]
    n_days = len(days)
    arrivals: dict[int, int] = defaultdict(int)
    for idx, units in lots:
        arrivals[min(max(idx, 0), n_days - 1)] += units
    total = sum(arrivals.values())
    net = run.get("net")
    if net is None:
        net = (1 - p.refund_rate) * (1 - p.fee_rate)
    unit = landed_unit_cost(p)
    share = run["share"]
    dshare = [share[i + 1] - share[i] for i in range(n_days)]
    dl_idx = min(max((deadline - days[0]).days, 0), n_days - 1)
    storage_rate = p.storage_per_unit_month / 30
    fixed = p.lot_fixed_cost * len(arrivals)

    sold, left, lost, revenue, ads_spent, profit, fill = [], [], [], [], [], [], []
    stockout_days: list[float] = []
    first_stockout: list[int] = []
    left_deadline: list[float] = []
    inv_by_day: list[list[float]] = [[] for _ in range(n_days)] if curve else []
    for cum, val in zip(run["cums"], run["vals"], strict=True):
        inv = 0.0
        n_sold = n_lost = gross = storage = spent = 0.0
        out_days = 0
        first = -1
        at_deadline = 0.0
        for i in range(n_days):
            inv += arrivals.get(i, 0)
            demand = cum[i + 1] - cum[i]
            if inv > 0:
                spent += dshare[i]
            served = min(demand, inv)
            if demand > 0:
                gross += (val[i + 1] - val[i]) * (served / demand)
            if served < demand:
                n_lost += demand - served
                out_days += 1
                if first < 0:
                    first = i
            inv -= served
            n_sold += served
            storage += inv * storage_rate
            if i == dl_idx:
                at_deadline = inv
            if curve:
                inv_by_day[i].append(inv)
        rev = gross * net
        recovered = inv * unit * p.leftover_recovery
        spend = p.ads_budget * spent
        sold.append(n_sold)
        left.append(inv)
        lost.append(n_lost)
        revenue.append(rev)
        ads_spent.append(spend)
        profit.append(rev - total * unit - fixed - storage - spend + recovered)
        fill.append(n_sold / (n_sold + n_lost) if n_sold + n_lost > 0 else 1.0)
        stockout_days.append(out_days)
        left_deadline.append(at_deadline)
        if first >= 0:
            first_stockout.append(first)
    n = len(profit)
    out: dict[str, Any] = {
        "lots": len(arrivals),
        "units": total,
        "p_stockout": len(first_stockout) / n,
        "fill_rate": sum(fill) / n,
        "p_clear_deadline": sum(1 for x in left_deadline if x < 0.5) / n,
        "first_stockout": days[
            int(quantile([float(i) for i in first_stockout], 0.5))
        ].isoformat()
        if first_stockout
        else None,
        "stockout_days": stats(stockout_days),
        "units_sold": stats(sold),
        "leftover": stats(left),
        "lost_demand": stats(lost),
        "revenue": stats(revenue),
        "ads_spent": stats(ads_spent),
        "profit": stats(profit),
        "p_loss": sum(1 for x in profit if x < 0) / n,
        "capital": total * unit + fixed,
    }
    if curve:
        out["inventory"] = [
            {
                "date": d.isoformat(),
                "p10": quantile(col, 0.10),
                "p50": quantile(col, 0.50),
                "p90": quantile(col, 0.90),
            }
            for d, col in zip(days, inv_by_day, strict=True)
        ]
    return out


def _sims(p: SimParams, single: int, multi: int) -> SimParams:
    return replace(
        p, n_sims=min(p.n_sims, multi if p.by_channel else single), detail=False
    )


def staged_plan(
    cal: dict[str, Any], p: SimParams, restocks: list[tuple[date, int]]
) -> dict[str, Any]:
    """Plan con lote inicial `p.units` y las reposiciones (fecha de llegada, unidades), contra el mismo total junto."""
    q = _sims(p, STAGED_SIMS, MULTI_STAGED_SIMS)
    run = _runner(q)(cal, q, cal["price_ref"])
    days = run["days"]
    deadline = _deadline(q)
    warnings: list[dict[str, Any]] = []
    lots: list[tuple[int, int]] = [(0, p.units)]
    shown: list[dict[str, Any]] = [{"date": days[0].isoformat(), "units": p.units}]
    for when, units in sorted(restocks):
        idx = (when - days[0]).days
        if idx >= len(days):
            warnings.append({"code": "restock_after_horizon", "date": when.isoformat()})
            continue
        if idx < 0:
            warnings.append({"code": "restock_before_start", "date": when.isoformat()})
            idx = 0
        lots.append((idx, units))
        shown.append({"date": days[idx].isoformat(), "units": units})
    total = sum(u for _, u in lots)
    staged = evaluate_staged(run, q, lots, deadline, curve=True)
    single = evaluate_staged(run, q, [(0, total)], deadline, curve=True)
    return {
        "params": {
            "start": days[0].isoformat(),
            "deadline": deadline.isoformat(),
            "initial_units": p.units,
            "total_units": total,
            "n_sims": q.n_sims,
        },
        "lots": shown,
        "staged": staged,
        "single": single,
        "delta": {
            "profit_mean": staged["profit"]["mean"] - single["profit"]["mean"],
            "profit_p10": staged["profit"]["p10"] - single["profit"]["p10"],
            "fill_rate": staged["fill_rate"] - single["fill_rate"],
            "p_stockout": staged["p_stockout"] - single["p_stockout"],
            "leftover_mean": staged["leftover"]["mean"] - single["leftover"]["mean"],
        },
        "warnings": warnings,
    }


# ------------------------------------------------------------------------------------------ metas
def _grid(reference: int) -> list[int]:
    lo = max(10.0, reference * GRID_LOW)
    hi = max(lo * 2, reference * GRID_HIGH)
    sizes = {
        round(lo * (hi / lo) ** (i / (GRID_POINTS - 1))) for i in range(GRID_POINTS)
    }
    return sorted(sizes | {reference})


def _row(ev: dict[str, Any]) -> dict[str, Any]:
    sold, lost = ev["units_sold"]["mean"], ev["lost_demand"]["mean"]
    return {
        "units": ev["units"],
        "service_level": 1 - ev["p_sold_out"],
        "fill_rate": sold / (sold + lost) if sold + lost > 0 else 1.0,
        "p_sold_deadline": ev["p_sold_deadline"],
        "profit_mean": ev["profit"]["mean"],
        "profit_p10": ev["profit"]["p10"],
        "p_loss": ev["p_loss"],
        "leftover_mean": ev["leftover"]["mean"],
        "capital": ev["capital"],
    }


def meets(row: dict[str, Any], goals: dict[str, float]) -> dict[str, bool]:
    """Qué metas cumple una fila de la curva (solo las metas pedidas)."""
    checks = {
        "service_level": lambda t: row["service_level"] >= t,
        "fill_rate": lambda t: row["fill_rate"] >= t,
        "min_profit": lambda t: row["profit_mean"] >= t,
        "min_profit_p10": lambda t: row["profit_p10"] >= t,
        "max_loss_prob": lambda t: row["p_loss"] <= t,
        "min_deadline_prob": lambda t: row["p_sold_deadline"] >= t,
    }
    return {k: checks[k](v) for k, v in goals.items()}


def goal_seek(
    cal: dict[str, Any], p: SimParams, goals: dict[str, float]
) -> dict[str, Any]:
    """Lote mínimo que cumple todas las `goals` (claves de GOAL_KEYS), y el lote que exige cada una."""
    goals = {k: v for k, v in goals.items() if k in GOAL_KEYS and v is not None}
    q = _sims(p, GOAL_SIMS, MULTI_GOAL_SIMS)
    run = _runner(q)(cal, q, cal["price_ref"])
    deadline = _deadline(q)

    def at(units: int) -> dict[str, Any]:
        ev = evaluate(
            run["cums"],
            run["vals"],
            run["share"],
            run["prices"],
            run["days"],
            q,
            units,
            deadline,
            run.get("net"),
        )
        return _row(ev)

    rows = [at(n) for n in _grid(p.units)]
    ok = [all(meets(r, goals).values()) for r in rows]

    recommended = None
    if any(ok):
        k = ok.index(True)
        lo, hi = (rows[k - 1]["units"] if k > 0 else 0), rows[k]["units"]
        best = rows[k]
        for _ in range(
            REFINE_STEPS
        ):  # afina el borde entre el último lote que no cumple y el primero que sí
            if hi - lo <= 1:
                break
            mid = (lo + hi) // 2
            row = at(mid)
            if all(meets(row, goals).values()):
                hi, best = mid, row
            else:
                lo = mid
        recommended = best

    per_goal = []
    for key, target in goals.items():
        good = [r["units"] for r in rows if meets(r, {key: target})[key]]
        per_goal.append(
            {
                "key": key,
                "target": target,
                "min_units": min(good) if good else None,
                "max_units": max(good) if good else None,
                "met_at_reference": meets(at(p.units), {key: target})[key],
            }
        )
    feasible = [r["units"] for r, good in zip(rows, ok, strict=True) if good]
    if (
        recommended
    ):  # el lote afinado puede quedar bajo el primer punto de la rejilla que cumple
        feasible.append(recommended["units"])
    best_profit = max(rows, key=lambda r: r["profit_mean"])
    closest = None
    if (
        recommended is None
    ):  # ninguna combinación cumple todo: el lote que cumple más metas y, a igualdad, más utilidad
        closest = max(
            rows, key=lambda r: (sum(meets(r, goals).values()), r["profit_mean"])
        )
    return {
        "params": {
            "reference_units": p.units,
            "deadline": deadline.isoformat(),
            "n_sims": q.n_sims,
        },
        "goals": per_goal,
        "recommended": recommended,
        "closest": closest,
        "feasible": {"min_units": min(feasible), "max_units": max(feasible)}
        if feasible
        else None,
        "best_profit": best_profit,
        "curve": rows,
    }


# ------------------------------------------------------------------------------------------ entradas asíncronas
async def staged_for(
    session: AsyncSession, *, restocks: list[tuple[date, int]], **run: Any
) -> dict[str, Any]:
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(staged_plan, cal, p, restocks)
    return {**out, "scope": run["sku"], "channel": run["channel"]}


async def goals_for(
    session: AsyncSession, *, goals: dict[str, float], **run: Any
) -> dict[str, Any]:
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(goal_seek, cal, p, goals)
    return {**out, "scope": run["sku"], "channel": run["channel"]}
