"""Endpoint de solo lectura de la demanda de TikTok Shop por estado (ver app/state_demand.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.state_demand import state_demand_report

router = APIRouter(prefix="/api/state-demand")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def state_demand(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
) -> dict:
    """Ventas, ticket, cancelaciones y devoluciones por estado de destino."""
    return await state_demand_report(session, start=start, end=end, account=account)
