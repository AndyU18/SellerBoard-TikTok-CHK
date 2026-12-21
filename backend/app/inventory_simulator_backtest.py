"""Backtest del simulador de inventario: ¿qué tanto acierta el modelo cuando se le esconde la temporada que ya pasó?

Para cada temporada `Y` con datos (2025, 2026) se calibra el simulador SOLO con lo que se sabía antes de que empezara
(ventas hasta el 31 de enero de `Y`) y se compara el pronóstico contra lo que de verdad se vendió desde 60 días antes
de Thanksgiving hasta el último día con datos (para 2026, 17 de diciembre). Responde lo que el simulador por sí solo no
puede: cuánto creerle a la incertidumbre (`sigma`) y al crecimiento frenado (`growth_damping`).

Reglas para que la prueba sea limpia:

  * Misma vara en ambos lados: el pronóstico se entrena y se evalúa en los canales que ya existían antes de la
    temporada (hoy Amazon). Los canales nuevos (TikTok desde el 19 de octubre de 2026, Walmart) no tienen historial
    propio: se reportan aparte como "efecto de canales nuevos" frente a lo que el modelo esperaba.
  * Se compara hasta el mismo día en ambos lados: el pronóstico usa la parte de la forma de temporada que ya pasó.
  * Cada producto con historial suficiente se pronostica por separado; la cobertura (¿cayó lo real dentro del rango
    de 10 % a 90 %?) debería rondar el 80 %. Si es mucho menor, el rango es demasiado angosto: el modelo está
    demasiado seguro de sí mismo.

No se prueban anuncios ni precio: no hay anuncios antes de 2026 ni precios históricos por SKU. Solo lectura.
"""

from __future__ import annotations

import asyncio
import math
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    DEFAULT_DISPERSION,
    DEFAULT_GROWTH_DAMPING,
    DEFAULT_SIGMA,
    WINDOW_AFTER,
    WINDOW_BEFORE,
    HistoryRow,
    _season_units,
    build_calibration,
    load_history,
    poisson,
    quantile,
    thanksgiving,
)

# ------------------------------------------------------------------------------------------ constantes
BACKTEST_SIMS = 3000
MIN_BASE_UNITS = (
    40  # un producto necesita al menos estas unidades en la temporada de entrenamiento
)
MAX_SKUS = 25
DAMPING_STEPS = (0.0, 0.25, 0.5, 0.75, 1.0)
NOMINAL_COVERAGE = (
    0.80  # el rango p10-p90 debería contener lo real el 80 % de las veces
)
COVERAGE_TOLERANCE = 0.15
BIAS_TOLERANCE = (
    0.15  # |ln(real / pronóstico)| mediana a partir de la cual se avisa de sesgo
)
SIGMA_RANGE = (0.10, 1.0)
MIN_SKUS_FOR_STATS = 8


# ------------------------------------------------------------------------------------------ piezas puras
def units_to(rows: list[HistoryRow], year: int, k_hi: int, sku: str = ALL) -> float:
    """Unidades de la temporada `year` desde -60 hasta `k_hi` días respecto a Thanksgiving."""
    sel = rows if sku == ALL else [r for r in rows if r.sku == sku]
    raw = _season_units(sel, year)
    return sum(v for k, v in raw.items() if -WINDOW_BEFORE <= k <= k_hi)


def share_to(shape: dict[str, float], k_hi: int) -> tuple[float, float]:
    """(parte de la temporada que cae hasta `k_hi`, suma de cuadrados de los pesos diarios dentro de ese tramo)."""
    ws = [shape.get(str(k), 0.0) for k in range(-WINDOW_BEFORE, k_hi + 1)]
    share = sum(ws)
    if share <= 0:
        return 0.0, 1.0
    return share, sum((w / share) ** 2 for w in ws)


def sample_totals(
    mean: float, sigma: float, r_eff: float, n: int, rng: random.Random
) -> list[float]:
    """Unidades de un tramo de temporada: choque lognormal del nivel x ruido diario (Gamma agregado) x Poisson."""
    r = max(r_eff, 0.5)
    out = []
    for _ in range(n):
        shock = math.exp(sigma * rng.gauss(0, 1) - sigma**2 / 2)
        out.append(float(poisson(rng, mean * shock * rng.gammavariate(r, 1 / r))))
    return out


def pit(samples: list[float], real: float) -> float:
    """Posición de lo real dentro de lo simulado (0 = muy por debajo de lo esperado, 1 = muy por encima)."""
    if not samples:
        return 0.5
    below = sum(1 for s in samples if s < real)
    equal = sum(1 for s in samples if s == real)
    return (below + equal / 2) / len(samples)


def predicted_mean(cal: dict[str, Any], damping: float, k_cut: int) -> float:
    """Unidades esperadas hasta `k_cut` con el crecimiento observado frenado en `damping`."""
    share, _ = share_to(cal["shape"], k_cut)
    g = max(cal["growth"]["observed"], 0.0)
    return cal["base_units"] * (1 + g * damping) * share


def _log_ratio(real: float, mean: float) -> float:
    return math.log((real + 1.0) / (mean + 1.0))


def _median(values: list[float]) -> float:
    s = sorted(values)
    mid = len(s) // 2
    if not s:
        return 0.0
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def _band(samples: list[float]) -> dict[str, float]:
    return {
        "p10": quantile(samples, 0.10),
        "p25": quantile(samples, 0.25),
        "p50": quantile(samples, 0.50),
        "p75": quantile(samples, 0.75),
        "p90": quantile(samples, 0.90),
    }


def _forecast_scope(
    cal: dict[str, Any],
    real: float,
    *,
    key: str,
    sigma: float,
    damping: float,
    k_cut: int,
    n_sims: int,
    seed: int,
) -> dict[str, Any]:
    share, sq = share_to(cal["shape"], k_cut)
    r_eff = DEFAULT_DISPERSION / max(sq, 1e-9)
    mean = predicted_mean(cal, damping, k_cut)
    samples = sample_totals(
        mean, sigma, r_eff, n_sims, random.Random(f"{seed}:{key}:{damping}")
    )
    band = _band(samples)
    return {
        "scope": key,
        "base_units": round(cal["base_units"]),
        "predicted": {"mean": mean, **band},
        "realized": real,
        "ratio": real / mean if mean > 0 else None,
        "in_band": band["p10"] <= real <= band["p90"],
        "in_band_50": band["p25"] <= real <= band["p75"],
        "pit": pit(samples, real),
        # internos para el resumen (no salen en la respuesta)
        "_mean": mean,
        "_base": cal["base_units"],
        "_share": share,
        "_sq": sq,
        "_g": max(cal["growth"]["observed"], 0.0),
        "_noise": 1.0 / (mean + 1.0) + 1.0 / max(r_eff, 1.0),
    }


def _public(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in rec.items() if not k.startswith("_")}


def _sigma_fit(recs: list[dict[str, Any]]) -> dict[str, float | None]:
    """Incertidumbre del nivel que habría hecho falta: error en log de lo real contra lo esperado, sin el ruido
    de Poisson/diario que el simulador ya agrega aparte. `centered` descuenta el sesgo medio (se corrige con el
    crecimiento); `total` lo deja dentro; `robust` usa la desviación absoluta mediana (un par de productos
    extremos no la inflan) y es la que se sugiere."""
    if len(recs) < 2:
        return {"total": None, "centered": None, "robust": None, "suggested": None}
    z = [_log_ratio(r["realized"], r["_mean"]) for r in recs]
    noise = sum(r["_noise"] for r in recs) / len(recs)
    mean_z, med_z = sum(z) / len(z), _median(z)

    def net(var: float) -> float:
        return math.sqrt(max(var - noise, 0.0))

    robust = net((1.4826 * _median([abs(x - med_z) for x in z])) ** 2)
    return {
        "total": net(sum(x * x for x in z) / len(z)),
        "centered": net(sum((x - mean_z) ** 2 for x in z) / len(z)),
        "robust": robust,
        "suggested": min(max(robust, SIGMA_RANGE[0]), SIGMA_RANGE[1]),
    }


def _coverage_with(
    recs: list[dict[str, Any]], sigma: float, n: int, seed: int
) -> float:
    """Cobertura p10-p90 si el simulador hubiera usado `sigma` (dentro de la muestra: orientativa)."""
    hits = 0
    for r in recs:
        draws = sample_totals(
            r["_mean"],
            sigma,
            DEFAULT_DISPERSION / max(r["_sq"], 1e-9),
            n,
            random.Random(f"{seed}:s:{r['scope']}"),
        )
        hits += quantile(draws, 0.10) <= r["realized"] <= quantile(draws, 0.90)
    return hits / len(recs)


def _damping_sweep(
    recs: list[dict[str, Any]], brand: dict[str, Any], observed: float
) -> list[dict[str, Any]]:
    """Error del pronóstico con cada nivel de freno al crecimiento (solo si hubo crecimiento que frenar)."""
    if observed <= 0 or not recs:
        return []
    total_real = sum(r["realized"] for r in recs) or 1.0
    out = []
    for d in DAMPING_STEPS:
        preds = [r["_base"] * (1 + r["_g"] * d) * r["_share"] for r in recs]
        brand_pred = brand["_base"] * (1 + brand["_g"] * d) * brand["_share"]
        out.append(
            {
                "damping": d,
                "applied_growth": observed * d,
                "wape": sum(
                    abs(r["realized"] - p) for r, p in zip(recs, preds, strict=True)
                )
                / total_real,
                "bias": math.exp(
                    _median(
                        [
                            _log_ratio(r["realized"], p)
                            for r, p in zip(recs, preds, strict=True)
                        ]
                    )
                )
                - 1,
                "brand_error": brand_pred / brand["realized"] - 1
                if brand["realized"] > 0
                else None,
            }
        )
    return out


def _summary(recs: list[dict[str, Any]], sigma_used: float) -> dict[str, Any]:
    n = len(recs)
    if not n:
        return {"n": 0, "sigma_used": sigma_used}
    total_real = sum(r["realized"] for r in recs) or 1.0
    return {
        "n": n,
        "sigma_used": sigma_used,
        "coverage_80": sum(1 for r in recs if r["in_band"]) / n,
        "coverage_50": sum(1 for r in recs if r["in_band_50"]) / n,
        # +0.2 = lo real fue 20 % mayor que lo esperado (mediana entre productos)
        "bias": math.exp(_median([_log_ratio(r["realized"], r["_mean"]) for r in recs]))
        - 1,
        "wape": sum(abs(r["realized"] - r["_mean"]) for r in recs) / total_real,
    }


def _findings(
    summary: dict[str, Any],
    growth: dict[str, Any],
    new_share: float,
    new_products_share: float,
    coverage_of_units: float,
) -> list[dict[str, Any]]:
    """Conclusiones como códigos (el texto, en el idioma del usuario, lo pone la pantalla)."""
    out: list[dict[str, Any]] = []
    n = summary.get("n", 0)
    if n < MIN_SKUS_FOR_STATS:
        out.append({"code": "few_skus", "n": n})
    if n:
        cov = summary["coverage_80"]
        if cov < NOMINAL_COVERAGE - COVERAGE_TOLERANCE:
            out.append({"code": "overconfident", "coverage": cov})
        elif cov > NOMINAL_COVERAGE + COVERAGE_TOLERANCE:
            out.append({"code": "underconfident", "coverage": cov})
        else:
            out.append({"code": "calibrated", "coverage": cov})
        bias = summary["bias"]
        if abs(math.log1p(bias)) > BIAS_TOLERANCE:
            out.append(
                {"code": "underpredicts" if bias > 0 else "overpredicts", "bias": bias}
            )
    if growth["testable"] and growth["implied"] > growth["applied"] * 1.5 + 0.1:
        out.append(
            {
                "code": "growth_underestimated",
                "applied": growth["applied"],
                "implied": growth["implied"],
            }
        )
    if new_share > 0.05:
        out.append({"code": "new_channels", "share": new_share})
    if new_products_share > 0.10:
        out.append({"code": "new_products", "share": new_products_share})
    if coverage_of_units < 0.7:
        out.append({"code": "low_coverage_of_units", "share": coverage_of_units})
    return out


def _new_channels(
    rows: list[HistoryRow],
    common: set[str],
    year: int,
    k_cut: int,
    brand_mean: float,
    real_common: float,
) -> list[dict[str, Any]]:
    """Canales sin historial en el entrenamiento: lo que vendieron y cuánto pesan frente a lo que el modelo esperaba."""
    t = thanksgiving(year)
    out = []
    for ch in sorted({r.channel for r in rows} - common):
        sel = [
            r
            for r in rows
            if r.channel == ch
            and r.units > 0
            and -WINDOW_BEFORE <= (r.day - t).days <= k_cut
            and (r.day.year == year or (r.day.year == year + 1 and r.day.month == 1))
        ]
        if not sel:
            continue
        units = sum(r.units for r in sel)
        first, last = min(r.day for r in sel), max(r.day for r in sel)
        days = (last - first).days + 1
        out.append(
            {
                "channel": ch,
                "units": units,
                "first_day": first.isoformat(),
                "days": days,
                "units_per_day": units / days,
                "vs_model": units / brand_mean if brand_mean > 0 else None,
                "share_of_total": units / (units + real_common)
                if units + real_common
                else 0.0,
            }
        )
    return out


def backtest_year(
    rows: list[HistoryRow],
    year: int,
    *,
    sigma: float = DEFAULT_SIGMA,
    damping: float = DEFAULT_GROWTH_DAMPING,
    n_sims: int = BACKTEST_SIMS,
    seed: int = 11,
    max_skus: int = MAX_SKUS,
) -> dict[str, Any]:
    """Pronóstico "a ciegas" de la temporada `year` contra lo vendido. Devuelve {"error": …} si no se puede probar."""
    if not rows:
        return {"error": "no_history"}
    last_day = max(r.day for r in rows)
    t = thanksgiving(year)
    k_cut = min(WINDOW_AFTER, (last_day - t).days)
    if k_cut < 0:
        return {"error": "season_not_started"}
    train = [r for r in rows if r.day <= date(year, 1, 31)]
    today = date(year, 9, 1)

    # canales que ya vendían en la temporada de entrenamiento: la comparación justa
    common = {
        c
        for c in {r.channel for r in train}
        if sum(_season_units([r for r in train if r.channel == c], year - 1).values())
        > 0
    }
    train_common = [r for r in train if r.channel in common]
    cal_all = build_calibration(
        train_common, [], sku=ALL, today=today, growth_damping=damping
    )
    if "error" in cal_all or cal_all["base_year"] != year - 1:
        return {"error": "no_training_season"}
    common_rows = [r for r in rows if r.channel in common]

    real_brand = units_to(common_rows, year, k_cut)
    brand = _forecast_scope(
        cal_all,
        real_brand,
        key=ALL,
        sigma=sigma,
        damping=damping,
        k_cut=k_cut,
        n_sims=n_sims,
        seed=seed,
    )

    # productos con volumen suficiente en la temporada de entrenamiento
    base_by_sku = {
        s: units_to(train_common, year - 1, WINDOW_AFTER, s)
        for s in {r.sku for r in train_common}
    }
    chosen = sorted(
        (s for s, u in base_by_sku.items() if u >= MIN_BASE_UNITS),
        key=lambda s: (-base_by_sku[s], s),
    )[:max_skus]

    recs = []
    for sku in chosen:
        cal = build_calibration(
            train_common, [], sku=sku, today=today, growth_damping=damping
        )
        if "error" in cal:
            continue
        recs.append(
            _forecast_scope(
                cal,
                units_to(common_rows, year, k_cut, sku),
                key=sku,
                sigma=sigma,
                damping=damping,
                k_cut=k_cut,
                n_sims=n_sims,
                seed=seed,
            )
        )

    fit = _sigma_fit(recs)
    summary = _summary(recs, sigma)
    if fit["suggested"] is not None:
        summary["coverage_80_suggested"] = _coverage_with(
            recs, fit["suggested"], max(n_sims // 3, 300), seed
        )
    observed = cal_all["growth"]["observed"]
    expected_base = brand["_base"] * brand["_share"]
    growth = {
        "testable": cal_all["growth"]["pair"] is not None and observed > 0,
        "pair": cal_all["growth"]["pair"],
        "observed": observed,
        "applied": cal_all["growth"]["applied"],
        # el crecimiento que habría acertado la temporada (frente a la temporada de entrenamiento)
        "implied": real_brand / expected_base - 1 if expected_base > 0 else 0.0,
    }
    sweep = _damping_sweep(recs, brand, observed) if growth["testable"] else []
    best = min(sweep, key=lambda x: x["wape"])["damping"] if sweep else None

    evaluated = sum(r["realized"] for r in recs)
    new_products = sum(
        units_to(common_rows, year, k_cut, s)
        for s in {r.sku for r in common_rows}
        if base_by_sku.get(s, 0) <= 0
    )
    channels = _new_channels(rows, common, year, k_cut, brand["_mean"], real_brand)
    new_total = sum(c["units"] for c in channels)
    findings = _findings(
        summary,
        growth,
        new_total / (new_total + real_brand) if new_total + real_brand else 0.0,
        new_products / real_brand if real_brand else 0.0,
        evaluated / real_brand if real_brand else 0.0,
    )
    return {
        "year": year,
        "train_year": year - 1,
        "cutoff": (t + timedelta(days=k_cut)).isoformat(),
        "cutoff_offset": k_cut,
        "channels": sorted(common),
        "brand": _public(brand),
        "skus": [_public(r) for r in sorted(recs, key=lambda x: -x["realized"])],
        "summary": summary,
        "sigma": fit,
        "growth": growth,
        "damping_sweep": sweep,
        "best_damping": best,
        "new_channels": channels,
        "new_products_units": new_products,
        "coverage_of_units": evaluated / real_brand if real_brand else 0.0,
        "findings": findings,
    }


def backtest(
    rows: list[HistoryRow],
    *,
    sigma: float = DEFAULT_SIGMA,
    damping: float = DEFAULT_GROWTH_DAMPING,
    n_sims: int = BACKTEST_SIMS,
    seed: int = 11,
) -> dict[str, Any]:
    """Todas las temporadas que se pueden probar (necesitan una temporada de entrenamiento y datos posteriores)."""
    if not rows:
        return {"error": "no_history"}
    holdouts = []
    for y in sorted({r.day.year for r in rows})[1:]:
        res = backtest_year(
            rows, y, sigma=sigma, damping=damping, n_sims=n_sims, seed=seed
        )
        if "error" not in res:
            holdouts.append(res)
    if not holdouts:
        return {"error": "no_holdout"}
    sigmas = [h["sigma"]["suggested"] for h in holdouts if h["sigma"]["suggested"]]
    dampings = [h["best_damping"] for h in holdouts if h["best_damping"] is not None]
    return {
        "sigma": sigma,
        "damping": damping,
        "n_sims": n_sims,
        "holdouts": holdouts,
        "headline_year": holdouts[-1]["year"],
        # lo que se le sugiere al simulador: la incertidumbre típica entre temporadas y el freno que mejor acertó
        "recommended": {
            "sigma": _median(sigmas) if sigmas else None,
            "damping": dampings[-1] if dampings else None,
        },
    }


async def backtest_report(
    session: AsyncSession,
    *,
    sigma: float = DEFAULT_SIGMA,
    damping: float = DEFAULT_GROWTH_DAMPING,
    n_sims: int = BACKTEST_SIMS,
    today: date | None = None,
) -> dict[str, Any]:
    """Carga el historial y corre el backtest fuera del event loop."""
    rows, _ = await load_history(session)
    report = await asyncio.to_thread(
        backtest, rows, sigma=sigma, damping=damping, n_sims=n_sims
    )
    report["today"] = (today or datetime.now(UTC).date()).isoformat()
    return report
