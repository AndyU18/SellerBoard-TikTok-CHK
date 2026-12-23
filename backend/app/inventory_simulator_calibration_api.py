"""Calibración del pronóstico (ver app/inventory_simulator_calibration.py): ruta de solo lectura.

Exige `profit.view`. Corre la validación semanal por canal, el backtest de temporadas y el perfil de devoluciones sobre el
historial; no escribe nada ni cambia lo que calcula el simulador.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.inventory_simulator_calibration import calibration_report

router = APIRouter(prefix="/api/inventory-simulator")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/calibration", dependencies=VIEW)
async def calibration(session: SessionDep) -> dict[str, Any]:
    """Qué corrección de sesgo y de rangos habría mejorado el pronóstico (probada de avance) y las devoluciones por canal."""
    return await calibration_report(session)
