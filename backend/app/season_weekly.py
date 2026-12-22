"""Pronóstico de temporada por semana y por canal, contra lo vendido: dónde y cuándo se está desviando.

Usa el mismo pronóstico que el seguimiento (`season_tracking.py`): se arma solo con los años anteriores a `target_year` y se
reparte en el tiempo y entre canales. Reglas visibles en la respuesta (`method`):

  - Semanas: de lunes a domingo, recortadas a la temporada (1 de octubre al 31 de diciembre).
  - Reparto en el tiempo: la demanda de cada mes (forma del propio pronóstico) se reparte de forma lineal entre los días del
    mes, así que un pico como Black Friday se diluye: la semana de un pico suele salir "por encima" y las de alrededor "por
    debajo" aunque el mes cuadre. Es una aproximación, no un pronóstico diario.
  - Reparto entre canales: la demanda que viene del historial se divide según los canales que vendió ese SKU en su último año
    con ventas; la del canal nuevo (TikTok Shop) es exactamente lo que ya suma el pronóstico (sus unidades del año anterior x
    el factor del escenario).
  - Real: unidades de `ops.sales_history_daily` hasta AYER (hoy está incompleto). La semana en curso se compara contra lo
    esperado solo de los días que ya pasaron.
  - Un canal sin ventas diarias en el sistema (por ejemplo Wix) aparece con `tracked = False`: su real no es "cero", es
    desconocido.
Solo lectura. Devuelve códigos y números: los textos los arma el cliente en ES/EN.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, SalesHistory, SalesHistoryDaily
from app.season_forecast import (
    FAMILY,
    NEW_CHANNEL,
    NEW_CHANNEL_FACTOR,
    SCENARIOS,
    SEASON_MONTHS,
    build_season_forecast,
    load_history,
    load_new_channel,
    norm_sku,
)
from app.season_tracking import default_tracking_year

METHOD = "linear_in_month"
TOP_SKUS = 25  # filas del mapa de calor: las de más unidades esperadas o vendidas
UNKNOWN_CHANNEL = "other"

DailyRow = tuple[date, str, str, int]  # (día, canal, SKU base, unidades)
ChannelHistory = list[
    tuple[int, str, str, int]
]  # (año, SKU base, canal, unidades) de todos los meses


def season_weeks(year: int) -> list[dict[str, Any]]:
    """Semanas (lunes a domingo) que tocan la temporada; `first`/`last` son los días de la semana dentro de ella."""
    start = date(year, SEASON_MONTHS[0], 1)
    end = date(year, 12, 31)
    monday = start - timedelta(days=start.weekday())
    out = []
    while monday <= end:
        first, last = max(monday, start), min(monday + timedelta(days=6), end)
        out.append(
            {
                "start": monday.isoformat(),
                "first": first,
                "last": last,
                "days": (last - first).days + 1,
            }
        )
        monday += timedelta(days=7)
    return out


def day_shares(curve: list[dict[str, Any]], year: int) -> dict[str, dict[date, float]]:
    """Por escenario, la parte de la demanda de la temporada que toca a cada día (lineal dentro del mes)."""
    point = {p["month"]: p for p in curve}
    out: dict[str, dict[date, float]] = {}
    for s in SCENARIOS:
        whole = sum(point[m][s] for m in SEASON_MONTHS)
        shares: dict[date, float] = {}
        for m in SEASON_MONTHS:
            days = calendar.monthrange(year, m)[1]
            for d in range(1, days + 1):
                shares[date(year, m, d)] = point[m][s] / whole / days if whole else 0.0
        out[s] = shares
    return out


def channel_shares(
    history_ch: ChannelHistory, before_year: int
) -> dict[str, dict[str, float]]:
    """SKU base -> parte de sus unidades por canal en su último año con ventas anterior a `before_year`."""
    by_year: dict[str, dict[int, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    for year, sku, channel, units in history_ch:
        if year < before_year and units > 0:
            by_year[sku][year][channel or UNKNOWN_CHANNEL] += units
    out: dict[str, dict[str, float]] = {}
    for sku, years in by_year.items():
        units = years[max(years)]
        total = sum(units.values())
        out[sku] = {c: u / total for c, u in units.items()}
    return out


def _round(v: float) -> float:
    return round(v, 1)


def build_weekly(
    history: list[tuple[int, int, str, int, float]],
    history_ch: ChannelHistory,
    new_channel: dict[str, int],
    daily: list[DailyRow],
    tracked: set[str],
    names: dict[str, str],
    *,
    target_year: int,
    today: date,
    top: int = TOP_SKUS,
) -> dict[str, Any]:
    """Pronóstico semanal por SKU y por canal contra lo vendido. Pura: no toca la base."""
    base = {"target_year": target_year, "method": METHOD}
    prior = [r for r in history if r[0] < target_year]
    if not prior:
        return {**base, "status": "no_history"}

    forecast = build_season_forecast(
        prior, new_channel, {}, target_year=target_year, today=today
    )
    shares = day_shares(forecast["curve"], target_year)
    weeks = season_weeks(target_year)
    n = len(weeks)
    start = date(target_year, SEASON_MONTHS[0], 1)
    end = min(
        today - timedelta(days=1), date(target_year, 12, 31)
    )  # último día con venta completa
    covered = [
        0 if end < w["first"] else (min(end, w["last"]) - w["first"]).days + 1
        for w in weeks
    ]

    def spread(
        demand: float, scenario: str = "base", *, to_date: bool = False
    ) -> list[float]:
        """La demanda repartida en las semanas (o solo en los días que ya pasaron)."""
        sh = shares[scenario]
        out = []
        for w in weeks:
            last = min(w["last"], end) if to_date else w["last"]
            days = max((last - w["first"]).days + 1, 0)
            out.append(
                demand * sum(sh[w["first"] + timedelta(days=i)] for i in range(days))
            )
        return out

    week_of: dict[date, int] = {}
    for i, w in enumerate(weeks):
        for k in range(w["days"]):
            week_of[w["first"] + timedelta(days=k)] = i

    actual_sku: dict[str, list[int]] = defaultdict(lambda: [0] * n)
    actual_ch: dict[str, list[int]] = defaultdict(lambda: [0] * n)
    actual_all = [0] * n
    for day, channel, sku, units in daily:
        if start <= day <= end:
            i = week_of[day]
            actual_sku[sku][i] += units
            actual_ch[channel][i] += units
            actual_all[i] += units

    def seen(per_week: list[int]) -> list[int | None]:
        """Lo vendido por semana; semanas que aún no empiezan quedan en None."""
        return [per_week[i] if covered[i] > 0 else None for i in range(n)]

    rows = {r["sku"]: r for r in forecast["rows"]}
    # ---- por SKU
    sku_rows = []
    for sku in sorted(set(rows) | set(actual_sku)):
        demand = rows[sku]["demand"]["base"] if sku in rows else 0
        exp, exp_td = spread(demand), spread(demand, to_date=True)
        act = seen(actual_sku[sku]) if sku in actual_sku else seen([0] * n)
        total_act = sum(a or 0 for a in act)
        if demand <= 0 and total_act == 0:
            continue
        total_td = sum(exp_td)
        sku_rows.append(
            {
                "sku": sku,
                "name": names.get(sku),
                "expected": [_round(v) for v in exp],
                "expected_to_date": [_round(v) for v in exp_td],
                "actual": act,
                "total_expected": _round(sum(exp)),
                "total_expected_to_date": _round(total_td),
                "total_actual": total_act,
                "ratio": total_act / total_td if total_td > 0 else None,
            }
        )
    sku_rows.sort(key=lambda r: -max(r["total_expected"], r["total_actual"]))

    # ---- por canal: la demanda de cada SKU repartida con su mezcla de canales
    mix = channel_shares(history_ch, target_year)
    channel_demand: dict[str, float] = defaultdict(float)
    for sku, r in rows.items():
        new_part = r["new_channel_units"] * NEW_CHANNEL_FACTOR["base"]
        old_part = max(0.0, r["demand"]["base"] - new_part)
        for channel, share in (mix.get(sku) or {UNKNOWN_CHANNEL: 1.0}).items():
            channel_demand[channel] += old_part * share
        if new_part:
            channel_demand[NEW_CHANNEL] += new_part
    channel_rows = []
    for channel in sorted(set(channel_demand) | set(actual_ch)):
        demand = channel_demand.get(channel, 0.0)
        exp, exp_td = spread(demand), spread(demand, to_date=True)
        is_tracked = channel in tracked
        act = seen(actual_ch[channel] if channel in actual_ch else [0] * n)
        total_act = sum(a or 0 for a in act)
        total_td = sum(exp_td)
        channel_rows.append(
            {
                "channel": channel,
                "tracked": is_tracked,
                "expected": [_round(v) for v in exp],
                "actual": act if is_tracked else [None] * n,
                "total_expected": _round(sum(exp)),
                "total_expected_to_date": _round(total_td),
                "total_actual": total_act if is_tracked else None,
                "ratio": total_act / total_td if is_tracked and total_td > 0 else None,
            }
        )
    channel_rows.sort(key=lambda r: -r["total_expected"])

    # ---- totales por semana (todo el pronóstico, con su banda)
    total_demand = {s: sum(r["demand"][s] for r in rows.values()) for s in SCENARIOS}
    bands = {s: spread(total_demand[s], s) for s in SCENARIOS}
    to_date = spread(total_demand["base"], to_date=True)
    total_seen = seen(actual_all)
    week_rows = [
        {
            "start": w["start"],
            "first": w["first"].isoformat(),
            "last": w["last"].isoformat(),
            "days": w["days"],
            "covered_days": covered[i],
            "expected": {s: _round(bands[s][i]) for s in SCENARIOS},
            "expected_to_date": _round(to_date[i]),
            "actual": total_seen[i],
        }
        for i, w in enumerate(weeks)
    ]
    return {
        **base,
        "status": "ok",
        "as_of": end.isoformat() if end >= start else None,
        "weeks": week_rows,
        "skus": sku_rows[:top],
        "skus_total": len(sku_rows),
        "channels": channel_rows,
        "totals": {
            "expected": _round(total_demand["base"]),
            "expected_to_date": _round(sum(to_date)),
            "actual": sum(actual_all),
        },
    }


async def season_weekly_report(
    session: AsyncSession,
    *,
    target_year: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    target_year = target_year or default_tracking_year(today)
    history = await load_history(session)
    history_ch: ChannelHistory = [
        (int(y), norm_sku(sku), str(ch or UNKNOWN_CHANNEL).lower(), int(u))
        for y, sku, ch, u in (
            await session.execute(
                select(
                    SalesHistory.year,
                    SalesHistory.sku,
                    SalesHistory.channel,
                    func.sum(SalesHistory.units),
                )
                .where(func.upper(SalesHistory.sku).like(f"%{FAMILY}%"))
                .group_by(SalesHistory.year, SalesHistory.sku, SalesHistory.channel)
            )
        ).all()
    ]
    new_channel = await load_new_channel(session, target_year - 1)
    daily: list[DailyRow] = [
        (day, str(channel).lower(), norm_sku(sku), int(units))
        for day, channel, sku, units in (
            await session.execute(
                select(
                    SalesHistoryDaily.day,
                    SalesHistoryDaily.channel,
                    SalesHistoryDaily.sku,
                    func.sum(SalesHistoryDaily.units),
                )
                .where(
                    SalesHistoryDaily.day >= date(target_year, SEASON_MONTHS[0], 1),
                    SalesHistoryDaily.day <= date(target_year, 12, 31),
                    func.upper(SalesHistoryDaily.sku).like(f"%{FAMILY}%"),
                )
                .group_by(
                    SalesHistoryDaily.day,
                    SalesHistoryDaily.channel,
                    SalesHistoryDaily.sku,
                )
            )
        ).all()
    ]
    tracked = {
        str(c).lower()
        for (c,) in (
            await session.execute(select(SalesHistoryDaily.channel).distinct())
        ).all()
    }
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
    return build_weekly(
        history,
        history_ch,
        new_channel,
        daily,
        tracked,
        names,
        target_year=target_year,
        today=today,
    )
