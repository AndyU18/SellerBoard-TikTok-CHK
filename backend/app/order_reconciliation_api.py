"""Endpoint de solo lectura de la conciliación por orden de TikTok Shop (ver app/order_reconciliation.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.order_reconciliation import GRACE_DAYS, order_reconciliation_report

router = APIRouter(prefix="/api/order-reconciliation")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def order_reconciliation(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
    grace_days: Annotated[int, Query(ge=1, le=120)] = GRACE_DAYS,
) -> dict:
    """Órdenes sin liquidar, comisiones de más, reembolsos sin respaldo, ajustes y estados de cuenta que no cuadran."""
    return await order_reconciliation_report(
        session, start=start, end=end, account=account, grace_days=grace_days
    )
