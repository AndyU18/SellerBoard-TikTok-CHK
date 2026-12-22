"""Picos de ventas diarias y su precio: los días que más se vendió, a qué precio y qué los rodeó.

Sobre el historial diario (`HistoryRow`: día, canal, producto, unidades, venta) de un producto o de toda la marca, en un
canal o en todos:

  * los días pico por unidades y por venta, con su precio promedio, su índice de precio, cuántas veces la mediana de un día
    normal fue, qué evento de temporada fue (Thanksgiving, Black Friday, Cyber Monday), cómo estaban los días vecinos y qué
    productos y canales lo hicieron;
  * el pico de cada temporada (de 60 días antes a 40 después de Thanksgiving) y qué parte de la temporada fue ese día;
  * el pico de cada producto;
  * el volumen que se vende según el precio: días agrupados por índice de precio, con el volumen relativo al día normal del
    mismo producto y canal;
  * el perfil por día de la semana y la serie diaria con los picos marcados.

Índice de precio = precio realizado / precio típico - 1, donde el precio típico es la mediana del historial del producto en
cada canal (así una mezcla de productos o de canales no parece un cambio de precio). Límites que la pantalla debe decir: el
volumen por rango de precio NO es elasticidad (los descuentos suelen coincidir con eventos que de por sí venden más); el precio
es el realizado (venta / unidades), no el de lista; los reembolsos del día son los registrados ese día. Funciones puras sobre
`HistoryRow`; el cargador las corre fuera del event loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    WINDOW_AFTER,
    WINDOW_BEFORE,
    HistoryRow,
    load_history,
    thanksgiving,
)
from app.inventory_simulator_whatif import resolve_scope

MAX_RANGE_DAYS: Final = 800
DEFAULT_RANGE_DAYS: Final = 365
TOP_N: Final = 10
TOP_SKUS: Final = 40
NEIGHBOR_DAYS: Final = 3
TOP_ITEMS: Final = 3  # productos que más aportaron al día pico
MIN_BUCKET_ROWS: Final = 5
MIN_SEASON_DAYS: Final = 14  # una temporada con menos días de venta no se muestra
# límites del índice de precio de cada rango (None = sin límite): descuentos fuertes, moderados, leves, normal y alzas
BUCKETS: Final[tuple[tuple[float | None, float | None], ...]] = (
    (None, -0.25),
    (-0.25, -0.15),
    (-0.15, -0.05),
    (-0.05, 0.05),
    (0.05, 0.15),
    (0.15, None),
)
EVENT_OFFSETS: Final = {0: "thanksgiving", 1: "black_friday", 4: "cyber_monday"}

Key = tuple[str, str]  # (canal, producto)


class _Day:
    """Lo vendido en un día dentro del alcance; `expected` es la venta si todo se hubiera vendido a su precio típico."""

    __slots__ = ("by_channel", "by_sku", "expected", "refunds", "sales", "units")

    def __init__(self) -> None:
        self.units = 0.0
        self.sales = 0.0
        self.refunds = 0.0
        self.expected = 0.0
        self.by_sku: dict[str, list[float]] = defaultdict(
            lambda: [0.0, 0.0, 0.0]
        )  # unidades, venta, esperado
        self.by_channel: dict[str, float] = defaultdict(float)


def season_year(day: date) -> int:
    """Año de la temporada a la que pertenece un día (enero cuenta para la temporada del año anterior)."""
    return day.year - 1 if day.month == 1 else day.year


def season_offset(day: date) -> int:
    return (day - thanksgiving(season_year(day))).days


def in_season(day: date) -> bool:
    return -WINDOW_BEFORE <= season_offset(day) <= WINDOW_AFTER


def _price(sales: float, units: float) -> float | None:
    return sales / units if units > 0 else None


def _index(sales: float, expected: float) -> float | None:
    return sales / expected - 1 if expected > 0 else None


def typical_prices(
    rows: list[HistoryRow],
) -> tuple[dict[Key, float], dict[Key, float]]:
    """Precio típico y unidades de un día normal (medianas de los días con venta) por canal y producto."""
    prices: dict[Key, list[float]] = defaultdict(list)
    units: dict[Key, list[float]] = defaultdict(list)
    for r in rows:
        if r.units > 0:
            units[(r.channel, r.sku)].append(r.units)
            if r.sales > 0:
                prices[(r.channel, r.sku)].append(r.sales / r.units)
    return (
        {k: statistics.median(v) for k, v in prices.items()},
        {k: statistics.median(v) for k, v in units.items()},
    )


def daily(rows: list[HistoryRow], typical: dict[Key, float]) -> dict[date, _Day]:
    out: dict[date, _Day] = defaultdict(_Day)
    for r in rows:
        d = out[r.day]
        exp = r.units * typical.get((r.channel, r.sku), 0.0)
        d.units += r.units
        d.sales += r.sales
        d.refunds += abs(r.refunds)
        d.expected += exp
        s = d.by_sku[r.sku]
        s[0] += r.units
        s[1] += r.sales
        s[2] += exp
        d.by_channel[r.channel] += r.units
    return out


def _entry(
    day: date,
    days: dict[date, _Day],
    median_units: float,
    *,
    detail: bool,
) -> dict[str, Any]:
    """Un día pico con su precio y lo que lo rodeó. `detail`: productos y canales que lo hicieron."""
    d = days[day]
    near = [
        days[day + timedelta(days=k)]
        for k in range(-NEIGHBOR_DAYS, NEIGHBOR_DAYS + 1)
        if k != 0 and (day + timedelta(days=k)) in days
    ]
    near_sales = sum(x.sales for x in near)
    near_exp = sum(x.expected for x in near)
    k = season_offset(day)
    entry: dict[str, Any] = {
        "date": day.isoformat(),
        "weekday": day.weekday(),
        "units": d.units,
        "sales": d.sales,
        "price": _price(d.sales, d.units),
        "price_index": _index(d.sales, d.expected),
        "units_vs_median": d.units / median_units if median_units > 0 else None,
        "refund_rate": min(d.refunds / d.sales, 1.0) if d.sales > 0 else 0.0,
        "event": EVENT_OFFSETS.get(k) if in_season(day) else None,
        "season_offset": k if in_season(day) else None,
        "neighbor_units": sum(x.units for x in near) / len(near) if near else None,
        "neighbor_price_index": _index(near_sales, near_exp),
        "top_skus": [],
        "channels": [],
    }
    if detail:
        entry["top_skus"] = [
            {
                "sku": s,
                "units": v[0],
                "price": _price(v[1], v[0]),
                "price_index": _index(v[1], v[2]),
            }
            for s, v in sorted(d.by_sku.items(), key=lambda x: -x[1][0])[:TOP_ITEMS]
        ]
        entry["channels"] = [
            {"channel": c, "units": u, "share": u / d.units if d.units > 0 else 0.0}
            for c, u in sorted(d.by_channel.items(), key=lambda x: -x[1])
        ]
    return entry


def _top(days: dict[date, _Day], key: str, n: int) -> list[date]:
    return sorted(days, key=lambda x: (-getattr(days[x], key), x))[:n]


def _seasons(days: dict[date, _Day], *, detail: bool) -> list[dict[str, Any]]:
    """El pico de cada temporada (60 días antes a 40 después de Thanksgiving) y qué parte de ella fue ese día.

    `coverage` es la parte de los 101 días de la temporada que tiene ventas (una temporada que el historial apenas toca no es
    comparable) y el "día normal" de cada pico es la mediana del año que termina en él, para no mezclar épocas de otro tamaño."""
    by_year: dict[int, list[date]] = defaultdict(list)
    for x in days:
        if in_season(x):
            by_year[season_year(x)].append(x)
    out = []
    for year in sorted(by_year):
        pool = {x: days[x] for x in by_year[year]}
        if len(pool) < MIN_SEASON_DAYS:
            continue
        peak = max(pool, key=lambda x: (pool[x].units, -x.toordinal()))
        year_back = peak - timedelta(days=364)
        median_units = statistics.median(
            v.units for x, v in days.items() if year_back <= x <= peak
        )
        total = sum(v.units for v in pool.values())
        out.append(
            {
                "year": year,
                "entry": _entry(peak, days, median_units, detail=detail),
                "season_units": total,
                "peak_share": pool[peak].units / total if total > 0 else 0.0,
                "days": len(pool),
                "coverage": len(pool) / (WINDOW_BEFORE + WINDOW_AFTER + 1),
            }
        )
    return out


def _skus(
    rows: list[HistoryRow], typical: dict[Key, float], start: date, end: date
) -> list[dict[str, Any]]:
    """El pico de cada producto en el rango: su día, unidades, precio y cuántas veces un día normal."""
    by_sku: dict[str, dict[date, list[float]]] = defaultdict(
        lambda: defaultdict(lambda: [0.0, 0.0, 0.0])
    )
    for r in rows:
        if start <= r.day <= end and r.units > 0:
            v = by_sku[r.sku][r.day]
            v[0] += r.units
            v[1] += r.sales
            v[2] += r.units * typical.get((r.channel, r.sku), 0.0)
    out = []
    for sku, per_day in by_sku.items():
        peak = max(per_day, key=lambda x: (per_day[x][0], -x.toordinal()))
        u, s, e = per_day[peak]
        normal = statistics.median(v[0] for v in per_day.values())
        out.append(
            {
                "sku": sku,
                "total_units": sum(v[0] for v in per_day.values()),
                "days": len(per_day),
                "peak_date": peak.isoformat(),
                "peak_units": u,
                "peak_price": _price(s, u),
                "peak_price_index": _index(s, e),
                "peak_vs_median": u / normal if normal > 0 else None,
                "event": EVENT_OFFSETS.get(season_offset(peak))
                if in_season(peak)
                else None,
            }
        )
    out.sort(key=lambda r: -r["total_units"])
    return out[:TOP_SKUS]


def _buckets(
    rows: list[HistoryRow],
    typical: dict[Key, float],
    base_units: dict[Key, float],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """Volumen relativo al día normal del mismo producto y canal, por rango de índice de precio. Descriptivo: no es elasticidad."""
    # por rango: filas, suma de razones de volumen, unidades y suma de índices de precio
    acc: list[list[float]] = [[0.0, 0.0, 0.0, 0.0] for _ in BUCKETS]
    for r in rows:
        key = (r.channel, r.sku)
        if not (start <= r.day <= end) or r.units <= 0 or r.sales <= 0:
            continue
        if key not in typical or typical[key] <= 0 or base_units.get(key, 0) <= 0:
            continue
        idx = r.sales / r.units / typical[key] - 1
        for i, (lo, hi) in enumerate(BUCKETS):
            if (lo is None or idx >= lo) and (hi is None or idx < hi):
                a = acc[i]
                a[0] += 1
                a[1] += r.units / base_units[key]
                a[2] += r.units
                a[3] += idx
                break
    return [
        {
            "lo": lo,
            "hi": hi,
            "rows": int(a[0]),
            "units": a[2],
            "avg_volume_ratio": a[1] / a[0] if a[0] else None,
            "avg_price_index": a[3] / a[0] if a[0] else None,
            "enough": a[0] >= MIN_BUCKET_ROWS,
        }
        for (lo, hi), a in zip(BUCKETS, acc, strict=True)
    ]


def _weekdays(days: dict[date, _Day]) -> list[dict[str, Any]]:
    acc: dict[int, list[float]] = defaultdict(list)
    for x, v in days.items():
        acc[x.weekday()].append(v.units)
    return [
        {
            "weekday": w,
            "days": len(acc[w]),
            "avg_units": sum(acc[w]) / len(acc[w]) if acc[w] else None,
        }
        for w in range(7)
    ]


def analyze(
    rows: list[HistoryRow],
    *,
    start: date | None = None,
    end: date | None = None,
    sku: str = ALL,
    channel: str | None = None,
    top: int = TOP_N,
) -> dict[str, Any]:
    """Picos de ventas del rango [start, end] (omitido: el último año de historia), un producto o todos, un canal o todos."""
    if not rows:
        return {"error": "no_history"}
    scope, scope_error = resolve_scope(rows, sku, channel)
    if scope_error:
        return {"error": scope_error}
    first_day, last_day = min(r.day for r in scope), max(r.day for r in scope)
    all_last = max(r.day for r in rows)
    end_eff = min(end or last_day, last_day)
    begin = start or max(first_day, end_eff - timedelta(days=DEFAULT_RANGE_DAYS - 1))
    if begin > (end or last_day):
        return {"error": "bad_range"}
    if end_eff < begin or not any(begin <= r.day <= end_eff for r in scope):
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    if (end_eff - begin).days + 1 > MAX_RANGE_DAYS:
        return {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}

    typical, base_units = typical_prices(scope)
    days = daily(scope, typical)
    selling = {x: v for x, v in days.items() if v.units > 0}
    span = {x: v for x, v in selling.items() if begin <= x <= end_eff}
    if not span:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    median_units = statistics.median(v.units for v in span.values())
    detail = sku == ALL
    top_units = _top(span, "units", top)
    top_sales = _top(span, "sales", top)
    peak_set = set(top_units)
    units = sum(v.units for v in span.values())
    sales = sum(v.sales for v in span.values())
    expected = sum(v.expected for v in span.values())
    best = top_units[0]
    series = []
    for i in range((end_eff - begin).days + 1):
        x = begin + timedelta(days=i)
        v = span.get(x)
        series.append(
            {
                "date": x.isoformat(),
                "units": v.units if v else 0.0,
                "sales": v.sales if v else 0.0,
                "price": _price(v.sales, v.units) if v else None,
                "price_index": _index(v.sales, v.expected) if v else None,
                "peak": x in peak_set,
            }
        )
    return {
        "params": {
            "start": begin.isoformat(),
            "end": (end or last_day).isoformat(),
            "end_effective": end_eff.isoformat(),
            "first_day": first_day.isoformat(),
            "last_day": all_last.isoformat(),
            "sku": sku,
            "channel": channel,
            "channels": sorted({r.channel for r in rows}),
            "range_days": (end_eff - begin).days + 1,
            "days_with_sales": len(span),
            "top": top,
        },
        "summary": {
            "units": units,
            "sales": sales,
            "avg_price": _price(sales, units),
            "price_index": _index(sales, expected),
            "median_daily_units": median_units,
            "peak_date": best.isoformat(),
            "peak_units": span[best].units,
            "peak_price": _price(span[best].sales, span[best].units),
            "peak_price_index": _index(span[best].sales, span[best].expected),
            "peak_multiple": span[best].units / median_units
            if median_units > 0
            else None,
            "top_share": sum(span[x].units for x in top_units) / units
            if units > 0
            else 0.0,
        },
        "peaks": {
            "units": [_entry(x, span, median_units, detail=detail) for x in top_units],
            "sales": [_entry(x, span, median_units, detail=detail) for x in top_sales],
        },
        "seasons": _seasons(selling, detail=detail),
        "skus": _skus(scope, typical, begin, end_eff),
        "buckets": _buckets(scope, typical, base_units, begin, end_eff),
        "weekdays": _weekdays(span),
        "series": series,
    }


async def peaks_report(
    session: AsyncSession,
    *,
    start: date | None,
    end: date | None,
    sku: str,
    channel: str | None,
    top: int,
) -> dict[str, Any]:
    """Carga el historial y calcula fuera del event loop (solo lectura)."""
    rows, _ = await load_history(session)
    return await asyncio.to_thread(
        analyze, rows, start=start, end=end, sku=sku, channel=channel, top=top
    )
