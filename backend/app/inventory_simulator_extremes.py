"""100 casos extremos: dónde se rompe el plan.

Toma el plan (lote, precio y anuncios) y lo prueba contra 100 escenarios límite que mueven a la vez la demanda de la
temporada (se desploma o se dispara), la elasticidad al precio, el precio al que de verdad se vende, el gasto real en
anuncios y su respuesta, las devoluciones, el costo por unidad y el retraso en la llegada del lote. Los casos son: el base,
cada palanca en sus dos extremos, dos tormentas (una mala y una buena) y combinaciones aleatorias en las colas, con una
semilla fija. Reutiliza los casos y la forma de aplicarlos del Lab (`build_cases`, `apply_case`) y añade el retraso de entrega.

Un caso "rompe" el plan si pierde dinero (utilidad promedio negativa) o si el lote no se agota a tiempo (menos de la mitad
de las simulaciones lo agotan antes de la fecha límite). Se dice:

  * cuántos casos pierden, cuántos no se agotan, cuántos rompen por cualquiera de las dos y cuántos se sostienen;
  * los puntos de quiebre: para cada palanca por separado (las demás en su valor base), el valor donde la utilidad cruza el
    cero y donde el lote deja de agotarse a tiempo, y el margen que hay desde el valor base;
  * qué palanca mueve más la utilidad en los 100 casos (correlación) y los peores y mejores casos;
  * qué lote aguanta mejor los 100 casos.

Retraso de entrega: el lote llega `d` días tarde, así que la demanda de esos días se pierde; los anuncios siguen corriendo
(se gasta sin vender), que es lo que pasa si no se pausan. El módulo devuelve números y códigos; el texto en español o inglés lo
arma el cliente. Funciones puras; el cargador las corre fuera del event loop. Solo lectura. No reemplaza a la prueba de estrés
del Lab: esa sigue igual.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import replace
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import SimParams, _run, evaluate, quantile
from app.inventory_simulator_channels import prepare_run
from app.inventory_simulator_lab import (
    STRESS_RANGES,
    _ads_base,
    _cell,
    _deadline,
    _neutral,
    _pearson,
    _sizes,
    _value,
    apply_case,
    build_cases,
)

CASES: Final = 100
DELAY_MAX: Final = 60  # días de retraso del caso más extremo
CASE_SIMS: Final = 150
SWEEP_SIMS: Final = 120
SWEEP_SEVERITIES: Final = (-1.0, -0.5, 0.0, 0.5, 1.0)
DELAY_SEVERITIES: Final = (0.0, 0.25, 0.5, 0.75, 1.0)
STALL_BELOW: Final = 0.5  # el lote "no se agota" si menos de la mitad de las simulaciones lo agotan a tiempo
LEVERS: Final = (
    "level",
    "elasticity",
    "price",
    "ads",
    "ads_beta",
    "refunds",
    "cost",
    "delay",
)
STORM_DELAY: Final = {
    "collapse": 0.5,
    "boom": 0.0,
}  # fracción de DELAY_MAX de cada tormenta


def _delayed(run: dict[str, Any], delay: int) -> dict[str, Any]:
    """Las trayectorias con el lote llegando `delay` días tarde: la demanda y la venta de esos días se pierden. Los anuncios
    siguen corriendo, así que la parte del gasto (`share`) no se toca."""
    n_days = len(run["days"])
    d = min(max(int(delay), 0), n_days - 1)
    if d == 0:
        return run

    def shift(rows: list[list[float]]) -> list[list[float]]:
        return [
            [0.0 if j <= d else v - row[d] for j, v in enumerate(row)] for row in rows
        ]

    return {**run, "cums": shift(run["cums"]), "vals": shift(run["vals"])}


def _cells(
    cal: dict[str, Any], q: SimParams, sizes: list[int], delay: int
) -> list[dict[str, Any]]:
    run = _delayed(_run(cal, q, cal["price_ref"]), delay)
    deadline = _deadline(q)
    return [
        _cell(
            evaluate(
                run["cums"],
                run["vals"],
                run["share"],
                run["prices"],
                run["days"],
                q,
                n,
                deadline,
                run.get("net"),
            ),
            run["days"],
        )
        for n in sizes
    ]


def _breaks(cell: dict[str, Any]) -> list[str]:
    out = []
    if cell["profit_mean"] < 0:
        out.append("loss")
    if cell["p_sold_deadline"] < STALL_BELOW:
        out.append("stall")
    return out


def build(p: SimParams, n_cases: int, seed: int) -> list[dict[str, Any]]:
    """Los casos del Lab más el retraso de entrega: un caso con solo el retraso máximo, retraso en la tormenta mala y retraso
    aleatorio en la mitad de las combinaciones. `severity["delay"]` va de 0 a 1 y `values["delay"]` son días."""
    cases = build_cases(p, n_cases - 1, seed)
    rng = random.Random(seed + 17)
    for c in cases:
        sev = 0.0
        if c["kind"] in STORM_DELAY:
            sev = STORM_DELAY[c["kind"]]
        elif c["kind"] == "mixed" and rng.random() < 0.5:
            sev = rng.uniform(0.0, 1.0)
        c["severity"]["delay"] = sev
        c["values"]["delay"] = round(DELAY_MAX * sev)
    base = cases[0]  # el caso base trae los valores neutros de todas las demás palancas
    cases.append(
        {
            "kind": "single",
            "param": "delay",
            "side": "high",
            "severity": {**base["severity"], "delay": 1.0},
            "values": {**base["values"], "delay": DELAY_MAX},
        }
    )
    for i, case in enumerate(cases, 1):
        case["id"] = i
    return cases


def _sweep_values(p: SimParams, k: str, s: float) -> dict[str, float]:
    """Los valores del caso base con solo la palanca `k` en la severidad `s`."""
    neutral = _neutral(p)
    keys = [x for x in STRESS_RANGES if p.by_channel or x != "corr"]
    values = {x: _value(neutral[x], STRESS_RANGES[x], 0.0) for x in keys}
    if k == "delay":
        values["delay"] = round(DELAY_MAX * s)
    else:
        values[k] = _value(neutral[k], STRESS_RANGES[k], s)
    return values


def _crossing(
    pts: list[dict[str, Any]], start: int, step: int, key: str, level: float
) -> float | None:
    """Valor donde `key` cruza `level` yendo del valor base hacia un extremo (interpolación lineal), o None."""
    i = start
    while 0 <= i + step < len(pts):
        a, b = pts[i], pts[i + step]
        if (a[key] - level) * (b[key] - level) <= 0 and a[key] != b[key]:
            frac = (level - a[key]) / (b[key] - a[key])
            return a["value"] + frac * (b["value"] - a["value"])
        i += step
    return None


def sweeps(
    cal: dict[str, Any], p: SimParams, ads_base: float, sims: int
) -> list[dict[str, Any]]:
    """Cada palanca por separado (las demás en su valor base): resultado del plan en 5 puntos y dónde se rompe."""
    base = replace(p, n_sims=sims, detail=False)
    out = []
    for k in LEVERS:
        sevs = DELAY_SEVERITIES if k == "delay" else SWEEP_SEVERITIES
        pts = []
        for s in sevs:
            v = _sweep_values(p, k, s)
            q = apply_case(base, v, ads_base)
            cell = _cells(cal, q, [p.units], int(v.get("delay", 0)))[0]
            pts.append(
                {
                    "severity": s,
                    "value": v[k],
                    "profit_mean": cell["profit_mean"],
                    "profit_p10": cell["profit_p10"],
                    "p_loss": cell["p_loss"],
                    "p_sold_deadline": cell["p_sold_deadline"],
                }
            )
        mid = sevs.index(0.0)
        at_base = pts[mid]
        losing = at_base["profit_mean"] < 0
        stalled = at_base["p_sold_deadline"] < STALL_BELOW
        one_sided = k == "delay"  # el retraso solo va hacia un lado
        out.append(
            {
                "param": k,
                "base": at_base["value"],
                "min": pts[0]["value"],
                "max": pts[-1]["value"],
                "points": pts,
                "already_losing": losing,
                "already_stalled": stalled,
                "loss_low": None
                if losing or one_sided
                else _crossing(pts, mid, -1, "profit_mean", 0.0),
                "loss_high": None
                if losing
                else _crossing(pts, mid, 1, "profit_mean", 0.0),
                "stall_low": None
                if stalled or one_sided
                else _crossing(pts, mid, -1, "p_sold_deadline", STALL_BELOW),
                "stall_high": None
                if stalled
                else _crossing(pts, mid, 1, "p_sold_deadline", STALL_BELOW),
            }
        )
    return out


def run_cases(
    cal: dict[str, Any], p: SimParams, n_cases: int = CASES
) -> dict[str, Any]:
    """Los casos extremos contra el plan, los puntos de quiebre por palanca y qué lote aguanta mejor."""
    sims = min(p.n_sims, CASE_SIMS)
    sizes = _sizes(p.units)
    ads_base = _ads_base(cal, p)
    base = replace(p, n_sims=sims, detail=False)
    cases = build(p, n_cases, p.seed)
    results = []
    for c in cases:
        q = apply_case(base, c["values"], ads_base)
        cells = _cells(cal, q, sizes, int(c["values"]["delay"]))
        now = next(x for x in cells if x["units"] == p.units)
        results.append({**c, "metrics": now, "breaks": _breaks(now), "by_size": cells})

    profits = [r["metrics"]["profit_mean"] for r in results]
    n = len(results)
    losing = sum(1 for r in results if "loss" in r["breaks"])
    stalled = sum(1 for r in results if "stall" in r["breaks"])
    broken = sum(1 for r in results if r["breaks"])
    drivers = []
    for k in LEVERS:
        corr = _pearson([r["severity"].get(k, 0.0) for r in results], profits)
        if corr is not None:
            drivers.append({"param": k, "corr": corr})
    drivers.sort(key=lambda d: -abs(d["corr"]))

    by_size = []
    for i, units in enumerate(sizes):
        cells = [r["by_size"][i] for r in results]
        pm = [c["profit_mean"] for c in cells]
        by_size.append(
            {
                "units": units,
                "profit_mean": sum(pm) / n,
                "profit_p10": quantile(pm, 0.10),
                "profit_worst": min(pm),
                "share_losing": sum(1 for x in pm if x < 0) / n,
                "share_broken": sum(1 for c in cells if _breaks(c)) / n,
                "current": units == p.units,
            }
        )
    ranked = sorted(results, key=lambda r: r["metrics"]["profit_mean"])
    slim = [{k: v for k, v in r.items() if k != "by_size"} for r in results]
    keys = set(results[0]["values"]) - {"delay"}
    return {
        "n_cases": n,
        "n_sims": sims,
        "units": p.units,
        "price": p.price,
        "ads_budget": ads_base,
        "unit_cost": p.unit_cost,
        "deadline": _deadline(p).isoformat(),
        "ranges": {
            **{k: list(v) for k, v in STRESS_RANGES.items() if k in keys},
            "delay": [0, DELAY_MAX],
        },
        "neutral": {**{k: v for k, v in _neutral(p).items() if k in keys}, "delay": 0},
        "cases": slim,
        "summary": {
            "share_losing": losing / n,
            "share_stalled": stalled / n,
            "share_broken": broken / n,
            "share_holding": 1 - broken / n,
            "n_losing": losing,
            "n_stalled": stalled,
            "n_broken": broken,
            "profit": {
                "worst": min(profits),
                "p5": quantile(profits, 0.05),
                "p25": quantile(profits, 0.25),
                "p50": quantile(profits, 0.50),
                "p75": quantile(profits, 0.75),
                "p95": quantile(profits, 0.95),
                "best": max(profits),
            },
            "worst_case": ranked[0]["id"],
            "best_case": ranked[-1]["id"],
        },
        "drivers": drivers,
        "breakpoints": sweeps(cal, p, ads_base, min(p.n_sims, SWEEP_SIMS)),
        "by_size": by_size,
        "robust": {
            "max_p10_units": max(by_size, key=lambda x: x["profit_p10"])["units"],
            "max_mean_units": max(by_size, key=lambda x: x["profit_mean"])["units"],
            "min_broken_units": min(
                by_size, key=lambda x: (x["share_broken"], -x["profit_mean"])
            )["units"],
        },
    }


async def extremes_for(
    session: AsyncSession, *, cases: int, **run: Any
) -> dict[str, Any]:
    """Calibra la vista elegida (mezcla de canales o un canal) y corre los casos fuera del event loop."""
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(run_cases, cal, p, cases)
    return {**out, "scope": run["sku"], "channel": run["channel"]}
