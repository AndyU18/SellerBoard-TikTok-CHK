"""Endpoint de solo lectura del pronóstico de temporada (ver app/season_forecast.py)."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.lang import LangDep
from app.reorder import DEFAULT_LEAD_TIME_DAYS, DEFAULT_SAFETY_DAYS
from app.season_forecast import DEFAULT_FOB_DAYS_BEFORE, season_forecast_report
from app.season_forecast_export import forecast_xlsx
from app.season_tracking import season_accuracy_report, season_tracking_report
from app.season_weekly import season_weekly_report

router = APIRouter(prefix="/api/season-forecast")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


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


@router.get("/tracking", dependencies=VIEW)
async def season_tracking(
    session: SessionDep,
    target_year: Annotated[int | None, Query(ge=2025, le=2100)] = None,
    lead_days: Annotated[int, Query(ge=0, le=365)] = DEFAULT_LEAD_TIME_DAYS,
    safety_days: Annotated[int, Query(ge=0, le=180)] = DEFAULT_SAFETY_DAYS,
) -> dict:
    """Qué tanto acertó el pronóstico y, si el ritmo se desvía, cuánto reponer (según el plazo de entrega)."""
    return await season_tracking_report(
        session, target_year=target_year, lead_days=lead_days, safety_days=safety_days
    )


@router.get("/accuracy", dependencies=VIEW)
async def season_accuracy(session: SessionDep) -> dict:
    """Error del pronóstico en cada temporada cerrada y los SKU que más fallan."""
    return await season_accuracy_report(session)


@router.get("/weekly", dependencies=VIEW)
async def season_weekly(
    session: SessionDep,
    target_year: Annotated[int | None, Query(ge=2025, le=2100)] = None,
) -> dict:
    """Pronóstico por semana, por SKU y por canal contra lo vendido (mapa de calor y desvíos)."""
    return await season_weekly_report(session, target_year=target_year)


@router.get("/export", dependencies=VIEW)
async def season_export(
    session: SessionDep,
    lang: LangDep,
    target_year: Annotated[int | None, Query(ge=2025, le=2100)] = None,
    tracking_year: Annotated[int | None, Query(ge=2025, le=2100)] = None,
    lead_days: Annotated[int, Query(ge=0, le=365)] = DEFAULT_LEAD_TIME_DAYS,
    safety_days: Annotated[int, Query(ge=0, le=180)] = DEFAULT_SAFETY_DAYS,
    fob_days_before: Annotated[int, Query(ge=0, le=180)] = DEFAULT_FOB_DAYS_BEFORE,
) -> Response:
    """Excel con el pronóstico y, si la temporada en curso ya empezó, su seguimiento y las alertas."""
    forecast = await season_forecast_report(
        session,
        target_year=target_year,
        lead_days=lead_days,
        safety_days=safety_days,
        fob_days_before=fob_days_before,
    )
    tracking = await season_tracking_report(session, target_year=tracking_year)
    content = await asyncio.to_thread(forecast_xlsx, forecast, tracking, lang)
    name = f"pronostico_temporada_{forecast['target_year']}.xlsx"
    return Response(
        content,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
