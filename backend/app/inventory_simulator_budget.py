"""Plan de compra con tope de efectivo: cuántas unidades de cada SKU comprar para ganar lo máximo sin pasarse del presupuesto.

Cada SKU tiene su propia curva "capital -> utilidad" (la del lote de cada tamaño, simulada con su historial). El reparto es un
problema de mochila con una opción por SKU: se toma la envolvente cóncava de cada curva y se compran, en orden, los tramos
que más utilidad dan por dólar hasta que se acaba el efectivo; lo que sobra se intenta usar con el mejor salto que quepa.

    utilidad por dólar de un tramo   (utilidad al lote siguiente - utilidad al lote actual) / (capital extra)
    lote sin tope                    el de mayor utilidad de cada SKU (lo que se compraría con efectivo ilimitado)

Solo recomienda: no escribe nada ni crea órdenes. `allocate` y `frontier` son puras y se prueban a mano; las curvas de cada
SKU salen del mismo motor del simulador (`_evaluate_sizes`), así que el riesgo y la utilidad significan lo mismo que allí.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    DEFAULT_GROWTH_DAMPING,
    landed_unit_cost,
    load_history,
    params_to_sim,
    sku_list,
)
from app.inventory_simulator_channels import ALL, _calibrate, params_to_multi
from app.inventory_simulator_lab import _evaluate_sizes, _sizes

BUDGET_SIMS = 300
MULTI_BUDGET_SIMS = 150
DEFAULT_SKUS = 12
MAX_SKUS = 30
FRONTIER_FRACTIONS = (0.1, 0.25, 0.4, 0.55, 0.7, 0.85, 1.0)
EPS = 1e-9

ZERO_POINT: dict[str, Any] = {
    "units": 0,
    "capital": 0.0,
    "profit_mean": 0.0,
    "profit_p10": 0.0,
    "p_loss": 0.0,
    "p_sold_deadline": 0.0,
    "leftover_mean": 0.0,
}
POINT_KEYS = tuple(ZERO_POINT)


def _score(point: dict[str, Any], objective: str) -> float:
    return point["profit_p10"] if objective == "p10" else point["profit_mean"]


def usable_points(
    curve: list[dict[str, Any]], objective: str, max_p_loss: float
) -> list[dict[str, Any]]:
    """Puntos de la curva que respetan el riesgo máximo y que de verdad suben la utilidad al subir el capital.
    Siempre incluye "no comprar nada" (capital 0, utilidad 0)."""
    ok = [p for p in curve if p["units"] > 0 and p["p_loss"] <= max_p_loss]
    out = [ZERO_POINT]
    for p in sorted(ok, key=lambda x: (x["capital"], x["units"])):
        if (
            p["capital"] > out[-1]["capital"] + EPS
            and _score(p, objective) > _score(out[-1], objective) + EPS
        ):
            out.append(p)
    return out


def hull(points: list[dict[str, Any]], objective: str) -> list[dict[str, Any]]:
    """Envolvente cóncava superior de (capital, utilidad): los puntos donde el rendimiento por dólar va bajando."""
    out: list[dict[str, Any]] = []
    for p in points:
        while len(out) >= 2:
            a, b = out[-2], out[-1]
            cross = (b["capital"] - a["capital"]) * (
                _score(p, objective) - _score(a, objective)
            ) - (_score(b, objective) - _score(a, objective)) * (
                p["capital"] - a["capital"]
            )
            if (
                cross >= 0
            ):  # b queda debajo del segmento a-p: no es parte de la envolvente
                out.pop()
            else:
                break
        out.append(p)
    return out


def allocate(
    curves: dict[str, list[dict[str, Any]]],
    cap: float,
    *,
    objective: str = "mean",
    max_p_loss: float = 1.0,
) -> dict[str, dict[str, Any]]:
    """Un punto por SKU que maximiza la utilidad total con capital total <= `cap`."""
    usable = {s: usable_points(c, objective, max_p_loss) for s, c in curves.items()}
    hulls = {s: hull(pts, objective) for s, pts in usable.items()}
    at = {s: 0 for s in hulls}  # posición en la envolvente
    spent = 0.0

    # 1) tramos de la envolvente en orden de utilidad por dólar
    while True:
        best: tuple[float, str] | None = None
        for s, h in hulls.items():
            i = at[s]
            if i + 1 >= len(h):
                continue
            extra = h[i + 1]["capital"] - h[i]["capital"]
            if spent + extra > cap + EPS:
                continue
            slope = (_score(h[i + 1], objective) - _score(h[i], objective)) / extra
            if best is None or slope > best[0]:
                best = (slope, s)
        if best is None:
            break
        s = best[1]
        spent += hulls[s][at[s] + 1]["capital"] - hulls[s][at[s]]["capital"]
        at[s] += 1
    current = {s: hulls[s][at[s]] for s in hulls}

    # 2) con lo que sobra, el mejor salto (aunque no esté en la envolvente) que todavía quepa
    while True:
        best_jump: tuple[float, str, dict[str, Any]] | None = None
        for s, pts in usable.items():
            here = current[s]
            for p in pts:
                extra = p["capital"] - here["capital"]
                gain = _score(p, objective) - _score(here, objective)
                if extra <= EPS or gain <= EPS or spent + extra > cap + EPS:
                    continue
                if best_jump is None or gain / extra > best_jump[0]:
                    best_jump = (gain / extra, s, p)
        if best_jump is None:
            break
        _, s, p = best_jump
        spent += p["capital"] - current[s]["capital"]
        current[s] = p
    return current


def best_unconstrained(
    curves: dict[str, list[dict[str, Any]]], objective: str, max_p_loss: float
) -> dict[str, dict[str, Any]]:
    """Lo que se compraría con efectivo ilimitado: el punto de mayor utilidad de cada SKU."""
    return {
        s: max(
            usable_points(c, objective, max_p_loss), key=lambda p: _score(p, objective)
        )
        for s, c in curves.items()
    }


def _total(plan: dict[str, dict[str, Any]], key: str) -> float:
    return sum(p[key] for p in plan.values())


def frontier(
    curves: dict[str, list[dict[str, Any]]],
    cap: float,
    *,
    objective: str,
    max_p_loss: float,
) -> list[dict[str, float]]:
    """Utilidad total según el efectivo disponible: dice cuánto vale cada dólar de presupuesto y dónde ya no rinde."""
    free = best_unconstrained(curves, objective, max_p_loss)
    full = _total(free, "capital")
    caps = sorted({round(full * f, 2) for f in FRONTIER_FRACTIONS} | {round(cap, 2)})
    key = "profit_p10" if objective == "p10" else "profit_mean"
    out = []
    for c in caps:
        plan = allocate(curves, c, objective=objective, max_p_loss=max_p_loss)
        out.append(
            {"cap": c, "capital": _total(plan, "capital"), "profit": _total(plan, key)}
        )
    return out


def budget_plan(
    curves: dict[str, list[dict[str, Any]]],
    cap: float,
    *,
    objective: str = "mean",
    max_p_loss: float = 1.0,
) -> dict[str, Any]:
    """El reparto, su comparación contra efectivo ilimitado y la curva de utilidad según el presupuesto."""
    plan = allocate(curves, cap, objective=objective, max_p_loss=max_p_loss)
    free = best_unconstrained(curves, objective, max_p_loss)
    rows = []
    for sku, p in plan.items():
        top = free[sku]
        rows.append(
            {
                "sku": sku,
                **{k: p[k] for k in POINT_KEYS},
                "free_units": top["units"],
                "free_capital": top["capital"],
                "free_profit_mean": top["profit_mean"],
                "capped": p["units"] < top["units"],
            }
        )
    rows.sort(key=lambda r: (-r["capital"], r["sku"]))
    key = "profit_p10" if objective == "p10" else "profit_mean"
    capital = _total(plan, "capital")
    profit = _total(plan, key)
    free_capital = _total(free, "capital")
    free_profit = _total(free, key)
    return {
        "rows": rows,
        "totals": {
            "cap": cap,
            "capital": capital,
            "unspent": max(0.0, cap - capital),
            "profit_mean": _total(plan, "profit_mean"),
            "profit_p10": _total(plan, "profit_p10"),
            "free_capital": free_capital,
            "free_profit": free_profit,
            "lost_profit": max(0.0, free_profit - profit),
            "binding": capital < free_capital - EPS,
            "objective": objective,
        },
        "frontier": frontier(curves, cap, objective=objective, max_p_loss=max_p_loss),
    }


def sku_curve(cal: dict[str, Any], p: Any, *, sims: int) -> list[dict[str, Any]]:
    """Utilidad y riesgo del lote de cada tamaño para un SKU (más el punto "no comprar")."""
    base = replace(p, n_sims=min(p.n_sims, sims), detail=False)
    cells, _ = _evaluate_sizes(cal, base, _sizes(p.units))
    return [ZERO_POINT, *({k: c[k] for k in POINT_KEYS} for c in cells)]


def build_curves(
    rows: list[Any],
    ads: list[Any],
    *,
    skus: list[str],
    channel: str | None,
    params: dict[str, Any],
    growth_damping: float,
    channel_corr: float,
    today: date,
) -> tuple[
    dict[str, list[dict[str, Any]]], list[dict[str, str]], dict[str, Any] | None
]:
    """(curvas por SKU, SKU omitidos con su motivo, error de toda la vista). Síncrona: corre en un hilo."""
    curves: dict[str, list[dict[str, Any]]] = {}
    skipped: list[dict[str, str]] = []
    for sku in skus:
        cal = _calibrate(rows, ads, sku, channel, today, growth_damping)
        if "error" in cal:
            if cal["error"] == "unknown_channel":
                return {}, [], cal
            skipped.append({"sku": sku, "reason": cal["error"]})
            continue
        p = (
            params_to_multi(cal, params, {}, channel_corr)
            if channel == ALL
            else params_to_sim(cal, params)
        )
        if landed_unit_cost(p) <= 0:
            skipped.append({"sku": sku, "reason": "no_cost"})
            continue
        sims = MULTI_BUDGET_SIMS if p.by_channel else BUDGET_SIMS
        curves[sku] = sku_curve(cal, p, sims=sims)
    return curves, skipped, None


async def budget_for(
    session: AsyncSession,
    *,
    skus: list[str],
    channel: str | None,
    cash_cap: float,
    objective: str,
    max_p_loss: float,
    params: dict[str, Any],
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    channel_corr: float = 0.5,
    today: date | None = None,
) -> dict[str, Any]:
    """Reparte `cash_cap` entre los SKU. Sin `skus` usa los de mayor venta de la última temporada."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    if not skus:
        skus = [x["sku"] for x in sku_list(rows) if x["season_units"] > 0][
            :DEFAULT_SKUS
        ]
    curves, skipped, error = await asyncio.to_thread(
        build_curves,
        rows,
        ads,
        skus=skus,
        channel=channel,
        params=params,
        growth_damping=growth_damping,
        channel_corr=channel_corr,
        today=today,
    )
    if error:
        return error
    if not curves:
        return {
            "error": "no_history" if not rows else "nothing_to_plan",
            "skipped": skipped,
        }
    out = budget_plan(curves, cash_cap, objective=objective, max_p_loss=max_p_loss)
    return {
        **out,
        "skipped": skipped,
        "channel": channel,
        "params": {"max_p_loss": max_p_loss, "skus": len(curves)},
    }
