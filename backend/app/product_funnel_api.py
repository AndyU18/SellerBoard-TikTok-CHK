"""Endpoint de solo lectura del embudo por producto de TikTok Shop (ver app/product_funnel.py)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.product_funnel import product_funnel_report

router = APIRouter(prefix="/api/product-funnel")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def product_funnel(session: SessionDep, snapshot: date | None = None) -> dict:
    """Impresiones → visitas → órdenes por producto, origen del GMV y productos a revisar o escalar."""
    return await product_funnel_report(session, snapshot=snapshot)
