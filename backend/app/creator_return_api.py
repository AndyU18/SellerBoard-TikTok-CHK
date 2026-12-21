"""Endpoint de solo lectura del retorno por creador (ver app/creator_return.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.creator_return import creator_return_report
from app.db import get_session

router = APIRouter(prefix="/api/creator-return")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def creator_return(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 300,
) -> dict:
    """Comisión y muestras contra ventas atribuidas, más el embudo de videos por creador."""
    return await creator_return_report(session, start=start, end=end, limit=limit)
