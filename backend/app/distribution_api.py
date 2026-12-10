"""API de la distribución de inventario: matriz por tienda y canal, y el plan que el usuario guarda por producto.

Lectura con `profit.view` (como el resto del inventario); guardar o borrar un plan exige `inventory.edit` y queda
auditado con el usuario. El plan solo se guarda: nada se envía a los marketplaces.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.planner import Params
from app.stock_distribution import (
    MAX_ALLOCATIONS,
    MAX_QTY,
    PlanError,
    clear_plan,
    distribution_report,
    save_plan,
)

router = APIRouter(prefix="/api/distribution")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
EDIT = [Depends(require("inventory.edit", writes=True))]


class Allocation(BaseModel):
    channel: str = Field(min_length=1, max_length=40)
    account: str = Field(min_length=1, max_length=120)
    qty: int = Field(ge=0, le=MAX_QTY)


class PlanBody(BaseModel):
    sku: str = Field(min_length=1, max_length=120)
    allocations: list[Allocation] = Field(max_length=MAX_ALLOCATIONS)


@router.get("", dependencies=VIEW)
async def distribution(
    session: SessionDep,
    lead_time_days: Annotated[int, Query(ge=1, le=365)] = 60,
    safety_days: Annotated[int, Query(ge=0, le=180)] = 14,
    cover_days: Annotated[int, Query(ge=7, le=365)] = 60,
    demand_multiplier: Annotated[float, Query(ge=0.1, le=10)] = 1.0,
    recent_weight: Annotated[float, Query(ge=0, le=1)] = 0.5,
) -> dict:
    """Existencias por tienda y canal, bodega, días de inventario, reparto sugerido y plan guardado por SKU."""
    params = Params(lead_time_days, safety_days, cover_days, demand_multiplier, recent_weight)
    return await distribution_report(session, params)


@router.put("/plan", dependencies=EDIT)
async def put_plan(body: PlanBody, session: SessionDep) -> dict:
    """Guarda (reemplaza) el plan de un SKU: unidades de la bodega para cada tienda."""
    try:
        saved = await save_plan(session, body.sku, [(a.channel, a.account, a.qty) for a in body.allocations])
    except PlanError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    return saved


@router.delete("/plan/{sku}", dependencies=EDIT)
async def delete_plan(sku: str, session: SessionDep) -> dict:
    """Quita el plan guardado de un SKU (vuelve a verse solo la sugerencia)."""
    removed = await clear_plan(session, sku)
    await session.commit()
    return {"sku": sku, "removed": removed}
