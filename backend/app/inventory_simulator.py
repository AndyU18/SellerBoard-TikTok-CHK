"""Simulador de inventario: cuánto tardaría en venderse un lote, con qué probabilidad y con qué utilidad.

Pregunta de Mateo: "traigo 1,000 unidades, las empiezo a vender en septiembre a este precio y con este presupuesto de
anuncios: ¿cuándo se me acaba, cuánto margen dejo y cuánto arriesgo?". Es un pronóstico: devuelve probabilidades, no una
fecha única.

Se calibra con lo que hay (nada inventado; cada supuesto queda en `calibration`/`warnings`):

    historial diario   `ops.sales_history_daily`: Amazon, TikTok y Walmart de 2024 a dic-2026 (ver sim_history_seed.py)
    anuncios           `ops.ads_campaign_history`: Amazon Ads 2026 por campaña y TikTok Ads por día

Modelo (cada paso es un parámetro o una regla visible):

  1. Forma de la temporada: unidades por día relativo al Día de Acción de Gracias (Thanksgiving), así el Black Friday
     (+1) y el Cyber Monday (+4) caen en el mismo lugar cada año aunque cambie la fecha. Ventana -60 a +40 días. Se
     mezclan los años con más peso al reciente (0.60 / 0.25 / 0.15) y se suaviza (los años 2024-2025 vienen de fechas de
     liquidación, con ruido; 2026 es más preciso y se suaviza poco).
  2. Nivel: unidades de la temporada del último año con historial, completadas si el año aún no cierra con la forma de
     los años completos. Crecimiento: el observado entre los dos últimos años completos (2024 -> 2025) frenado a la
     mitad por defecto (`growth_damping`); se puede fijar a mano. 2025 -> 2026 (con TikTok nuevo) no es repetible.
  3. Precio: elasticidad constante, ventas x (precio / precio de referencia)^e. La e es un parámetro (por defecto la
     medida en TikTok, frágil: ver `price_elasticity.py`); el barrido de precios muestra qué tanto importa.
  4. Anuncios: el historial ya incluye el gasto de 2026 (intensidad de referencia, $ por unidad). Ventas x
     (orgánico + (1 - orgánico) x (intensidad / referencia)^beta). beta sale de las campañas de Amazon 2026 (mínimos
     cuadrados sobre log(unidades/día) ~ log(gasto/día)); si no es estable se usa un valor típico y se avisa.
  5. Azar: choque de temporada lognormal (incertidumbre del nivel, `sigma`) x ruido diario Gamma-Poisson. El inventario
     se agota cuando la demanda acumulada alcanza el lote; lo que sobra queda como capital atrapado.
  6. Utilidad: todo el lote se paga (compras = unidades x costo), por eso comprar de más cuesta. Ingreso neto de
     devoluciones y comisiones a la tasa histórica; los anuncios dejan de gastarse cuando se agota el producto.

Limitaciones: pocos años de historia (el nivel y el crecimiento son lo más incierto), efectos de precio y anuncios
observacionales, sin canibalización entre productos. Solo lectura.
"""

from __future__ import annotations

import asyncio
import math
import random
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator_elasticity import fit_elasticity
from app.inventory_simulator_events import (
    SimEvent,
    event_lift,
    event_price_factor,
    events_to_json,
    impact,
    parse_events,
)
from app.inventory_simulator_lost import MIN_SHARE_TO_WARN, estimate_lost
from app.models import AdsCampaignHistory, SalesHistoryDaily
from app.price_elasticity import ols

# ------------------------------------------------------------------------------------------ constantes
WINDOW_BEFORE = 60  # días antes de Thanksgiving donde empieza la forma de temporada
WINDOW_AFTER = 40  # y días después donde termina (Thanksgiving + 40 = 5 de enero)
YEAR_WEIGHTS = (0.60, 0.25, 0.15)  # último año, anterior, anteriores
KERNEL_RECENT = (1, 2, 1)
KERNEL_OLDER = (1, 2, 3, 2, 1)
PRE_SEASON_LOOKBACK = (
    120  # días antes de la ventana para medir el ritmo fuera de temporada
)
DEFAULT_GROWTH_DAMPING = 0.5
DEFAULT_PRICE_ELASTICITY = (
    -1.7
)  # medida en TikTok (price_elasticity.py): -1.68, t = 2.0 (frágil)
DEFAULT_ORGANIC_SHARE = 0.4
DEFAULT_SIGMA = 0.60  # el backtest de 2026 cubrió 23 % del rango 10-90 % con 0.35: la incertidumbre real es mayor
DEFAULT_DISPERSION = 8.0  # forma de la Gamma del ruido diario (más alta = menos ruido)
ADS_BETA_PRIOR = 0.45
ADS_BETA_RANGE = (0.10, 0.90)
ADS_MIN_CAMPAIGNS = 15
ADS_CURVATURE_PRIOR = (
    -0.05
)  # saturación típica: cada duplicación de gasto rinde un poco menos que la anterior
ADS_U_CAP = 2.0  # ln(gasto / gasto de referencia) donde la respuesta deja de crecer (~7x la referencia)
MIN_SCOPE_UNITS = (
    30  # unidades de la temporada base para usar la economía propia del SKU
)
MIN_SEASON_SHARE = 0.30  # tope a la corrección de una temporada incompleta (evita dividir por casi cero)
DEFAULT_SIMS = 2000
SWEEP_SIMS = 600
MULTI_SWEEP_SIMS = (
    300  # la suma de canales simula cada canal: los barridos usan menos trayectorias
)
ALL = "ALL"
GROWTH_SCENARIOS = ("none", "damped", "observed")
PRICE_STEPS = (0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3)
ADS_STEPS = (0.0, 0.5, 1.0, 1.5, 2.0)
UNITS_STEPS = (0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5)
SAFE_PROBABILITY = 0.80


# ------------------------------------------------------------------------------------------ utilidades
def thanksgiving(year: int) -> date:
    """Cuarto jueves de noviembre."""
    first = date(year, 11, 1)
    return first + timedelta(days=(3 - first.weekday()) % 7 + 21)


def quantile(values: list[float], q: float) -> float:
    """Cuantil con interpolación lineal; `values` puede venir sin ordenar."""
    if not values:
        return 0.0
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def stats(values: list[float]) -> dict[str, float]:
    n = len(values)
    return {
        "mean": sum(values) / n if n else 0.0,
        "p10": quantile(values, 0.10),
        "p50": quantile(values, 0.50),
        "p90": quantile(values, 0.90),
    }


def smooth(
    series: dict[int, float], kernel: tuple[int, ...], lo: int, hi: int
) -> dict[int, float]:
    """Suavizado triangular centrado sobre los offsets lo..hi (los faltantes valen 0)."""
    half = len(kernel) // 2
    total = sum(kernel)
    return {
        k: sum(series.get(k + j - half, 0.0) * w for j, w in enumerate(kernel)) / total
        for k in range(lo, hi + 1)
    }


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam < 30:  # Knuth
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= rng.random()
            if p <= limit:
                return k
            k += 1
    return max(0, round(rng.gauss(lam, math.sqrt(lam))))


# ------------------------------------------------------------------------------------------ calibración
@dataclass(frozen=True)
class HistoryRow:
    day: date
    channel: str
    sku: str
    units: int
    sales: float
    refunds: float
    fees: float
    cogs: float


@dataclass(frozen=True)
class AdsRow:
    start: date
    end: date
    channel: str
    sku: str
    impressions: int
    clicks: int
    spend: float
    units: int
    sales: float


def _season_units(rows: list[HistoryRow], year: int) -> dict[int, float]:
    """Unidades por día relativo a Thanksgiving de `year` (incluye enero siguiente: liquidaciones de diciembre)."""
    t = thanksgiving(year)
    out: dict[int, float] = defaultdict(float)
    for r in rows:
        if r.day.year == year or (r.day.year == year + 1 and r.day.month == 1):
            k = (r.day - t).days
            if -WINDOW_BEFORE - 3 <= k <= WINDOW_AFTER + 3:
                out[k] += r.units
    return out


def _window_total(raw: dict[int, float]) -> float:
    return sum(v for k, v in raw.items() if -WINDOW_BEFORE <= k <= WINDOW_AFTER)


def _complete(year: int, last_day: date) -> bool:
    """Un año está completo si hay datos posteriores a su temporada (o el corte llega a fin de diciembre)."""
    return year < last_day.year or last_day >= date(year, 12, 28)


def build_shape(rows: list[HistoryRow]) -> dict[str, Any]:
    """Forma pooled de la temporada (offset -> participación) y total estimado de la temporada base."""
    if not rows:
        return {"shape": {}}
    last_day = max(r.day for r in rows)
    lo, hi = -WINDOW_BEFORE, WINDOW_AFTER
    raw_by_year = {
        y: _season_units(rows, y) for y in sorted({r.day.year for r in rows})
    }
    years = [y for y, raw in raw_by_year.items() if _window_total(raw) > 0]
    if not years:
        return {"shape": {}}
    base_year = years[-1]
    observed = {y: _window_total(raw_by_year[y]) for y in years}
    per_year = {
        y: smooth(
            raw_by_year[y], KERNEL_RECENT if y == base_year else KERNEL_OLDER, lo, hi
        )
        for y in years
    }

    # forma de los años completos: referencia para la cola de una temporada que aún no cierra
    complete_years = [y for y in years if _complete(y, last_day)]
    ref_shape = {k: 0.0 for k in range(lo, hi + 1)}
    for y in complete_years:
        tot = sum(per_year[y].values()) or 1.0
        for k in ref_shape:
            ref_shape[k] += per_year[y][k] / tot / len(complete_years)

    partial = not _complete(base_year, last_day)
    cutoff_k = (last_day - thanksgiving(base_year)).days
    if partial and complete_years:
        tail = sum(v for k, v in ref_shape.items() if k > cutoff_k)
        base_total = observed[base_year] / max(1.0 - tail, MIN_SEASON_SHARE)
        shape_base = {
            k: (per_year[base_year][k] / base_total if k <= cutoff_k else ref_shape[k])
            for k in ref_shape
        }
    else:
        base_total = observed[base_year]
        tot = sum(per_year[base_year].values()) or 1.0
        shape_base = {k: per_year[base_year][k] / tot for k in ref_shape}

    shapes: dict[int, dict[int, float]] = {base_year: shape_base}
    for y in years:
        if y != base_year:
            tot = sum(per_year[y].values()) or 1.0
            shapes[y] = {k: per_year[y][k] / tot for k in ref_shape}
    ordered = sorted(years, reverse=True)
    weights = {
        y: YEAR_WEIGHTS[min(i, len(YEAR_WEIGHTS) - 1)] for i, y in enumerate(ordered)
    }
    wsum = sum(weights.values())
    shape = {k: sum(weights[y] * shapes[y][k] for y in years) / wsum for k in ref_shape}
    norm = sum(shape.values()) or 1.0
    return {
        "shape": {k: v / norm for k, v in shape.items()},
        "base_year": base_year,
        "years": observed,
        "weights": weights,
        "partial": partial,
        "cutoff": last_day,
        "base_total": base_total,
    }


def observed_growth(rows: list[HistoryRow]) -> dict[str, Any]:
    """Crecimiento en unidades de temporada entre los dos últimos años completos, solo en canales presentes en ambos."""
    if not rows:
        return {"observed": 0.0, "pair": None}
    last_day = max(r.day for r in rows)
    channels = sorted({r.channel for r in rows})
    units: dict[int, dict[str, float]] = defaultdict(dict)
    for y in sorted({r.day.year for r in rows}):
        if not _complete(y, last_day):
            continue
        for c in channels:
            total = _window_total(_season_units([r for r in rows if r.channel == c], y))
            if total > 0:
                units[y][c] = total
    years = sorted(units)
    if len(years) < 2:
        return {"observed": 0.0, "pair": None}
    a, b = years[-2], years[-1]
    common = sorted(set(units[a]) & set(units[b]))
    ua, ub = sum(units[a][c] for c in common), sum(units[b][c] for c in common)
    if ua <= 0:
        return {"observed": 0.0, "pair": None}
    return {
        "observed": ub / ua - 1,
        "pair": [a, b],
        "channels": common,
        "units": [ua, ub],
    }


def _economics(rows: list[HistoryRow], year: int) -> dict[str, Any]:
    """Precio efectivo, comisiones, devoluciones y costo por unidad de la temporada base."""
    t = thanksgiving(year)
    sel = [r for r in rows if r.day.year == year and (r.day - t).days >= -WINDOW_BEFORE]
    units = sum(r.units for r in sel)
    sales = sum(r.sales for r in sel)
    costed = [r for r in sel if r.cogs > 0 and r.units > 0]
    cost_units = sum(r.units for r in costed)
    return {
        "units": units,
        "price": sales / units if units else 0.0,
        "fee_rate": sum(r.fees for r in sel) / sales if sales else 0.0,
        "refund_rate": min(sum(r.refunds for r in sel) / sales, 0.5) if sales else 0.0,
        "unit_cost": sum(r.cogs for r in costed) / cost_units if cost_units else 0.0,
        "cogs_missing_share": 1 - cost_units / units if units else 1.0,
    }


def _curvature_bounds(beta: float) -> tuple[float, float]:
    """La respuesta ln m = beta u + gamma u^2 debe seguir subiendo con el gasto hasta `ADS_U_CAP`."""
    return -beta / (2 * ADS_U_CAP), 0.0


def _fit_curvature(
    xs: list[list[float]], ys: list[float], beta: float
) -> tuple[float, float | None, str]:
    """Saturación de anuncios: término cuadrático de ln(unidades) contra ln(gasto) de las campañas.

    Solo se acepta si es significativo (t <= -2) y entra en los límites; si no, la saturación típica."""
    lo, hi = _curvature_bounds(beta)
    prior = min(max(ADS_CURVATURE_PRIOR, lo), hi)
    if len(ys) < ADS_MIN_CAMPAIGNS:
        return prior, None, "prior"
    mean = sum(x[0] for x in xs) / len(xs)
    fit = ols([[x[0] - mean, (x[0] - mean) ** 2] for x in xs], ys)
    if not fit:
        return prior, None, "prior"
    g, t_stat = fit["beta"][1], fit["t"][1]
    if t_stat is not None and t_stat <= -2.0:
        return min(max(g, lo), hi), t_stat, "campaigns"
    return prior, t_stat, "prior"


def ads_response(rho: float, rho_ref: float, beta: float, curvature: float) -> float:
    """Multiplicador de la parte de la demanda que depende de anuncios (1 en la intensidad de referencia)."""
    if rho <= 0 or rho_ref <= 0:
        return 0.0
    u = min(math.log(rho / rho_ref), ADS_U_CAP)
    return math.exp(beta * u + curvature * u * u)


def fit_ads(
    ads: list[AdsRow], scope_units: float, total_units: float, sku: str
) -> dict[str, Any]:
    """Intensidad de anuncios de referencia ($ por unidad) y beta (respuesta de las ventas al gasto)."""
    amazon = [a for a in ads if a.channel == "amazon"]
    tiktok_total = sum(a.spend for a in ads if a.channel == "tiktok_shop")
    share = scope_units / total_units if total_units else 0.0
    if sku == ALL:
        spend = sum(a.spend for a in amazon) + tiktok_total
    else:
        spend = sum(a.spend for a in amazon if a.sku == sku) + tiktok_total * share
        if spend <= 0:  # sin campañas propias: intensidad de la marca
            spend = (sum(a.spend for a in amazon) + tiktok_total) * share
    rho_ref = spend / scope_units if scope_units > 0 else 0.0

    xs, ys = [], []
    for a in amazon:
        days = (a.end - a.start).days + 1
        if a.spend > 0 and a.units > 0 and days > 0:
            xs.append([math.log(a.spend / days)])
            ys.append(math.log(a.units / days))
    fit = ols(xs, ys) if len(ys) >= ADS_MIN_CAMPAIGNS else None
    beta, source = ADS_BETA_PRIOR, "prior"
    t_stat = r2 = None
    if fit:
        b, t_stat, r2 = fit["beta"][0], fit["t"][0], fit["r2"]
        if (
            t_stat is not None
            and t_stat >= 2.0
            and ADS_BETA_RANGE[0] <= b <= ADS_BETA_RANGE[1]
        ):
            beta, source = b, "campaigns"
    gamma, gamma_t, gamma_source = _fit_curvature(xs, ys, beta)
    amazon_spend = sum(a.spend for a in amazon)
    amazon_units = sum(a.units for a in amazon)
    return {
        "curvature": gamma,
        "curvature_t": gamma_t,
        "curvature_source": gamma_source,
        "rho_ref": rho_ref,
        "beta": beta,
        "beta_raw": fit["beta"][0] if fit else None,
        "beta_t": t_stat,
        "beta_r2": r2,
        "beta_source": source,
        "campaigns": len(ys),
        "spend_total": spend,
        "roas": sum(a.sales for a in amazon) / amazon_spend if amazon_spend else None,
        "cost_per_unit": amazon_spend / amazon_units if amazon_units else None,
    }


def build_calibration(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    *,
    sku: str = ALL,
    today: date,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    shape_rows: list[HistoryRow] | None = None,
) -> dict[str, Any]:
    """Todo lo que el simulador aprende del historial para un SKU (o la marca entera con `ALL`).

    `shape_rows` (opcional) es el historial del que se toma la FORMA de la temporada cuando `rows` es solo un canal
    con poca historia (p. ej. TikTok desde octubre): el nivel, crecimiento y economía salen de `rows`; la forma, de
    `shape_rows` (la marca completa)."""
    family = build_shape(shape_rows if shape_rows is not None else rows)
    if not family["shape"]:
        return {"error": "no_history"}
    base_year = family["base_year"]
    scope_rows = rows if sku == ALL else [r for r in rows if r.sku == sku]
    season = _season_units(scope_rows, base_year)
    scope_observed = _window_total(season)
    # quiebres inferidos de las ventas: lo vendido subestima la demanda del mercado (solo por producto; la marca entera no se
    # quiebra a la vez, y sumar los productos sería otra pregunta)
    last_k = (
        (family["cutoff"] - thanksgiving(base_year)).days
        if family["partial"]
        else WINDOW_AFTER
    )
    lost = (
        estimate_lost(
            season,
            {int(k): v for k, v in family["shape"].items()},
            min(last_k, WINDOW_AFTER),
            thanksgiving(base_year),
        )
        if sku != ALL
        else {"units": 0.0, "days": 0, "share": 0.0, "runs": []}
    )
    restored = scope_observed + lost["units"]

    # el nivel del SKU se completa con la cola de la forma de la marca si la temporada aún no cierra
    if sku == ALL and shape_rows is None:
        base_units = family["base_total"]
    elif family["partial"]:
        cutoff_k = (family["cutoff"] - thanksgiving(base_year)).days
        tail = sum(v for k, v in family["shape"].items() if k > cutoff_k)
        base_units = restored / max(1.0 - tail, MIN_SEASON_SHARE)
    else:
        base_units = restored

    fam_econ = _economics(rows, base_year)
    econ = _economics(scope_rows, base_year) if sku != ALL else fam_econ
    own = sku == ALL or econ["units"] >= MIN_SCOPE_UNITS
    use = econ if own else fam_econ
    growth = observed_growth(rows)
    applied = max(growth["observed"], 0.0) * growth_damping

    t = thanksgiving(base_year)
    off_start, off_end = (
        t - timedelta(days=WINDOW_BEFORE + PRE_SEASON_LOOKBACK),
        t - timedelta(days=WINDOW_BEFORE),
    )
    off_rate = (
        sum(r.units for r in scope_rows if off_start <= r.day < off_end)
        / PRE_SEASON_LOOKBACK
    )

    shape = family["shape"]
    # elasticidad propia del alcance; si no alcanza la información, la del conjunto y, al final, la típica
    elasticity = {
        **fit_elasticity(scope_rows, shape, thanksgiving, DEFAULT_PRICE_ELASTICITY),
        "level": "scope",
    }
    if elasticity["source"] == "typical" and sku != ALL:
        wider = fit_elasticity(rows, shape, thanksgiving, DEFAULT_PRICE_ELASTICITY)
        if wider["source"] != "typical":
            elasticity = {**wider, "level": "family"}
    peaks = sorted(shape.items(), key=lambda kv: -kv[1])[:3]
    return {
        "scope": sku,
        "base_year": base_year,
        "target_year": today.year + 1 if today.month >= 10 else today.year,
        "base_units": base_units,
        "base_units_observed": scope_observed,
        "lost_demand": lost,
        "partial": family["partial"],
        "cutoff": family["cutoff"].isoformat(),
        "history_years": {str(y): round(u) for y, u in family["years"].items()},
        "year_weights": {str(y): w for y, w in family["weights"].items()},
        "growth": {**growth, "damping": growth_damping, "applied": applied},
        "price_ref": use["price"],
        "fee_rate": use["fee_rate"],
        "refund_rate": use["refund_rate"],
        "unit_cost": use["unit_cost"],
        "cogs_missing_share": use["cogs_missing_share"],
        "own_economics": own,
        "off_rate": off_rate,
        "ads": fit_ads(ads, econ["units"], fam_econ["units"], sku),
        "elasticity": elasticity,
        "shape": {str(k): v for k, v in shape.items()},
        "shape_peaks": [{"offset": k, "share": v} for k, v in peaks],
        "thanksgiving_base": t.isoformat(),
    }


# ------------------------------------------------------------------------------------------ simulación
@dataclass
class SimParams:
    units: int
    start: date
    price: float
    ads_budget: float = 0.0
    unit_cost: float = 0.0
    fee_rate: float = 0.0
    refund_rate: float = 0.0
    growth: float = 0.0
    price_elasticity: float = DEFAULT_PRICE_ELASTICITY
    ads_beta: float = ADS_BETA_PRIOR
    organic_share: float = DEFAULT_ORGANIC_SHARE
    sigma: float = DEFAULT_SIGMA
    dispersion: float = DEFAULT_DISPERSION
    leftover_recovery: float = 0.0
    ads_curvature: float = 0.0  # saturación de anuncios (<= 0): la elasticidad al gasto baja al subir el gasto
    # costos de llegada a bodega por lote: se suman al costo por unidad (ver `landed_unit_cost`)
    freight_per_unit: float = 0.0
    duty_rate: float = 0.0  # arancel como fracción del costo por unidad
    lot_fixed_cost: float = (
        0.0  # costo fijo del lote (agente aduanal, inspección, recibo)
    )
    storage_per_unit_month: float = 0.0  # almacenaje por unidad en bodega al mes
    season_demand: float | None = (
        None  # unidades de temporada a precio y anuncios de referencia (producto nuevo)
    )
    deadline: date | None = None
    price_plan: list[tuple[date, float]] = field(
        default_factory=list
    )  # (desde, precio)
    events: list[SimEvent] = field(
        default_factory=list
    )  # promociones, picos o caídas con fecha y efecto (ver inventory_simulator_events.py)
    n_sims: int = DEFAULT_SIMS
    seed: int = 7
    # --- varios canales (ver inventory_simulator_channels.py): un SimParams completo por canal y factores globales ---
    by_channel: dict[str, SimParams] = field(default_factory=dict)
    price_factor: float = (
        1.0  # multiplica el precio de todos los canales (barrido de precio)
    )
    ads_factor: float = (
        1.0  # multiplica el presupuesto de todos los canales (barrido de anuncios)
    )
    growth_scenario: str | None = (
        None  # none | damped | observed: el crecimiento de cada canal según su propia historia
    )
    channel_corr: float = 0.5  # parte del choque de temporada que comparten los canales (0 = independientes)
    detail: bool = True  # False en los barridos: no hace falta el desglose por canal


def landed_unit_cost(p: SimParams) -> float:
    """Costo por unidad puesto en bodega: costo + arancel sobre el costo + flete."""
    return p.unit_cost * (1 + p.duty_rate) + p.freight_per_unit


def season_year_for(start: date) -> int:
    return (
        start.year
        if start <= thanksgiving(start.year) + timedelta(days=WINDOW_AFTER)
        else start.year + 1
    )


def horizon_days(p: SimParams) -> list[date]:
    end = date(season_year_for(p.start) + 1, 1, 31)
    n = (end - p.start).days + 1
    return [p.start + timedelta(days=i) for i in range(max(n, 1))]


def price_on(p: SimParams, day: date) -> float:
    price = p.price
    for since, value in sorted(p.price_plan):
        if day >= since:
            price = value
    return price


def expected_daily(
    cal: dict[str, Any], p: SimParams, days: list[date], price_ref: float
) -> tuple[list[float], list[float]]:
    """(demanda esperada por día, precio de cada día), ya con precio, anuncios y crecimiento aplicados."""
    t = thanksgiving(season_year_for(p.start))
    shape = {int(k): v for k, v in cal["shape"].items()}
    if p.season_demand is not None:
        base = p.season_demand
        off = (
            cal["off_rate"] * base / cal["base_units"] if cal["base_units"] > 0 else 0.0
        )
    else:
        base, off = cal["base_units"], cal["off_rate"]
    base, off = base * (1 + p.growth), off * (1 + p.growth)
    prices = [
        price_on(p, d) * p.price_factor * event_price_factor(p.events, d) for d in days
    ]
    pmult = [
        (max(pr, 0.01) / price_ref) ** p.price_elasticity if price_ref > 0 else 1.0
        for pr in prices
    ]
    raw = []
    for d, m in zip(days, pmult, strict=True):
        k = (d - t).days
        raw.append((base * shape[k] if k in shape else off) * m * event_lift(p.events, d))
    rho_ref, total = cal["ads"]["rho_ref"], sum(raw)
    mult = 1.0
    if rho_ref > 0 and total > 0:
        rho = p.ads_budget * p.ads_factor / total
        mult = p.organic_share + (1 - p.organic_share) * ads_response(
            rho, rho_ref, p.ads_beta, p.ads_curvature
        )
    return [x * mult for x in raw], prices


def simulate_paths(
    mu: list[float], prices: list[float], p: SimParams
) -> tuple[list[list[float]], list[list[float]]]:
    """Demanda acumulada y valor acumulado (precio x demanda) por simulación; ambas con un 0 al inicio."""
    rng = random.Random(p.seed)
    r = max(p.dispersion, 0.5)
    cums, vals = [], []
    for _ in range(p.n_sims):
        shock = math.exp(p.sigma * rng.gauss(0, 1) - p.sigma**2 / 2)
        cum, val = [0.0], [0.0]
        c = v = 0.0
        for m, pr in zip(mu, prices, strict=True):
            d = poisson(rng, m * shock * rng.gammavariate(r, 1 / r)) if m > 0 else 0
            c += d
            v += d * pr
            cum.append(c)
            val.append(v)
        cums.append(cum)
        vals.append(val)
    return cums, vals


def evaluate(
    cums: list[list[float]],
    vals: list[list[float]],
    mu_cum_share: list[float],
    prices: list[float],
    days: list[date],
    p: SimParams,
    units: int,
    deadline: date,
    net: float | None = None,
    *,
    samples: bool = False,
) -> dict[str, Any]:
    """Resultados del lote `units` sobre las trayectorias ya simuladas. `net` (opcional) reemplaza el factor
    (1 - devoluciones) x (1 - comisiones) cuando `vals`/`prices` ya vienen netos (varios canales con tasas distintas)."""
    sold_out: list[int] = []
    sold, left, lost, revenue, ads_spent, profit, margin = [], [], [], [], [], [], []
    if net is None:
        net = (1 - p.refund_rate) * (1 - p.fee_rate)
    unit = landed_unit_cost(p)
    for cum, val in zip(cums, vals, strict=True):
        i = bisect_left(cum, units)  # primer índice con demanda acumulada >= lote
        if cum[-1] >= units and i >= 1:
            frac = (
                (units - cum[i - 1]) / (cum[i] - cum[i - 1])
                if cum[i] > cum[i - 1]
                else 1.0
            )
            gross = val[i - 1] + prices[i - 1] * (units - cum[i - 1])
            spent_share = (
                mu_cum_share[i - 1] + (mu_cum_share[i] - mu_cum_share[i - 1]) * frac
            )
            sold_out.append(i - 1)
            n_sold, n_left, n_lost = units, 0.0, cum[-1] - units
            days_held = i
        else:
            gross, spent_share = val[-1], 1.0
            n_sold, n_left, n_lost = cum[-1], units - cum[-1], 0.0
            days_held = len(cum) - 1
        spend = p.ads_budget * spent_share
        rev = gross * net
        recovered = n_left * unit * p.leftover_recovery
        # almacenaje: inventario promedio en bodega (el lote baja de forma lineal hasta lo que queda) x meses
        storage = p.storage_per_unit_month * (units + n_left) / 2 * days_held / 30
        sold.append(n_sold)
        left.append(n_left)
        lost.append(n_lost)
        revenue.append(rev)
        ads_spent.append(spend)
        profit.append(
            rev - units * unit - p.lot_fixed_cost - storage - spend + recovered
        )
        margin.append(rev - n_sold * unit - spend)
    n = len(cums)
    dl_idx = (deadline - days[0]).days
    extra = {"profit_samples": profit} if samples else {}  # solo si se piden: no engorda las respuestas de siempre
    return {
        **extra,
        "units": units,
        "n": n,
        "p_sold_out": len(sold_out) / n,
        "p_sold_deadline": sum(1 for i in sold_out if i <= dl_idx) / n,
        "sellout_days": sold_out,
        "units_sold": stats(sold),
        "leftover": stats(left),
        "lost_demand": stats(lost),
        "revenue": stats(revenue),
        "ads_spent": stats(ads_spent),
        "margin": stats(margin),
        "profit": stats(profit),
        "p_loss": sum(1 for x in profit if x < 0) / n,
        "capital": units * unit + p.lot_fixed_cost,
    }


def _sellout_dates(ev: dict[str, Any], days: list[date]) -> dict[str, str | None]:
    """Fecha de agotamiento por percentil sobre TODAS las simulaciones: si en ese percentil aún no se agota, None."""
    idx = sorted(ev["sellout_days"])
    out: dict[str, str | None] = {}
    for key, q in (("p10", 0.10), ("p50", 0.50), ("p90", 0.90)):
        pos = int(q * ev["n"])
        out[key] = days[idx[pos]].isoformat() if pos < len(idx) else None
    return out


def _summary(ev: dict[str, Any], days: list[date], deadline: date) -> dict[str, Any]:
    out = {k: v for k, v in ev.items() if k not in ("sellout_days", "n")}
    out["sellout"] = _sellout_dates(ev, days)
    out["deadline"] = deadline.isoformat()
    return out


def checkpoints(
    ev: dict[str, Any], days: list[date], t: date, season_year: int
) -> list[dict[str, Any]]:
    """Probabilidad de que el lote ya esté agotado a cada fecha clave (las que caen dentro del horizonte)."""
    marks = [
        ("oct_end", date(season_year, 10, 31)),
        ("black_friday", t + timedelta(days=1)),
        ("cyber_monday", t + timedelta(days=4)),
        ("nov_end", date(season_year, 11, 30)),
        ("dec_15", date(season_year, 12, 15)),
        ("dec_24", date(season_year, 12, 24)),
        ("dec_31", date(season_year, 12, 31)),
        ("horizon_end", days[-1]),
    ]
    idx = ev["sellout_days"]
    return [
        {
            "key": key,
            "date": d.isoformat(),
            "p": sum(1 for i in idx if i <= (d - days[0]).days) / ev["n"],
        }
        for key, d in marks
        if days[0] <= d <= days[-1]
    ]


def _events(cal: dict[str, Any], t: date) -> list[dict[str, str]]:
    """Thanksgiving, Black Friday, Cyber Monday y los días de mayor venta de la historia que no son esos tres."""
    out = [
        {"date": (t + timedelta(days=k)).isoformat(), "key": key}
        for k, key in ((0, "thanksgiving"), (1, "black_friday"), (4, "cyber_monday"))
    ]
    out += [
        {"date": (t + timedelta(days=pk["offset"])).isoformat(), "key": "peak"}
        for pk in cal["shape_peaks"]
        if pk["offset"] not in (0, 1, 4)
    ]
    return out


def _plan_demand(
    cal: dict[str, Any], p: SimParams, days: list[date], price_ref: float
) -> tuple[list[float], list[float]]:
    """Demanda esperada y precio medio por día del plan completo (suma de canales si los hay), sin simular."""
    if not p.by_channel:
        return expected_daily(cal, p, days, price_ref)
    mu = [0.0] * len(days)
    revenue = [0.0] * len(days)
    for c, pc in p.by_channel.items():
        sub = cal["channels"][c]
        q = replace(pc, price_factor=p.price_factor, ads_factor=p.ads_factor)
        m, pr = expected_daily(sub, q, days, sub["price_ref"])
        for i, (x, y) in enumerate(zip(m, pr, strict=True)):
            mu[i] += x
            revenue[i] += x * y
    return mu, [r / m if m > 0 else 0.0 for r, m in zip(revenue, mu, strict=True)]


def event_impact(
    cal: dict[str, Any], p: SimParams, days: list[date], price_ref: float
) -> list[dict[str, Any]]:
    """Unidades y dinero que agrega cada evento configurado contra el mismo plan sin él."""
    if not p.events:
        return []
    mu, pr = _plan_demand(cal, p, days, price_ref)
    without: dict[int, tuple[list[float], list[float]]] = {}
    for i in range(len(p.events)):
        rest = [e for j, e in enumerate(p.events) if j != i]
        q = replace(
            p,
            events=rest,
            by_channel={c: replace(pc, events=rest) for c, pc in p.by_channel.items()},
        )
        without[i] = _plan_demand(cal, q, days, price_ref)
    return impact(p.events, days, mu, pr, without)


def _share(mu: list[float]) -> list[float]:
    total = sum(mu) or 1.0
    out, acc = [0.0], 0.0
    for m in mu:
        acc += m
        out.append(acc / total)
    return out


def _run(cal: dict[str, Any], p: SimParams, price_ref: float) -> dict[str, Any]:
    days = horizon_days(p)
    mu, prices = expected_daily(cal, p, days, price_ref)
    cums, vals = simulate_paths(mu, prices, p)
    return {
        "days": days,
        "mu": mu,
        "prices": prices,
        "cums": cums,
        "vals": vals,
        "share": _share(mu),
        "demand_no_ads": sum(
            expected_daily(cal, replace(p, ads_budget=0.0), days, price_ref)[0]
        ),
    }


def _curve(run: dict[str, Any], units: int, t: date) -> list[dict[str, Any]]:
    events = {0: "thanksgiving", 1: "black_friday", 4: "cyber_monday"}
    out = []
    for i, d in enumerate(run["days"]):
        sold = [min(c[i + 1], units) for c in run["cums"]]
        out.append(
            {
                "date": d.isoformat(),
                "sold_p10": quantile(sold, 0.10),
                "sold_p50": quantile(sold, 0.50),
                "sold_p90": quantile(sold, 0.90),
                "demand": run["mu"][i],
                "price": run.get("display_prices", run["prices"])[i],
                "event": events.get((d - t).days),
            }
        )
    return out


def run_simulation(
    cal: dict[str, Any], p: SimParams, runner: Any = _run
) -> dict[str, Any]:
    """Simulación completa: resultado, curva de inventario, riesgo por tamaño de lote y barridos de precio/anuncios.

    `runner(cal, p, price_ref)` produce las trayectorias: `_run` para un solo flujo de demanda y, para la suma de
    canales, el de inventory_simulator_channels.py (devuelve además `net`, `display_prices` y `extra`)."""
    price_ref = cal["price_ref"]
    t = thanksgiving(season_year_for(p.start))
    deadline = p.deadline or date(season_year_for(p.start), 12, 31)
    multi = bool(p.by_channel)
    run = runner(cal, p, price_ref)
    days = run["days"]
    main = evaluate(
        run["cums"],
        run["vals"],
        run["share"],
        run["prices"],
        days,
        p,
        p.units,
        deadline,
        run.get("net"),
    )

    # riesgo por tamaño de lote: mismas trayectorias, otro N
    sizes = sorted(
        {max(10, round(p.units * f / 10) * 10) for f in UNITS_STEPS} | {p.units}
    )
    risk = []
    for n in sizes:
        ev = evaluate(
            run["cums"],
            run["vals"],
            run["share"],
            run["prices"],
            days,
            p,
            n,
            deadline,
            run.get("net"),
        )
        risk.append(
            {
                "units": n,
                "p_sold_deadline": ev["p_sold_deadline"],
                "p_sold_out": ev["p_sold_out"],
                "sellout_p50": _sellout_dates(ev, days)["p50"],
                "leftover_mean": ev["leftover"]["mean"],
                "lost_mean": ev["lost_demand"]["mean"],
                "profit_mean": ev["profit"]["mean"],
                "profit_p10": ev["profit"]["p10"],
                "p_loss": ev["p_loss"],
                "capital": ev["capital"],
                "current": n == p.units,
            }
        )
    best = max(risk, key=lambda r: r["profit_mean"])
    safe = [r for r in risk if r["p_sold_deadline"] >= SAFE_PROBABILITY]
    safest = max(safe, key=lambda r: r["units"]) if safe else None

    def sweep(**changes: Any) -> dict[str, Any]:
        q = SimParams(
            **{
                **p.__dict__,
                **changes,
                "n_sims": min(p.n_sims, MULTI_SWEEP_SIMS if multi else SWEEP_SIMS),
                "detail": False,
            }
        )
        r = runner(cal, q, price_ref)
        ev = evaluate(
            r["cums"],
            r["vals"],
            r["share"],
            r["prices"],
            r["days"],
            q,
            q.units,
            deadline,
            r.get("net"),
        )
        return {
            "p_sold_deadline": ev["p_sold_deadline"],
            "sellout_p50": _sellout_dates(ev, r["days"])["p50"],
            "units_sold_mean": ev["units_sold"]["mean"],
            "revenue_mean": ev["revenue"]["mean"],
            "ads_spent_mean": ev["ads_spent"]["mean"],
            "profit_mean": ev["profit"]["mean"],
            "profit_p10": ev["profit"]["p10"],
            "p_loss": ev["p_loss"],
        }

    price_sweep = [
        {
            "factor": f,
            "price": round(p.price * f, 2),
            **sweep(
                price=p.price * f,
                price_plan=[(d, v * f) for d, v in p.price_plan],
                **({"price_factor": f} if multi else {}),
            ),
        }
        for f in PRICE_STEPS
    ]
    ads_base = (
        p.ads_budget if p.ads_budget > 0 else cal["ads"]["rho_ref"] * sum(run["mu"])
    )
    ads_sweep = [
        {
            "factor": f,
            "budget": round(ads_base * f, 2),
            **sweep(ads_budget=ads_base * f, **({"ads_factor": f} if multi else {})),
        }
        for f in ADS_STEPS
    ]
    growth_values = (0.0, cal["growth"]["applied"], max(cal["growth"]["observed"], 0.0))
    growth_sweep = [
        {
            "scenario": name,
            "growth": g,
            **sweep(growth=g, **({"growth_scenario": name} if multi else {})),
        }
        for name, g in zip(GROWTH_SCENARIOS, growth_values, strict=True)
    ]
    report = {
        "params": {
            "units": p.units,
            "start": p.start.isoformat(),
            "season_year": season_year_for(p.start),
            "horizon_end": days[-1].isoformat(),
            "deadline": deadline.isoformat(),
            "price": p.price,
            "ads_budget": p.ads_budget,
            "unit_cost": p.unit_cost,
            "freight_per_unit": p.freight_per_unit,
            "duty_rate": p.duty_rate,
            "lot_fixed_cost": p.lot_fixed_cost,
            "storage_per_unit_month": p.storage_per_unit_month,
            "landed_unit_cost": landed_unit_cost(p),
            "ads_curvature": p.ads_curvature,
            "fee_rate": p.fee_rate,
            "refund_rate": p.refund_rate,
            "growth": p.growth,
            "price_elasticity": p.price_elasticity,
            "ads_beta": p.ads_beta,
            "organic_share": p.organic_share,
            "sigma": p.sigma,
            "leftover_recovery": p.leftover_recovery,
            "season_demand": p.season_demand,
            "price_plan": [
                {"from": d.isoformat(), "price": v} for d, v in sorted(p.price_plan)
            ],
            "events": events_to_json(p.events),
            "n_sims": p.n_sims,
            "seed": p.seed,
        },
        "result": _summary(main, days, deadline),
        "checkpoints": checkpoints(main, days, t, season_year_for(p.start)),
        "expected_demand": sum(run["mu"]),
        "expected_demand_without_ads": run["demand_no_ads"],
        "curve": _curve(run, p.units, t),
        "events": _events(cal, t)
        + [
            {"date": e.start.isoformat(), "key": "custom", "name": e.name, "end": e.end.isoformat()}
            for e in p.events
        ],
        "event_impact": event_impact(cal, p, days, price_ref),
        "risk_by_units": risk,
        "best": {
            "max_profit_units": best["units"],
            "safe_units": safest["units"] if safest else None,
            "safe_probability": SAFE_PROBABILITY,
        },
        "price_sweep": price_sweep,
        "ads_sweep": ads_sweep,
        "growth_sweep": growth_sweep,
    }
    report.update(run.get("extra", {}))  # desglose por canal (suma de canales)
    return report


def warnings_for(cal: dict[str, Any], p: SimParams) -> list[dict[str, Any]]:
    """Avisos que el usuario debe ver junto a los números (códigos; el texto lo arma el cliente)."""
    out: list[dict[str, Any]] = []
    if cal["partial"]:
        out.append({"code": "partial_season", "cutoff": cal["cutoff"]})
    if len(cal["history_years"]) < 3:
        out.append({"code": "few_years", "years": len(cal["history_years"])})
    if cal["base_units_observed"] < MIN_SCOPE_UNITS and p.season_demand is None:
        out.append({"code": "thin_history", "units": round(cal["base_units_observed"])})
    if not cal["own_economics"]:
        out.append({"code": "family_economics"})
    if p.unit_cost <= 0:
        out.append({"code": "no_cost"})
    elif cal["cogs_missing_share"] > 0.05:
        out.append({"code": "cost_partial", "share": cal["cogs_missing_share"]})
    if cal["ads"]["rho_ref"] <= 0:
        out.append({"code": "no_ads_history"})
    elif cal["ads"]["beta_source"] == "prior":
        out.append({"code": "ads_prior", "beta": cal["ads"]["beta"]})
    if cal["elasticity"]["source"] == "typical":
        out.append({"code": "elasticity_prior", "value": p.price_elasticity})
    lost = cal.get("lost_demand") or {}
    if lost.get("share", 0.0) >= MIN_SHARE_TO_WARN:
        out.append(
            {
                "code": "lost_demand",
                "units": round(lost["units"]),
                "days": lost["days"],
                "share": lost["share"],
            }
        )
    if cal["growth"]["observed"] > 1.0:
        out.append({"code": "growth_high", "observed": cal["growth"]["observed"]})
    return out


# ------------------------------------------------------------------------------------------ carga
async def load_history(session: AsyncSession) -> tuple[list[HistoryRow], list[AdsRow]]:
    rows = [
        HistoryRow(
            r.day,
            r.channel,
            r.sku,
            int(r.units),
            float(r.sales),
            float(r.refunds),
            float(r.fees),
            float(r.cogs),
        )
        for r in (await session.execute(select(SalesHistoryDaily))).scalars()
    ]
    ads = [
        AdsRow(
            a.period_start,
            a.period_end,
            a.channel,
            a.sku,
            int(a.impressions),
            int(a.clicks),
            float(a.spend),
            int(a.units),
            float(a.sales),
        )
        for a in (await session.execute(select(AdsCampaignHistory))).scalars()
    ]
    return rows, ads


def sku_list(rows: list[HistoryRow]) -> list[dict[str, Any]]:
    """SKU con historial, ordenados por las unidades de su última temporada."""
    if not rows:
        return []
    base_year = max(r.day.year for r in rows)
    t = thanksgiving(base_year)
    season: dict[str, float] = defaultdict(float)
    total: dict[str, float] = defaultdict(float)
    for r in rows:
        total[r.sku] += r.units
        if r.day.year == base_year and (r.day - t).days >= -WINDOW_BEFORE:
            season[r.sku] += r.units
    return sorted(
        (
            {
                "sku": s,
                "season_units": round(season.get(s, 0)),
                "total_units": round(total[s]),
            }
            for s in total
        ),
        key=lambda x: (-x["season_units"], x["sku"]),
    )


def default_params(cal: dict[str, Any]) -> dict[str, Any]:
    """Valores iniciales sugeridos para el formulario (lo calibrado con el historial)."""
    expected = cal["base_units"] * (1 + cal["growth"]["applied"])
    return {
        "start": date(cal["target_year"], 9, 1).isoformat(),
        "units": max(10, round(expected / 10) * 10) if expected else 1000,
        "price": round(cal["price_ref"], 2),
        "unit_cost": round(cal["unit_cost"], 2),
        "fee_rate": round(cal["fee_rate"], 4),
        "refund_rate": round(cal["refund_rate"], 4),
        "ads_budget": round(cal["ads"]["rho_ref"] * expected, 0),
        "growth": cal["growth"]["applied"],
        "price_elasticity": cal["elasticity"]["value"],
        "ads_beta": cal["ads"]["beta"],
        "ads_curvature": cal["ads"]["curvature"],
        "organic_share": DEFAULT_ORGANIC_SHARE,
        "sigma": DEFAULT_SIGMA,
        "leftover_recovery": 0.0,
    }


def params_to_sim(cal: dict[str, Any], raw: dict[str, Any]) -> SimParams:
    """Completa con los valores calibrados lo que el usuario no fijó."""
    merged = {**default_params(cal), **{k: v for k, v in raw.items() if v is not None}}
    keep = set(SimParams.__dataclass_fields__) - {"price_plan", "events"}
    out = {k: v for k, v in merged.items() if k in keep}
    for key in ("start", "deadline"):
        if isinstance(out.get(key), str):
            out[key] = date.fromisoformat(out[key])
    plan = [
        (
            x["from"] if isinstance(x["from"], date) else date.fromisoformat(x["from"]),
            float(x["price"]),
        )
        for x in raw.get("price_plan") or []
    ]
    return SimParams(**out, price_plan=plan, events=parse_events(raw.get("events")))


async def simulator_defaults(
    session: AsyncSession,
    *,
    sku: str = ALL,
    today: date | None = None,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    if sku != ALL and not any(r.sku == sku for r in rows):
        return {"error": "unknown_sku", "skus": sku_list(rows)}
    cal = build_calibration(
        rows, ads, sku=sku, today=today, growth_damping=growth_damping
    )
    if "error" in cal:
        return {"error": cal["error"], "skus": []}
    return {
        "calibration": {k: v for k, v in cal.items() if k != "shape"},
        "defaults": default_params(cal),
        "skus": sku_list(rows),
        "today": today.isoformat(),
    }


async def simulation_report(
    session: AsyncSession,
    *,
    sku: str,
    params: dict[str, Any],
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    today: date | None = None,
) -> dict[str, Any]:
    """Calibra con el historial y simula. `params` ya viene validado (ver inventory_simulator_api.py)."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    if sku != ALL and not any(r.sku == sku for r in rows):
        return {"error": "unknown_sku"}
    cal = build_calibration(
        rows, ads, sku=sku, today=today, growth_damping=growth_damping
    )
    if "error" in cal:
        return cal
    p = params_to_sim(cal, params)
    report = await asyncio.to_thread(
        run_simulation, cal, p
    )  # ~4 s de CPU: fuera del event loop
    report["calibration"] = {k: v for k, v in cal.items() if k != "shape"}
    report["shape"] = cal["shape"]
    report["warnings"] = warnings_for(cal, p)
    report["scope"] = sku
    return report
