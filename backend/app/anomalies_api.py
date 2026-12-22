"""Endpoint de solo lectura: días anómalos por canal y métrica, costos que cambiaron y canales sin datos recientes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.anomalies import DEFAULT_DAYS, MAX_DAYS, anomalies_report
from app.auth import require
from app.db import get_session

router = APIRouter(prefix="/api/anomalies")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def anomalies(
    session: SessionDep, days: Annotated[int, Query(ge=7, le=MAX_DAYS)] = DEFAULT_DAYS
) -> dict[str, Any]:
    """Anomalías de los últimos `days` días de cada canal contra el mismo día de la semana de las 6 semanas previas."""
    return await anomalies_report(session, days=days)
