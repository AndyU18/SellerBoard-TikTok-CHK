"""Endpoint de solo lectura de las recomendaciones de precio (lógica en `app.price_advice`).

Cuelga de /api/pricing junto a /floor, /parity y /min-price: la ruta propia es /advice, sin choques.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.price_advice import HIGH_DAYS, LOW_DAYS, STEP, price_advice_report
from app.pricing import DEFAULT_TARGET_MARGIN

router = APIRouter(prefix="/api/pricing")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/advice", dependencies=VIEW)
async def price_advice(
    session: SessionDep,
    days: Annotated[int, Query(ge=7, le=365)] = 60,
    margin_floor: Annotated[float, Query(ge=0, le=0.8)] = DEFAULT_TARGET_MARGIN,
    low_days: Annotated[int, Query(ge=1, le=60)] = LOW_DAYS,
    high_days: Annotated[int, Query(ge=15, le=365)] = HIGH_DAYS,
    step: Annotated[float, Query(gt=0, le=0.3)] = STEP,
) -> dict:
    """Subir o bajar el precio de lista por SKU y canal según los días de stock, sin pasar del piso con margen mínimo."""
    return await price_advice_report(
        session, days=days, margin_floor=margin_floor, low_days=low_days, high_days=high_days, step=step
    )
