"""Desvío del pronóstico por canal (ver app/inventory_simulator_deviation.py): ruta de solo lectura.

Exige `profit.view`. Compara lo vendido en las últimas semanas con el rango que el simulador esperaba para cada canal. El
informe se guarda en memoria unos minutos; `fresh=true` lo recalcula. No escribe nada.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.inventory_simulator_deviation import deviation_report

router = APIRouter(prefix="/api/inventory-simulator")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/deviation", dependencies=VIEW)
async def deviation(session: SessionDep, fresh: bool = False) -> dict[str, Any]:
    """Estado de cada canal contra su pronóstico: dentro del rango, por encima o por debajo, y desde cuántas semanas."""
    return await deviation_report(session, fresh=fresh)
