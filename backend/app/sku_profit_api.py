"""Endpoint de solo lectura de la utilidad por producto y mes (ver app/sku_profit.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.models import Channel
from app.sku_profit import sku_profit_report

router = APIRouter(prefix="/api/sku-profit")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def sku_profit(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    channel: Channel | None = None,
    account: str | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    only_loss: bool = False,
) -> dict:
    """Utilidad (antes de publicidad) por SKU y por mes, con veredicto: pierde, deja poco u ok."""
    return await sku_profit_report(
        session,
        start=start,
        end=end,
        channel=channel,
        account=account,
        q=q,
        only_loss=only_loss,
    )
