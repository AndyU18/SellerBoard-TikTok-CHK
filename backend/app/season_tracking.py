"""Seguimiento del pronóstico de temporada contra lo vendido: qué tanto acertó y dónde se desvió.

El pronóstico de una temporada (ver season_forecast.py) se vuelve a armar como se habría armado ANTES de que empezara:
solo con el historial de años anteriores (`history` con año < `target_year`) y el canal nuevo del año previo. Eso se
compara con las ventas reales de oct-dic de `target_year` (`ops.sales_history_daily`: Amazon, TikTok Shop y Walmart).

Qué se compara (reglas visibles en la respuesta, `method`):
  - Real a la fecha: unidades vendidas del 1 de octubre hasta AYER (hoy está incompleto).
  - Esperado a la fecha: la demanda del escenario x la parte de la temporada que ya debería haber pasado. La parte se
    toma de la forma mensual del propio pronóstico (oct, nov, dic); el mes en curso se prorratea de forma lineal por
    días, así que cerca de un pico (Black Friday) es una aproximación.
  - Estado por SKU: `below` / `within` / `above` frente a la banda bajo-alto; `unforecast` si no tenía pronóstico.
  - Alerta: desvío de al menos ALERT_PCT contra el escenario base y de al menos ALERT_MIN_UNITS unidades.
Solo lectura. Devuelve códigos y números: los textos los arman el cliente y el Excel en ES/EN.
"""

from __future__ import annotations

import calendar
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, SalesHistoryDaily
from app.reorder import DEFAULT_LEAD_TIME_DAYS, DEFAULT_SAFETY_DAYS
from app.season_forecast import (
    FAMILY,
    SCENARIOS,
    SEASON_DAYS,
    SEASON_MONTHS,
    build_season_forecast,
    load_history,
    load_new_channel,
    load_stock,
    norm_sku,
)

ALERT_PCT = 0.25
ALERT_MIN_UNITS = 15
DANGER_PCT = 0.5
MAX_ALERTS = 12
MIN_SHARE = (
    0.03  # con menos de esto de la temporada transcurrida no se proyecta el total
)
ACCURATE_PCT = 0.10
FAIR_PCT = 0.25
METHOD = "linear_in_month"
REORDER_TRIGGER = (
    0.15  # desde este desvío del ritmo se sugiere reponer (o frenar compras)
)
SHRINK_UNITS = 30.0  # el ritmo de un SKU se mezcla con el global como si tuviera estas unidades esperadas de más
SEASON_END_MONTH, SEASON_END_DAY = 12, 31
WORST_MIN_SEASONS = 2  # un SKU entra al ranking de "siempre falla" con al menos estas temporadas comparadas
WORST_LISTED = 10

Daily = tuple[date, str, int]  # (día, SKU base, unidades)


def default_tracking_year(today: date) -> int:
    """La temporada en curso desde octubre; antes, la última que terminó."""
    return today.year if today.month >= SEASON_MONTHS[0] else today.year - 1


def _elapsed(month: int, year: int, end: date) -> float:
    """Fracción del mes `month` de `year` que ya pasó al día `end` (inclusive)."""
    first = date(year, month, 1)
    days = calendar.monthrange(year, month)[1]
    if end < first:
        return 0.0
    if end >= date(year, month, days):
        return 1.0
    return ((end - first).days + 1) / days


def _status(actual: float, expected: dict[str, float]) -> str:
    if expected["base"] <= 0:
        return "unforecast" if actual > 0 else "within"
    if actual > expected["high"]:
        return "above"
    if actual < expected["low"]:
        return "below"
    return "within"


def build_tracking(
    history: list[tuple[int, int, str, int, float]],
    new_channel: dict[str, int],
    daily: list[Daily],
    names: dict[str, str],
    *,
    target_year: int,
    today: date,
) -> dict[str, Any]:
    """Compara el pronóstico (armado solo con años anteriores) con lo vendido en la temporada de `target_year`."""
    start = date(target_year, SEASON_MONTHS[0], 1)
    end = min(today - timedelta(days=1), date(target_year, 12, 31))
    base = {"target_year": target_year, "method": METHOD}
    if end < start:
        return {**base, "status": "not_started", "season_start": start.isoformat()}
    prior = [r for r in history if r[0] < target_year]
    if not prior:
        return {**base, "status": "no_history", "season_start": start.isoformat()}

    forecast = build_season_forecast(
        prior, new_channel, {}, target_year=target_year, today=today
    )
    curve = {p["month"]: p for p in forecast["curve"]}
    frac = {m: _elapsed(m, target_year, end) for m in SEASON_MONTHS}
    share = {}
    for s in SCENARIOS:
        whole = sum(curve[m][s] for m in SEASON_MONTHS)
        share[s] = (
            sum(curve[m][s] * frac[m] for m in SEASON_MONTHS) / whole if whole else 0.0
        )

    actual_sku: dict[str, int] = defaultdict(int)
    actual_month: dict[int, int] = defaultdict(int)
    for day, sku, units in daily:
        if start <= day <= end:
            actual_sku[sku] += units
            actual_month[day.month] += units

    rows: list[dict[str, Any]] = []
    forecast_rows = {r["sku"]: r for r in forecast["rows"]}
    for sku in sorted(set(forecast_rows) | set(actual_sku)):
        demand = forecast_rows.get(sku, {}).get("demand", dict.fromkeys(SCENARIOS, 0))
        expected = {s: demand[s] * share[s] for s in SCENARIOS}
        actual = actual_sku.get(sku, 0)
        if actual == 0 and expected["base"] <= 0:
            continue
        gap = actual - expected["base"]
        rows.append(
            {
                "sku": sku,
                "name": names.get(sku),
                "actual": actual,
                "expected": expected,
                "season_demand": dict(demand),
                "gap": gap,
                "deviation": gap / expected["base"] if expected["base"] > 0 else None,
                "status": _status(actual, expected),
            }
        )
    rows.sort(key=lambda r: -abs(r["gap"]))

    alerts = []
    for r in rows:
        dev = r["deviation"]
        if r["status"] == "within" or abs(r["gap"]) < ALERT_MIN_UNITS:
            continue
        if dev is not None and abs(dev) < ALERT_PCT:
            continue
        alerts.append(
            {
                "sku": r["sku"],
                "name": r["name"],
                "kind": "unforecast"
                if r["status"] == "unforecast"
                else ("above" if r["gap"] > 0 else "below"),
                "severity": "danger"
                if dev is None or abs(dev) >= DANGER_PCT
                else "warning",
                "actual": r["actual"],
                "expected": r["expected"]["base"],
                "gap": r["gap"],
                "deviation": dev,
            }
        )
    alerts = alerts[:MAX_ALERTS]

    total_actual = sum(r["actual"] for r in rows)
    total_expected = {s: sum(r["expected"][s] for r in rows) for s in SCENARIOS}
    abs_gap = sum(abs(r["gap"]) for r in rows)
    pace = total_actual / total_expected["base"] if total_expected["base"] > 0 else None
    full = {s: sum(r["season_demand"][s] for r in rows) for s in SCENARIOS}
    complete = end >= date(target_year, 12, 31)
    if pace is None:
        verdict = "no_forecast"
    elif abs(pace - 1) <= ACCURATE_PCT:
        verdict = "accurate"
    elif abs(pace - 1) <= FAIR_PCT:
        verdict = "fair"
    else:
        verdict = "off"
    if complete:
        projected: float | None = float(total_actual)
    else:
        projected = total_actual / share["base"] if share["base"] >= MIN_SHARE else None
    monthly = [
        {
            "month": m,
            "forecast": {s: curve[m][s] for s in SCENARIOS},
            "expected_to_date": curve[m]["base"] * frac[m],
            "actual": actual_month.get(m, 0),
            "elapsed": frac[m],
        }
        for m in SEASON_MONTHS
    ]
    return {
        **base,
        "status": "ok",
        "season_start": start.isoformat(),
        "as_of": end.isoformat(),
        "complete": complete,
        "share_elapsed": share,
        "summary": {
            "actual": total_actual,
            "expected": total_expected,
            "season_forecast": full,
            "pace": pace,
            "direction": None if pace is None else ("above" if pace > 1 else "below"),
            "verdict": verdict,
            "projected_total": projected,
        },
        "accuracy": {
            "wape": abs_gap / total_actual if total_actual else None,
            "bias": (total_expected["base"] - total_actual) / total_actual
            if total_actual
            else None,
            "skus": len(rows),
            "within_band": sum(1 for r in rows if r["status"] == "within"),
            "above": sum(1 for r in rows if r["status"] == "above"),
            "below": sum(1 for r in rows if r["status"] == "below"),
            "unforecast": sum(1 for r in rows if r["status"] == "unforecast"),
        },
        "monthly": monthly,
        "rows": rows,
        "alerts": alerts,
    }


def reorder_advice(
    tracking: dict[str, Any],
    stock: dict[str, dict[str, Any]],
    *,
    today: date,
    lead_days: int,
    safety_pct: float,
) -> dict[str, Any]:
    """Reajuste durante la temporada: si el ritmo se desvía, cuánto reponer por SKU y si todavía llega a tiempo.

    Demanda que falta de un SKU = (demanda de la temporada − lo esperado a la fecha) x ritmo ajustado, con el ritmo del SKU
    mezclado con el global (`SHRINK_UNITS`) para que un SKU con pocas ventas no dispare cifras absurdas. Solo cuenta la
    demanda posterior a la llegada (lineal por días); las existencias de hoy cubren primero la demanda hasta la llegada.
    """
    if tracking.get("status") != "ok" or tracking["complete"]:
        return {"status": "inactive", "rows": []}
    pace = tracking["summary"]["pace"]
    if pace is None:
        return {"status": "inactive", "rows": []}
    season_end = date(tracking["target_year"], SEASON_END_MONTH, SEASON_END_DAY)
    arrives = today + timedelta(days=lead_days)
    left_days = max((season_end - today).days, 1)
    after = max((season_end - arrives).days, 0) / left_days
    rows = []
    for r in tracking["rows"]:
        expected = r["expected"]["base"]
        remaining = max(r["season_demand"]["base"] - expected, 0.0)
        pace_sku = (r["actual"] + SHRINK_UNITS * pace) / (expected + SHRINK_UNITS)
        projected = remaining * pace_sku
        have = int(stock.get(r["sku"], {}).get("available", 0))
        addressable = projected * after
        surplus = max(have - projected * (1 - after), 0.0)
        suggest = max(0, math.ceil(addressable * (1 + safety_pct)) - math.ceil(surplus))
        info = stock.get(r["sku"], {})
        unit_cost = float(info.get("fob", 0.0)) + float(info.get("landed", 0.0))
        rows.append(
            {
                "sku": r["sku"],
                "name": r["name"],
                "pace": pace_sku,
                "remaining_forecast": remaining,
                "remaining_projected": projected,
                "available": have,
                "suggest": suggest,
                "unit_cost": unit_cost,
                "cash": suggest * unit_cost,
                "no_cost": unit_cost <= 0 and suggest > 0,
            }
        )
    rows = [
        x
        for x in rows
        if x["suggest"] > 0 or x["remaining_projected"] >= ALERT_MIN_UNITS
    ]
    rows.sort(key=lambda x: -x["suggest"])
    triggered = abs(pace - 1) >= REORDER_TRIGGER
    return {
        "status": "triggered" if triggered else "on_track",
        "pace": pace,
        "trigger": REORDER_TRIGGER,
        "lead_days": lead_days,
        "arrives": arrives.isoformat(),
        "too_late": arrives >= season_end,
        "share_after_arrival": after,
        "total_suggest": sum(x["suggest"] for x in rows),
        "total_cash": sum(x["cash"] for x in rows),
        "rows": rows,
    }


def accuracy_history(
    history: list[tuple[int, int, str, int, float]], complete_years: list[int]
) -> dict[str, Any]:
    """Qué tanto acertó el pronóstico en cada temporada ya cerrada y qué SKU falla siempre.

    Cada año `Y` con años previos se pronostica solo con los años anteriores (sin el canal nuevo: no hay su historial) y se
    compara con las unidades reales de oct-dic de `Y`. El error es el ponderado por unidades (WAPE); el sesgo es positivo
    cuando se pronosticó de más.
    """
    seasons = []
    per_sku: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for year in sorted(set(complete_years)):
        prior = [r for r in history if r[0] < year]
        if not prior:
            continue
        actual: dict[str, int] = defaultdict(int)
        for y, m, sku, units, _sales in history:
            if y == year and m in SEASON_MONTHS:
                actual[sku] += units
        if not actual:
            continue
        fc = build_season_forecast(
            prior, {}, {}, target_year=year, today=date(year, 9, 1)
        )
        demand = {r["sku"]: r["demand"] for r in fc["rows"]}
        skus = sorted(set(actual) | set(demand))
        total_actual = sum(actual.values())
        abs_gap = sum(
            abs(actual.get(k, 0) - demand.get(k, {}).get("base", 0)) for k in skus
        )
        totals = {s: sum(d[s] for d in demand.values()) for s in SCENARIOS}
        for k in skus:
            per_sku[k].append(
                (float(demand.get(k, {}).get("base", 0)), float(actual.get(k, 0)))
            )
        seasons.append(
            {
                "year": year,
                "actual": total_actual,
                "forecast": totals,
                "wape": abs_gap / total_actual if total_actual else None,
                "bias": (totals["base"] - total_actual) / total_actual
                if total_actual
                else None,
                "within_band": totals["low"] <= total_actual <= totals["high"],
                "skus": len(skus),
            }
        )
    worst = []
    for sku, pairs in per_sku.items():
        if len(pairs) < WORST_MIN_SEASONS:
            continue
        act = sum(a for _f, a in pairs)
        if act <= 0:
            continue
        gap = sum(abs(a - f) for f, a in pairs)
        bias = sum(f - a for f, a in pairs)
        worst.append(
            {
                "sku": sku,
                "seasons": len(pairs),
                "actual": act,
                "wape": gap / act,
                "bias": bias / act,
                "direction": "over" if bias > 0 else "under",
            }
        )
    worst.sort(key=lambda x: -x["wape"] * math.sqrt(x["actual"]))
    return {"seasons": seasons, "worst_skus": worst[:WORST_LISTED]}


async def season_tracking_report(
    session: AsyncSession,
    *,
    target_year: int | None = None,
    today: date | None = None,
    lead_days: int = DEFAULT_LEAD_TIME_DAYS,
    safety_days: int = DEFAULT_SAFETY_DAYS,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    target_year = target_year or default_tracking_year(today)
    history = await load_history(session)
    new_channel = await load_new_channel(session, target_year - 1)
    daily: list[Daily] = [
        (day, norm_sku(sku), int(units))
        for day, sku, units in (
            await session.execute(
                select(
                    SalesHistoryDaily.day,
                    SalesHistoryDaily.sku,
                    func.sum(SalesHistoryDaily.units),
                )
                .where(
                    SalesHistoryDaily.day >= date(target_year, SEASON_MONTHS[0], 1),
                    SalesHistoryDaily.day <= date(target_year, 12, 31),
                    func.upper(SalesHistoryDaily.sku).like(f"%{FAMILY}%"),
                )
                .group_by(SalesHistoryDaily.day, SalesHistoryDaily.sku)
            )
        ).all()
    ]
    names = {
        norm_sku(sku): name
        for sku, name in (
            await session.execute(
                select(Product.sku, Product.name).where(
                    func.upper(Product.sku).like(f"%{FAMILY}%")
                )
            )
        ).all()
        if name
    }
    tracking = build_tracking(
        history, new_channel, daily, names, target_year=target_year, today=today
    )
    if tracking["status"] == "ok" and not tracking["complete"]:
        tracking["reorder"] = reorder_advice(
            tracking,
            await load_stock(session, today),
            today=today,
            lead_days=lead_days,
            safety_pct=safety_days / SEASON_DAYS,
        )
    return tracking


async def season_accuracy_report(
    session: AsyncSession, *, today: date | None = None
) -> dict[str, Any]:
    """Exactitud del pronóstico en las temporadas ya cerradas (solo lectura)."""
    today = today or datetime.now(UTC).date()
    history = await load_history(session)
    closed = [
        y
        for y in {r[0] for r in history}
        if y < today.year or (today.month, today.day) == (12, 31)
    ]
    return accuracy_history(history, closed)
