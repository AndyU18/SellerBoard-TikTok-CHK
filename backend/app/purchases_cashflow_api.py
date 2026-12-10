"""Endpoint de solo lectura de las compras en el flujo de caja (lógica en `app.purchases_cashflow`).

Cuelga de /api/cashflow junto a /cashflow/projection: la ruta propia es /cashflow/purchases, sin choques.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.purchases_cashflow import (
    DEFAULT_FOB_DAYS_BEFORE,
    DEFAULT_HORIZON_DAYS,
    purchases_cashflow_report,
)

router = APIRouter(prefix="/api")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/cashflow/purchases", dependencies=VIEW)
async def cashflow_purchases(
    session: SessionDep,
    horizon_days: Annotated[int, Query(ge=14, le=180)] = DEFAULT_HORIZON_DAYS,
    fob_days_before: Annotated[int, Query(ge=0, le=120)] = DEFAULT_FOB_DAYS_BEFORE,
    transit_fob_paid: bool = True,
    include_suggested: bool = False,
) -> dict:
    """Pagos por órdenes en producción, embarques en tránsito y pedidos sugeridos, contra lo que se espera cobrar."""
    return await purchases_cashflow_report(
        session,
        horizon_days=horizon_days,
        fob_days_before=fob_days_before,
        transit_fob_paid=transit_fob_paid,
        include_suggested=include_suggested,
    )
