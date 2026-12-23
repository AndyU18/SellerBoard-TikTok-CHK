"""Eventos del simulador desde las promociones reales de TikTok (ver app/inventory_simulator_promo_events.py): solo lectura.

Exige `profit.view`. Mide cada promoción contra los 14 días previos (ajustada por temporada) y propone eventos para el
simulador solo cuando la medición es creíble; no escribe nada ni cambia lo que calcula el simulador.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.inventory_simulator_promo_events import promo_events_report

router = APIRouter(prefix="/api/inventory-simulator")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/promo-events", dependencies=VIEW)
async def promo_events(session: SessionDep) -> dict[str, Any]:
    """Veredicto de cada promoción de TikTok, su efecto medido y los eventos que se pueden llevar al simulador."""
    return await promo_events_report(session)
