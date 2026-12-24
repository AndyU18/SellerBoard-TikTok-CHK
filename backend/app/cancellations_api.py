"""Endpoint de solo lectura de las cancelaciones de TikTok Shop (ver app/cancellations.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.cancellation_packages import cancellation_packages
from app.cancellations import cancellations_report
from app.db import get_session

router = APIRouter(prefix="/api/cancellations")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def cancellations(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
) -> dict:
    """Cancelaciones por causa, motivo, mes y SKU, con la parte evitable (stock y operación)."""
    return await cancellations_report(session, start=start, end=end, account=account)


@router.get("/packages", dependencies=VIEW)
async def cancellations_packages(session: SessionDep, start: date | None = None, end: date | None = None) -> dict:
    """Hasta dónde llegó cada orden cancelada: sin paquete, paquete cancelado o enviada igual."""
    return await cancellation_packages(session, start=start, end=end)
