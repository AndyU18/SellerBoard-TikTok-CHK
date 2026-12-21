"""Elasticidad de precio propia de un producto o canal, medida con su historial diario (ver inventory_simulator.py).

Antes el simulador usaba una sola elasticidad (la medida en TikTok, frágil). Aquí se mide con las ventas de cada
alcance (producto x canal, o el canal, o la marca) y se mezcla con la elasticidad típica según cuánta información
trae el dato (contracción bayesiana): con poca variación de precio o pocas semanas, gana la típica; con mucha, el dato.

Modelo: por semana completa dentro de la ventana de temporada, ln(unidades / masa de la forma de temporada) contra
ln(precio medio), con un efecto fijo por temporada (cada año tiene su nivel). La forma de temporada ya explica el
Black Friday y los picos; lo que queda es cuánto se desvía la venta cuando el precio se desvía. Solo lectura, sin
dependencias del motor: recibe la forma y el ancla (Thanksgiving) como argumentos.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

from app.price_elasticity import ols

PRIOR_SD = 0.7  # desviación de la elasticidad típica: qué tan lejos puede estar la de un producto concreto
MIN_WEEKS = 8
MIN_PRICE_SPREAD = 0.02  # desviación estándar de ln(precio) dentro de cada temporada
MIN_WEEK_UNITS = 5
ELASTICITY_RANGE = (-4.0, -0.5)
OWN_WEIGHT = 0.5  # peso del dato a partir del cual la elasticidad se llama "propia"
BLEND_WEIGHT = 0.1  # por debajo de esto el dato casi no cuenta: se usa la típica


def _season_year(day: date) -> int:
    return day.year if day.month >= 2 else day.year - 1


def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())


def weekly_points(
    rows: Iterable[Any],
    shape: dict[str, float],
    anchor: Callable[[int], date],
) -> list[tuple[int, float, float]]:
    """(temporada, ln precio, ln de unidades por masa de la forma) de cada semana completa de la ventana."""
    mass = {int(k): v for k, v in shape.items()}
    units: dict[tuple[int, date], float] = defaultdict(float)
    sales: dict[tuple[int, date], float] = defaultdict(float)
    days: dict[tuple[int, date], set[date]] = defaultdict(set)
    last = date.min
    for r in rows:
        last = max(last, r.day)
        sy = _season_year(r.day)
        if (r.day - anchor(sy)).days in mass:
            key = (sy, _week(r.day))
            units[key] += r.units
            sales[key] += r.sales
            days[key].add(r.day)
    out = []
    for key, u in units.items():
        sy, monday = key
        week = [monday + timedelta(days=i) for i in range(7)]
        weight = sum(mass.get((d - anchor(sy)).days, 0.0) for d in week)
        # solo semanas completas, con datos de los 7 días, ventas y masa de temporada
        if (
            len(days[key]) < 7
            or week[-1] > last
            or weight <= 0
            or u < MIN_WEEK_UNITS
            or sales[key] <= 0
        ):
            continue
        out.append((sy, math.log(sales[key] / u), math.log(u / weight)))
    return out


def fit_elasticity(
    rows: Iterable[Any],
    shape: dict[str, float],
    anchor: Callable[[int], date],
    prior: float,
) -> dict[str, Any]:
    """Elasticidad medida y mezclada con la típica `prior`. Siempre devuelve un valor usable y de dónde sale.

    `source`: "own" (manda el dato), "blend" (mezcla) o "typical" (no hay información suficiente)."""
    base = {
        "value": prior,
        "raw": None,
        "se": None,
        "weeks": 0,
        "weight": 0.0,
        "source": "typical",
        "prior": prior,
    }
    pts = weekly_points(rows, shape, anchor)
    base["weeks"] = len(pts)
    if len(pts) < MIN_WEEKS:
        return base
    by_year: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for sy, x, y in pts:
        by_year[sy].append((x, y))
    xs: list[float] = []
    ys: list[float] = []
    for (
        items
    ) in by_year.values():  # efecto fijo por temporada: se resta la media de cada año
        if len(items) < 2:
            continue
        mx = sum(x for x, _ in items) / len(items)
        my = sum(y for _, y in items) / len(items)
        xs += [x - mx for x, _ in items]
        ys += [y - my for _, y in items]
    spread = math.sqrt(sum(x * x for x in xs) / len(xs)) if xs else 0.0
    if len(xs) < MIN_WEEKS or spread < MIN_PRICE_SPREAD:
        return base
    fit = ols([[x] for x in xs], ys, intercept=False, extra_dof=len(by_year))
    if not fit or not fit["se"][0] or fit["se"][0] <= 0:
        return base
    raw, se = fit["beta"][0], fit["se"][0]
    w_data, w_prior = 1 / se**2, 1 / PRIOR_SD**2
    weight = w_data / (w_data + w_prior)
    value = (raw * w_data + prior * w_prior) / (w_data + w_prior)
    value = min(max(value, ELASTICITY_RANGE[0]), ELASTICITY_RANGE[1])
    source = (
        "own"
        if weight >= OWN_WEIGHT
        else "blend"
        if weight >= BLEND_WEIGHT
        else "typical"
    )
    return {
        **base,
        "value": value if source != "typical" else prior,
        "raw": raw,
        "se": se,
        "weight": weight,
        "source": source,
    }
