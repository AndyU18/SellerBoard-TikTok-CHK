"""Elasticidad de anuncios: cuánto responden las ventas al gasto en campañas, y cuánto conviene gastar.

Sobre las campañas (`AdsRow`: periodo, canal, producto, impresiones, clics, gasto, unidades y venta atribuidas) y el historial
(`HistoryRow`) de un producto o de toda la marca, en un canal o en todos, para un rango de fechas:

  * el resumen de campañas (gasto, venta y unidades atribuidas, impresiones, clics, CTR, CPC, conversión, ACOS, ROAS y costo por
    unidad) en total, por canal y por producto, y su serie por semana o mes (el gasto de cada campaña se reparte por día);
  * la elasticidad del gasto: pendiente de ln(unidades/día) contra ln(gasto/día) entre campañas (error estándar, t, R², intervalo)
    y la saturación (término cuadrático), con los mismos criterios y respaldos que el motor del simulador;
  * la curva de respuesta a otros niveles de gasto (0.25x a 3x): unidades atribuidas, utilidad después de anuncios y retorno
    marginal de cada dólar extra, el ACOS de equilibrio y el nivel de gasto que más utilidad deja.

    utilidad = unidades x margen unitario - gasto      margen unitario = precio x (1 - comisión - reembolso) - costo

Límites que la pantalla debe decir: las unidades son las que reporta la campaña (no se prueba causalidad ni se separan las
orgánicas); la temporada confunde gasto con demanda; TikTok no atribuye unidades, así que no tiene elasticidad; Walmart no
trae anuncios; si el costo del producto falta, la utilidad sale inflada. Funciones puras; el cargador corre fuera del event
loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
import math
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ADS_BETA_PRIOR,
    ADS_BETA_RANGE,
    ADS_MIN_CAMPAIGNS,
    ALL,
    AdsRow,
    HistoryRow,
    _fit_curvature,
    ads_response,
    load_history,
)
from app.inventory_simulator_history import auto_grain, bucket
from app.price_elasticity import ols

MAX_RANGE_DAYS: Final = 1500
TOP_PRODUCTS: Final = 25
FACTORS: Final = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
CI_Z: Final = 1.96
ATTRIBUTED_CHANNEL: Final = "amazon"  # el único canal cuyas campañas traen unidades


def _div(a: float, b: float) -> float | None:
    return a / b if b else None


class _Acc:
    """Sumas de un grupo de campañas (ya repartidas al rango)."""

    __slots__ = ("campaigns", "clicks", "impressions", "sales", "spend", "units")

    def __init__(self) -> None:
        self.spend = 0.0
        self.sales = 0.0
        self.units = 0.0
        self.impressions = 0.0
        self.clicks = 0.0
        self.campaigns = 0

    def add(self, a: AdsRow, share: float) -> None:
        self.spend += a.spend * share
        self.sales += a.sales * share
        self.units += a.units * share
        self.impressions += a.impressions * share
        self.clicks += a.clicks * share
        self.campaigns += 1

    def metrics(self) -> dict[str, Any]:
        return {
            "spend": self.spend,
            "sales": self.sales,
            "units": self.units,
            "impressions": self.impressions,
            "clicks": self.clicks,
            "campaigns": self.campaigns,
            "ctr": _div(self.clicks, self.impressions),
            "cpc": _div(self.spend, self.clicks),
            "conversion": _div(self.units, self.clicks) if self.units else None,
            "acos": _div(self.spend, self.sales) if self.sales else None,
            "roas": _div(self.sales, self.spend) if self.spend else None,
            "cost_per_unit": _div(self.spend, self.units) if self.units else None,
        }


def _overlap(a: AdsRow, start: date, end: date) -> float:
    """Parte de la campaña (por días) que cae dentro del rango, de 0 a 1."""
    first, last = max(a.start, start), min(a.end, end)
    if last < first:
        return 0.0
    return ((last - first).days + 1) / max((a.end - a.start).days + 1, 1)


def _spread(a: AdsRow, start: date, end: date) -> Iterator[tuple[date, float]]:
    """(día, fracción de la campaña) para cada día de la campaña dentro del rango."""
    first, last = max(a.start, start), min(a.end, end)
    total = max((a.end - a.start).days + 1, 1)
    day = first
    while day <= last:
        yield day, 1.0 / total
        day += timedelta(days=1)


def _fit(camps: list[AdsRow]) -> dict[str, Any]:
    """Elasticidad entre campañas con unidades: pendiente de ln(unidades/día) contra ln(gasto/día) y su saturación."""
    xs: list[list[float]] = []
    ys: list[float] = []
    for a in camps:
        days = (a.end - a.start).days + 1
        if a.spend > 0 and a.units > 0 and days > 0:
            xs.append([math.log(a.spend / days)])
            ys.append(math.log(a.units / days))
    if len(ys) < ADS_MIN_CAMPAIGNS:
        return {"n": len(ys), "enough": False}
    fit = ols(xs, ys)
    if not fit:
        return {"n": len(ys), "enough": False}
    raw, se, t = fit["beta"][0], fit["se"][0], fit["t"][0]
    usable = (
        t is not None and t >= 2.0 and ADS_BETA_RANGE[0] <= raw <= ADS_BETA_RANGE[1]
    )
    beta = raw if usable else ADS_BETA_PRIOR
    gamma, gamma_t, gamma_source = _fit_curvature(xs, ys, beta)
    return {
        "n": len(ys),
        "enough": True,
        "beta": beta,
        "beta_raw": raw,
        "se": se,
        "t": t,
        "r2": fit["r2"],
        "ci": [raw - CI_Z * se, raw + CI_Z * se],
        "source": "campaigns" if usable else "prior",
        "curvature": gamma,
        "curvature_t": gamma_t,
        "curvature_source": gamma_source,
    }


def _elasticity(
    camps: list[AdsRow], all_amazon: list[AdsRow]
) -> tuple[dict[str, Any], str]:
    """La elasticidad que se usa y de dónde sale: 'selection' (campañas de la selección), 'brand' (las de toda la marca en
    Amazon, si la selección tiene pocas) o 'prior' (valor típico, si ni así alcanzan)."""
    own = _fit(camps)
    if own["enough"] and own["source"] == "campaigns":
        return own, "selection"
    wide = _fit(all_amazon) if len(all_amazon) > len(camps) else None
    if wide and wide["enough"] and wide["source"] == "campaigns":
        return {**wide, "own_n": own["n"]}, "brand"
    gamma, gamma_t, gamma_source = _fit_curvature([], [], ADS_BETA_PRIOR)
    has = own["enough"]
    return {
        "n": own["n"],
        "enough": has,
        "beta": ADS_BETA_PRIOR,
        "beta_raw": own["beta_raw"] if has else None,
        "se": own["se"] if has else None,
        "t": own["t"] if has else None,
        "r2": own["r2"] if has else None,
        "ci": own["ci"] if has else None,
        "source": "prior",
        "curvature": own["curvature"] if has else gamma,
        "curvature_t": own["curvature_t"] if has else gamma_t,
        "curvature_source": own["curvature_source"] if has else gamma_source,
    }, "prior"


def _economics(rows: list[HistoryRow]) -> dict[str, Any]:
    """Precio realizado, comisión, reembolso y costo por unidad de las ventas de las filas dadas."""
    units = sum(r.units for r in rows)
    sales = sum(r.sales for r in rows)
    costed = [r for r in rows if r.cogs > 0 and r.units > 0]
    cost_units = sum(r.units for r in costed)
    price = sales / units if units else 0.0
    fee = sum(abs(r.fees) for r in rows) / sales if sales else 0.0
    refund = min(sum(abs(r.refunds) for r in rows) / sales, 0.5) if sales else 0.0
    cost = sum(abs(r.cogs) for r in costed) / cost_units if cost_units else 0.0
    margin = price * (1 - fee - refund) - cost
    return {
        "price": price,
        "fee_rate": fee,
        "refund_rate": refund,
        "unit_cost": cost,
        "unit_margin": margin,
        "breakeven_acos": (margin / price) if price > 0 and margin > 0 else 0.0,
        "cogs_missing_share": 1 - cost_units / units if units else 1.0,
    }


def _curve(
    spend: float,
    units: float,
    ads_price: float,
    margin: float,
    fit: dict[str, Any],
) -> list[dict[str, Any]]:
    """Unidades atribuidas, venta y utilidad (después de anuncios) a cada nivel de gasto, y el retorno marginal de cada
    dólar extra respecto del nivel anterior."""
    out: list[dict[str, Any]] = []
    prev: dict[str, Any] | None = None
    for f in FACTORS:
        s = spend * f
        u = units * ads_response(f, 1.0, fit["beta"], fit["curvature"])
        point = {
            "factor": f,
            "spend": s,
            "units": u,
            "sales": u * ads_price,
            "profit": u * margin - s,
            "acos": _div(s, u * ads_price) if u else None,
            "marginal": None,
        }
        if prev is not None and s > prev["spend"]:
            point["marginal"] = (u - prev["units"]) * margin / (s - prev["spend"]) - 1
        out.append(point)
        prev = point
    return out


def analyze(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    *,
    start: date | None = None,
    end: date | None = None,
    sku: str = ALL,
    channel: str | None = None,
    grain: str = "auto",
    top: int = TOP_PRODUCTS,
) -> dict[str, Any]:
    """Resumen de campañas, elasticidad y curva de gasto para un rango, un producto o todos, un canal o todos."""
    if not ads:
        return {"error": "no_ads"}
    first_day = min(a.start for a in ads)
    last_day = max(a.end for a in ads)
    start, end = start or first_day, end or last_day
    if start > end:
        return {"error": "bad_range"}
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        return {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}

    in_channel = [a for a in ads if channel is None or a.channel == channel]
    if not in_channel:
        return {"error": "no_ads_in_channel"}
    if sku != ALL and not any(a.sku == sku for a in in_channel):
        return {"error": "no_ads_for_sku"}
    chosen = [a for a in in_channel if sku == ALL or a.sku == sku]
    chosen = [a for a in chosen if _overlap(a, start, end) > 0]
    if not chosen:
        return {"error": "no_ads_in_range", "last_day": last_day.isoformat()}

    n_days = (end - start).days + 1
    grain = auto_grain(n_days) if grain == "auto" else grain

    total = _Acc()
    by_channel: dict[str, _Acc] = defaultdict(_Acc)
    by_sku: dict[str, _Acc] = defaultdict(_Acc)
    series: dict[date, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for a in chosen:
        share = _overlap(a, start, end)
        total.add(a, share)
        by_channel[a.channel].add(a, share)
        if a.sku != ALL:
            by_sku[a.sku].add(a, share)
        for day, frac in _spread(a, start, end):
            cell = series[bucket(day, grain)]
            cell[0] += a.spend * frac
            cell[1] += a.sales * frac
            cell[2] += a.units * frac

    channels = sorted(
        ({"channel": c, **acc.metrics()} for c, acc in by_channel.items()),
        key=lambda d: -d["spend"],
    )
    products = sorted(
        ({"sku": s, **acc.metrics()} for s, acc in by_sku.items()),
        key=lambda d: -d["spend"],
    )
    series_out = [
        {
            "start": b.isoformat(),
            "spend": v[0],
            "sales": v[1],
            "units": v[2],
            "acos": _div(v[0], v[1]) if v[1] else None,
        }
        for b, v in sorted(series.items())
    ]

    # elasticidad y curva: solo con campañas que traen unidades (Amazon)
    attributed = [a for a in chosen if a.channel == ATTRIBUTED_CHANNEL]
    all_amazon = [a for a in ads if a.channel == ATTRIBUTED_CHANNEL]
    notes: list[str] = []
    if any(a.channel != ATTRIBUTED_CHANNEL for a in chosen):
        notes.append("unattributed_channel")
    if sku != ALL and any(a.sku == ALL for a in in_channel):
        notes.append("campaigns_without_product")

    elasticity: dict[str, Any] | None = None
    fit_scope: str | None = None
    economics: dict[str, Any] | None = None
    curve: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    att = _Acc()
    for a in attributed:
        att.add(a, _overlap(a, start, end))
    if attributed and att.units > 0 and att.spend > 0:
        elasticity, fit_scope = _elasticity(attributed, all_amazon)
        scoped = [
            r
            for r in rows
            if r.channel == ATTRIBUTED_CHANNEL and (sku == ALL or r.sku == sku)
        ]
        window = [r for r in scoped if start <= r.day <= end]
        economics = _economics(window or scoped)
        ads_price = att.sales / att.units
        curve = _curve(
            att.spend, att.units, ads_price, economics["unit_margin"], elasticity
        )
        top_point = max(curve, key=lambda p: p["profit"])
        best = {
            "factor": top_point["factor"],
            "profit": top_point["profit"],
            "at_edge": top_point["factor"] in (FACTORS[0], FACTORS[-1]),
            "current_profit": next(p["profit"] for p in curve if p["factor"] == 1.0),
        }
        if fit_scope == "prior":
            notes.append("prior_elasticity")
        elif fit_scope == "brand":
            notes.append("brand_elasticity")
        if elasticity["beta"] >= 1.0:
            notes.append("beta_not_saturating")
        if economics["unit_margin"] <= 0:
            notes.append("no_margin")
        if economics["cogs_missing_share"] > 0.05:
            notes.append("cost_missing")
    elif attributed:
        notes.append("no_units_attributed")
    else:
        notes.append("no_attribution")

    return {
        "range": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": n_days,
            "grain": grain,
        },
        "scope": {"sku": sku, "channel": channel},
        "data": {"first_day": first_day.isoformat(), "last_day": last_day.isoformat()},
        "totals": total.metrics(),
        "channels": channels,
        "products": products[:top],
        "products_total": len(products),
        "series": series_out,
        "elasticity": elasticity,
        "fit_scope": fit_scope,
        "economics": economics,
        "curve": curve,
        "best": best,
        "notes": notes,
    }


async def ads_report(
    session: AsyncSession,
    *,
    start: date | None,
    end: date | None,
    sku: str,
    channel: str | None,
    grain: str,
    top: int,
) -> dict[str, Any]:
    """Carga historial y campañas y calcula fuera del event loop (solo lectura)."""
    rows, ads = await load_history(session)
    return await asyncio.to_thread(
        analyze,
        rows,
        ads,
        start=start,
        end=end,
        sku=sku,
        channel=channel,
        grain=grain,
        top=top,
    )
