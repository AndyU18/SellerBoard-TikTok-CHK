"""Escenarios con metas de las herramientas nuevas del simulador (punto óptimo conjunto, casos extremos y simulador base).

Un escenario guarda lo que el usuario corrió (`params`: el mismo JSON que recibe la herramienta, se vuelve a correr tal cual),
una foto de sus resultados (`metrics`) y las metas que le puso (`goals`: una cifra y el valor que debe alcanzar).
Las metas no llevan sentido: cada cifra tiene el suyo (la utilidad debe llegar a un mínimo, la probabilidad de pérdida no
debe pasar de un máximo), así que una meta es solo `{metric, target}` y `evaluate_goals` dice si se cumple y por cuánto.

No hace falta tabla nueva: se usa `ops.simulator_scenario`. La herramienta va en `body["tool"]` y las cifras, metas y la foto
en `summary`; los escenarios del simulador original no traen `tool`, así que se distinguen sin tocar la base.

Funciones puras (`summarize`, `evaluate_goals`, `validate_goals`, `change_since`) y funciones con base que no hacen commit: lo
agrupa el llamador. Ver inventory_simulator_scenarios.py para el patrón del que parte.
"""

from __future__ import annotations

import math
from typing import Any, Final

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SimulatorScenario

TOOLS: Final = ("optimal", "extremes", "base")
MAX_PER_TOOL = 30  # escenarios guardados por herramienta y producto
MAX_GOALS = 6
MIN_COMPARE, MAX_COMPARE = 2, 6
NAME_MAX = 80
# una meta cumplida por menos de este margen (en fracción de la meta) se marca "al límite"
NEAR = 0.05

# Cifras con meta, por herramienta: True = más es mejor (la meta es un mínimo), False = menos es mejor (un máximo).
GOAL_METRICS: Final[dict[str, dict[str, bool]]] = {
    "optimal": {
        "profit_mean": True,
        "profit_p10": True,
        "gain_mean": True,
        "p_loss": False,
        "p_sold_deadline": True,
        "capital": False,
    },
    "extremes": {
        "base_profit_mean": True,
        "profit_worst": True,
        "profit_p50": True,
        "share_broken": False,
        "share_losing": False,
        "share_stalled": False,
    },
    "base": {
        "profit": True,
        "profit_delta": True,
        "margin": True,
        "sales": True,
        "breakeven_volume": False,
    },
}
# Cifras que solo informan (sin meta), para describir el escenario en la lista y al compararlo.
INFO_METRICS: Final[dict[str, tuple[str, ...]]] = {
    "optimal": ("units", "price", "ads_budget"),
    "extremes": ("n_cases", "robust_units"),
    "base": ("price_change", "volume_change", "cost_change"),
}


class GoalError(ValueError):
    """Un escenario o una meta que no se puede guardar o comparar. El mensaje es un código; el API lo traduce."""


# ----------------------------------------------------------------------------------------------- foto de resultados
def _num(v: Any) -> float | None:
    return (
        float(v)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        else None
    )


def summarize(tool: str, report: dict[str, Any]) -> dict[str, float | None]:
    """Las cifras de un reporte de la herramienta, planas: las que llevan meta y las que solo informan."""
    if tool == "optimal":
        best = report.get("best") or {}
        return {
            "profit_mean": _num(best.get("profit_mean")),
            "profit_p10": _num(best.get("profit_p10")),
            "gain_mean": _num(report.get("gain_mean")),
            "p_loss": _num(best.get("p_loss")),
            "p_sold_deadline": _num(best.get("p_sold_deadline")),
            "capital": _num(best.get("capital")),
            "units": _num(best.get("units")),
            "price": _num(best.get("price")),
            "ads_budget": _num(best.get("ads_budget")),
        }
    if tool == "extremes":
        s = report.get("summary") or {}
        profit = s.get("profit") or {}
        cases = report.get("cases") or []
        base = (cases[0].get("metrics") or {}) if cases else {}
        return {
            "base_profit_mean": _num(base.get("profit_mean")),
            "profit_worst": _num(profit.get("worst")),
            "profit_p50": _num(profit.get("p50")),
            "share_broken": _num(s.get("share_broken")),
            "share_losing": _num(s.get("share_losing")),
            "share_stalled": _num(s.get("share_stalled")),
            "n_cases": _num(report.get("n_cases")),
            "robust_units": _num((report.get("robust") or {}).get("min_broken_units")),
        }
    if tool == "base":
        scen, inp = report.get("scenario") or {}, report.get("inputs") or {}
        return {
            "profit": _num(scen.get("profit")),
            "profit_delta": _num((report.get("delta") or {}).get("profit")),
            "margin": _num(scen.get("margin")),
            "sales": _num(scen.get("sales")),
            "breakeven_volume": _num(report.get("breakeven_volume")),
            "price_change": _num(inp.get("price")),
            "volume_change": _num(inp.get("volume")),
            "cost_change": _num(inp.get("cost")),
        }
    raise GoalError("tool")


# ----------------------------------------------------------------------------------------------------------- metas
def validate_goals(
    tool: str, goals: list[dict[str, Any]]
) -> list[dict[str, float | str]]:
    """Metas válidas de la herramienta, sin repetir cifra. Lanza `GoalError` con el código de lo que falla."""
    allowed = GOAL_METRICS.get(tool)
    if allowed is None:
        raise GoalError("tool")
    if len(goals) > MAX_GOALS:
        raise GoalError("goals_count")
    out: list[dict[str, float | str]] = []
    seen: set[str] = set()
    for g in goals:
        metric, target = g.get("metric"), _num(g.get("target"))
        if not isinstance(metric, str) or metric not in allowed:
            raise GoalError("goal_metric")
        if metric in seen:
            raise GoalError("goal_duplicate")
        if target is None:
            raise GoalError("goal_target")
        seen.add(metric)
        out.append({"metric": metric, "target": target})
    return out


def evaluate_goals(
    tool: str, metrics: dict[str, Any], goals: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Cada meta contra las cifras: valor, si se cumple y la holgura (positiva: sobra; negativa: falta), en las unidades de la
    cifra. `near` marca la cumplida por menos del 5 % de la meta; `unknown`, una cifra que no se pudo calcular."""
    directions = GOAL_METRICS.get(tool, {})
    out = []
    for g in goals:
        metric, target = g["metric"], float(g["target"])
        value = _num(metrics.get(metric))
        if value is None:
            out.append(
                {
                    "metric": metric,
                    "target": target,
                    "value": None,
                    "met": False,
                    "gap": None,
                    "near": False,
                    "unknown": True,
                }
            )
            continue
        gap = value - target if directions.get(metric, True) else target - value
        scale = abs(target) if target else 1.0
        out.append(
            {
                "metric": metric,
                "target": target,
                "value": value,
                "met": gap >= 0,
                "gap": gap,
                "near": 0 <= gap <= NEAR * scale,
                "unknown": False,
            }
        )
    return out


def status_of(evaluation: list[dict[str, Any]]) -> str:
    """'none' sin metas, 'met' si todas se cumplen, 'unmet' si ninguna, 'partial' en medio."""
    if not evaluation:
        return "none"
    met = sum(1 for e in evaluation if e["met"])
    return "met" if met == len(evaluation) else "unmet" if met == 0 else "partial"


def change_since(saved: dict[str, Any], now: dict[str, Any]) -> dict[str, float | None]:
    """Cuánto cambió cada cifra (ahora menos lo guardado); None donde falta alguna de las dos."""
    out: dict[str, float | None] = {}
    for key, new in now.items():
        old = saved.get(key)
        out[key] = (
            new - old if _num(new) is not None and _num(old) is not None else None
        )
    return out


# -------------------------------------------------------------------------------------------------------- escenarios
def scenario_row(s: SimulatorScenario, *, with_body: bool = False) -> dict[str, Any]:
    summary = s.summary or {}
    tool = (s.body or {}).get("tool", "")
    goals = summary.get("goals", [])
    metrics = summary.get("metrics", {})
    evaluation = evaluate_goals(tool, metrics, goals)
    out: dict[str, Any] = {
        "id": s.id,
        "name": s.name,
        "tool": tool,
        "sku": s.sku,
        "channel": s.channel,
        "metrics": metrics,
        "goals": goals,
        "evaluation": evaluation,
        "status": status_of(evaluation),
        "cutoff": summary.get("cutoff"),
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }
    if with_body:
        out["params"] = (s.body or {}).get("params", {})
    return out


def compare_table(scenarios: list[SimulatorScenario]) -> dict[str, Any]:
    """Escenarios de una misma herramienta lado a lado: una fila por cifra, con el mejor marcado donde hay sentido claro."""
    tools = {(s.body or {}).get("tool") for s in scenarios}
    if len(tools) != 1:
        raise GoalError("mixed")
    tool = tools.pop()
    rows = []
    for key in [*GOAL_METRICS[tool], *INFO_METRICS[tool]]:
        values = [(s.summary or {}).get("metrics", {}).get(key) for s in scenarios]
        higher = GOAL_METRICS[tool].get(key)
        numeric = [(i, v) for i, v in enumerate(values) if _num(v) is not None]
        best = None
        if higher is not None and len(numeric) >= 2:
            top = (max if higher else min)(v for _, v in numeric)
            winners = [i for i, v in numeric if v == top]
            best = winners[0] if len(winners) == 1 else None  # empate: nadie se marca
        rows.append(
            {"key": key, "values": values, "best": best, "info": higher is None}
        )
    return {
        "tool": tool,
        "scenarios": [scenario_row(s) for s in scenarios],
        "metrics": rows,
    }


def _is_tool(tool: str):
    return SimulatorScenario.body["tool"].as_string() == tool


async def save_scenario(
    session: AsyncSession,
    *,
    name: str,
    tool: str,
    sku: str,
    channel: str | None,
    params: dict[str, Any],
    report: dict[str, Any],
    goals: list[dict[str, Any]],
    created_by: str | None,
) -> SimulatorScenario:
    """Guarda lo corrido, su foto y las metas. No hace commit."""
    name = name.strip()
    if not name or len(name) > NAME_MAX:
        raise GoalError("name")
    clean = validate_goals(tool, goals)
    taken = await session.scalar(
        select(func.count())
        .select_from(SimulatorScenario)
        .where(SimulatorScenario.sku == sku, _is_tool(tool))
    )
    if (taken or 0) >= MAX_PER_TOOL:
        raise GoalError("limit")
    row = SimulatorScenario(
        name=name,
        sku=sku,
        channel=channel,
        body={"tool": tool, "params": params},
        summary={
            "metrics": summarize(tool, report),
            "goals": clean,
            "cutoff": report.get("last_day"),
        },
        created_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row


async def list_scenarios(
    session: AsyncSession, tool: str | None, sku: str | None
) -> list[SimulatorScenario]:
    """Los escenarios con metas (los más nuevos primero), de una herramienta o de todas, de un producto o de todos."""
    q = select(SimulatorScenario).where(
        SimulatorScenario.body["tool"].as_string().in_(TOOLS)
    )
    if tool:
        q = q.where(_is_tool(tool))
    if sku:
        q = q.where(SimulatorScenario.sku == sku)
    q = q.order_by(SimulatorScenario.created_at.desc(), SimulatorScenario.id.desc())
    return list((await session.scalars(q.limit(200))).all())


async def get_scenario(
    session: AsyncSession, scenario_id: int
) -> SimulatorScenario | None:
    """Un escenario con metas; None si no existe o es del simulador original."""
    row = await session.get(SimulatorScenario, scenario_id)
    return row if row is not None and (row.body or {}).get("tool") in TOOLS else None


async def get_scenarios(
    session: AsyncSession, ids: list[int]
) -> list[SimulatorScenario]:
    """Los escenarios pedidos, en el orden pedido. Falla si faltan o si son pocos o demasiados para comparar."""
    ids = list(dict.fromkeys(ids))
    if not MIN_COMPARE <= len(ids) <= MAX_COMPARE:
        raise GoalError("count")
    found = {
        s.id: s
        for s in (
            await session.scalars(
                select(SimulatorScenario).where(SimulatorScenario.id.in_(ids))
            )
        ).all()
        if (s.body or {}).get("tool") in TOOLS
    }
    if any(i not in found for i in ids):
        raise GoalError("missing")
    return [found[i] for i in ids]


async def update_goals(
    session: AsyncSession, row: SimulatorScenario, goals: list[dict[str, Any]]
) -> SimulatorScenario:
    """Cambia las metas de un escenario guardado (la foto de cifras no se toca). No hace commit."""
    clean = validate_goals((row.body or {}).get("tool", ""), goals)
    row.summary = {
        **(row.summary or {}),
        "goals": clean,
    }  # se reasigna: el JSON no avisa si se muta por dentro
    await session.flush()
    return row


async def delete_scenario(session: AsyncSession, scenario_id: int) -> bool:
    """Borra un escenario con metas; False si no existía (o es del simulador original). No hace commit."""
    result = await session.execute(
        delete(SimulatorScenario).where(
            SimulatorScenario.id == scenario_id,
            SimulatorScenario.body["tool"].as_string().in_(TOOLS),
        )
    )
    return bool(result.rowcount)
