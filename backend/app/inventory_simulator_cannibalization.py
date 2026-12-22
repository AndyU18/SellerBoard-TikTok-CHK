"""Canibalización entre SKU: cuánto vende un producto a costa de otro cuando se promociona.

Con el historial diario (todos los canales) se busca, para cada SKU A, los días en que se vendió con descuento
(precio relativo por canal <= 1 - `PROMO_DISCOUNT`) y se mira qué le pasó ese mismo día a cada otro SKU B:

  * línea base de B   promedio diario de B en los `WINDOW_DAYS` días antes y después, sin contar días en promoción de A ni de B
  * ajuste de mercado lo que se movió el resto del catálogo (mediana de las razones de los demás SKU contra su
                      propio promedio de la ventana; con pocos SKU la mediana pierde robustez), para no
                      confundir una semana buena de todo con un efecto de A (los días en que el resto sale de `MARKET_BAND` se descartan)
  * efecto            unidades reales de B menos las esperadas (línea base × ajuste), en unidades por día y en %
  * t                 efecto medio / error estándar de la media; |t| < `T_MIN` no se distingue del ruido

Veredicto por par A→B: `cannibal` (B baja de forma distinguible), `halo` (B sube), `none` (sin cambio distinguible),
`unclear` (cambio grande pero ruidoso) o `insufficient` (pocos días en promoción o B casi no vende).

Por SKU promocionado se resumen: el alza propia en promoción, las unidades que quita a otros por día de promoción, las que
suma por efecto halo, el neto, y `rate` = unidades quitadas / unidades extra propias (solo si el alza propia es distinguible del ruido; es la tasa con que se puede convertir el
efecto de un evento configurado del simulador en canibalización estimada).

Es observacional: sin experimento no separa causa de coincidencia (dos promociones el mismo día se confunden). Solo
lectura; los textos los arma el cliente con códigos y cifras.
"""

from __future__ import annotations

import asyncio
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import HistoryRow, load_history

PROMO_DISCOUNT: Final = 0.10  # descuento mínimo contra el precio habitual del canal para contar como promoción
WINDOW_DAYS: Final = 14  # días a cada lado para la línea base
MIN_PROMO_DAYS: Final = 6  # días en promoción de A para analizarlo
MIN_BASE_UNITS: Final = (
    0.5  # unidades por día de B en su línea base; con menos no hay qué canibalizar
)
MIN_MARKET_SKUS: Final = (
    2  # SKU distintos de A y B para armar el índice de mercado del día
)
MARKET_BAND: Final = (
    0.5,
    2.0,
)  # fuera de esta banda es un cambio de temporada y la línea base no vale: el día se descarta
T_MIN: Final = 3.0  # exigente: se prueban cientos de pares y con t=2 salen falsos positivos por azar
EFFECT_MIN: Final = 0.05  # 5 %: efecto más chico no se reporta como canibal ni halo
MAX_PAIRS: Final = 200
HISTORY_DAYS: Final = 730


def _daily(
    rows: list[HistoryRow], since: date
) -> tuple[dict[str, dict[date, float]], dict[str, dict[date, float]]]:
    """(unidades por día de cada SKU, precio relativo por día de cada SKU).

    El precio relativo de un día es el precio del canal entre su precio habitual (mediana de ese SKU y canal), ponderado por
    unidades: 1.0 = precio normal, 0.85 = 15 % de descuento. Así un día con más Walmart (más caro) no parece sin descuento.
    """
    prices: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in rows:
        if r.day >= since and r.units > 0 and r.sales > 0:
            prices[(r.sku, r.channel)].append(r.sales / r.units)
    usual = {k: median(v) for k, v in prices.items() if v}
    units: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    weighted: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if r.day < since or r.units <= 0:
            continue
        units[r.sku][r.day] += r.units
        ref = usual.get((r.sku, r.channel))
        if ref and r.sales > 0:
            weighted[r.sku][r.day] += r.units * (r.sales / r.units) / ref
        else:
            weighted[r.sku][r.day] += (
                r.units
            )  # sin precio: se cuenta como precio normal
    rel = {
        sku: {d: weighted[sku][d] / u for d, u in per.items()}
        for sku, per in units.items()
    }
    return units, rel


def _promo_days(
    rel: dict[date, float], units: dict[date, float], discount: float
) -> set[date]:
    return {d for d, x in rel.items() if x <= 1 - discount and units.get(d, 0) > 0}


def _mean_std(values: list[float]) -> tuple[float, float]:
    n = len(values)
    mean = sum(values) / n
    if n < 2:
        return mean, 0.0
    return mean, math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def _t(values: list[float]) -> float:
    mean, std = _mean_std(values)
    if std == 0:
        return 0.0 if mean == 0 else math.copysign(math.inf, mean)
    return mean / (std / math.sqrt(len(values)))


def _verdict(effect: float, t: float, n: int) -> str:
    if n < MIN_PROMO_DAYS:
        return "insufficient"
    if abs(t) < T_MIN:
        return "none"
    if abs(effect) < EFFECT_MIN:
        return "none"
    return "cannibal" if effect < 0 else "halo"


def _base(
    target: dict[date, float], skip: set[date], day: date, first: date, last: date
) -> float | None:
    """Unidades diarias normales del SKU alrededor de `day` (sin `skip`) o None si no hay base suficiente."""
    base = [
        target.get(d, 0.0)
        for d in (day + timedelta(days=k) for k in range(-WINDOW_DAYS, WINDOW_DAYS + 1))
        if d != day and d not in skip and first <= d <= last
    ]
    if len(base) < WINDOW_DAYS:
        return None
    mean = sum(base) / len(base)
    return mean if mean >= MIN_BASE_UNITS else None


def _ratios(
    units: dict[str, dict[date, float]],
    span: dict[str, tuple[date, date]],
    promos: dict[str, set[date]],
    a: str,
    a_days: set[date],
    day: date,
) -> dict[str, float]:
    """Cómo vendió cada otro SKU ese día frente a lo normal (1.0 = normal), sin contar los que estaban en promoción."""
    out: dict[str, float] = {}
    for sku, per in units.items():
        first, last = span[sku]
        if sku == a or day in promos[sku] or not first <= day <= last:
            continue
        base = _base(per, a_days | promos[sku], day, first, last)
        if base is not None:
            out[sku] = per.get(day, 0.0) / base
    return out


def _market(ratios: dict[str, float], drop: set[str]) -> float | None:
    """Índice de mercado del día: mediana de las razones de los demás SKU. La mediana aguanta que unos pocos reaccionen a A."""
    values = [r for sku, r in ratios.items() if sku not in drop]
    if len(values) < MIN_MARKET_SKUS:
        return None
    m = median(values)
    return m if MARKET_BAND[0] <= m <= MARKET_BAND[1] else None


def _effect(
    target: dict[date, float],
    a_days: set[date],
    skip_extra: set[date],
    first: date,
    last: date,
    ratios: dict[date, dict[str, float]],
    drop: set[str],
) -> dict[str, Any] | None:
    """Efecto de los días en promoción de A sobre `target` (que puede ser A mismo, para su alza propia)."""
    skip = a_days | skip_extra
    devs: list[float] = []
    rel_devs: list[
        float
    ] = []  # desviación relativa: la prueba t no la dominan los días de pico
    expected: list[float] = []
    for day in sorted(a_days):
        if not first <= day <= last or day in skip_extra:
            continue
        base = _base(target, skip, day, first, last)
        market = _market(ratios[day], drop)
        if base is None or market is None:
            continue
        exp = base * market
        dev = target.get(day, 0.0) - exp
        devs.append(dev)
        rel_devs.append(dev / exp)
        expected.append(exp)
    if not devs:
        return None
    total_exp = sum(expected)
    return {
        "days": len(devs),
        "units_per_day": sum(devs) / len(devs),
        "effect_pct": sum(devs) / total_exp,
        "t": _t(rel_devs),
        "base_per_day": total_exp / len(devs),
    }


def _finite(t: float) -> float:
    return t if math.isfinite(t) else math.copysign(99.0, t)


def analyze(
    rows: list[HistoryRow],
    *,
    today: date | None = None,
    discount: float = PROMO_DISCOUNT,
) -> dict[str, Any]:
    """Pares A→B con su efecto y resumen por SKU promocionado, con el historial de `HISTORY_DAYS` días hasta hoy."""
    today = today or datetime.now(UTC).date()
    since = today - timedelta(days=HISTORY_DAYS)
    units, rel = _daily(rows, since)
    span = {sku: (min(per), max(per)) for sku, per in units.items() if per}
    promos = {sku: _promo_days(rel[sku], units[sku], discount) for sku in units}

    pairs: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    for a, a_days in sorted(promos.items()):
        if len(a_days) < MIN_PROMO_DAYS:
            continue
        a_first, a_last = span[a]
        ratios = {d: _ratios(units, span, promos, a, a_days, d) for d in a_days}
        own = _effect(units[a], a_days, set(), a_first, a_last, ratios, set())
        taken = gained = 0.0
        a_pairs: list[dict[str, Any]] = []
        for b in sorted(units):
            if b == a:
                continue
            b_first, b_last = span[b]
            res = _effect(units[b], a_days, promos[b], b_first, b_last, ratios, {b})
            if res is None:
                continue
            verdict = _verdict(res["effect_pct"], res["t"], res["days"])
            item = {
                "from": a,
                "to": b,
                **res,
                "t": _finite(res["t"]),
                "verdict": verdict,
            }
            a_pairs.append(item)
            if verdict == "cannibal":
                taken += -res["units_per_day"]
            elif verdict == "halo":
                gained += res["units_per_day"]
        own_extra = own["units_per_day"] if own else 0.0
        summary.append(
            {
                "sku": a,
                "promo_days": len(a_days),
                "discount_mean": 1 - sum(rel[a][d] for d in a_days) / len(a_days),
                "own_uplift_pct": own["effect_pct"] if own else None,
                "own_extra_per_day": own_extra,
                "own_t": _finite(own["t"]) if own else None,
                "cannibalized_per_day": taken,
                "halo_per_day": gained,
                "net_per_day": own_extra - taken + gained,
                "own_significant": bool(own)
                and own["t"] >= T_MIN
                and own["units_per_day"] > 0,
                "rate": taken / own_extra
                if own and own["t"] >= T_MIN and own_extra > 0
                else None,
                "cannibal_skus": sum(1 for p in a_pairs if p["verdict"] == "cannibal"),
            }
        )
        pairs.extend(a_pairs)

    meaningful = [p for p in pairs if p["verdict"] in ("cannibal", "halo")]
    meaningful.sort(key=lambda p: abs(p["units_per_day"]), reverse=True)
    return {
        "as_of": today.isoformat(),
        "params": {
            "discount": discount,
            "window_days": WINDOW_DAYS,
            "min_promo_days": MIN_PROMO_DAYS,
            "t_min": T_MIN,
            "effect_min": EFFECT_MIN,
            "history_days": HISTORY_DAYS,
        },
        "skus": sorted(summary, key=lambda s: s["cannibalized_per_day"], reverse=True),
        "pairs": meaningful[:MAX_PAIRS],
        "pairs_tested": len(pairs),
        "skus_total": len(units),
    }


async def cannibalization_report(
    session: AsyncSession, *, today: date | None = None
) -> dict[str, Any]:
    """Carga el historial y calcula fuera del event loop (solo lectura)."""
    rows, _ = await load_history(session)
    return await asyncio.to_thread(analyze, rows, today=today)
