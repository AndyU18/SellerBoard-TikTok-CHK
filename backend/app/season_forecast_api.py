"""Endpoint de solo lectura del pronóstico de temporada (ver app/season_forecast.py)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.reorder import DEFAULT_LEAD_TIME_DAYS, DEFAULT_SAFETY_DAYS
from app.season_forecast import DEFAULT_FOB_DAYS_BEFORE, season_forecast_report

router = APIRouter(prefix="/api/season-forecast")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def season_forecast(
    session: SessionDep,
    target_year: Annotated[int | None, Query(ge=2025, le=2100)] = None,
    lead_days: Annotated[int, Query(ge=0, le=365)] = DEFAULT_LEAD_TIME_DAYS,
    safety_days: Annotated[int, Query(ge=0, le=180)] = DEFAULT_SAFETY_DAYS,
    fob_days_before: Annotated[int, Query(ge=0, le=180)] = DEFAULT_FOB_DAYS_BEFORE,
) -> dict:
    """Cuánto comprar para la próxima temporada, cuándo pedirlo y el efectivo que sale, en tres escenarios."""
    return await season_forecast_report(
        session,
        target_year=target_year,
        lead_days=lead_days,
        safety_days=safety_days,
        fob_days_before=fob_days_before,
    )
