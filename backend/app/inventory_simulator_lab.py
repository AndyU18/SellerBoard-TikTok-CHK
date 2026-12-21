"""Laboratorio del simulador de inventario: punto óptimo, elasticidades, casos extremos y variables por canal.

Se apoya en el motor (inventory_simulator.py) y en las vistas por canal (inventory_simulator_channels.py), así que
funciona igual para la mezcla, un canal o la suma de canales. Solo lectura; devuelve códigos y números (los textos los
arma el cliente en ES/EN).

  * `optimize`   busca el precio, el presupuesto de anuncios y el tamaño de lote que maximizan la utilidad (promedio o
                 escenario malo), con topes opcionales de probabilidad de pérdida y de agotarse a tiempo. Reutiliza las
                 mismas trayectorias para todos los tamaños de lote; después afina alrededor del mejor punto.
  * `response_curves` elasticidad de la demanda al precio y a los anuncios, y retorno marginal de cada dólar de anuncios,
                 sin límite de inventario (la demanda que el mercado pediría).
  * `stress`     N casos extremos (100 por defecto): un parámetro a la vez en sus extremos, tormentas (todo en contra o
                 todo a favor) y combinaciones aleatorias en las colas. Dice qué parámetros mandan y qué lote aguanta.
  * `variables_for` todas las variables calibradas: de toda la marca y de cada canal por separado.
"""

from __future__ import annotations

import asyncio
import math
import random
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    DEFAULT_GROWTH_DAMPING,
    UNITS_STEPS,
    SimParams,
    _run,
    _sellout_dates,
    evaluate,
    expected_daily,
    horizon_days,
    landed_unit_cost,
    load_history,
    quantile,
    season_year_for,
)
from app.inventory_simulator_channels import (
    _calibrate,
    _scenario_growth,
    prepare_run,
    public_calibration,
    run_multi,
)

OPT_SIMS = 300
MULTI_OPT_SIMS = 150
STRESS_SIMS = 150
MULTI_STRESS_SIMS = 100
OPT_PRICE_STEPS = (0.7, 0.85, 1.0, 1.15, 1.3, 1.5)
OPT_ADS_STEPS = (0.0, 0.5, 1.0, 2.0, 3.0, 4.0)
CURVE_PRICE_STEPS = (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5)
CURVE_ADS_STEPS = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)
STRESS_CASES = 100
OBJECTIVES = ("mean", "p10")

# parámetro -> (mínimo, máximo) de los casos extremos; el valor neutro sale de la simulación base
STRESS_RANGES: dict[str, tuple[float, float]] = {
    "level": (-0.5, 1.0),  # nivel de demanda de la temporada vs lo calibrado (fracción)
    "elasticity": (0.4, 2.2),  # multiplica la elasticidad de precio
    "ads_beta": (0.10, 0.90),  # respuesta de las ventas a los anuncios
    "organic_share": (0.10, 0.80),  # parte de la demanda que no depende de anuncios
    "sigma": (0.15, 1.00),  # incertidumbre del nivel de la temporada
    "dispersion": (3.0, 30.0),  # ruido diario (más alto = menos ruido)
    "price": (0.75, 1.25),  # precio al que realmente se vende vs el planeado
    "ads": (0.25, 2.00),  # gasto real en anuncios vs el planeado
    "refunds": (0.5, 3.0),  # multiplica la tasa de devoluciones
    "cost": (0.9, 1.5),  # multiplica el costo por unidad (sobrecostos de importación)
    "corr": (0.0, 1.0),  # correlación entre canales (solo en la suma de canales)
}
STORMS = {
    "collapse": {
        "level": -1,
        "elasticity": 1,
        "ads_beta": -1,
        "sigma": 1,
        "refunds": 1,
        "cost": 1,
        "dispersion": -1,
    },
    "boom": {"level": 1, "elasticity": -1, "ads_beta": 1, "sigma": 1},
}


# ------------------------------------------------------------------------------------------ utilidades
def _runner(p: SimParams) -> Any:
    return run_multi if p.by_channel else _run


def _deadline(p: SimParams) -> date:
    return p.deadline or date(season_year_for(p.start), 12, 31)


def _sizes(units: int) -> list[int]:
    return sorted({max(10, round(units * f / 10) * 10) for f in UNITS_STEPS} | {units})


def _channels(
    cal: dict[str, Any], p: SimParams
) -> list[tuple[dict[str, Any], SimParams]]:
    """(calibración, parámetros) de cada flujo de demanda: uno por canal en la suma, o uno solo."""
    if not p.by_channel:
        return [(cal, p)]
    out = []
    for c, q in p.by_channel.items():
        sub = cal["channels"][c]
        out.append(
            (
                sub,
                replace(
                    q,
                    price_factor=p.price_factor,
                    ads_factor=p.ads_factor,
                    growth=_scenario_growth(sub, p.growth_scenario, q.growth),
                ),
            )
        )
    return out


def expected_economics(cal: dict[str, Any], p: SimParams) -> tuple[float, float, float]:
    """(demanda esperada, margen antes de anuncios, gasto en anuncios) sin límite de inventario."""
    demand = margin = spend = 0.0
    for sub, q in _channels(cal, p):
        days = horizon_days(q)
        mu, prices = expected_daily(sub, q, days, sub["price_ref"])
        net = (1 - q.refund_rate) * (1 - q.fee_rate)
        demand += sum(mu)
        margin += sum(
            m * (pr * net - landed_unit_cost(q))
            for m, pr in zip(mu, prices, strict=True)
        )
        spend += q.ads_budget * (q.ads_factor if p.by_channel else 1.0)
    return demand, margin, spend


def _ads_base(cal: dict[str, Any], p: SimParams) -> float:
    if p.ads_budget > 0 or p.by_channel:
        return p.ads_budget
    return cal["ads"]["rho_ref"] * expected_economics(cal, p)[0]


def with_levers(
    p: SimParams, pf: float = 1.0, af: float = 1.0, ads_base: float | None = None
) -> SimParams:
    """El mismo plan con el precio multiplicado por `pf` y los anuncios por `af` (en la suma, en todos los canales)."""
    base = p.ads_budget if ads_base is None else ads_base
    if p.by_channel:
        return replace(
            p,
            ads_budget=p.ads_budget * af,
            price_factor=p.price_factor * pf,
            ads_factor=p.ads_factor * af,
        )
    return replace(
        p,
        price=p.price * pf,
        price_plan=[(d, v * pf) for d, v in p.price_plan],
        ads_budget=base * af,
    )


def _cell(ev: dict[str, Any], days: list[date]) -> dict[str, Any]:
    return {
        "units": ev["units"],
        "profit_mean": ev["profit"]["mean"],
        "profit_p10": ev["profit"]["p10"],
        "p_loss": ev["p_loss"],
        "p_sold_deadline": ev["p_sold_deadline"],
        "leftover_mean": ev["leftover"]["mean"],
        "lost_mean": ev["lost_demand"]["mean"],
        "capital": ev["capital"],
        "sellout_p50": _sellout_dates(ev, days)["p50"],
    }


def _evaluate_sizes(
    cal: dict[str, Any], q: SimParams, sizes: list[int]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    r = _runner(q)(cal, q, cal["price_ref"])
    deadline = _deadline(q)
    cells = [
        _cell(
            evaluate(
                r["cums"],
                r["vals"],
                r["share"],
                r["prices"],
                r["days"],
                q,
                n,
                deadline,
                r.get("net"),
            ),
            r["days"],
        )
        for n in sizes
    ]
    return cells, r


# ------------------------------------------------------------------------------------------ curvas de respuesta
def _log_slope(y1: float, y2: float, x1: float, x2: float) -> float | None:
    if min(y1, y2, x1, x2) <= 0 or x1 == x2:
        return None
    return math.log(y2 / y1) / math.log(x2 / x1)


def response_curves(
    cal: dict[str, Any], p: SimParams, ads_base: float
) -> dict[str, Any]:
    """Cómo responde la demanda al precio y a los anuncios, y dónde está el mejor punto si el inventario no limitara."""
    price_rows = []
    for f in CURVE_PRICE_STEPS:
        d, m, s = expected_economics(cal, with_levers(p, pf=f, ads_base=ads_base))
        price_rows.append(
            {
                "factor": f,
                "price": p.price * f,
                "demand": d,
                "margin": m,
                "profit": m - s,
            }
        )
    for i, row in enumerate(price_rows):
        lo, hi = price_rows[max(i - 1, 0)], price_rows[min(i + 1, len(price_rows) - 1)]
        row["elasticity"] = _log_slope(
            lo["demand"], hi["demand"], lo["factor"], hi["factor"]
        )

    ads_rows = []
    for f in CURVE_ADS_STEPS:
        d, m, s = expected_economics(cal, with_levers(p, af=f, ads_base=ads_base))
        ads_rows.append(
            {"factor": f, "budget": s, "demand": d, "margin": m, "profit": m - s}
        )
    for i, row in enumerate(ads_rows):
        prev = ads_rows[i - 1] if i else None
        spend = row["budget"] - prev["budget"] if prev else 0.0
        # retorno marginal: margen adicional por cada dólar adicional de anuncios (> 1 compensa)
        row["marginal_return"] = (
            (row["margin"] - prev["margin"]) / spend if prev and spend > 0 else None
        )
        row["extra_units_per_dollar"] = (
            (row["demand"] - prev["demand"]) / spend if prev and spend > 0 else None
        )
        lo, hi = ads_rows[max(i - 1, 0)], ads_rows[min(i + 1, len(ads_rows) - 1)]
        row["elasticity"] = _log_slope(
            lo["demand"], hi["demand"], lo["budget"], hi["budget"]
        )
    return {
        "price": price_rows,
        "ads": ads_rows,
        "best_price_factor": max(price_rows, key=lambda r: r["profit"])["factor"],
        "best_ads_factor": max(ads_rows, key=lambda r: r["profit"])["factor"],
    }


# ------------------------------------------------------------------------------------------ optimizador
def optimize(
    cal: dict[str, Any],
    p: SimParams,
    *,
    objective: str = "mean",
    max_p_loss: float = 1.0,
    min_p_deadline: float = 0.0,
) -> dict[str, Any]:
    """Rejilla de precio x anuncios; para cada punto, el mejor lote. Después afina alrededor del mejor."""
    multi = bool(p.by_channel)
    sims = min(p.n_sims, MULTI_OPT_SIMS if multi else OPT_SIMS)
    sizes = _sizes(p.units)
    ads_base = _ads_base(cal, p)
    base = replace(p, n_sims=sims, detail=False)

    def score(c: dict[str, Any]) -> float:
        return c["profit_p10"] if objective == "p10" else c["profit_mean"]

    def feasible(c: dict[str, Any]) -> bool:
        return c["p_loss"] <= max_p_loss and c["p_sold_deadline"] >= min_p_deadline

    cache: dict[tuple[float, float], dict[str, Any]] = {}

    def point(pf: float, af: float) -> dict[str, Any]:
        key = (round(pf, 4), round(af, 4))
        if key in cache:
            return cache[key]
        q = with_levers(base, key[0], key[1], ads_base)
        cells, _ = _evaluate_sizes(cal, q, sizes)
        ok = [c for c in cells if feasible(c)]
        best = max(ok or cells, key=score)
        cache[key] = {
            "price_factor": key[0],
            "ads_factor": key[1],
            "price": p.price * key[0],
            "ads_budget": q.ads_budget,
            "feasible": bool(ok),
            "cells": cells,
            **best,
        }
        return cache[key]

    ads_steps = OPT_ADS_STEPS if ads_base > 0 else (1.0,)
    grid = [point(pf, af) for pf in OPT_PRICE_STEPS for af in ads_steps]
    first = max(grid, key=lambda g: (g["feasible"], score(g)))
    # afinado: medio paso alrededor del mejor punto de la rejilla
    d_af = 0.25 if ads_base > 0 else 0.0
    refined = [
        point(
            first["price_factor"] + i * 0.05, max(first["ads_factor"] + j * d_af, 0.0)
        )
        for i in (-1, 0, 1)
        for j in ((-1, 0, 1) if d_af else (0,))
        if (i or j) and first["price_factor"] + i * 0.05 > 0.1
    ]
    pool = [*grid, *refined]
    best = max(pool, key=lambda g: (g["feasible"], score(g)))
    current = point(1.0, 1.0)
    current_cell = next(c for c in current["cells"] if c["units"] == p.units)

    def strip(g: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in g.items() if k != "cells"}

    ranked = sorted((g for g in pool if g["feasible"]), key=score, reverse=True)[:5]
    by_channel = [
        {
            "channel": c,
            "price": q.price * best["price_factor"],
            "ads_budget": q.ads_budget * best["ads_factor"],
        }
        for c, q in p.by_channel.items()
    ]
    return {
        "objective": objective,
        "constraints": {"max_p_loss": max_p_loss, "min_p_deadline": min_p_deadline},
        "n_sims": sims,
        "best": {**strip(best), "by_channel": by_channel},
        "current": {**strip(current), **current_cell},
        "gain_mean": best["profit_mean"] - current_cell["profit_mean"],
        "gain_p10": best["profit_p10"] - current_cell["profit_p10"],
        "lot_at_edge": best["units"] in (sizes[0], sizes[-1]),
        # un óptimo en el borde de la rejilla es una extrapolación: hay que mirarlo con cuidado
        "price_at_edge": best["price_factor"] >= OPT_PRICE_STEPS[-1]
        or best["price_factor"] <= OPT_PRICE_STEPS[0],
        "ads_at_edge": ads_base > 0 and best["ads_factor"] >= OPT_ADS_STEPS[-1],
        "top": [strip(g) for g in ranked],
        "grid": [strip(g) for g in grid],
        "refined": [strip(g) for g in refined],
        "any_feasible": any(g["feasible"] for g in pool),
        "curves": response_curves(cal, base, ads_base),
    }


# ------------------------------------------------------------------------------------------ casos extremos
def _neutral(p: SimParams) -> dict[str, float]:
    return {
        "level": 0.0,
        "elasticity": 1.0,
        "ads_beta": p.ads_beta,
        "organic_share": p.organic_share,
        "sigma": p.sigma,
        "dispersion": p.dispersion,
        "price": 1.0,
        "ads": 1.0,
        "refunds": 1.0,
        "cost": 1.0,
        "corr": p.channel_corr,
    }


def _value(neutral: float, bounds: tuple[float, float], s: float) -> float:
    """`s` en [-1, 1]: 0 = neutro, 1 = el máximo del rango, -1 = el mínimo."""
    lo, hi = bounds
    return neutral + (s * (hi - neutral) if s >= 0 else -s * (lo - neutral))


def build_cases(p: SimParams, n_cases: int, seed: int) -> list[dict[str, Any]]:
    """Baseline, cada parámetro en sus dos extremos, dos tormentas y combinaciones aleatorias en las colas."""
    multi = bool(p.by_channel)
    params = [k for k in STRESS_RANGES if multi or k != "corr"]
    neutral = _neutral(p)
    rng = random.Random(seed)

    def make(
        kind: str,
        severity: dict[str, float],
        param: str | None = None,
        side: str | None = None,
    ) -> dict[str, Any]:
        return {
            "kind": kind,
            "param": param,
            "side": side,
            "severity": {k: severity.get(k, 0.0) for k in params},
            "values": {
                k: _value(neutral[k], STRESS_RANGES[k], severity.get(k, 0.0))
                for k in params
            },
        }

    cases = [make("baseline", {})]
    for k in params:
        for side, s in (("low", -1.0), ("high", 1.0)):
            cases.append(make("single", {k: s}, k, side))
    for name, sev in STORMS.items():
        cases.append(make(name, {k: float(v) for k, v in sev.items() if k in params}))
    while len(cases) < n_cases:
        sev = {}
        for k in params:
            if rng.random() < 0.5:  # cola
                sev[k] = rng.choice((-1, 1)) * rng.uniform(0.8, 1.0)
            else:
                sev[k] = rng.uniform(-0.3, 0.3)
        cases.append(make("mixed", sev))
    cases = cases[:n_cases]
    for i, c in enumerate(cases, 1):
        c["id"] = i
    return cases


def apply_case(p: SimParams, v: dict[str, float], ads_base: float) -> SimParams:
    """Aplica los valores de un caso a la simulación base (en la suma, a cada canal)."""

    def shift(q: SimParams) -> SimParams:
        return replace(
            q,
            growth=(1 + q.growth) * (1 + v["level"]) - 1,
            price_elasticity=q.price_elasticity * v["elasticity"],
            ads_beta=v["ads_beta"],
            organic_share=v["organic_share"],
            refund_rate=min(q.refund_rate * v["refunds"], 0.5),
            unit_cost=q.unit_cost * v["cost"],
            freight_per_unit=q.freight_per_unit * v["cost"],
        )

    top = shift(p)
    if p.by_channel:
        top = replace(
            top,
            ads_budget=p.ads_budget * v["ads"],
            price_factor=p.price_factor * v["price"],
            ads_factor=p.ads_factor * v["ads"],
            channel_corr=v.get("corr", p.channel_corr),
            by_channel={c: shift(q) for c, q in p.by_channel.items()},
        )
    else:
        top = replace(
            top,
            price=p.price * v["price"],
            price_plan=[(d, x * v["price"]) for d, x in p.price_plan],
            ads_budget=ads_base * v["ads"],
        )
    return replace(top, sigma=v["sigma"], dispersion=v["dispersion"])


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (sx * sy)


def stress(
    cal: dict[str, Any], p: SimParams, n_cases: int = STRESS_CASES
) -> dict[str, Any]:
    """Corre `n_cases` casos extremos con el lote actual y con los demás tamaños, y resume qué manda y qué lote aguanta."""
    multi = bool(p.by_channel)
    sims = min(p.n_sims, MULTI_STRESS_SIMS if multi else STRESS_SIMS)
    sizes = _sizes(p.units)
    ads_base = _ads_base(cal, p)
    cases = build_cases(p, n_cases, p.seed)
    base = replace(p, n_sims=sims, detail=False)
    results = []
    for c in cases:
        q = apply_case(base, c["values"], ads_base)
        cells, r = _evaluate_sizes(cal, q, sizes)
        now = next(x for x in cells if x["units"] == p.units)
        results.append({**c, "demand": sum(r["mu"]), "metrics": now, "by_size": cells})

    profits = [r["metrics"]["profit_mean"] for r in results]
    drivers = []
    for k in results[0]["severity"]:
        corr = _pearson([r["severity"][k] for r in results], profits)
        if corr is not None:
            drivers.append({"param": k, "corr": corr})
    drivers.sort(key=lambda d: -abs(d["corr"]))

    by_size = []
    for i, n in enumerate(sizes):
        pm = [r["by_size"][i]["profit_mean"] for r in results]
        by_size.append(
            {
                "units": n,
                "profit_mean": sum(pm) / len(pm),
                "profit_p10": quantile(pm, 0.10),
                "profit_worst": min(pm),
                "share_losing": sum(1 for x in pm if x < 0) / len(pm),
                "p_sold_deadline": sum(
                    r["by_size"][i]["p_sold_deadline"] for r in results
                )
                / len(results),
                "current": n == p.units,
            }
        )
    ranked = sorted(results, key=lambda r: r["metrics"]["profit_mean"])
    slim = [{k: v for k, v in r.items() if k != "by_size"} for r in results]
    keys = set(results[0]["values"])
    return {
        "n_cases": len(results),
        "n_sims": sims,
        "units": p.units,
        "ranges": {k: list(v) for k, v in STRESS_RANGES.items() if k in keys},
        "neutral": {k: v for k, v in _neutral(p).items() if k in keys},
        "cases": slim,
        "summary": {
            "profit": {
                "worst": min(profits),
                "p5": quantile(profits, 0.05),
                "p25": quantile(profits, 0.25),
                "p50": quantile(profits, 0.50),
                "p75": quantile(profits, 0.75),
                "p95": quantile(profits, 0.95),
                "best": max(profits),
            },
            "share_losing": sum(1 for x in profits if x < 0) / len(profits),
            "share_sold_by_deadline": sum(
                1 for r in results if r["metrics"]["p_sold_deadline"] >= 0.5
            )
            / len(results),
            "worst_case": ranked[0]["id"],
            "best_case": ranked[-1]["id"],
        },
        "drivers": drivers,
        "by_size": by_size,
        "robust": {
            "max_mean_units": max(by_size, key=lambda x: x["profit_mean"])["units"],
            "max_p10_units": max(by_size, key=lambda x: x["profit_p10"])["units"],
            "min_losing_units": min(
                by_size, key=lambda x: (x["share_losing"], -x["profit_mean"])
            )["units"],
        },
    }


# ------------------------------------------------------------------------------------------ variables
VARIABLES: tuple[tuple[str, str, str], ...] = (
    # (clave, grupo, unidad)
    ("base_units", "demand", "units"),
    ("base_units_observed", "demand", "units"),
    ("expected_demand", "demand", "units"),
    ("growth_observed", "demand", "pct"),
    ("growth_applied", "demand", "pct"),
    ("off_rate", "demand", "per_day"),
    ("lost_units", "demand", "units"),
    ("lost_days", "demand", "count"),
    ("lost_share", "demand", "pct"),
    ("price_ref", "economics", "usd"),
    ("fee_rate", "economics", "pct"),
    ("refund_rate", "economics", "pct"),
    ("unit_cost", "economics", "usd"),
    ("unit_margin", "economics", "usd"),
    ("cogs_missing_share", "economics", "pct"),
    ("own_economics", "economics", "flag"),
    ("elasticity", "response", "ratio"),
    ("elasticity_source", "response", "text"),
    ("elasticity_raw", "response", "ratio"),
    ("elasticity_weeks", "response", "count"),
    ("ads_rho_ref", "ads", "usd"),
    ("ads_beta", "ads", "ratio"),
    ("ads_beta_source", "ads", "text"),
    ("ads_curvature", "ads", "ratio"),
    ("ads_campaigns", "ads", "count"),
    ("ads_spend_total", "ads", "usd"),
    ("ads_roas", "ads", "ratio"),
    ("ads_cost_per_unit", "ads", "usd"),
    ("shape_source", "history", "text"),
    ("history_seasons", "history", "count"),
    ("base_year", "history", "year"),
    ("cutoff", "history", "date"),
    ("partial", "history", "flag"),
)


def _variable_values(cal: dict[str, Any]) -> dict[str, Any]:
    g, ads = cal["growth"], cal["ads"]
    return {
        "base_units": cal["base_units"],
        "base_units_observed": cal["base_units_observed"],
        "expected_demand": cal["base_units"] * (1 + g["applied"]),
        "growth_observed": g["observed"],
        "growth_applied": g["applied"],
        "off_rate": cal["off_rate"],
        "price_ref": cal["price_ref"],
        "fee_rate": cal["fee_rate"],
        "refund_rate": cal["refund_rate"],
        "unit_cost": cal["unit_cost"],
        "unit_margin": cal["price_ref"]
        * (1 - cal["refund_rate"])
        * (1 - cal["fee_rate"])
        - cal["unit_cost"],
        "cogs_missing_share": cal["cogs_missing_share"],
        "own_economics": cal["own_economics"],
        "elasticity": cal["elasticity"]["value"],
        "elasticity_source": cal["elasticity"]["source"],
        "elasticity_raw": cal["elasticity"].get("raw"),
        "elasticity_weeks": cal["elasticity"].get("weeks", 0),
        "lost_units": cal["lost_demand"]["units"],
        "lost_days": cal["lost_demand"]["days"],
        "lost_share": cal["lost_demand"]["share"],
        "ads_rho_ref": ads["rho_ref"],
        "ads_beta": ads["beta"],
        "ads_beta_source": ads["beta_source"],
        "ads_curvature": ads["curvature"],
        "ads_campaigns": ads["campaigns"],
        "ads_spend_total": ads["spend_total"],
        "ads_roas": ads["roas"],
        "ads_cost_per_unit": ads["cost_per_unit"],
        "shape_source": cal.get("shape_source", "own"),
        "history_seasons": len(cal["history_years"]),
        "base_year": cal["base_year"],
        "cutoff": cal["cutoff"],
        "partial": cal["partial"],
    }


async def variables_for(
    session: AsyncSession,
    *,
    sku: str = ALL,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    today: date | None = None,
) -> dict[str, Any]:
    """Todas las variables calibradas: la marca (suma de canales) y cada canal, lado a lado."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    cal = _calibrate(rows, ads, sku, ALL, today, growth_damping)
    if "error" in cal:
        return cal
    columns = [ALL, *cal["channels"]]
    values = {ALL: _variable_values(public_calibration(cal))}
    for c, sub in cal["channels"].items():
        values[c] = _variable_values(sub)
    return {
        "scope": sku,
        "columns": columns,
        "variables": [
            {
                "key": key,
                "group": group,
                "unit": unit,
                "values": {c: values[c][key] for c in columns},
            }
            for key, group, unit in VARIABLES
        ],
        "today": today.isoformat(),
    }


# ------------------------------------------------------------------------------------------ entradas asíncronas
async def optimize_for(
    session: AsyncSession,
    *,
    objective: str,
    max_p_loss: float,
    min_p_deadline: float,
    **run: Any,
) -> dict[str, Any]:
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(
        optimize,
        cal,
        p,
        objective=objective,
        max_p_loss=max_p_loss,
        min_p_deadline=min_p_deadline,
    )
    return {**out, "scope": run["sku"], "channel": run["channel"], "units": p.units}


async def stress_for(
    session: AsyncSession, *, cases: int, **run: Any
) -> dict[str, Any]:
    cal, p = await prepare_run(session, **run)
    if p is None:
        return cal
    out = await asyncio.to_thread(stress, cal, p, cases)
    return {**out, "scope": run["sku"], "channel": run["channel"]}
