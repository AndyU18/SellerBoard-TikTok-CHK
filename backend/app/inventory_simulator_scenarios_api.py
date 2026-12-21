"""Escenarios guardados del simulador de inventario (ver app/inventory_simulator_scenarios.py).

Leer y comparar exige `profit.view`; guardar o borrar exige `inventory.edit` y queda auditado con el usuario. Guardar corre
la simulación del plan y guarda su foto; no se envía nada a los marketplaces.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser, require
from app.db import get_session
from app.inventory_simulator import ALL
from app.inventory_simulator_api import SimulateIn, _check
from app.inventory_simulator_channels import report_for
from app.inventory_simulator_scenarios import (
    MAX_COMPARE,
    MAX_PER_SKU,
    MIN_COMPARE,
    NAME_MAX,
    ScenarioError,
    compare_table,
    delete_scenario,
    get_scenario,
    get_scenarios,
    list_scenarios,
    save_scenario,
    scenario_row,
)
from app.lang import LangDep, tr

router = APIRouter(prefix="/api/inventory-simulator/scenarios")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
EditUser = Annotated[CurrentUser, Depends(require("inventory.edit", writes=True))]


class ScenarioIn(SimulateIn):
    """El plan a guardar: los mismos campos que /run y un nombre."""

    name: str = Field(min_length=1, max_length=NAME_MAX)


def _message(code: str, lang: Any) -> str:
    if code == "limit":
        return tr(
            lang,
            "Ya hay {n} escenarios guardados de este producto: borra alguno antes de guardar otro.",
            n=MAX_PER_SKU,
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
    return tr(lang, "Ponle un nombre al escenario (hasta {n} letras).", n=NAME_MAX)


@router.get("", dependencies=VIEW)
async def scenarios(
    session: SessionDep,
    sku: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
) -> dict[str, Any]:
    """Escenarios guardados (los más nuevos primero), de un producto o de todos."""
    return {
        "scenarios": [scenario_row(s) for s in await list_scenarios(session, sku)],
        "limit": MAX_PER_SKU,
    }


@router.get("/compare", dependencies=VIEW)
async def compare(
    session: SessionDep,
    lang: LangDep,
    ids: Annotated[list[int], Query(min_length=1, max_length=MAX_COMPARE + 4)],
) -> dict[str, Any]:
    """Los escenarios elegidos lado a lado: una fila por métrica, con el mejor marcado."""
    try:
        return compare_table(await get_scenarios(session, ids))
    except ScenarioError as exc:
        raise HTTPException(422, _message(str(exc), lang)) from exc


@router.get("/{scenario_id}", dependencies=VIEW)
async def scenario(
    scenario_id: int, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Un escenario con su plan completo (para volver a cargarlo en el simulador)."""
    row = await get_scenario(session, scenario_id)
    if row is None:
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    return scenario_row(row, with_body=True)


@router.post("")
async def save(
    body: ScenarioIn, session: SessionDep, lang: LangDep, user: EditUser
) -> dict[str, Any]:
    """Corre la simulación del plan y guarda el plan con la foto de sus resultados."""
    if body.sku == ALL:
        raise HTTPException(
            422, tr(lang, "El escenario se guarda por producto: elige un SKU.")
        )
    report = _check(
        await report_for(
            session,
            sku=body.sku,
            channel=body.channel,
            params=body.sim_params(),
            channel_inputs=body.channel_inputs(),
            channel_corr=body.channel_corr,
            growth_damping=body.growth_damping,
        ),
        lang,
    )
    try:
        row = await save_scenario(
            session,
            name=body.name,
            sku=body.sku,
            channel=body.channel,
            body=body.model_dump(
                mode="json", by_alias=True, exclude_none=True, exclude={"name"}
            ),
            report=report,
            created_by=user.email,
        )
    except ScenarioError as exc:
        raise HTTPException(
            409 if str(exc) == "limit" else 422, _message(str(exc), lang)
        ) from exc
    await session.commit()
    return scenario_row(row)


@router.delete("/{scenario_id}")
async def remove(
    scenario_id: int, session: SessionDep, lang: LangDep, user: EditUser
) -> dict[str, Any]:
    """Borra un escenario guardado."""
    del (
        user
    )  # el permiso ya se verificó; la dependencia marca al usuario en la auditoría
    if not await delete_scenario(session, scenario_id):
        raise HTTPException(404, tr(lang, "Ese escenario no existe."))
    await session.commit()
    return {"id": scenario_id, "removed": True}
