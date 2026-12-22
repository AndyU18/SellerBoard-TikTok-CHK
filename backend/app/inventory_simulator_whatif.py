"""¿Qué hubiera pasado con stock ilimitado? Ventas reales de un rango de fechas contra lo que el mercado habría comprado.

No hay historial de existencias, así que los quiebres se infieren de las ventas (ver `inventory_simulator_lost.py`): dentro de
la temporada (Thanksgiving - 60 a + 40 días), una racha de días muy por debajo de lo que la forma de temporada y el ritmo
vecino predicen. Aquí se aplica por producto y se recorta al rango pedido; las unidades que faltaron se valoran con el precio
del rango y se les aplican las tasas históricas de reembolso, comisión y costo del mismo producto:

  sin límite de stock = real + perdido
  devoluciones extra  = venta perdida × reembolsos / venta del producto en el rango
  utilidad extra      = venta perdida - devoluciones - comisiones - costo de las unidades extra (antes de anuncios y fletes)

Vistas: `channel=None` junta todos los canales (el quiebre se infiere sobre las ventas sumadas del producto); con un canal se
infiere solo sobre las ventas de ese canal (un quiebre de Amazon puede no serlo de TikTok).

Límites que la pantalla debe decir: es una inferencia, no un dato; el historial no trae cancelaciones, solo reembolsos, y se
usan como su sustituto; fuera de temporada no se reconstruyen quiebres; sin precio ni elasticidad: es demanda perdida a precio
normal. Funciones puras sobre `HistoryRow`; el cargador las corre fuera del event loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    WINDOW_AFTER,
    WINDOW_BEFORE,
    HistoryRow,
    _season_units,
    build_shape,
    load_history,
    thanksgiving,
)
from app.inventory_simulator_lost import estimate_lost

MAX_RANGE_DAYS: Final = 400
TOP_SKUS: Final = 60
TOP_RUNS: Final = 40


def _rate(part: float, whole: float) -> float:
    return min(max(part / whole, 0.0), 1.0) if whole > 0 else 0.0


def season_years(start: date, end: date) -> list[int]:
    """Temporadas (por año de su Thanksgiving) cuya ventana toca el rango."""
    return [
        y
        for y in range(start.year - 1, end.year + 1)
        if thanksgiving(y) - timedelta(days=WINDOW_BEFORE) <= end
        and thanksgiving(y) + timedelta(days=WINDOW_AFTER) >= start
    ]


def resolve_scope(
    rows: list[HistoryRow], sku: str, channel: str | None
) -> tuple[list[HistoryRow], str | None]:
    """Las filas del producto y canal pedidos y, si no hay ninguna, por qué (código de error). Lo usan también las
    demás herramientas de ventas históricas (picos de ventas)."""
    scope = [
        r
        for r in rows
        if (channel is None or r.channel == channel) and (sku == ALL or r.sku == sku)
    ]
    if scope:
        return scope, None
    if sku != ALL and not any(r.sku == sku for r in rows):
        return scope, "unknown_sku"
    if channel is not None and not any(r.channel == channel for r in rows):
        return scope, "unknown_channel"
    return scope, "no_sales_in_channel"


def analyze(
    rows: list[HistoryRow],
    *,
    start: date,
    end: date,
    sku: str = ALL,
    channel: str | None = None,
) -> dict[str, Any]:
    """Real contra sin límite de stock para el rango [start, end], un producto o todos, un canal o todos."""
    if not rows:
        return {"error": "no_history"}
    last_day = max(r.day for r in rows)
    channels = sorted({r.channel for r in rows})
    family = build_shape(rows)
    scope, scope_error = resolve_scope(rows, sku, channel)
    if not family.get("shape"):
        return {"error": "no_history"}
    if scope_error:
        return {"error": scope_error}
    shape = {int(k): v for k, v in family["shape"].items()}
    end_eff = min(end, last_day)
    if end_eff < start:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    years = season_years(start, end_eff)
    n_days = (end_eff - start).days + 1
    in_season = {
        start + timedelta(days=i)
        for i in range(n_days)
        for y in years
        if thanksgiving(y) - timedelta(days=WINDOW_BEFORE)
        <= start + timedelta(days=i)
        <= thanksgiving(y) + timedelta(days=WINDOW_AFTER)
    }

    by_sku: dict[str, list[HistoryRow]] = defaultdict(list)
    for r in scope:
        by_sku[r.sku].append(r)

    daily: dict[date, dict[str, float]] = {
        start + timedelta(days=i): defaultdict(float) for i in range(n_days)
    }
    sku_rows: list[dict[str, Any]] = []
    runs_out: list[dict[str, Any]] = []
    for name, srows in by_sku.items():
        rng = [r for r in srows if start <= r.day <= end_eff]
        units = float(sum(r.units for r in rng))
        sales = sum(r.sales for r in rng)
        refunds = sum(abs(r.refunds) for r in rng)
        fees = sum(abs(r.fees) for r in rng)
        cogs = sum(abs(r.cogs) for r in rng)
        for r in rng:
            d = daily[r.day]
            d["units"] += r.units
            d["sales"] += r.sales
            d["refunds"] += abs(r.refunds)
        lost_by_day: dict[date, float] = defaultdict(float)
        runs: list[dict[str, Any]] = []
        for y in years:
            t = thanksgiving(y)
            last_off = min(WINDOW_AFTER, (last_day - t).days)
            if last_off < -WINDOW_BEFORE:
                continue
            res = estimate_lost(
                _season_units(srows, y), shape, last_off, t, with_daily=True
            )
            for run in res["runs"]:
                inside = {
                    t + timedelta(days=k): v
                    for k, v in run["daily"].items()
                    if start <= t + timedelta(days=k) <= end_eff
                }
                if not inside:
                    continue
                for d, v in inside.items():
                    lost_by_day[d] += v
                runs.append(
                    {
                        "sku": name,
                        "start": min(inside).isoformat(),
                        "end": max(inside).isoformat(),
                        "days": len(inside),
                        "lost_units": sum(inside.values()),
                    }
                )
        lost = sum(lost_by_day.values())
        # precio y tasas del propio producto en el rango; sin ventas en el rango, las de todo su historial en el alcance
        ref = rng if units > 0 else srows
        r_units = float(sum(r.units for r in ref)) or 1.0
        r_sales = sum(r.sales for r in ref)
        price = r_sales / r_units
        refund_rate = _rate(sum(abs(r.refunds) for r in ref), r_sales)
        fee_rate = _rate(sum(abs(r.fees) for r in ref), r_sales)
        unit_cogs = sum(abs(r.cogs) for r in ref) / r_units
        lost_rev = lost * price
        extra_returns = lost_rev * refund_rate
        extra_fees = lost_rev * fee_rate
        extra_profit = lost_rev - extra_returns - extra_fees - lost * unit_cogs
        for d, v in lost_by_day.items():
            daily[d]["lost_units"] += v
            daily[d]["lost_revenue"] += v * price
            daily[d]["lost_returns"] += v * price * refund_rate
        for run in runs:
            run["lost_revenue"] = run["lost_units"] * price
        runs_out.extend(runs)
        if units > 0 or lost > 0:
            sku_rows.append(
                {
                    "sku": name,
                    "units": units,
                    "sales": sales,
                    "refunds": refunds,
                    "fees": fees,
                    "cogs": cogs,
                    "price": price,
                    "lost_units": lost,
                    "lost_revenue": lost_rev,
                    "lost_days": len(lost_by_day),
                    "lost_share": lost / (units + lost) if units + lost > 0 else 0.0,
                    "extra_returns": extra_returns,
                    "extra_fees": extra_fees,
                    "extra_profit": extra_profit,
                    "stockouts": len(runs),
                }
            )

    def total(key: str) -> float:
        return float(sum(r[key] for r in sku_rows))

    units, sales = total("units"), total("sales")
    lost_units, lost_rev = total("lost_units"), total("lost_revenue")
    refunds, extra_returns = total("refunds"), total("extra_returns")
    sku_rows.sort(key=lambda r: (-r["lost_revenue"], -r["units"]))
    runs_out.sort(key=lambda r: -r["lost_units"])
    series = []
    for d in sorted(daily):
        x = daily[d]
        series.append(
            {
                "date": d.isoformat(),
                "units": x["units"],
                "lost_units": x["lost_units"],
                "sales": x["sales"],
                "lost_revenue": x["lost_revenue"],
                "refunds": x["refunds"],
                "lost_returns": x["lost_returns"],
                "in_season": d in in_season,
            }
        )
    return {
        "params": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "end_effective": end_eff.isoformat(),
            "last_day": last_day.isoformat(),
            "sku": sku,
            "channel": channel,
            "channels": channels,
            "range_days": n_days,
            "season_days": len(in_season),
            "seasons": years,
        },
        "summary": {
            "units": units,
            "sales": sales,
            "refunds": refunds,
            "fees": total("fees"),
            "lost_units": lost_units,
            "lost_revenue": lost_rev,
            "lost_share": lost_units / (units + lost_units)
            if units + lost_units > 0
            else 0.0,
            "unlimited_units": units + lost_units,
            "unlimited_sales": sales + lost_rev,
            "uplift_units": lost_units / units if units > 0 else None,
            "extra_returns": extra_returns,
            "unlimited_refunds": refunds + extra_returns,
            "refund_rate": _rate(refunds, sales),
            "extra_fees": total("extra_fees"),
            "extra_profit": total("extra_profit"),
            "lost_days": max((r["lost_days"] for r in sku_rows), default=0),
            "skus_with_stockout": sum(1 for r in sku_rows if r["lost_units"] > 0),
            "skus_total": len(sku_rows),
        },
        "series": series,
        "skus": sku_rows[:TOP_SKUS],
        "runs": runs_out[:TOP_RUNS],
    }


async def whatif_report(
    session: AsyncSession,
    *,
    start: date,
    end: date,
    sku: str = ALL,
    channel: str | None = None,
) -> dict[str, Any]:
    """Carga el historial y calcula fuera del event loop (solo lectura)."""
    rows, _ = await load_history(session)
    return await asyncio.to_thread(
        analyze, rows, start=start, end=end, sku=sku, channel=channel
    )
