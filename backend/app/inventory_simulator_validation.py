"""Validación del pronóstico por canal dentro de la temporada en curso: ¿acertó el simulador con TikTok, Walmart y Amazon?

El backtest de `inventory_simulator_backtest.py` esconde temporadas ENTERAS ya pasadas y solo puede probar canales que
existían antes. Aquí se prueba lo que sí se puede probar hoy: pronósticos de corto plazo (7 y 14 días) hechos con lo que
se sabía en una fecha de corte, contra lo que el canal vendió de verdad después. Se repite cada semana de la temporada
(origen móvil), con la misma calibración que usa el simulador para ese canal (`build_channel_calibration`).

Para cada canal y horizonte se mide:

  * sesgo         pronóstico total / real total - 1 (positivo = el simulador se pasa de optimista)
  * WAPE          error absoluto total / ventas reales (qué tan lejos queda cada pronóstico)
  * cobertura     parte de los cortes donde lo real cayó dentro del rango p10-p90 (debería rondar 80 %)
  * habilidad     1 - WAPE del modelo / WAPE de un pronóstico ingenuo ("seguirá vendiendo lo de los últimos 7 días");
                  si es negativa, el modelo no le gana a no hacer nada

La prueba es limpia: cada corte usa SOLO filas con fecha <= corte. No prueba precio ni anuncios (se usan los valores
calibrados). Todo el cálculo es puro y síncrono; el cargador lo corre fuera del event loop. Solo lectura. Los textos
de las lecturas clave los arma el cliente con códigos y cifras.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    WINDOW_BEFORE,
    AdsRow,
    HistoryRow,
    expected_daily,
    load_history,
    params_to_sim,
    quantile,
    season_year_for,
    simulate_paths,
    thanksgiving,
)
from app.inventory_simulator_channels import build_channel_calibration

HORIZONS: Final = (7, 14)
STEP_DAYS: Final = 7  # un corte por semana
RECENT_DAYS: Final = 28
MIN_RECENT_UNITS: Final = 20  # unidades del canal en los 28 días previos al corte; con menos no hay qué calibrar
N_SIMS: Final = 400
MIN_CUTOFFS: Final = 4  # con menos cortes las métricas no dicen nada
BIAS_TOLERANCE: Final = 0.25
LOW_COVERAGE: Final = 0.5
NOMINAL_COVERAGE: Final = 0.8
GOOD_WAPE: Final = 0.3
OK_WAPE: Final = 0.6
CORRECTION_BAND: Final = (
    0.8,
    1.25,
)  # real/pronóstico fuera de esta banda: se sugiere corregir
MIN_CHANNEL_UNITS: Final = (
    40  # unidades del canal en la temporada para entrar a la prueba
)


def cutoff_dates(
    season_from: date, last_day: date, horizon: int, step: int = STEP_DAYS
) -> list[date]:
    """Cortes semanales hacia atrás desde el último que aún tiene `horizon` días reales por delante."""
    out: list[date] = []
    d = last_day - timedelta(days=horizon)
    while d >= season_from:
        out.append(d)
        d -= timedelta(days=step)
    return sorted(out)


def window_units(rows: list[HistoryRow], after: date, upto: date) -> int:
    """Unidades con fecha en (after, upto]."""
    return sum(r.units for r in rows if after < r.day <= upto)


def naive_forecast(rows: list[HistoryRow], cutoff: date, horizon: int) -> float:
    """Pronóstico ingenuo: el ritmo de los últimos 7 días se mantiene."""
    return window_units(rows, cutoff - timedelta(days=7), cutoff) * horizon / 7


def forecast_window(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    channel: str,
    cutoff: date,
    horizon: int,
    n_sims: int = N_SIMS,
) -> dict[str, float] | None:
    """Pronóstico del canal para los `horizon` días siguientes al corte, con lo que se sabía ese día; `None` si no hay base."""
    train = [r for r in rows if r.day <= cutoff]
    mine = [r for r in train if r.channel == channel]
    if (
        window_units(mine, cutoff - timedelta(days=RECENT_DAYS), cutoff)
        < MIN_RECENT_UNITS
    ):
        return None
    cal = build_channel_calibration(
        train, [a for a in ads if a.start <= cutoff], channel, today=cutoff
    )
    if "error" in cal:
        return None
    start = cutoff + timedelta(days=1)
    p = params_to_sim(cal, {"start": start.isoformat(), "n_sims": n_sims})
    days = [start + timedelta(days=i) for i in range(horizon)]
    mu, prices = expected_daily(cal, p, days, cal["price_ref"])
    cums, _ = simulate_paths(mu, prices, p)
    finals = sorted(c[-1] for c in cums)
    return {
        "mean": sum(mu),
        "p10": quantile(finals, 0.1),
        "p50": quantile(finals, 0.5),
        "p90": quantile(finals, 0.9),
    }


def evaluate_cutoff(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    channel: str,
    cutoff: date,
    horizon: int,
    n_sims: int = N_SIMS,
) -> dict[str, Any] | None:
    """Un pronóstico contra lo vendido después (`None` si el canal aún no tenía base para pronosticar)."""
    fc = forecast_window(rows, ads, channel, cutoff, horizon, n_sims)
    if fc is None:
        return None
    mine = [r for r in rows if r.channel == channel]
    real = window_units(mine, cutoff, cutoff + timedelta(days=horizon))
    return {
        "cutoff": cutoff.isoformat(),
        "predicted": round(fc["mean"], 1),
        "p10": round(fc["p10"], 1),
        "p50": round(fc["p50"], 1),
        "p90": round(fc["p90"], 1),
        "real": real,
        "naive": round(naive_forecast(mine, cutoff, horizon), 1),
        "in_band": fc["p10"] <= real <= fc["p90"],
    }


def _half_bias(records: list[dict[str, Any]]) -> tuple[float | None, float | None]:
    """Sesgo de la primera y de la segunda mitad de los cortes (por fecha): ¿la temporada llegó antes o después de lo esperado?"""
    if len(records) < MIN_CUTOFFS:
        return None, None
    ordered = sorted(records, key=lambda r: r["cutoff"])
    mid = len(ordered) // 2

    def bias(part: list[dict[str, Any]]) -> float | None:
        real = sum(r["real"] for r in part)
        return round(sum(r["predicted"] for r in part) / real - 1, 4) if real else None

    return bias(ordered[:mid]), bias(ordered[mid:])


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Sesgo, WAPE, cobertura y habilidad frente al pronóstico ingenuo."""
    n = len(records)
    early, late = _half_bias(records)
    real = sum(r["real"] for r in records)
    pred = sum(r["predicted"] for r in records)
    err_model = sum(abs(r["predicted"] - r["real"]) for r in records)
    err_naive = sum(abs(r["naive"] - r["real"]) for r in records)
    wape = err_model / real if real else None
    wape_naive = err_naive / real if real else None
    skill = 1 - err_model / err_naive if err_naive > 0 else None
    level = "unknown"
    if n >= MIN_CUTOFFS and wape is not None:
        level = "good" if wape < GOOD_WAPE else "fair" if wape < OK_WAPE else "poor"
        if skill is not None and skill < 0 and level != "poor":
            level = "fair" if level == "good" else "poor"
    return {
        "n": n,
        "real": round(real),
        "predicted": round(pred),
        "bias": round(pred / real - 1, 4) if real else None,
        "wape": round(wape, 4) if wape is not None else None,
        "wape_naive": round(wape_naive, 4) if wape_naive is not None else None,
        "skill": round(skill, 4) if skill is not None else None,
        "coverage": round(sum(r["in_band"] for r in records) / n, 4) if n else None,
        "level": level,
        "bias_early": early,
        "bias_late": late,
        "correction": round(real / pred, 3) if pred > 0 and real > 0 else None,
    }


def findings_for(s: dict[str, Any]) -> list[dict[str, Any]]:
    """Lecturas clave como código y cifras (el cliente arma el texto)."""
    if s["n"] < MIN_CUTOFFS:
        return [{"code": "too_few", "n": s["n"], "min": MIN_CUTOFFS}]
    out: list[dict[str, Any]] = []
    early, late = s["bias_early"], s["bias_late"]
    shifted = (
        early is not None
        and late is not None
        and early < -BIAS_TOLERANCE
        and late > BIAS_TOLERANCE
    )
    if shifted:
        out.append({"code": "season_shifted", "early": early, "late": late})
    bias = s["bias"]
    if bias is not None and bias > BIAS_TOLERANCE:
        out.append({"code": "overforecast", "bias": bias})
    elif bias is not None and bias < -BIAS_TOLERANCE:
        out.append({"code": "underforecast", "bias": bias})
    if s["coverage"] is not None and s["coverage"] < LOW_COVERAGE:
        out.append(
            {
                "code": "narrow_band",
                "coverage": s["coverage"],
                "nominal": NOMINAL_COVERAGE,
            }
        )
    if s["skill"] is not None:
        out.append(
            {
                "code": "beats_naive" if s["skill"] > 0 else "worse_than_naive",
                "skill": s["skill"],
                "wape": s["wape"],
                "wape_naive": s["wape_naive"],
            }
        )
    corr = s["correction"]
    if corr is not None and not CORRECTION_BAND[0] <= corr <= CORRECTION_BAND[1]:
        out.append({"code": "correction", "factor": corr})
    return out


def channels_to_test(rows: list[HistoryRow], season_from: date) -> list[str]:
    units: dict[str, int] = defaultdict(int)
    for r in rows:
        if r.day >= season_from:
            units[r.channel] += r.units
    return sorted(
        (c for c, u in units.items() if u >= MIN_CHANNEL_UNITS),
        key=lambda c: (-units[c], c),
    )


def validate(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    *,
    horizons: tuple[int, ...] = HORIZONS,
    n_sims: int = N_SIMS,
    today: date,
) -> dict[str, Any]:
    """Informe completo (puro): por canal y horizonte, los cortes y su resumen."""
    if not rows:
        return {"today": today.isoformat(), "horizons": list(horizons), "channels": []}
    last_any = max(r.day for r in rows)
    season_year = season_year_for(min(last_any, today))
    season_from = thanksgiving(season_year) - timedelta(days=WINDOW_BEFORE)
    channels = []
    for ch in channels_to_test(rows, season_from):
        last = max(r.day for r in rows if r.channel == ch)
        by_h: dict[str, Any] = {}
        for h in horizons:
            records = [
                rec
                for c in cutoff_dates(season_from, last, h)
                if (rec := evaluate_cutoff(rows, ads, ch, c, h, n_sims)) is not None
            ]
            summary = summarize(records)
            by_h[str(h)] = {
                "summary": summary,
                "findings": findings_for(summary),
                "records": records,
            }
        channels.append({"channel": ch, "last_day": last.isoformat(), "horizons": by_h})
    return {
        "today": today.isoformat(),
        "season_from": season_from.isoformat(),
        "horizons": list(horizons),
        "channels": channels,
    }


async def channel_validation_report(
    session: AsyncSession,
    *,
    horizons: tuple[int, ...] = HORIZONS,
    n_sims: int = N_SIMS,
    today: date | None = None,
) -> dict[str, Any]:
    """Carga el historial y corre la validación fuera del event loop (solo lectura)."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    return await asyncio.to_thread(
        validate, rows, ads, horizons=horizons, n_sims=n_sims, today=today
    )
