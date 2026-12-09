"""API del planificador de inventario: plan por SKU, control y carga del Excel del tracker.

Lectura con `profit.view` (como Reposición); la carga exige `import.run` y queda auditada con el usuario.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.config import settings
from app.db import get_session
from app.planner import Params, build_report, load_planner_data
from app.planner_control import run_control
from app.planner_import import (
    PlannerFileError,
    parse_planner_workbook,
    save_planner_snapshot,
)

router = APIRouter(prefix="/api")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/planner", dependencies=VIEW)
async def planner(
    session: SessionDep,
    lead_time_days: Annotated[int, Query(ge=1, le=365)] = 60,
    safety_days: Annotated[int, Query(ge=0, le=180)] = 14,
    cover_days: Annotated[int, Query(ge=7, le=365)] = 60,
    demand_multiplier: Annotated[float, Query(ge=0.1, le=10)] = 1.0,
    recent_weight: Annotated[float, Query(ge=0, le=1)] = 0.5,
) -> dict:
    """Existencias por canal, bodega, tránsito y producción; días de inventario, agotamiento, pedido y reparto."""
    params = Params(lead_time_days, safety_days, cover_days, demand_multiplier, recent_weight)
    return build_report(await load_planner_data(session), params)


@router.get("/planner/control", dependencies=VIEW)
async def planner_control(session: SessionDep) -> dict:
    """Revisión automática: fotos viejas, órdenes repetidas o atrasadas, SKU sin producto, ventas sin stock."""
    return run_control(await load_planner_data(session))


@router.post("/import/planner", dependencies=[Depends(require("import.run", writes=True))])
async def upload_planner(session: SessionDep, file: UploadFile) -> dict:
    """Excel del tracker (hojas WH, POs in production, POs in transit): reemplaza la foto de lo que trae."""
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "Archivo demasiado grande")
    try:
        parsed = parse_planner_workbook(data)
    except PlannerFileError as exc:
        raise HTTPException(422, {"problems": [str(exc)]}) from exc
    result = await save_planner_snapshot(session, parsed)
    await session.commit()
    return result
