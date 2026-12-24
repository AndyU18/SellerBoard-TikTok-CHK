"""Histórico de ventas por producto, día y canal.

Sobre el historial diario (`HistoryRow`: día, canal, producto, unidades, venta, reembolsos, comisiones, costo) de un producto
o de toda la marca, en un canal o en todos, para un rango de fechas:

  * la serie por día, semana o mes (a elección o automática según el largo del rango) con unidades, venta, utilidad, precio
    promedio y, en la vista general, el reparto por canal;
  * el total del rango contra el rango anterior de la misma duración;
  * los productos (venta, unidades, precio promedio, reembolsos, margen, cambio contra el rango anterior, mejor día y venta
    por canal) y los canales (con cuántos productos vendieron);
  * el perfil por día de la semana.

    utilidad = venta - reembolsos - comisiones - costo de las unidades   (antes de anuncios y fletes)

Límites que la pantalla debe decir: el historial no trae cancelaciones (solo reembolsos); el costo faltante de un producto
cuenta cero (su utilidad sale inflada); el precio es el realizado (venta / unidades). Funciones puras sobre `HistoryRow`; el
cargador las corre fuera del event loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import ALL, HistoryRow, load_history
from app.inventory_simulator_peaks import DEFAULT_RANGE_DAYS
from app.inventory_simulator_whatif import resolve_scope

MAX_RANGE_DAYS: Final = 1500
TOP_PRODUCTS: Final = 25
GRAINS: Final = ("day", "week", "month", "quarter", "year")
DAY_LIMIT: Final = 120  # hasta este largo (días) la serie automática es diaria
WEEK_LIMIT: Final = 550  # hasta este largo, semanal; más allá, mensual


class _Acc:
    """Sumas de un grupo de filas (un periodo, un producto o un canal)."""

    __slots__ = ("cogs", "days", "fees", "refunds", "sales", "units")

    def __init__(self) -> None:
        self.units = 0.0
        self.sales = 0.0
        self.refunds = 0.0
        self.fees = 0.0
        self.cogs = 0.0
        self.days: set[date] = set()

    def add(self, r: HistoryRow) -> None:
        self.units += r.units
        self.sales += r.sales
        self.refunds += abs(r.refunds)
        self.fees += abs(r.fees)
        self.cogs += abs(r.cogs)
        if r.units > 0:
            self.days.add(r.day)

    @property
    def profit(self) -> float:
        return self.sales - self.refunds - self.fees - self.cogs


def auto_grain(n_days: int) -> str:
    return "day" if n_days <= DAY_LIMIT else "week" if n_days <= WEEK_LIMIT else "month"


def bucket(day: date, grain: str) -> date:
    """Primer día del periodo (el día, el lunes de su semana o el primero de su mes, trimestre o año)."""
    if grain == "week":
        return day - timedelta(days=day.weekday())
    if grain == "month":
        return day.replace(day=1)
    if grain == "quarter":
        return day.replace(month=3 * ((day.month - 1) // 3) + 1, day=1)
    if grain == "year":
        return day.replace(month=1, day=1)
    return day


def _next(start: date, grain: str) -> date:
    if grain == "week":
        return start + timedelta(days=7)
    if grain == "month":
        return (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    if grain == "quarter":
        return _next(_next(_next(start, "month"), "month"), "month")
    if grain == "year":
        return start.replace(year=start.year + 1)
    return start + timedelta(days=1)


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole > 0 else None


def _change(cur: float, prev: float) -> float | None:
    return (cur - prev) / prev if prev > 0 else None


def _totals(a: _Acc) -> dict[str, Any]:
    return {
        "units": a.units,
        "sales": a.sales,
        "refunds": a.refunds,
        "profit": a.profit,
        "avg_price": _ratio(a.sales, a.units),
        "refund_rate": _ratio(a.refunds, a.sales),
        "margin": _ratio(a.profit, a.sales),
        "days": len(a.days),
    }


def analyze(
    rows: list[HistoryRow],
    *,
    start: date | None = None,
    end: date | None = None,
    sku: str = ALL,
    channel: str | None = None,
    grain: str = "auto",
    top: int = TOP_PRODUCTS,
) -> dict[str, Any]:
    """Historial del rango [start, end] (omitido: el último año de historia), un producto o todos, un canal o todos."""
    if not rows:
        return {"error": "no_history"}
    scope, scope_error = resolve_scope(rows, sku, channel)
    if scope_error:
        return {"error": scope_error}
    first_day, last_day = min(r.day for r in scope), max(r.day for r in scope)
    end_eff = min(end or last_day, last_day)
    begin = max(
        start or (end_eff - timedelta(days=DEFAULT_RANGE_DAYS - 1)),
        first_day,
    )
    if start and end and start > end:
        return {"error": "bad_range"}
    in_range = [r for r in scope if begin <= r.day <= end_eff]
    if end_eff < begin or not in_range:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    n_days = (end_eff - begin).days + 1
    if n_days > MAX_RANGE_DAYS:
        return {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}
    used_grain = grain if grain in GRAINS else auto_grain(n_days)
    detail = sku == ALL

    # rango anterior de la misma duración (solo si el historial llega hasta allí)
    prev_end = begin - timedelta(days=1)
    prev_begin = prev_end - timedelta(days=n_days - 1)
    has_prev = prev_end >= first_day
    prev_rows = (
        [r for r in scope if prev_begin <= r.day <= prev_end] if has_prev else []
    )

    total, prev_total = _Acc(), _Acc()
    periods: dict[date, _Acc] = defaultdict(_Acc)
    period_channels: dict[date, dict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    by_sku: dict[str, _Acc] = defaultdict(_Acc)
    by_sku_channel: dict[str, dict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    by_sku_day: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    by_channel: dict[str, _Acc] = defaultdict(_Acc)
    channel_skus: dict[str, set[str]] = defaultdict(set)
    weekdays: dict[int, _Acc] = defaultdict(_Acc)
    for r in in_range:
        key = bucket(r.day, used_grain)
        total.add(r)
        periods[key].add(r)
        period_channels[key][r.channel] += r.sales
        by_sku[r.sku].add(r)
        by_sku_channel[r.sku][r.channel] += r.sales
        by_sku_day[r.sku][r.day] += r.units
        by_channel[r.channel].add(r)
        if r.units > 0:
            channel_skus[r.channel].add(r.sku)
        weekdays[r.day.weekday()].add(r)
    prev_by_sku: dict[str, float] = defaultdict(float)
    prev_by_channel: dict[str, float] = defaultdict(float)
    for r in prev_rows:
        prev_total.add(r)
        prev_by_sku[r.sku] += r.units
        prev_by_channel[r.channel] += r.sales

    series = []
    cursor, last_period = bucket(begin, used_grain), bucket(end_eff, used_grain)
    while cursor <= last_period:
        acc = periods.get(cursor)
        series.append(
            {
                "start": cursor.isoformat(),
                "units": acc.units if acc else 0.0,
                "sales": acc.sales if acc else 0.0,
                "profit": acc.profit if acc else 0.0,
                "avg_price": _ratio(acc.sales, acc.units) if acc else None,
                "days": len(acc.days) if acc else 0,
                "channels": (
                    dict(period_channels.get(cursor, {})) if channel is None else {}
                ),
            }
        )
        cursor = _next(cursor, used_grain)

    products = []
    for name, acc in sorted(by_sku.items(), key=lambda kv: -kv[1].sales):
        best_day, best_units = max(
            by_sku_day[name].items(), key=lambda kv: (kv[1], kv[0])
        )
        days_active = sorted(d for d, u in by_sku_day[name].items() if u > 0)
        products.append(
            {
                "sku": name,
                **_totals(acc),
                "share": _ratio(acc.sales, total.sales),
                "change_units": (
                    _change(acc.units, prev_by_sku.get(name, 0.0)) if has_prev else None
                ),
                "best_day": best_day.isoformat(),
                "best_day_units": best_units,
                "first_day": days_active[0].isoformat() if days_active else None,
                "last_day": days_active[-1].isoformat() if days_active else None,
                "channels": dict(by_sku_channel[name]),
            }
        )
    shown, rest = products[:top], products[top:]
    channel_rows = [
        {
            "channel": name,
            **_totals(acc),
            "share": _ratio(acc.sales, total.sales),
            "products": len(channel_skus[name]),
            "change_sales": (
                _change(acc.sales, prev_by_channel.get(name, 0.0)) if has_prev else None
            ),
        }
        for name, acc in sorted(by_channel.items(), key=lambda kv: -kv[1].sales)
    ]
    return {
        "params": {
            "start": begin.isoformat(),
            "end": (end or last_day).isoformat(),
            "end_effective": end_eff.isoformat(),
            "first_day": first_day.isoformat(),
            "last_day": last_day.isoformat(),
            "sku": sku,
            "channel": channel,
            "channels": sorted({r.channel for r in scope}),
            "range_days": n_days,
            "grain": used_grain,
            "top": top,
        },
        "totals": _totals(total),
        "previous": (
            {
                "start": prev_begin.isoformat(),
                "end": prev_end.isoformat(),
                **_totals(prev_total),
                "partial": prev_begin < first_day,
            }
            if has_prev and prev_rows
            else None
        ),
        "series": series,
        "products": shown,
        "products_total": len(products),
        "other": (
            {
                "count": len(rest),
                "units": sum(p["units"] for p in rest),
                "sales": sum(p["sales"] for p in rest),
            }
            if rest and detail
            else None
        ),
        "channels": channel_rows if channel is None else [],
        "weekdays": [
            {
                "weekday": w,
                "days": len(weekdays[w].days),
                "avg_units": _ratio(weekdays[w].units, len(weekdays[w].days)),
                "sales": weekdays[w].sales,
            }
            for w in range(7)
            if w in weekdays
        ],
    }


async def history_report(
    session: AsyncSession,
    *,
    start: date | None,
    end: date | None,
    sku: str,
    channel: str | None,
    grain: str,
    top: int,
) -> dict[str, Any]:
    """Carga el historial y calcula fuera del event loop (solo lectura)."""
    rows, _ = await load_history(session)
    return await asyncio.to_thread(
        analyze,
        rows,
        start=start,
        end=end,
        sku=sku,
        channel=channel,
        grain=grain,
        top=top,
    )
