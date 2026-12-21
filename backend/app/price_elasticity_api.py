"""Endpoint de solo lectura de la elasticidad de precio de TikTok (ver app/price_elasticity.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.price_elasticity import DEFAULT_FEE_RATE, price_elasticity_report

router = APIRouter(prefix="/api/price-elasticity")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def price_elasticity(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
    fee_rate: Annotated[
        float,
        Query(ge=0, lt=1, description="Comisión supuesta para el punto de equilibrio"),
    ] = DEFAULT_FEE_RATE,
) -> dict:
    """Cuánto suben las unidades por cada punto de descuento, por SKU y en conjunto."""
    return await price_elasticity_report(
        session, start=start, end=end, account=account, fee_rate=fee_rate
    )
