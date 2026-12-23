"""Calibración del pronóstico: ¿corregir el sesgo y ensanchar los rangos habría mejorado de verdad lo que se pronosticó?

El backtest y la validación por canal miden cuánto se equivoca el simulador. Aquí se prueba lo siguiente: si se hubiera
corregido el pronóstico con lo que ya se sabía, ¿habría acertado más? La prueba es honesta ("de avance", walk-forward):
cada corte se corrige SOLO con los cortes cuyo resultado ya se conocía ese día (la ventana real de un corte termina
`horizonte` días después). Con eso se mide, contra lo vendido de verdad:

  * Sesgo corregido    factor = mediana de real / pronóstico de los cortes previos (acotado). Se aplica al pronóstico y a su
                       rango. Solo "ayuda" si el error absoluto (WAPE) baja al menos 5 %; si lo sube o queda igual, no se aplica.
  * Rangos calibrados  el menor múltiplo del ancho del rango p10-p90 (en log) con el que los cortes previos habrían quedado
                       dentro del 80 % de las veces. "Ayuda" si la cobertura de los cortes evaluados queda más cerca del 80 %.
  * Temporadas         lo mismo entre temporadas enteras: el factor de una temporada aplicado a la siguiente, por producto.
  * Devoluciones       tasa de devolución por canal (real o estimada), su tendencia y la tasa que pesa por la mezcla de canales
                       de las últimas semanas, frente a la mezclada de la temporada que usa la vista general.

Nada se escribe ni cambia lo que calcula el simulador: es un informe de solo lectura con la recomendación y su prueba. Los
textos los arma la pantalla con los códigos de `findings`, en español o inglés.
"""

from __future__ import annotations

import asyncio
import itertools
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.inventory_simulator import (
    WINDOW_BEFORE,
    HistoryRow,
    load_history,
    season_year_for,
    thanksgiving,
)
from app.inventory_simulator_backtest import backtest
from app.inventory_simulator_validation import validate

MIN_PRIOR: Final = 3  # cortes previos conocidos para poder corregir
MIN_EVAL: Final = 3  # cortes evaluados para dar un veredicto
FACTOR_RANGE: Final = (0.25, 4.0)
WIDTH_GRID: Final = tuple(
    1.0 + 0.25 * i for i in range(13)
)  # 1.0x a 4.0x el ancho (en log)
NOMINAL: Final = 0.8
HELP_MARGIN: Final = (
    0.05  # el WAPE debe bajar al menos 5 % (relativo) para decir que ayuda
)
COVERAGE_MARGIN: Final = 0.02
MIN_SEASON_SKUS: Final = 5
SIM_SEASON: Final = 1000  # simulaciones del backtest de temporadas (el informe es más ligero que la pantalla de backtest)
SIM_CUTS: Final = 300

REFUND_DAYS: Final = 365
MIX_DAYS: Final = 28
MONTHS: Final = 6
MIN_SALES: Final = 500.0  # ventas mínimas del canal para confiar en su tasa
MAX_RATE: Final = 0.5
SPREAD: Final = 2.0  # un canal devuelve al menos el doble que otro
MIX_GAP: Final = (
    0.01  # diferencia de tasa (1 punto) entre la mezcla actual y la de la temporada
)
ESTIMATED_SHARE: Final = 0.05
AMAZON: Final = "amazon"


def _median(values: list[float]) -> float:
    s = sorted(values)
    mid = len(s) // 2
    if not s:
        return 0.0
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def _ln1(x: float) -> float:
    return math.log(max(x, 0.0) + 1.0)


def _exp1(x: float) -> float:
    return max(math.exp(x) - 1.0, 0.0)


def _clamp(v: float) -> float:
    return min(max(v, FACTOR_RANGE[0]), FACTOR_RANGE[1])


# ------------------------------------------------------------------------------------------ corrección de avance
def correction_factor(records: list[dict[str, Any]]) -> float | None:
    """Mediana de real / pronóstico de los cortes dados (None si son pocos)."""
    ratios = [
        r["real"] / r["predicted"]
        for r in records
        if r["predicted"] > 0 and r["real"] > 0
    ]
    if len(ratios) < MIN_PRIOR:
        return None
    return _clamp(_median(ratios))


def corrected_band(
    rec: dict[str, Any], factor: float, width: float
) -> tuple[float, float]:
    """Rango p10-p90 recentrado por `factor` y con `width` veces su ancho (en log)."""
    center = _ln1(rec["p50"] * factor)
    lo = _exp1(center + width * (_ln1(rec["p10"]) - _ln1(rec["p50"])))
    hi = _exp1(center + width * (_ln1(rec["p90"]) - _ln1(rec["p50"])))
    return lo, hi


def fitted_width(prior: list[dict[str, Any]], factor: float) -> float:
    """El menor ancho con el que los cortes previos (ya corregidos) habrían quedado dentro del rango el 80 % de las veces."""
    if not prior:
        return 1.0
    for w in WIDTH_GRID:
        hits = sum(
            1
            for r in prior
            if (b := corrected_band(r, factor, w))[0] <= r["real"] <= b[1]
        )
        if hits / len(prior) >= NOMINAL - 1e-9:
            return w
    return WIDTH_GRID[-1]


def walk_forward(records: list[dict[str, Any]], horizon: int) -> list[dict[str, Any]]:
    """Cada corte corregido solo con los cortes cuyo resultado ya se conocía ese día."""
    ordered = sorted(records, key=lambda r: r["cutoff"])
    out: list[dict[str, Any]] = []
    for i, rec in enumerate(ordered):
        cut = date.fromisoformat(rec["cutoff"])
        prior = [
            r
            for r in ordered[:i]
            if date.fromisoformat(r["cutoff"]) + timedelta(days=horizon) <= cut
        ]
        factor = correction_factor(prior)
        if factor is None:
            continue
        width = fitted_width(prior, factor)
        lo, hi = corrected_band(rec, factor, width)
        out.append(
            {
                "cutoff": rec["cutoff"],
                "real": rec["real"],
                "predicted": rec["predicted"],
                "corrected": round(rec["predicted"] * factor, 1),
                "factor": round(factor, 3),
                "width": width,
                "raw_lo": rec["p10"],
                "raw_hi": rec["p90"],
                "lo": round(lo, 1),
                "hi": round(hi, 1),
                "in_raw": rec["p10"] <= rec["real"] <= rec["p90"],
                "in_calibrated": lo <= rec["real"] <= hi,
            }
        )
    return out


def _verdict_error(raw: float | None, corrected: float | None) -> str:
    if raw is None or corrected is None:
        return "too_few"
    if corrected <= raw * (1 - HELP_MARGIN):
        return "helps"
    if corrected >= raw * (1 + HELP_MARGIN):
        return "hurts"
    return "neutral"


def _verdict_band(raw: float | None, calibrated: float | None) -> str:
    if raw is None or calibrated is None:
        return "too_few"
    d_raw, d_cal = abs(raw - NOMINAL), abs(calibrated - NOMINAL)
    if d_cal < d_raw - COVERAGE_MARGIN:
        return "helps"
    if d_cal > d_raw + COVERAGE_MARGIN:
        return "hurts"
    return "neutral"


def evaluate(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Error, sesgo y cobertura de los cortes evaluados, sin y con la corrección de avance, y el veredicto."""
    n = len(points)
    real = sum(p["real"] for p in points)
    if n < MIN_EVAL or real <= 0:
        return {
            "n": n,
            "raw": None,
            "corrected": None,
            "coverage": None,
            "verdict_bias": "too_few",
            "verdict_band": "too_few",
        }
    pred = sum(p["predicted"] for p in points)
    corr = sum(p["corrected"] for p in points)
    wape_raw = sum(abs(p["predicted"] - p["real"]) for p in points) / real
    wape_cor = sum(abs(p["corrected"] - p["real"]) for p in points) / real
    cov_raw = sum(p["in_raw"] for p in points) / n
    cov_cal = sum(p["in_calibrated"] for p in points) / n
    widths = [
        (p["hi"] - p["lo"]) / (p["raw_hi"] - p["raw_lo"])
        for p in points
        if p["raw_hi"] > p["raw_lo"]
    ]
    return {
        "n": n,
        "raw": {"wape": round(wape_raw, 4), "bias": round(pred / real - 1, 4)},
        "corrected": {"wape": round(wape_cor, 4), "bias": round(corr / real - 1, 4)},
        "coverage": {
            "raw": round(cov_raw, 4),
            "calibrated": round(cov_cal, 4),
            "nominal": NOMINAL,
            "width_ratio": round(sum(widths) / len(widths), 2) if widths else None,
        },
        "verdict_bias": _verdict_error(wape_raw, wape_cor),
        "verdict_band": _verdict_band(cov_raw, cov_cal),
    }


def channel_calibration(channel: dict[str, Any]) -> list[dict[str, Any]]:
    """Una fila por horizonte de un canal de la validación semanal: prueba de avance y recomendación de hoy."""
    out = []
    for h_key, block in sorted(channel["horizons"].items(), key=lambda kv: int(kv[0])):
        horizon = int(h_key)
        records = block["records"]
        points = walk_forward(records, horizon)
        ev = evaluate(points)
        factor = correction_factor(records)
        width = fitted_width(records, factor) if factor is not None else None
        out.append(
            {
                "channel": channel["channel"],
                "horizon": horizon,
                "n_records": len(records),
                **ev,
                "now": {
                    "factor": round(factor, 3) if factor is not None else None,
                    "width": width,
                    "apply_bias": ev["verdict_bias"] == "helps",
                    "apply_band": ev["verdict_band"] == "helps",
                },
                "shifted": any(
                    f["code"] == "season_shifted" for f in block["findings"]
                ),
                "points": points,
            }
        )
    return out


# ------------------------------------------------------------------------------------------ entre temporadas
def season_calibration(holdouts: list[dict[str, Any]]) -> dict[str, Any]:
    """La incertidumbre sugerida por temporada y la corrección de una temporada aplicada a la siguiente (por producto)."""
    seasons = [
        {
            "year": h["year"],
            "n": h["summary"].get("n", 0),
            "sigma_used": h["summary"].get("sigma_used"),
            "sigma_suggested": h["sigma"].get("suggested"),
            "coverage_80": h["summary"].get("coverage_80"),
            "coverage_80_suggested": h["summary"].get("coverage_80_suggested"),
            "bias": h["summary"].get("bias"),
            "wape": h["summary"].get("wape"),
        }
        for h in holdouts
    ]
    steps = []
    for prev, cur in itertools.pairwise(holdouts):
        ratios = [
            s["realized"] / s["predicted"]["mean"]
            for s in prev["skus"]
            if s["predicted"]["mean"] > 0 and s["realized"] > 0
        ]
        real = sum(s["realized"] for s in cur["skus"])
        if len(ratios) < MIN_SEASON_SKUS or real <= 0:
            continue
        factor = _clamp(_median(ratios))
        wape_raw = (
            sum(abs(s["predicted"]["mean"] - s["realized"]) for s in cur["skus"]) / real
        )
        wape_cor = (
            sum(
                abs(s["predicted"]["mean"] * factor - s["realized"])
                for s in cur["skus"]
            )
            / real
        )
        pred = sum(s["predicted"]["mean"] for s in cur["skus"])
        steps.append(
            {
                "from": prev["year"],
                "to": cur["year"],
                "n": len(cur["skus"]),
                "factor": round(factor, 3),
                "raw": {"wape": round(wape_raw, 4), "bias": round(pred / real - 1, 4)},
                "corrected": {
                    "wape": round(wape_cor, 4),
                    "bias": round(pred * factor / real - 1, 4),
                },
                "verdict": _verdict_error(wape_raw, wape_cor),
            }
        )
    return {"seasons": seasons, "steps": steps}


# ------------------------------------------------------------------------------------------ devoluciones
def _rate(refunds: float, sales: float) -> float | None:
    return min(refunds / sales, MAX_RATE) if sales > 0 else None


def refund_profile(
    rows: list[HistoryRow], today: date, seed_end: date
) -> dict[str, Any]:
    """Tasa de devolución (devoluciones / ventas) por canal, su tendencia mensual y qué tanto es estimada, frente a la mezcla."""
    if not rows:
        return {"channels": [], "blended": None, "mix": None, "findings": []}
    end = min(max(r.day for r in rows), today)
    start = end - timedelta(days=REFUND_DAYS)
    season_from = thanksgiving(season_year_for(end)) - timedelta(days=WINDOW_BEFORE)
    mix_from = end - timedelta(days=MIX_DAYS)
    months = sorted({(r.day.year, r.day.month) for r in rows if start < r.day <= end})[
        -MONTHS:
    ]

    acc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "year": [0.0, 0.0, 0.0],
            "season": [0.0, 0.0],
            "mix": 0.0,
            "estimated": 0.0,
            "month": defaultdict(lambda: [0.0, 0.0]),
        }
    )
    for r in rows:
        if r.day > end:
            continue
        a = acc[r.channel]
        if start < r.day:
            a["year"][0] += r.sales
            a["year"][1] += r.refunds
            a["year"][2] += r.units
            if r.channel == AMAZON and r.day > seed_end:
                a["estimated"] += r.sales
            m = a["month"][(r.day.year, r.day.month)]
            m[0] += r.sales
            m[1] += r.refunds
        if r.day >= season_from:
            a["season"][0] += r.sales
            a["season"][1] += r.refunds
        if r.day > mix_from:
            a["mix"] += r.sales

    channels = []
    for ch in sorted(acc, key=lambda c: -acc[c]["year"][0]):
        a = acc[ch]
        sales, refunds, units = a["year"]
        if sales <= 0:
            continue
        season_rate = (
            _rate(a["season"][1], a["season"][0])
            if a["season"][0] >= MIN_SALES
            else None
        )
        year_rate = _rate(refunds, sales)
        recommended = (
            season_rate
            if season_rate is not None
            else (year_rate if sales >= MIN_SALES else None)
        )
        est = a["estimated"] / sales
        channels.append(
            {
                "channel": ch,
                "sales": round(sales, 2),
                "refunds": round(refunds, 2),
                "units": int(units),
                "rate_year": year_rate,
                "rate_season": season_rate,
                "per_unit": refunds / units if units else None,
                "estimated_share": round(est, 4),
                "source": "estimated"
                if est > 0.5
                else "mixed"
                if est > ESTIMATED_SHARE
                else "real",
                "recommended": recommended,
                "mix_sales": round(a["mix"], 2),
                "months": [
                    {
                        "month": f"{y}-{m:02d}",
                        "sales": round(a["month"][(y, m)][0], 2),
                        "rate": _rate(a["month"][(y, m)][1], a["month"][(y, m)][0]),
                    }
                    for y, m in months
                    if (y, m) in a["month"]
                ],
            }
        )

    season_sales = sum(acc[c["channel"]]["season"][0] for c in channels)
    season_refunds = sum(acc[c["channel"]]["season"][1] for c in channels)
    blended = _rate(season_refunds, season_sales)
    mix_total = sum(c["mix_sales"] for c in channels if c["recommended"] is not None)
    mix = (
        sum(
            c["mix_sales"] / mix_total * c["recommended"]
            for c in channels
            if c["recommended"] is not None
        )
        if mix_total > 0
        else None
    )
    rates = [c["recommended"] for c in channels if c["recommended"] is not None]
    findings: list[dict[str, Any]] = []
    if len(rates) >= 2 and min(rates) > 0 and max(rates) / min(rates) >= SPREAD:
        hi = max(
            (c for c in channels if c["recommended"] is not None),
            key=lambda c: c["recommended"],
        )
        lo = min(
            (c for c in channels if c["recommended"] is not None),
            key=lambda c: c["recommended"],
        )
        findings.append(
            {
                "code": "spread",
                "high": hi["channel"],
                "low": lo["channel"],
                "ratio": hi["recommended"] / lo["recommended"],
            }
        )
    for c in channels:
        if c["source"] != "real":
            findings.append(
                {
                    "code": "estimated",
                    "channel": c["channel"],
                    "share": c["estimated_share"],
                }
            )
        if c["recommended"] is None:
            findings.append(
                {
                    "code": "thin",
                    "channel": c["channel"],
                    "sales": c["sales"],
                    "min": MIN_SALES,
                }
            )
    if blended is not None and mix is not None and abs(mix - blended) > MIX_GAP:
        findings.append({"code": "mix_gap", "blended": blended, "mix": mix})
    return {"channels": channels, "blended": blended, "mix": mix, "findings": findings}


# ------------------------------------------------------------------------------------------ informe
def _overall(
    channels: list[dict[str, Any]], steps: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Lectura global como códigos: qué corrección conviene aplicar y cuál no."""
    out: list[dict[str, Any]] = []
    tested = [c for c in channels if c["verdict_bias"] != "too_few"]
    if not tested:
        out.append({"code": "too_few"})
    for c in tested:
        if c["verdict_bias"] == "helps":
            out.append(
                {"code": "bias_helps", "channel": c["channel"], "horizon": c["horizon"]}
            )
        elif c["verdict_bias"] == "hurts":
            out.append(
                {"code": "bias_hurts", "channel": c["channel"], "horizon": c["horizon"]}
            )
        if c["verdict_band"] == "helps":
            out.append(
                {"code": "band_helps", "channel": c["channel"], "horizon": c["horizon"]}
            )
    for s in steps:
        if s["verdict"] == "hurts":
            out.append({"code": "season_hurts", "from": s["from"], "to": s["to"]})
        elif s["verdict"] == "helps":
            out.append({"code": "season_helps", "from": s["from"], "to": s["to"]})
    return out


def calibrate(
    rows: list[Any],
    ads: list[Any],
    *,
    today: date,
    seed_end: date,
    n_sims: int = SIM_CUTS,
    season_sims: int = SIM_SEASON,
) -> dict[str, Any]:
    """Informe completo (puro): corrección de avance por canal y horizonte, por temporada y devoluciones."""
    validation = validate(rows, ads, n_sims=n_sims, today=today)
    channels = [row for ch in validation["channels"] for row in channel_calibration(ch)]
    bt = backtest(rows, n_sims=season_sims) if rows else {"error": "no_history"}
    seasons = (
        season_calibration(bt["holdouts"])
        if "holdouts" in bt
        else {"seasons": [], "steps": []}
    )
    return {
        "today": today.isoformat(),
        "season_from": validation.get("season_from"),
        "channels": channels,
        "seasons": seasons,
        "refunds": refund_profile(rows, today, seed_end),
        "findings": _overall(channels, seasons["steps"]),
    }


async def calibration_report(
    session: AsyncSession, *, today: date | None = None
) -> dict[str, Any]:
    """Carga el historial y calcula el informe fuera del event loop (solo lectura)."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    return await asyncio.to_thread(
        calibrate, rows, ads, today=today, seed_end=settings.sim_history_seed_end
    )
