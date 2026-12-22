"""Comparador de planes de precio: ¿conviene más vender 10 000 unidades a $X o 2 000 a $Y?

Cada plan fija su lote, su precio (o un plan de precios por fecha) y su presupuesto de anuncios; todo lo demás (historial,
costos, comisiones, crecimiento, incertidumbre) es común y sale de la misma calibración. Cada plan corre las mismas
simulaciones (misma semilla) con el mismo motor del simulador (`_run` + `evaluate`), sin los barridos de `run_simulation`, y
se comparan:

  utilidad (promedio, escenario malo, escenario bueno), probabilidad de perder y de agotarse a tiempo, capital, retorno sobre
  el capital, unidades vendidas / sobrantes / perdidas, curva típica de ventas acumuladas y distribución de la utilidad.

Qué gana se dice con dos criterios (promedio y escenario malo) y se marca si la diferencia es clara: mayor que dos errores
estándar de la utilidad promedio (con la misma semilla las trayectorias no son idénticas entre planes, porque la demanda
de cada plan es distinta, así que no se compara simulación a simulación). El módulo devuelve números y códigos; el texto en
español o inglés lo arma el cliente. Funciones puras; el cargador las corre fuera del event loop. Solo lectura.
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
    landed_unit_cost,
    quantile,
    season_year_for,
)
from app.inventory_simulator_channels import prepare_run

MIN_PLANS: Final = 2
MAX_PLANS: Final = 6
HIST_BINS: Final = 14
CLEAR_Z: Final = (
    2.0  # la diferencia de utilidad promedio es "clara" si supera 2 errores estándar
)


def apply_plan(base: SimParams, plan: dict[str, Any]) -> SimParams:
    """El plan sobre los supuestos comunes: lote, precio y anuncios propios; el resto igual."""
    price = plan.get("price")
    ads = plan.get("ads_budget")
    return replace(
        base,
        units=int(plan["units"]),
        price=base.price if price is None else float(price),
        ads_budget=base.ads_budget if ads is None else float(ads),
        price_plan=[(d, float(v)) for d, v in plan.get("price_plan") or []],
        detail=False,
    )


def _std(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def _evaluate(
    cal: dict[str, Any], q: SimParams
) -> tuple[dict[str, Any], dict[str, Any], list[float]]:
    run = _run(cal, q, cal["price_ref"])
    deadline = q.deadline or date(season_year_for(q.start), 12, 31)
    ev = evaluate(
        run["cums"],
        run["vals"],
        run["share"],
        run["prices"],
        run["days"],
        q,
        q.units,
        deadline,
        run.get("net"),
        samples=True,
    )
    return ev, run, ev.pop("profit_samples")


def _sold_curve(run: dict[str, Any], units: int) -> dict[str, float]:
    """Unidades vendidas acumuladas del caso típico (mediana de las simulaciones), por día."""
    cums = run["cums"]
    return {
        d.isoformat(): quantile([min(c[j + 1], units) for c in cums], 0.5)
        for j, d in enumerate(run["days"])
    }


def _histogram(
    samples: list[list[float]],
) -> dict[str, Any]:
    """Distribución de la utilidad de todos los planes en los mismos intervalos (parte de las simulaciones en cada uno)."""
    lo = min(min(s) for s in samples)
    hi = max(max(s) for s in samples)
    width = (hi - lo) / HIST_BINS if hi > lo else 1.0
    counts = [[0] * HIST_BINS for _ in samples]
    for i, s in enumerate(samples):
        for v in s:
            counts[i][min(int((v - lo) / width), HIST_BINS - 1)] += 1
    return {
        "edges": [lo + width * k for k in range(HIST_BINS + 1)],
        "share": [
            [c / len(s) for c in row] for row, s in zip(counts, samples, strict=True)
        ],
    }


def _best(values: list[float | None], *, highest: bool = True) -> int | None:
    scored = [(v, i) for i, v in enumerate(values) if v is not None]
    if not scored:
        return None
    return (max if highest else min)(
        scored, key=lambda x: (x[0], -x[1] if highest else x[1])
    )[1]


def _z(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Diferencia de utilidad promedio entre dos planes en errores estándar."""
    se = math.hypot(a["profit_se"], b["profit_se"])
    diff = a["profit"]["mean"] - b["profit"]["mean"]
    if se <= 0:
        return math.inf if diff != 0 else 0.0
    return diff / se


def compare(
    cal: dict[str, Any], base: SimParams, plans: list[dict[str, Any]]
) -> dict[str, Any]:
    """Corre cada plan con los supuestos comunes de `base` y arma la comparación."""
    rows: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    samples: list[list[float]] = []
    for i, plan in enumerate(plans):
        q = apply_plan(base, plan)
        ev, run, profit = _evaluate(cal, q)
        unit = landed_unit_cost(q)
        capital = ev["capital"]
        sold = ev["units_sold"]["mean"]
        rows.append(
            {
                "index": i,
                "name": plan.get("name", ""),
                "units": q.units,
                "price": q.price,
                "price_plan": [
                    {"from": d.isoformat(), "price": v} for d, v in q.price_plan
                ],
                "ads_budget": q.ads_budget,
                "landed_unit_cost": unit,
                "capital": capital,
                "profit": ev["profit"],
                "profit_se": _std(profit) / math.sqrt(len(profit)),
                "roi": ev["profit"]["mean"] / capital if capital > 0 else None,
                "profit_per_unit": ev["profit"]["mean"] / q.units,
                "p_loss": ev["p_loss"],
                "p_sold_out": ev["p_sold_out"],
                "p_sold_deadline": ev["p_sold_deadline"],
                "sellout": _sellout_dates(ev, run["days"]),
                "units_sold": sold,
                "leftover": ev["leftover"]["mean"],
                "lost_demand": ev["lost_demand"]["mean"],
                "revenue": ev["revenue"]["mean"],
                "ads_spent": ev["ads_spent"]["mean"],
                "net_per_unit_sold": ev["revenue"]["mean"] / sold if sold > 0 else None,
            }
        )
        runs.append(run)
        samples.append(profit)

    first = rows[0]
    for r in rows[1:]:
        r["vs_first"] = {
            "profit_mean": r["profit"]["mean"] - first["profit"]["mean"],
            "profit_p10": r["profit"]["p10"] - first["profit"]["p10"],
            "capital": r["capital"] - first["capital"],
            "units_sold": r["units_sold"] - first["units_sold"],
            "clear": abs(_z(r, first)) >= CLEAR_Z,
        }
    by_mean = _best([r["profit"]["mean"] for r in rows])
    by_p10 = _best([r["profit"]["p10"] for r in rows])
    assert by_mean is not None and by_p10 is not None
    ranked = sorted(rows, key=lambda r: -r["profit"]["mean"])
    gap = _z(ranked[0], ranked[1])
    days = runs[0]["days"]
    curves = [_sold_curve(run, r["units"]) for run, r in zip(runs, rows, strict=True)]
    return {
        "params": {
            "start": base.start.isoformat(),
            "deadline": (
                base.deadline or date(season_year_for(base.start), 12, 31)
            ).isoformat(),
            "horizon_end": days[-1].isoformat(),
            "season_year": season_year_for(base.start),
            "n_sims": base.n_sims,
            "price_ref": cal["price_ref"],
            "unit_cost": base.unit_cost,
            "fee_rate": base.fee_rate,
            "refund_rate": base.refund_rate,
        },
        "plans": rows,
        "best": {
            "profit_mean": by_mean,
            "profit_p10": by_p10,
            "roi": _best([r["roi"] for r in rows]),
            "p_loss": _best([r["p_loss"] for r in rows], highest=False),
            "p_sold_deadline": _best([r["p_sold_deadline"] for r in rows]),
        },
        "verdict": {
            "winner": by_mean,
            "safest": by_p10,
            "agree": by_mean == by_p10,
            "clear": gap >= CLEAR_Z,
            "margin": ranked[0]["profit"]["mean"] - ranked[1]["profit"]["mean"],
        },
        "curve": [
            {"date": d.isoformat(), "sold": [c[d.isoformat()] for c in curves]}
            for d in days
        ],
        "histogram": _histogram(samples),
    }


async def compare_for(
    session: AsyncSession, *, plans: list[dict[str, Any]], **run: Any
) -> dict[str, Any]:
    """Calibra la vista elegida (mezcla de canales o un canal) y compara los planes fuera del event loop."""
    cal, base = await prepare_run(session, **run)
    if base is None:
        return cal
    out = await asyncio.to_thread(compare, cal, base, plans)
    return {**out, "scope": run["sku"], "channel": run["channel"]}
