"""Endpoint de solo lectura del efecto de promociones y cupones de TikTok Shop (ver app/promo_effect.py)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.promo_effect import promo_effect_report

router = APIRouter(prefix="/api/promo-effect")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("", dependencies=VIEW)
async def promo_effect(session: SessionDep) -> dict:
    """Qué promociones dejaron utilidad y cuáles regalaron margen, y cuánto cuestan los cupones."""
    return await promo_effect_report(session)
