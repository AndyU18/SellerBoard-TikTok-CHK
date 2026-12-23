"""Simulador base: el estado de resultados de un rango con el precio, el costo y el volumen cambiados a mano.

Es el escenario determinista que arma el equipo en una hoja (qué pasa si vendo más, a otro precio o con otro costo), sobre el
historial diario de ventas (`HistoryRow`) de un producto o de toda la marca, en un canal o en todos. Sin simulaciones: cada
cifra sale de una fórmula que se puede seguir a mano.

    venta       = precio × unidades
    reembolsos  = tasa de reembolso × venta          (la tasa del rango)
    comisiones  = tasa de comisiones y fletes × venta (la tasa del rango)
    costo       = costo por unidad × unidades
    utilidad    = venta - reembolsos - comisiones - costo   (antes de anuncios y almacenaje)

Con el precio cambiado en `p`, el volumen en `v`, el costo por unidad en `c` y la elasticidad `e`:

    unidades_nuevas = unidades × (1 + v) × (1 + p)^e        (e = 0: el volumen solo cambia por `v`)
    precio_nuevo    = precio × (1 + p)
    costo_unit_nuevo = costo_unit × (1 + c)

También da el volumen que habría que vender para quedar con la misma utilidad (punto de equilibrio) y una tabla precio ×
volumen. Límites que la pantalla debe decir: las unidades son de las filas de venta (no restan reembolsos); el costo faltante
de un producto cuenta cero (su utilidad sale inflada); las comisiones se tratan como porcentaje de la venta, aunque el flete
de Amazon es por unidad. Funciones puras sobre `HistoryRow`; el cargador las corre fuera del event loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import ALL, HistoryRow, load_history
from app.inventory_simulator_history import MAX_RANGE_DAYS
from app.inventory_simulator_peaks import DEFAULT_RANGE_DAYS
from app.inventory_simulator_whatif import resolve_scope

TOP_PRODUCTS: Final = 25
PRICE_GRID: Final = (-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3)
VOLUME_GRID: Final = (-0.4, -0.2, 0.0, 0.2, 0.4)
# límites de lo que se puede mover a mano (los valida también la API)
PRICE_MIN: Final = -0.9
VOLUME_MIN: Final = -0.95
COST_MIN: Final = -0.9


class _Acc:
    """Sumas de un grupo de filas (un producto, un canal o todo el rango)."""

    __slots__ = ("cogs", "fees", "no_cost_units", "refunds", "sales", "units")

    def __init__(self) -> None:
        self.units = 0.0
        self.sales = 0.0
        self.refunds = 0.0
        self.fees = 0.0
        self.cogs = 0.0
        self.no_cost_units = 0.0  # unidades vendidas sin costo cargado

    def add(self, r: HistoryRow) -> None:
        self.units += r.units
        self.sales += r.sales
        self.refunds += abs(r.refunds)
        self.fees += abs(r.fees)
        self.cogs += abs(r.cogs)
        if r.units > 0 and r.cogs == 0:
            self.no_cost_units += r.units


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole > 0 else None


def _line(a: _Acc) -> dict[str, float | None]:
    """El estado de resultados de un grupo: lo que se mueve (unidades y dinero) y lo que sale de ello."""
    profit = a.sales - a.refunds - a.fees - a.cogs
    return {
        "units": a.units,
        "sales": a.sales,
        "refunds": a.refunds,
        "fees": a.fees,
        "cogs": a.cogs,
        "profit": profit,
        "price": _ratio(a.sales, a.units),
        "unit_cost": _ratio(a.cogs, a.units),
        "margin": _ratio(profit, a.sales),
    }


def scenario(
    a: _Acc, *, price: float, volume: float, cost: float, elasticity: float
) -> dict[str, float | None]:
    """El mismo grupo con el precio, el volumen y el costo por unidad cambiados (fracciones: 0.1 = +10 %)."""
    price_f = 1.0 + price
    vol_f = (1.0 + volume) * price_f**elasticity
    scaled = _Acc()
    scaled.units = a.units * vol_f
    scaled.sales = a.sales * price_f * vol_f
    scaled.refunds = a.refunds * price_f * vol_f
    scaled.fees = a.fees * price_f * vol_f
    scaled.cogs = a.cogs * (1.0 + cost) * vol_f
    return _line(scaled)


def breakeven_volume(a: _Acc, *, price: float, cost: float) -> float | None:
    """Cambio de volumen (fracción) que deja la utilidad igual a la de antes con ese precio y costo; None si cada unidad
    ya no deja utilidad (ningún volumen la compensa) o no hay utilidad base."""
    base = a.sales - a.refunds - a.fees - a.cogs
    price_f = 1.0 + price
    per_volume = (a.sales - a.refunds - a.fees) * price_f - a.cogs * (1.0 + cost)
    if a.units <= 0 or per_volume <= 0 or base <= 0:
        return None
    return base / per_volume - 1.0


def _delta(
    base: dict[str, float | None], scen: dict[str, float | None]
) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for key in ("units", "sales", "refunds", "fees", "cogs", "profit"):
        b, s = base[key] or 0.0, scen[key] or 0.0
        out[key] = s - b
        out[f"{key}_pct"] = (s - b) / abs(b) if b else None
    return out


def _grid(a: _Acc, *, cost: float, elasticity: float) -> list[dict[str, Any]]:
    """Cambio de la utilidad (en dinero) para cada precio × volumen de la tabla."""
    base_profit = a.sales - a.refunds - a.fees - a.cogs
    cells = []
    for p in PRICE_GRID:
        for v in VOLUME_GRID:
            s = scenario(a, price=p, volume=v, cost=cost, elasticity=elasticity)
            cells.append(
                {
                    "price": p,
                    "volume": v,
                    "profit": s["profit"],
                    "delta": (s["profit"] or 0.0) - base_profit,
                }
            )
    return cells


def analyze(
    rows: list[HistoryRow],
    *,
    start: date | None = None,
    end: date | None = None,
    sku: str = ALL,
    channel: str | None = None,
    price: float = 0.0,
    volume: float = 0.0,
    cost: float = 0.0,
    elasticity: float = 0.0,
    top: int = TOP_PRODUCTS,
) -> dict[str, Any]:
    """Resultado del rango [start, end] (omitido: el último año de historia) y del escenario con los cambios dados."""
    if not rows:
        return {"error": "no_history"}
    scope, scope_error = resolve_scope(rows, sku, channel)
    if scope_error:
        return {"error": scope_error}
    if start and end and start > end:
        return {"error": "bad_range"}
    first_day, last_day = min(r.day for r in scope), max(r.day for r in scope)
    end_eff = min(end or last_day, last_day)
    begin = max(start or (end_eff - timedelta(days=DEFAULT_RANGE_DAYS - 1)), first_day)
    in_range = [r for r in scope if begin <= r.day <= end_eff]
    if end_eff < begin or not in_range:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    n_days = (end_eff - begin).days + 1
    if n_days > MAX_RANGE_DAYS:
        return {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}

    total = _Acc()
    by_sku: dict[str, _Acc] = defaultdict(_Acc)
    by_channel: dict[str, _Acc] = defaultdict(_Acc)
    for r in in_range:
        total.add(r)
        by_sku[r.sku].add(r)
        by_channel[r.channel].add(r)

    def group(name_key: str, name: str, acc: _Acc) -> dict[str, Any]:
        base = _line(acc)
        scen = scenario(
            acc, price=price, volume=volume, cost=cost, elasticity=elasticity
        )
        return {
            name_key: name,
            "base": base,
            "scenario": scen,
            "delta_profit": (scen["profit"] or 0.0) - (base["profit"] or 0.0),
            "share": _ratio(acc.sales, total.sales),
        }

    products = [
        group("sku", n, a)
        for n, a in sorted(by_sku.items(), key=lambda kv: -kv[1].sales)
    ]
    channels = (
        [
            group("channel", n, a)
            for n, a in sorted(by_channel.items(), key=lambda kv: -kv[1].sales)
        ]
        if channel is None
        else []
    )
    base_line = _line(total)
    scen_line = scenario(
        total, price=price, volume=volume, cost=cost, elasticity=elasticity
    )
    return {
        "start": begin.isoformat(),
        "end": end_eff.isoformat(),
        "days": n_days,
        "last_day": last_day.isoformat(),
        "sku": sku,
        "channel": channel,
        "inputs": {
            "price": price,
            "volume": volume,
            "cost": cost,
            "elasticity": elasticity,
            "volume_effective": (1.0 + volume) * (1.0 + price) ** elasticity - 1.0,
        },
        "base": base_line,
        "scenario": scen_line,
        "delta": _delta(base_line, scen_line),
        "breakeven_volume": breakeven_volume(total, price=price, cost=cost),
        "no_cost_share": _ratio(total.no_cost_units, total.units),
        "products": products[:top],
        "products_rest": len(products[top:]),
        "channels": channels,
        "grid": _grid(total, cost=cost, elasticity=elasticity),
        "price_grid": list(PRICE_GRID),
        "volume_grid": list(VOLUME_GRID),
    }


async def base_report(session: AsyncSession, **kwargs: Any) -> dict[str, Any]:
    """Carga el historial y calcula fuera del event loop (solo lectura)."""
    rows, _ = await load_history(session)
    return await asyncio.to_thread(analyze, rows, **kwargs)
