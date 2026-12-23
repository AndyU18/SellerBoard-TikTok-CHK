"""Escenarios con metas de las herramientas nuevas del simulador (ver app/inventory_simulator_goals.py).

Leer, comparar y volver a evaluar exige `profit.view`; guardar, cambiar metas o borrar exige `inventory.edit` y queda auditado
con el usuario. Guardar corre la herramienta con los parámetros del usuario y guarda la foto de sus resultados; refrescar la
vuelve a correr con los datos de hoy sin escribir nada. No se envía nada a los marketplaces.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser, require
from app.db import get_session
from app.inventory_simulator import ALL
from app.inventory_simulator_api import (
    ExtremeCasesIn,
    OptimalPointIn,
    _check,
    _run_args,
)
from app.inventory_simulator_base import base_report
from app.inventory_simulator_extremes import extremes_for
from app.inventory_simulator_goals import (
    GOAL_METRICS,
    INFO_METRICS,
    MAX_COMPARE,
    MAX_GOALS,
    MAX_PER_TOOL,
    MIN_COMPARE,
    NAME_MAX,
    GoalError,
    change_since,
    compare_table,
    delete_scenario,
    evaluate_goals,
    get_scenario,
    get_scenarios,
    list_scenarios,
    save_scenario,
    scenario_row,
    status_of,
    summarize,
    update_goals,
)
from app.inventory_simulator_joint import joint_for
from app.lang import LangDep, tr

router = APIRouter(prefix="/api/inventory-simulator/goal-scenarios")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
EditUser = Annotated[CurrentUser, Depends(require("inventory.edit", writes=True))]
Tool = Literal["optimal", "extremes", "base"]


class GoalIn(BaseModel):
    metric: str = Field(min_length=1, max_length=40)
    target: float = Field(allow_inf_nan=False)


class BaseParamsIn(BaseModel):
    """Lo que recibe GET /base-simulator, para guardarlo y volver a correrlo."""

    start: date | None = None
    end: date | None = None
    sku: str = Field(default=ALL, min_length=1, max_length=64)
    channel: str | None = Field(default=None, min_length=1, max_length=32)
    price: float = Field(default=0.0, ge=-0.9, le=3)
    volume: float = Field(default=0.0, ge=-0.95, le=10)
    cost: float = Field(default=0.0, ge=-0.9, le=5)
    elasticity: float = Field(default=0.0, ge=-5, le=1)
    top: int = Field(default=25, ge=5, le=100)


class GoalScenarioIn(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    tool: Tool
    params: dict[str, Any] = Field(default_factory=dict)
    goals: list[GoalIn] = Field(default_factory=list, max_length=MAX_GOALS)


class GoalsIn(BaseModel):
    goals: list[GoalIn] = Field(default_factory=list, max_length=MAX_GOALS)


def _message(code: str, lang: Any) -> str:
    if code == "limit":
        return tr(
            lang,
            "Ya hay {n} escenarios con metas de esta herramienta y producto: borra alguno antes de guardar otro.",
            n=MAX_PER_TOOL,
        )
    if code == "count":
        return tr(
            lang,
            "Elige de {a} a {b} escenarios para comparar.",
            a=MIN_COMPARE,
            b=MAX_COMPARE,
        )
    if code == "missing":
        return tr(lang, "Alguno de esos escenarios ya no existe.")
    if code == "mixed":
        return tr(lang, "Compara escenarios de la misma herramienta.")
    if code == "goals_count":
        return tr(lang, "Hasta {n} metas por escenario.", n=MAX_GOALS)
    if code == "goal_metric":
        return tr(lang, "Esa cifra no admite meta en esta herramienta.")
    if code == "goal_duplicate":
        return tr(lang, "Cada cifra lleva una sola meta.")
    if code == "goal_target":
        return tr(lang, "La meta necesita un número.")
    if code in ("tool", "params"):
        return tr(lang, "Los datos del escenario no son válidos para esta herramienta.")
    return tr(lang, "Ponle un nombre al escenario (hasta {n} letras).", n=NAME_MAX)


def _parse(tool: str, params: dict[str, Any]) -> Any:
    """Los parámetros guardados como el modelo de entrada de la herramienta (los mismos límites que su ruta)."""
    model = {
        "optimal": OptimalPointIn,
        "extremes": ExtremeCasesIn,
        "base": BaseParamsIn,
    }[tool]
    try:
        return model.model_validate(params)
    except ValidationError as exc:
        raise GoalError("params") from exc


async def _run(session: AsyncSession, tool: str, p: Any, lang: Any) -> dict[str, Any]:
    """Corre la herramienta con los parámetros guardados, igual que su propia ruta."""
    if tool == "base":
        return _check(await base_report(session, **p.model_dump()), lang)
    if p.channel == ALL:
        raise HTTPException(
            422,
            tr(
                lang,
                "Para buscar el punto óptimo elige la mezcla de canales o un canal, no la suma de canales.",
            )
            if tool == "optimal"
            else tr(
                lang,
                "Para probar casos extremos elige la mezcla de canales o un canal, no la suma de canales.",
            ),
        )
    if tool == "optimal":
        return _check(
            await joint_for(
                session,
                objective=p.objective,
                max_p_loss=p.max_p_loss,
                min_p_deadline=p.min_p_deadline,
                max_capital=p.max_capital,
                **_run_args(p),
            ),
            lang,
        )
    return _check(await extremes_for(session, cases=p.cases, **_run_args(p)), lang)


def _meta() -> dict[str, Any]:
    """Qué cifras admiten meta (y en qué sentido) y cuáles solo informan, para armar el formulario de metas."""
    return {
        tool: {
            "goals": [
                {"metric": m, "higher_is_better": hb} for m, hb in metrics.items()
            ],
            "info": list(INFO_METRICS[tool]),
        }
        for tool, metrics in GOAL_METRICS.items()
    }


@router.get("", dependencies=VIEW)
async def scenarios(
    session: SessionDep,
    tool: Tool | None = None,
    sku: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
) -> dict[str, Any]:
    """Escenarios con metas (los más nuevos primero), de una herramienta o de todas, con el estado de sus metas."""
    return {
        "scenarios": [
            scenario_row(s) for s in await list_scenarios(session, tool, sku)
        ],
        "limit": MAX_PER_TOOL,
        "max_goals": MAX_GOALS,
        "tools": _meta(),
    }


@router.get("/compare", dependencies=VIEW)
async def compare(
    session: SessionDep,
    lang: LangDep,
    ids: Annotated[list[int], Query(min_length=1, max_length=MAX_COMPARE + 4)],
) -> dict[str, Any]:
    """Escenarios de una misma herramienta lado a lado: una fila por cifra, con el mejor marcado."""
    try:
        return compare_table(await get_scenarios(session, ids))
    except GoalError as exc:
        raise HTTPException(422, _message(str(exc), lang)) from exc


@router.get("/{scenario_id}", dependencies=VIEW)
async def scenario(
    scenario_id: int, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Un escenario con los parámetros guardados (para volver a abrirlo en su herramienta)."""
    row = await get_scenario(session, scenario_id)
    if row is None:
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    return scenario_row(row, with_body=True)


@router.post("/{scenario_id}/refresh", dependencies=VIEW)
async def refresh(
    scenario_id: int, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Vuelve a correr el escenario con los datos de hoy y evalúa sus metas contra el resultado nuevo, junto con cuánto
    cambió cada cifra desde que se guardó. No escribe nada."""
    row = await get_scenario(session, scenario_id)
    if row is None:
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    tool = (row.body or {}).get("tool", "")
    try:
        params = _parse(tool, (row.body or {}).get("params", {}))
    except GoalError as exc:
        raise HTTPException(422, _message(str(exc), lang)) from exc
    metrics = summarize(tool, await _run(session, tool, params, lang))
    evaluation = evaluate_goals(tool, metrics, (row.summary or {}).get("goals", []))
    return {
        "scenario": scenario_row(row),
        "current": {
            "metrics": metrics,
            "evaluation": evaluation,
            "status": status_of(evaluation),
        },
        "change": change_since((row.summary or {}).get("metrics", {}), metrics),
    }


@router.post("")
async def save(
    body: GoalScenarioIn, session: SessionDep, lang: LangDep, user: EditUser
) -> dict[str, Any]:
    """Corre la herramienta con los parámetros dados y guarda el escenario con la foto de sus resultados y sus metas."""
    try:
        params = _parse(body.tool, body.params)
        report = await _run(session, body.tool, params, lang)
        row = await save_scenario(
            session,
            name=body.name,
            tool=body.tool,
            sku=params.sku,
            channel=params.channel,
            params=params.model_dump(mode="json", exclude_none=True),
            report=report,
            goals=[g.model_dump() for g in body.goals],
            created_by=user.email,
        )
    except GoalError as exc:
        raise HTTPException(
            409 if str(exc) == "limit" else 422, _message(str(exc), lang)
        ) from exc
    await session.commit()
    return scenario_row(row)


@router.put("/{scenario_id}/goals")
async def set_goals(
    scenario_id: int, body: GoalsIn, session: SessionDep, lang: LangDep, user: EditUser
) -> dict[str, Any]:
    """Cambia las metas de un escenario guardado; la foto de cifras queda como estaba."""
    del (
        user
    )  # el permiso ya se verificó; la dependencia marca al usuario en la auditoría
    row = await get_scenario(session, scenario_id)
    if row is None:
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    try:
        await update_goals(session, row, [g.model_dump() for g in body.goals])
    except GoalError as exc:
        raise HTTPException(422, _message(str(exc), lang)) from exc
    await session.commit()
    return scenario_row(row)


@router.delete("/{scenario_id}")
async def remove(
    scenario_id: int, session: SessionDep, lang: LangDep, user: EditUser
) -> dict[str, Any]:
    """Borra un escenario con metas."""
    del (
        user
    )  # el permiso ya se verificó; la dependencia marca al usuario en la auditoría
    if not await delete_scenario(session, scenario_id):
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    await session.commit()
    return {"id": scenario_id, "removed": True}
