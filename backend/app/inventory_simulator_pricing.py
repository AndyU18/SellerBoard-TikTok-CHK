"""¿Cuánto hubiera vendido a otro precio? Precio z y precio óptimo, sobre lo ocurrido y para el próximo lote.

Dos análisis, cada uno con su vista general (mezcla de canales) y una por canal:

  1. Contrafactual histórico (`analyze`): las ventas reales de un rango (un producto o todos, un canal o todos) rehechas a
     otro precio con una elasticidad constante: unidades x (precio nuevo / precio real) ^ e. El precio nuevo es un precio
     fijo z (solo con un producto) o un cambio en % sobre el precio real de cada día. Las ventas, reembolsos y comisiones
     siguen a la venta y el costo a las unidades:

         utilidad = venta - reembolsos - comisiones - costo de las unidades   (antes de anuncios y fletes)

     La curva de precios (de -40 % a +40 %) da el precio que más utilidad deja, el que más vende y, por producto y por canal,
     el cambio que le convendría a cada uno. La elasticidad es la del alcance (`fit_elasticity`, mezclada con la típica) y
     cada resultado trae su rango con elasticidad más y menos fuerte (± su error estándar, o la dispersión de la típica).

  2. Barrido de precio para el próximo lote (`sweep`): con el lote, los anuncios y los supuestos calibrados fijos, corre
     las mismas simulaciones del simulador (`_run` + `evaluate`) a una rejilla de precios y a los precios z que se pidan, y da
     unidades vendidas, demanda, utilidad (promedio y escenario malo) y probabilidades de perder y de agotarse.

Límites que la pantalla debe decir: la elasticidad es una estimación (con poca variación de precio manda la típica); fuera
del rango de precios que el historial ya vio, la curva es una extrapolación; si el producto es inelástico (|e| < 1) la
utilidad sigue subiendo con el precio y el "óptimo" cae en el borde de la rejilla, no es un máximo; los anuncios no se
incluyen en el contrafactual (el historial diario no los trae por producto); el costo faltante de un producto se cuenta cero.
El módulo devuelve números y códigos; el texto en español o inglés lo arma el cliente. Funciones puras; el cargador las
corre fuera del event loop. Solo lectura.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    DEFAULT_PRICE_ELASTICITY,
    HistoryRow,
    SimParams,
    _sellout_dates,
    build_shape,
    load_history,
    season_year_for,
    thanksgiving,
)
from app.inventory_simulator_channels import prepare_run
from app.inventory_simulator_elasticity import (
    ELASTICITY_RANGE,
    PRIOR_SD,
    fit_elasticity,
)
from app.inventory_simulator_peaks import DEFAULT_RANGE_DAYS, MAX_RANGE_DAYS
from app.inventory_simulator_plans import _evaluate, _std
from app.inventory_simulator_whatif import resolve_scope

MAX_SCENARIOS: Final = 6
DEFAULT_CHANGES: Final = (-0.20, -0.10, 0.10, 0.20)
CURVE_STEP: Final = 0.05
CURVE_LIMIT: Final = 0.40  # la curva va de -40 % a +40 % sobre el precio real
PLAIN_GAIN: Final = (
    0.02  # una ganancia menor a 2 % de la utilidad real se llama "plana"
)
PRICE_RATIO_LIMITS: Final = (
    0.2,
    5.0,
)  # un precio z fuera de 0.2x - 5x del precio real no es creíble
TOP_SKUS: Final = 25
OBSERVED_TAILS: Final = (
    0.05,
    0.95,
)  # el rango de precios "ya visto" ignora los extremos
SWEEP_MULTS: Final = tuple(
    0.60 + 0.05 * i for i in range(19)
)  # 0.60x .. 1.50x del precio base
SWEEP_MERGE: Final = (
    0.005  # un precio z a menos de 0.5 % de uno de la rejilla se funde con él
)
MAX_SWEEP_PRICES: Final = 6
MANUAL_E_RANGE: Final = (-6.0, -0.1)

# (producto, canal, unidades, venta, reembolsos, comisiones, costo, precio realizado)
_Row = tuple[str, str, float, float, float, float, float, float]
_ZERO = {"units": 0.0, "sales": 0.0, "refunds": 0.0, "fees": 0.0, "cogs": 0.0}


def _model_rows(rows: list[HistoryRow]) -> list[_Row]:
    """Filas con unidades y venta positivas (las únicas con precio realizado); el resto no se reescribe."""
    return [
        (
            r.sku,
            r.channel,
            float(r.units),
            r.sales,
            abs(r.refunds),
            abs(r.fees),
            abs(r.cogs),
            r.sales / r.units,
        )
        for r in rows
        if r.units > 0 and r.sales > 0
    ]


def elasticity_for(
    rows: list[HistoryRow],
    scope: list[HistoryRow],
    sku: str,
    override: float | None = None,
) -> dict[str, Any]:
    """Elasticidad del alcance (como en la calibración del simulador) y el rango para los resultados ±.

    `source`: own / blend / typical (de `fit_elasticity`) o "manual" si la fijó el usuario. Si el producto no tiene datos
    suficientes se usa la del conjunto de la marca (`level` = "family")."""
    if override is not None:
        fit: dict[str, Any] = {
            "value": override,
            "raw": None,
            "se": None,
            "weeks": 0,
            "weight": 0.0,
            "source": "manual",
            "prior": DEFAULT_PRICE_ELASTICITY,
            "level": "manual",
        }
    else:
        family = build_shape(rows)
        shape = {int(k): v for k, v in (family.get("shape") or {}).items()}
        fit = {
            **fit_elasticity(scope, shape, thanksgiving, DEFAULT_PRICE_ELASTICITY),
            "level": "scope",
        }
        if fit["source"] == "typical" and sku != ALL:
            wider = fit_elasticity(rows, shape, thanksgiving, DEFAULT_PRICE_ELASTICITY)
            if wider["source"] != "typical":
                fit = {**wider, "level": "family"}
    value = fit["value"]
    band = fit["se"] if fit.get("se") else PRIOR_SD
    lo_limit, hi_limit = ELASTICITY_RANGE if override is None else MANUAL_E_RANGE
    return {
        **fit,
        "low": max(value - band, lo_limit),  # más elástica: el precio pesa más
        "high": min(value + band, hi_limit),  # menos elástica: el precio pesa menos
    }


def _totals(
    rows: list[_Row], e: float, price_of: Callable[[float], float]
) -> dict[str, float]:
    """Totales si cada fila se hubiera vendido a `price_of(precio real)` con elasticidad `e`.

    Unidades y costo siguen al factor (nuevo / real)^e; la venta es unidades x precio nuevo; reembolsos y comisiones
    siguen a la venta."""
    out = dict(_ZERO)
    for _, _, units, sales, refunds, fees, cogs, price in rows:
        new = price_of(price)
        f = (new / price) ** e
        u = units * f
        s = u * new
        k = s / sales
        out["units"] += u
        out["sales"] += s
        out["refunds"] += refunds * k
        out["fees"] += fees * k
        out["cogs"] += cogs * f
    return out


def _profit(t: dict[str, float]) -> float:
    return t["sales"] - t["refunds"] - t["fees"] - t["cogs"]


def _point(
    rows: list[_Row],
    elasticity: dict[str, Any],
    price_of: Callable[[float], float],
    actual: dict[str, float],
) -> dict[str, Any]:
    """Resultado de un precio: totales con la elasticidad central y rango de unidades y utilidad con la más y menos fuerte."""
    central = _totals(rows, elasticity["value"], price_of)
    strong = _totals(rows, elasticity["low"], price_of)
    weak = _totals(rows, elasticity["high"], price_of)
    profit, base = _profit(central), _profit(actual)
    return {
        "price": central["sales"] / central["units"] if central["units"] > 0 else None,
        "units": central["units"],
        "sales": central["sales"],
        "refunds": central["refunds"],
        "fees": central["fees"],
        "cogs": central["cogs"],
        "profit": profit,
        "margin": profit / central["sales"] if central["sales"] > 0 else None,
        "d_units": central["units"] - actual["units"],
        "d_sales": central["sales"] - actual["sales"],
        "d_profit": profit - base,
        "range": {
            "units": sorted([strong["units"], weak["units"]]),
            "profit": sorted([_profit(strong), _profit(weak)]),
        },
    }


def _curve_changes() -> list[float]:
    n = round(CURVE_LIMIT / CURVE_STEP)
    return [round(i * CURVE_STEP, 4) for i in range(-n, n + 1)]


def _best(
    rows: list[_Row], e: float, actual_profit: float, key: str = "profit"
) -> dict[str, Any]:
    """El cambio de precio de la rejilla que más `key` deja, y si es un máximo de verdad o cae en el borde."""
    grid = _curve_changes()
    scored = []
    for c in grid:
        t = _totals(rows, e, lambda p, c=c: p * (1 + c))
        scored.append((_profit(t) if key == "profit" else t["sales"], c, t))
    top_value, change, t = max(scored, key=lambda x: (x[0], -abs(x[1])))
    reference = actual_profit if key == "profit" else sum(r[3] for r in rows)
    at_edge = change in (grid[0], grid[-1])
    return {
        "change": change,
        "at_edge": at_edge,
        "plain": abs(top_value - reference) < PLAIN_GAIN * max(abs(reference), 1.0),
        "price": t["sales"] / t["units"] if t["units"] > 0 else None,
        "units": t["units"],
        "sales": t["sales"],
        "profit": _profit(t),
        "d_profit": _profit(t) - actual_profit,
    }


def _group(
    rows: list[_Row],
    index: int,
    e: float,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """El cambio de precio que más utilidad le deja a cada producto (index 0) o canal (index 1), de mayor a menor venta."""
    groups: dict[str, list[_Row]] = {}
    for r in rows:
        groups.setdefault(r[index], []).append(r)
    out = []
    for name, part in groups.items():
        actual = _totals(part, e, lambda p: p)
        profit = _profit(actual)
        best = _best(part, e, profit)
        out.append(
            {
                "name": name,
                "units": actual["units"],
                "sales": actual["sales"],
                "profit": profit,
                "avg_price": actual["sales"] / actual["units"],
                "best": best,
            }
        )
    out.sort(key=lambda g: -g["sales"])
    return out[:limit] if limit else out


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(int(q * len(s)), len(s) - 1)]


def analyze(
    rows: list[HistoryRow],
    *,
    start: date | None = None,
    end: date | None = None,
    sku: str = ALL,
    channel: str | None = None,
    scenarios: list[dict[str, float]] | None = None,
    elasticity: float | None = None,
) -> dict[str, Any]:
    """Lo vendido en [start, end] (omitido: el último año de historia) rehecho a cada escenario y la curva de precios.

    Cada escenario es `{"price": z}` (precio fijo, solo con un producto) o `{"change": c}` (cambio sobre el precio real
    de cada día, p. ej. 0.10 = +10 %). Sin escenarios se usan -20 %, -10 %, +10 % y +20 %."""
    if not rows:
        return {"error": "no_history"}
    scope, scope_error = resolve_scope(rows, sku, channel)
    if scope_error:
        return {"error": scope_error}
    first_day, last_day = min(r.day for r in scope), max(r.day for r in scope)
    end_eff = min(end or last_day, last_day)
    begin = start or max(first_day, end_eff - timedelta(days=DEFAULT_RANGE_DAYS - 1))
    if begin > (end or last_day):
        return {"error": "bad_range"}
    in_range = [r for r in scope if begin <= r.day <= end_eff]
    if end_eff < begin or not in_range:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}
    if (end_eff - begin).days + 1 > MAX_RANGE_DAYS:
        return {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}
    model = _model_rows(in_range)
    if not model:
        return {"error": "no_data_in_range", "last_day": last_day.isoformat()}

    wanted = scenarios or [{"change": c} for c in DEFAULT_CHANGES]
    if any("price" in s for s in wanted) and sku == ALL:
        return {"error": "price_needs_sku"}

    elast = elasticity_for(rows, scope, sku, elasticity)
    e = elast["value"]
    actual = _totals(model, e, lambda p: p)
    actual_profit = _profit(actual)
    avg_price = actual["sales"] / actual["units"]
    # el precio de cada fila contra el medio de su producto y canal (mezclar productos no parece un cambio de precio)
    totals: dict[tuple[str, str], list[float]] = {}
    for r in model:
        acc = totals.setdefault((r[0], r[1]), [0.0, 0.0])
        acc[0] += r[3]
        acc[1] += r[2]
    ratios = [r[7] * totals[(r[0], r[1])][1] / totals[(r[0], r[1])][0] for r in model]
    observed = {
        "low": _percentile(ratios, OBSERVED_TAILS[0]) - 1,
        "high": _percentile(ratios, OBSERVED_TAILS[1]) - 1,
    }
    sales_total = sum(r[3] for r in model)
    cogs_missing = sum(r[3] for r in model if r[6] <= 0) / sales_total

    results = []
    for s in wanted:
        if "price" in s:
            z = float(s["price"])
            if not PRICE_RATIO_LIMITS[0] <= z / avg_price <= PRICE_RATIO_LIMITS[1]:
                return {"error": "price_out_of_range"}
            point = _point(model, elast, lambda _p, z=z: z, actual)
            change = z / avg_price - 1
            results.append({"kind": "price", "value": z, "change": change, **point})
        else:
            c = float(s["change"])
            point = _point(model, elast, lambda p, c=c: p * (1 + c), actual)
            results.append({"kind": "change", "value": c, "change": c, **point})
        results[-1]["extrapolated"] = not (
            observed["low"] - 1e-9 <= results[-1]["change"] <= observed["high"] + 1e-9
        )

    curve = []
    for c in _curve_changes():
        pt = _point(model, elast, lambda p, c=c: p * (1 + c), actual)
        curve.append(
            {
                "change": c,
                "price": pt["price"],
                "units": pt["units"],
                "sales": pt["sales"],
                "profit": pt["profit"],
                "profit_range": pt["range"]["profit"],
                "units_range": pt["range"]["units"],
            }
        )
    best_profit = _best(model, e, actual_profit)
    best_sales = _best(model, e, actual_profit, "sales")
    sensitivity = {
        "strong": _best(model, elast["low"], actual_profit)["change"],
        "weak": _best(model, elast["high"], actual_profit)["change"],
    }
    detail = sku == ALL
    return {
        "params": {
            "start": begin.isoformat(),
            "end": (end or last_day).isoformat(),
            "end_effective": end_eff.isoformat(),
            "first_day": first_day.isoformat(),
            "last_day": last_day.isoformat(),
            "sku": sku,
            "channel": channel,
            "channels": sorted({r.channel for r in rows}),
            "rows_used": len(model),
            "rows_skipped": len(in_range) - len(model),
        },
        "elasticity": elast,
        "actual": {
            **actual,
            "profit": actual_profit,
            "margin": actual_profit / actual["sales"],
            "avg_price": avg_price,
        },
        "observed": observed,
        "cogs_missing_share": cogs_missing,
        "scenarios": results,
        "curve": curve,
        "best": {
            "profit": best_profit,
            "sales": best_sales,
            "sensitivity": sensitivity,
        },
        "skus": _group(model, 0, e, limit=TOP_SKUS) if detail else [],
        "channels": _group(model, 1, e) if channel is None else [],
    }


async def pricing_report(
    session: AsyncSession,
    *,
    start: date | None,
    end: date | None,
    sku: str,
    channel: str | None,
    scenarios: list[dict[str, float]] | None,
    elasticity: float | None,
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
        scenarios=scenarios,
        elasticity=elasticity,
    )


# --- Barrido de precio para el próximo lote -------------------------------------------------------------------------


def sweep_prices(base_price: float, custom: list[float]) -> list[dict[str, Any]]:
    """Rejilla de precios (0.60x a 1.50x del precio base) más los precios z pedidos, sin repetir los casi iguales."""
    grid = [{"price": base_price * m, "mult": m, "custom": False} for m in SWEEP_MULTS]
    for z in custom:
        near = next(
            (g for g in grid if abs(g["price"] / z - 1) < SWEEP_MERGE),
            None,
        )
        if near:
            near["custom"] = True
        else:
            grid.append({"price": z, "mult": z / base_price, "custom": True})
    return sorted(grid, key=lambda g: g["price"])


def sweep(
    cal: dict[str, Any], base: SimParams, custom_prices: list[float]
) -> dict[str, Any]:
    """Corre las mismas simulaciones a cada precio con el lote y los anuncios de `base`."""
    points: list[dict[str, Any]] = []
    for g in sweep_prices(base.price, custom_prices):
        q = replace(base, price=g["price"], price_plan=[], detail=False)
        ev, run, profit = _evaluate(cal, q)
        sold = ev["units_sold"]["mean"]
        capital = ev["capital"]
        points.append(
            {
                **g,
                "units_sold": sold,
                "demand": sold + ev["lost_demand"]["mean"],
                "leftover": ev["leftover"]["mean"],
                "revenue": ev["revenue"]["mean"],
                "profit": ev["profit"],
                "profit_se": _std(profit) / len(profit) ** 0.5,
                "roi": ev["profit"]["mean"] / capital if capital > 0 else None,
                "p_loss": ev["p_loss"],
                "p_sold_out": ev["p_sold_out"],
                "p_sold_deadline": ev["p_sold_deadline"],
                "sellout": _sellout_dates(ev, run["days"]),
                "capital": capital,
            }
        )
    means = [p["profit"]["mean"] for p in points]
    p10s = [p["profit"]["p10"] for p in points]
    by_mean = means.index(max(means))
    by_p10 = p10s.index(max(p10s))
    sold = [p["units_sold"] for p in points]
    by_sold = sold.index(max(sold))
    ref = min(range(len(points)), key=lambda i: abs(points[i]["price"] - base.price))
    edge = (
        0,
        len(points) - 1,
    )  # el mejor precio en un borde de la rejilla no es un máximo: la utilidad sigue subiendo
    return {
        "params": {
            "units": base.units,
            "price": base.price,
            "ads_budget": base.ads_budget,
            "start": base.start.isoformat(),
            "n_sims": base.n_sims,
            "unit_cost": base.unit_cost,
            "fee_rate": base.fee_rate,
            "refund_rate": base.refund_rate,
            "price_ref": cal["price_ref"],
            "elasticity": cal["elasticity"],
            "deadline": (
                base.deadline or date(season_year_for(base.start), 12, 31)
            ).isoformat(),
        },
        "points": points,
        "reference": ref,
        "best": {
            "profit_mean": by_mean,
            "profit_p10": by_p10,
            "units_sold": by_sold,
            "at_edge": by_mean in edge,
            "p10_at_edge": by_p10 in edge,
            "gain": means[by_mean] - means[ref],
            "clear": (means[by_mean] - means[ref])
            >= 2.0
            * (points[by_mean]["profit_se"] ** 2 + points[ref]["profit_se"] ** 2)
            ** 0.5,
        },
    }


async def sweep_for(
    session: AsyncSession, *, prices: list[float], **run: Any
) -> dict[str, Any]:
    """Calibra la vista elegida (mezcla de canales o un canal) y barre los precios fuera del event loop."""
    cal, base = await prepare_run(session, **run)
    if base is None:
        return cal
    out = await asyncio.to_thread(sweep, cal, base, prices)
    return {**out, "scope": run["sku"], "channel": run["channel"]}
