"""Punto óptimo conjunto: la mejor combinación de precio, gasto en anuncios y tamaño de lote a la vez.

Cada combinación corre las mismas simulaciones (misma semilla) con el motor del simulador (`_run` + `evaluate`, como el
comparador de planes) y el mismo lote de trayectorias sirve para todos los tamaños de lote de un precio y unos anuncios. La
búsqueda es en tres pasos: una rejilla gruesa de precio x anuncios (cada punto con todos los lotes), un afinado alrededor del
mejor y los cortes y mapas que pasan exactamente por el mejor punto. Se dice:

  * el mejor punto según el criterio (utilidad promedio, utilidad del escenario malo o retorno sobre el capital) y con topes
    de probabilidad de pérdida, de agotarse a tiempo y de capital, contra el plan actual, y si la ganancia es clara (más de dos
    errores estándar);
  * los otros mejores (por promedio, por escenario malo y por retorno) y la frontera entre utilidad esperada y escenario malo;
  * cómo cambia la utilidad moviendo una sola palanca desde el mejor punto (precio, anuncios, lote) y los mapas de calor
    precio x lote y anuncios x lote;
  * si el mejor punto queda en el borde de lo probado (entonces no es un máximo: es solo el límite de la rejilla).

El módulo devuelve números y códigos; el texto en español o inglés lo arma el cliente. Funciones puras; el cargador las corre
fuera del event loop. Solo lectura. No reemplaza al optimizador del Lab: ese sigue igual.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import replace
from datetime import date
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    SimParams,
    _run,
    _sellout_dates,
    evaluate,
    season_year_for,
)
from app.inventory_simulator_channels import prepare_run
from app.inventory_simulator_lab import _ads_base, _sizes, with_levers
from app.inventory_simulator_plans import CLEAR_Z, _std

OBJECTIVES: Final = ("mean", "p10", "roi")
PRICE_STEPS: Final = (0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5)
ADS_STEPS: Final = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0)
REFINE_PRICE: Final = 0.05
REFINE_ADS: Final = 0.25
JOINT_SIMS: Final = 250
TOP_N: Final = 8
FRONTIER_MAX: Final = 12
POLISH_ROUNDS: Final = 2

Cell = dict[str, Any]


def _cells(cal: dict[str, Any], q: SimParams, sizes: list[int]) -> list[Cell]:
    """Un precio y unos anuncios: una tanda de simulaciones y el resultado de cada lote sobre ella."""
    run = _run(cal, q, cal["price_ref"])
    deadline = q.deadline or date(season_year_for(q.start), 12, 31)
    out: list[Cell] = []
    for n in sizes:
        ev = evaluate(
            run["cums"],
            run["vals"],
            run["share"],
            run["prices"],
            run["days"],
            q,
            n,
            deadline,
            run.get("net"),
            samples=True,
        )
        samples = ev.pop("profit_samples")
        capital = ev["capital"]
        mean = ev["profit"]["mean"]
        out.append(
            {
                "units": n,
                "profit_mean": mean,
                "profit_p10": ev["profit"]["p10"],
                "profit_se": _std(samples) / math.sqrt(len(samples)),
                "roi": mean / capital if capital > 0 else None,
                "p_loss": ev["p_loss"],
                "p_sold_deadline": ev["p_sold_deadline"],
                "sold": ev["units_sold"]["mean"],
                "leftover": ev["leftover"]["mean"],
                "lost": ev["lost_demand"]["mean"],
                "capital": capital,
                "sellout_p50": _sellout_dates(ev, run["days"])["p50"],
            }
        )
    return out


def _score(c: Cell, objective: str) -> float:
    if objective == "p10":
        return c["profit_p10"]
    if objective == "roi":
        return c["roi"] if c["roi"] is not None else -math.inf
    return c["profit_mean"]


def _z(a: Cell, b: Cell) -> float:
    """Diferencia de utilidad promedio entre dos combinaciones, en errores estándar."""
    se = math.hypot(a["profit_se"], b["profit_se"])
    diff = a["profit_mean"] - b["profit_mean"]
    if se <= 0:
        return math.inf if diff != 0 else 0.0
    return diff / se


def _key(c: Cell) -> tuple[float, float, int]:
    return (c["price_factor"], c["ads_factor"], c["units"])


def _pareto(cells: list[Cell]) -> list[Cell]:
    """Frontera entre utilidad promedio (más es mejor) y utilidad del escenario malo (más es mejor)."""
    out: list[Cell] = []
    top_p10 = -math.inf
    for c in sorted(cells, key=lambda c: (-c["profit_mean"], -c["profit_p10"])):
        if c["profit_p10"] > top_p10:
            out.append(c)
            top_p10 = c["profit_p10"]
    return out


def search(
    cal: dict[str, Any],
    p: SimParams,
    *,
    objective: str = "mean",
    max_p_loss: float = 1.0,
    min_p_deadline: float = 0.0,
    max_capital: float | None = None,
) -> dict[str, Any]:
    """Rejilla de precio x anuncios (con todos los lotes), afinado y cortes alrededor del mejor punto."""
    sims = min(p.n_sims, JOINT_SIMS)
    sizes = _sizes(p.units)
    ads_base = _ads_base(cal, p)
    base = replace(p, n_sims=sims, detail=False)
    ads_steps = ADS_STEPS if ads_base > 0 else (1.0,)
    cache: dict[tuple[float, float], list[Cell]] = {}

    def point(pf: float, af: float) -> list[Cell]:
        key = (round(pf, 4), round(af, 4))
        if key not in cache:
            q = with_levers(base, key[0], key[1], ads_base)
            cache[key] = [
                {
                    **c,
                    "price_factor": key[0],
                    "ads_factor": key[1],
                    "price": base.price * key[0],
                    "ads_budget": q.ads_budget,
                }
                for c in _cells(cal, q, sizes)
            ]
        return cache[key]

    def feasible(c: Cell) -> bool:
        return (
            c["p_loss"] <= max_p_loss
            and c["p_sold_deadline"] >= min_p_deadline
            and (max_capital is None or c["capital"] <= max_capital)
        )

    def pool() -> list[Cell]:
        return [c for cells in cache.values() for c in cells]

    def best_of(cells: list[Cell]) -> Cell:
        ok = [c for c in cells if feasible(c)]
        return max(ok or cells, key=lambda c: _score(c, objective))

    for pf in PRICE_STEPS:  # 1) rejilla gruesa
        for af in ads_steps:
            point(pf, af)
    first = best_of(pool())
    for i in (-1, 0, 1):  # 2) afinado: medio paso alrededor del mejor
        for j in (-1, 0, 1) if ads_base > 0 else (0,):
            pf = first["price_factor"] + i * REFINE_PRICE
            af = max(first["ads_factor"] + j * REFINE_ADS, 0.0)
            if (i or j) and pf > 0.1:
                point(pf, af)
    best = best_of(pool())
    for _ in range(POLISH_ROUNDS):  # 3) cortes que pasan exactamente por el mejor
        for pf in PRICE_STEPS:
            point(pf, best["ads_factor"])
        for af in ads_steps:
            point(best["price_factor"], af)
        again = best_of(pool())
        if _key(again) == _key(best):
            break
        best = again
    for pf in PRICE_STEPS:  # los cortes finales pasan por el mejor definitivo
        point(pf, best["ads_factor"])
    for af in ads_steps:
        point(best["price_factor"], af)

    everything = pool()
    ok = [c for c in everything if feasible(c)]
    current = next(c for c in point(1.0, 1.0) if c["units"] == p.units)
    pf_best, af_best = best["price_factor"], best["ads_factor"]
    at_best_ads = {pf: point(pf, af_best) for pf in PRICE_STEPS}
    at_best_price = {af: point(pf_best, af) for af in ads_steps}
    lot_cells = point(pf_best, af_best)

    def cell_slice(c: Cell) -> dict[str, Any]:
        return {
            k: c[k]
            for k in (
                "price_factor",
                "ads_factor",
                "price",
                "ads_budget",
                "units",
                "profit_mean",
                "profit_p10",
                "p_loss",
                "p_sold_deadline",
                "roi",
                "capital",
                "leftover",
                "lost",
                "sellout_p50",
            )
        }

    def at_lot(cells: list[Cell]) -> Cell:
        return next(c for c in cells if c["units"] == best["units"])

    def heat(rows: dict[float, list[Cell]]) -> dict[str, Any]:
        return {
            "rows": list(rows),
            "lots": sizes,
            "cells": [
                [
                    {
                        "profit_mean": c["profit_mean"],
                        "profit_p10": c["profit_p10"],
                        "score": _score(c, objective),
                        "feasible": feasible(c),
                    }
                    for c in cells
                ]
                for cells in rows.values()
            ],
        }

    def alt(key: str) -> Cell | None:
        return max(ok, key=lambda c: _score(c, key)) if ok else None

    ranked: list[Cell] = []
    seen: set[tuple[float, float, int]] = set()
    for c in sorted(ok, key=lambda c: -_score(c, objective)):
        if _key(c) not in seen:
            seen.add(_key(c))
            ranked.append(c)
        if len(ranked) == TOP_N:
            break

    def versus(c: Cell) -> dict[str, Any]:
        return {
            **cell_slice(c),
            "d_profit_mean": c["profit_mean"] - current["profit_mean"],
            "d_profit_p10": c["profit_p10"] - current["profit_p10"],
            "clear": _z(c, current) >= CLEAR_Z,
        }

    frontier = _pareto(ok)
    if len(frontier) > FRONTIER_MAX:
        step = len(frontier) / FRONTIER_MAX
        frontier = [frontier[int(i * step)] for i in range(FRONTIER_MAX)]
    notes: list[str] = []
    if ads_base <= 0:
        notes.append("no_ads_lever")
    if not ok:
        notes.append("none_feasible")
    return {
        "objective": objective,
        "constraints": {
            "max_p_loss": max_p_loss,
            "min_p_deadline": min_p_deadline,
            "max_capital": max_capital,
        },
        "params": {
            "units": p.units,
            "price": p.price,
            "ads_budget": ads_base,
            "start": p.start.isoformat(),
            "deadline": (
                p.deadline or date(season_year_for(p.start), 12, 31)
            ).isoformat(),
            "n_sims": sims,
            "unit_cost": p.unit_cost,
            "fee_rate": p.fee_rate,
            "refund_rate": p.refund_rate,
            "price_elasticity": p.price_elasticity,
            "ads_beta": p.ads_beta,
            "ads_curvature": p.ads_curvature,
            "price_ref": cal["price_ref"],
        },
        "n_runs": len(cache),
        "feasible_found": bool(ok),
        "best": cell_slice(best),
        "current": cell_slice(current),
        "gain_mean": best["profit_mean"] - current["profit_mean"],
        "gain_p10": best["profit_p10"] - current["profit_p10"],
        "clear": _z(best, current) >= CLEAR_Z,
        "edges": {
            "price": pf_best >= PRICE_STEPS[-1] or pf_best <= PRICE_STEPS[0],
            "ads": ads_base > 0 and af_best >= ADS_STEPS[-1],
            "lot": best["units"] in (sizes[0], sizes[-1]),
        },
        "alternatives": {
            k: (cell_slice(c) if (c := alt(k)) else None) for k in OBJECTIVES
        },
        "top": [versus(c) for c in ranked],
        "frontier": [versus(c) for c in frontier],
        "slices": {
            "price": [cell_slice(at_lot(cells)) for cells in at_best_ads.values()],
            "ads": [cell_slice(at_lot(cells)) for cells in at_best_price.values()],
            "lot": [cell_slice(c) for c in lot_cells],
        },
        "heat": {
            "price_lot": heat(at_best_ads),
            "ads_lot": heat(at_best_price),
        },
        "notes": notes,
    }


async def joint_for(
    session: AsyncSession,
    *,
    objective: str,
    max_p_loss: float,
    min_p_deadline: float,
    max_capital: float | None,
    **run: Any,
) -> dict[str, Any]:
    """Calibra la vista elegida (mezcla de canales o un canal) y busca el punto óptimo fuera del event loop."""
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(
        search,
        cal,
        p,
        objective=objective,
        max_p_loss=max_p_loss,
        min_p_deadline=min_p_deadline,
        max_capital=max_capital,
    )
    return {**out, "scope": run["sku"], "channel": run["channel"]}
