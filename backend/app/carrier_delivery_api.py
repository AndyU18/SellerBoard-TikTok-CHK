"""Endpoint de solo lectura de tiempos de entrega por transportista (ver app/carrier_delivery.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.carrier_delivery import carrier_delivery_report
from app.db import get_session

router = APIRouter(prefix="/api/carrier-delivery")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def carrier_delivery(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
) -> dict:
    """Días de entrega, puntualidad y paquetes demorados por transportista y por estado."""
    return await carrier_delivery_report(session, start=start, end=end, account=account)
