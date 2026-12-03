"""Historial de precios de un producto de TikTok Shop: a cuánto se vendió, cuándo, y qué pasó con las unidades.

Sale de `sales.order_snapshot.items` (una entrada por UNIDAD con `sale_price`, `original_price` y los descuentos del
vendedor y de la plataforma), así que cubre todas las órdenes reales: liquidadas o no. Se excluyen las canceladas, las
sin pagar y las muestras (no fueron una venta), y las unidades de precio $0 (regalos o piezas de paquete), que se
cuentan aparte para no ensuciar los promedios.

Las funciones de cálculo son PURAS (reciben `Unit`s, no la base) para poder probarlas con datos fijos. Lo que se
muestra son hechos: el precio y las unidades de cada fecha. NO se afirma causa y efecto: una subida de ventas tras una
bajada de precio puede ser el precio, una promoción de la plataforma o la temporada.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import time_intel as ti
from app.costs import load_cost_history
from app.models import Account, OrderSnapshot, Product

Basis = Literal["paid", "own"]
PromoFilter = Literal["all", "no_platform", "none"]
NOT_A_SALE = ("CANCELLED", "UNPAID")
DEFAULT_THRESHOLD = 0.03  # un cambio de precio cuenta desde el 3 %
CHANGE_WINDOW_DAYS = 7  # días antes y después de un cambio para ver las unidades por día
MAX_LEVELS = 10


@dataclass(frozen=True)
class Unit:
    """Una unidad vendida."""

    day: date
    sale: float  # precio de venta (lo que cuenta como GMV en Seller Center)
    list_price: float  # precio de lista (sin descuentos)
    seller_discount: float
    platform_discount: float


@dataclass(frozen=True)
class Loaded:
    name: str | None
    units: list[Unit]
    free_units: int  # unidades de $0 que se dejaron fuera
    product_id: int | None
    excluded_by_promo: int = 0  # unidades que el filtro de promociones dejó fuera
    platform_promo_units: int = 0  # unidades con descuento de la plataforma (antes del filtro)
    seller_promo_units: int = 0  # unidades con descuento del vendedor (antes del filtro)
    tax_rate: float | None = None  # impuesto / subtotal de las órdenes del producto (informativo)


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------------------- lectura
async def _rows(
    session: AsyncSession, start: date, end: date, account: str | None
) -> list[tuple[date, list, float, float]]:
    """(fecha, unidades de la orden, impuesto, subtotal) de cada orden real del período."""
    stmt = (
        select(OrderSnapshot.order_date, OrderSnapshot.items, OrderSnapshot.tax, OrderSnapshot.sub_total)
        .join(Account, Account.id == OrderSnapshot.account_id)
        .where(
            OrderSnapshot.order_date >= start,
            OrderSnapshot.order_date <= end,
            OrderSnapshot.is_sample.is_(False),
            OrderSnapshot.status.not_in(NOT_A_SALE),
        )
    )
    if account:
        stmt = stmt.where(Account.name == account)
    return [(day, items or [], _num(tax), _num(sub)) for day, items, tax, sub in (await session.execute(stmt)).all()]


async def load_units(
    session: AsyncSession, sku: str, start: date, end: date, account: str | None,
    basis: Basis = "paid", promo: PromoFilter = "all",
) -> Loaded:
    """Unidades vendidas de un SKU con el precio que pide `basis` y sin las que excluye `promo`.

    El `sale_price` de TikTok ya viene NETO de todos los descuentos (lista − descuento del vendedor − descuento de la
    plataforma) y SIN impuesto (el impuesto va aparte en la orden), así que aquí no hay que restar impuestos:
      * basis="paid": lo que se registró como precio de venta (neto de todo descuento).
      * basis="own":  tu precio, antes del descuento de la plataforma (sale_price + descuento de plataforma = lista −
                      tu descuento). Es el precio que realmente decides; los cupones de TikTok no lo mueven.
    `promo` deja fuera unidades que tuvieron promoción: "no_platform" las que llevaron descuento de la plataforma y
    "none" las que llevaron cualquier descuento (el «precio limpio»).
    """
    units: list[Unit] = []
    free = excluded = platform_promo = seller_promo = 0
    tax_sum = sub_sum = 0.0
    name: str | None = None
    for day, items, tax, sub in await _rows(session, start, end, account):
        counted = False
        for it in items:
            if it.get("seller_sku") != sku:
                continue
            name = name or it.get("product_name")
            sale = _num(it.get("sale_price"))
            if sale <= 0:
                free += 1
                continue
            seller, platform = _num(it.get("seller_discount")), _num(it.get("platform_discount"))
            platform_promo += platform > 0
            seller_promo += seller > 0
            if not counted:  # el impuesto es de la orden: se suma una sola vez aunque traiga varias unidades
                tax_sum, sub_sum, counted = tax_sum + tax, sub_sum + sub, True
            if (promo == "no_platform" and platform > 0) or (promo == "none" and (platform > 0 or seller > 0)):
                excluded += 1
                continue
            price = sale + platform if basis == "own" else sale
            units.append(Unit(day, price, _num(it.get("original_price")), seller, platform))
    product = await session.scalar(select(Product).where(Product.sku == sku))
    return Loaded(
        product.name if product and product.name else name, units, free, product.id if product else None,
        excluded_by_promo=excluded, platform_promo_units=platform_promo, seller_promo_units=seller_promo,
        tax_rate=round(tax_sum / sub_sum, 4) if sub_sum > 0 else None,
    )


async def list_skus(session: AsyncSession, start: date, end: date, account: str | None) -> list[dict[str, Any]]:
    """Productos vendidos en el período, para el selector: unidades y rango de precio de cada uno."""
    acc: dict[str, dict[str, Any]] = {}
    for _day, items, _tax, _sub in await _rows(session, start, end, account):
        for it in items:
            sku, sale = it.get("seller_sku"), _num(it.get("sale_price"))
            if not sku or sale <= 0:
                continue
            a = acc.setdefault(sku, {"sku": sku, "name": it.get("product_name"), "units": 0, "revenue": 0.0, "min": sale, "max": sale})
            a["units"] += 1
            a["revenue"] += sale
            a["min"], a["max"] = min(a["min"], sale), max(a["max"], sale)
    return [
        {
            "sku": a["sku"], "name": a["name"], "units": a["units"], "avg_price": round(a["revenue"] / a["units"], 2),
            "min_price": round(a["min"], 2), "max_price": round(a["max"], 2),
        }
        for a in sorted(acc.values(), key=lambda x: -x["units"])
    ]


# --------------------------------------------------------------------------------------- cálculo (puro)
def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _round(v: float | None, n: int = 2) -> float | None:
    return None if v is None else round(v, n)


def series(units: list[Unit], start: date, end: date, granularity: ti.Granularity) -> list[dict[str, Any]]:
    """Un punto por cubo de tiempo (también los vacíos, con precio nulo): unidades, precio medio, mínimo y máximo."""
    by: dict[date, list[Unit]] = defaultdict(list)
    for u in units:
        by[ti.bucket_start(u.day, granularity)].append(u)
    out: list[dict[str, Any]] = []
    for b in ti.buckets(start, end, granularity):
        us = by.get(b, [])
        sales = [u.sale for u in us]
        lists = [u.list_price for u in us if u.list_price > 0]
        avg, avg_list = _mean(sales), _mean(lists)
        out.append({
            "period": b.isoformat(), "units": len(us),
            "avg_price": _round(avg), "median_price": _round(statistics.median(sales)) if sales else None,
            "min_price": _round(min(sales)) if sales else None, "max_price": _round(max(sales)) if sales else None,
            "list_price": _round(avg_list),
            # Cuánto se descontó en promedio respecto del precio de lista (0 = sin descuento).
            "discount_pct": round(1 - avg / avg_list, 4) if avg is not None and avg_list else None,
            "platform_discount": _round(_mean([u.platform_discount for u in us])),
            "revenue": round(sum(sales), 2),
        })
    return out


def nice_step(prices: list[float], max_levels: int = MAX_LEVELS) -> float:
    """Ancho de nivel de precio: el más chico de una lista «redonda» que deja a lo más `max_levels` niveles."""
    if not prices:
        return 1.0
    spread = max(prices) - min(prices)
    for step in (0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0):
        if spread / step < max_levels:
            return step
    return 100.0


def levels(units: list[Unit], unit_cost: dict[date, float] | None, step: float | None = None) -> dict[str, Any]:
    """Unidades, días, ventas y margen sobre costo por nivel de precio («a qué precio vendimos más y mejor»)."""
    prices = [u.sale for u in units]
    step = step or nice_step(prices)
    groups: dict[float, list[Unit]] = defaultdict(list)
    for u in units:
        groups[math.floor(u.sale / step) * step].append(u)
    total = len(units) or 1
    rows = []
    for low in sorted(groups):
        us = groups[low]
        days = {u.day for u in us}
        avg = sum(u.sale for u in us) / len(us)
        costs = [unit_cost[u.day] for u in us if unit_cost and unit_cost.get(u.day)] if unit_cost else []
        margin = (avg - sum(costs) / len(costs)) / avg if costs and avg > 0 and len(costs) == len(us) else None
        rows.append({
            "low": round(low, 2), "high": round(low + step, 2), "units": len(us), "days": len(days),
            "units_per_day": round(len(us) / len(days), 2), "avg_price": round(avg, 2),
            "revenue": round(sum(u.sale for u in us), 2), "share": round(len(us) / total, 4),
            # Margen sobre el costo del producto, ANTES de comisiones, envío y publicidad.
            "margin_on_cost": _round(margin, 4),
        })

    def best(key: str) -> float | None:
        ranked = [r for r in rows if r[key] is not None]
        return max(ranked, key=lambda r: r[key])["low"] if ranked else None

    return {"step": step, "rows": rows, "best": {k: best(k) for k in ("units", "units_per_day", "revenue", "margin_on_cost")}}


def level_by_bucket(units: list[Unit], start: date, end: date, granularity: ti.Granularity, step: float) -> dict[str, Any]:
    """Mapa de calor: unidades vendidas en cada nivel de precio, período por período."""
    cells: dict[tuple[date, float], int] = defaultdict(int)
    lows: set[float] = set()
    for u in units:
        low = math.floor(u.sale / step) * step
        lows.add(low)
        cells[(ti.bucket_start(u.day, granularity), low)] += 1
    periods = ti.buckets(start, end, granularity)
    return {
        "levels": [round(v, 2) for v in sorted(lows)],
        "periods": [p.isoformat() for p in periods],
        "cells": [{"period": p.isoformat(), "low": round(low, 2), "units": n} for (p, low), n in sorted(cells.items())],
    }


def daily(units: list[Unit]) -> list[dict[str, Any]]:
    """Un punto por día con ventas: precio medio y unidades (para la dispersión precio contra unidades)."""
    by: dict[date, list[float]] = defaultdict(list)
    for u in units:
        by[u.day].append(u.sale)
    return [{"day": d.isoformat(), "units": len(v), "avg_price": round(sum(v) / len(v), 2)} for d, v in sorted(by.items())]


def detect_changes(units: list[Unit], start: date, end: date, threshold: float = DEFAULT_THRESHOLD) -> list[dict[str, Any]]:
    """Cambios de precio: el precio mediano diario sale de su nivel en 2 días vendidos seguidos (así un día raro no cuenta).

    Para cada cambio compara las unidades por día de los 7 días antes y de los 7 días desde la fecha del cambio.
    """
    by: dict[date, list[float]] = defaultdict(list)
    for u in units:
        by[u.day].append(u.sale)
    days = sorted(by)
    med = {d: statistics.median(by[d]) for d in days}
    per_day = {d: len(by[d]) for d in days}
    out: list[dict[str, Any]] = []
    if len(days) < 3:
        return out
    level = med[days[0]]
    i = 1
    while i < len(days) - 1:
        a, b = med[days[i]], med[days[i + 1]]
        first, second = (a - level) / level, (b - level) / level
        if abs(first) >= threshold and abs(second) >= threshold and first * second > 0:
            new = statistics.median([a, b])
            out.append(_change_row(days[i], level, new, per_day, start, end))
            level = new
            i += 2
        else:
            i += 1
    return out


def _window_avg(per_day: dict[date, int], first: date, last: date, start: date, end: date) -> tuple[float | None, int]:
    lo, hi = max(first, start), min(last, end)
    n = (hi - lo).days + 1
    if n <= 0:
        return None, 0
    return sum(v for d, v in per_day.items() if lo <= d <= hi) / n, n


def _change_row(day: date, old: float, new: float, per_day: dict[date, int], start: date, end: date) -> dict[str, Any]:
    before, nb = _window_avg(per_day, day - timedelta(days=CHANGE_WINDOW_DAYS), day - timedelta(days=1), start, end)
    after, na = _window_avg(per_day, day, day + timedelta(days=CHANGE_WINDOW_DAYS - 1), start, end)
    return {
        "date": day.isoformat(), "from_price": round(old, 2), "to_price": round(new, 2),
        "change_pct": round((new - old) / old, 4), "direction": "up" if new > old else "down",
        "units_per_day_before": _round(before), "units_per_day_after": _round(after),
        "days_before": nb, "days_after": na,
        "units_change_pct": round((after - before) / before, 4) if before and after is not None else None,
    }


def pearson(xs: list[float], ys: list[float]) -> float | None:
    """Correlación precio–unidades por día (None si no hay variación en alguno de los dos)."""
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (sx * sy), 3)


def stats(units: list[Unit], free_units: int) -> dict[str, Any]:
    if not units:
        return {"units": 0, "free_units": free_units}
    prices = [u.sale for u in units]
    days = daily(units)
    revenue = sum(prices)
    avg = revenue / len(prices)
    listed = [u for u in units if u.list_price > 0]
    return {
        "units": len(units), "free_units": free_units, "revenue": round(revenue, 2), "days_with_sales": len(days),
        "avg_price": round(avg, 2), "median_price": round(statistics.median(prices), 2),
        "min_price": round(min(prices), 2), "max_price": round(max(prices), 2),
        "volatility": round(statistics.pstdev(prices) / avg, 4) if avg else None,
        "highest_day": max(days, key=lambda d: d["avg_price"]),
        "lowest_day": min(days, key=lambda d: d["avg_price"]),
        "best_day": max(days, key=lambda d: d["units"]),
        "price_units_correlation": pearson([d["avg_price"] for d in days], [float(d["units"]) for d in days]),
        "avg_discount_pct": round(1 - sum(u.sale for u in listed) / sum(u.list_price for u in listed), 4) if listed else None,
    }


async def cost_by_day(session: AsyncSession, product_id: int | None, units: list[Unit]) -> dict[date, float] | None:
    """Costo unitario vigente en cada día con ventas (None si el producto no tiene costo cargado)."""
    if product_id is None:
        return None
    history = await load_cost_history(session)
    if not history.has_cost(product_id):
        return None
    return {d: history.unit_cost(product_id, d) for d in {u.day for u in units}}


async def build(
    session: AsyncSession, sku: str, start: date, end: date, account: str | None, granularity: ti.Granularity,
    step: float | None, threshold: float, basis: Basis = "paid", promo: PromoFilter = "all",
) -> dict[str, Any]:
    loaded = await load_units(session, sku, start, end, account, basis, promo)
    units = loaded.units
    costs = await cost_by_day(session, loaded.product_id, units)
    lv = levels(units, costs, step)
    return {
        "sku": sku, "name": loaded.name, "start": start.isoformat(), "end": end.isoformat(), "granularity": granularity,
        "has_cost": costs is not None,
        # Qué precio se está viendo y cuánto lo tocaron las promociones: el impuesto nunca está en el precio.
        "basis": basis,
        "promo": {
            "filter": promo,
            "excluded_units": loaded.excluded_by_promo,
            "platform_promo_units": loaded.platform_promo_units,
            "seller_promo_units": loaded.seller_promo_units,
            "units_before_filter": len(units) + loaded.excluded_by_promo,
            "tax_rate": loaded.tax_rate,
        },
        "stats": stats(units, loaded.free_units),
        "series": series(units, start, end, granularity),
        "levels": lv,
        "heat": level_by_bucket(units, start, end, granularity, lv["step"]),
        "daily": daily(units),
        "changes": detect_changes(units, start, end, threshold),
        "threshold": threshold,
    }
