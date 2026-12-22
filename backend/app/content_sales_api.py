"""Endpoint de solo lectura: contenido (videos y LIVE) -> ventas por SKU, con el desfase entre publicar y vender."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.content_sales import content_sales_report
from app.db import get_session
from app.lang import LangDep, tr

router = APIRouter(prefix="/api/content-sales")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
MAX_RANGE_DAYS = 366


@router.get("", dependencies=VIEW)
async def content_sales(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    """Ranking de videos y LIVE, ventas por SKU, mezcla diaria por origen y desfase publicar -> vender."""
    if start and end and (end < start or (end - start).days > MAX_RANGE_DAYS):
        raise HTTPException(
            422, tr(lang, "El rango de fechas no es válido (máximo un año).")
        )
    return await content_sales_report(session, start=start, end=end)
