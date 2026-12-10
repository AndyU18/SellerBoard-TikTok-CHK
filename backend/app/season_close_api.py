"""Endpoint de solo lectura del cierre de temporada (lógica en `app.season_close`).

Cuelga de /api/planner (el cierre usa el plan de inventario y vive en esa pantalla): /api/planner/season.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.season_close import DEFAULT_MARKDOWN_DAYS, season_close_report

router = APIRouter(prefix="/api/planner")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]


@router.get("/season", dependencies=VIEW)
async def season_close(
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    markdown_days: Annotated[int, Query(ge=0, le=60)] = DEFAULT_MARKDOWN_DAYS,
    match: Annotated[str | None, Query(max_length=200, description="Palabras (separadas por coma) del SKU o nombre")] = None,
) -> dict:
    """Vendido por SKU en la temporada, cuándo liquidar y capital que queda inmovilizado (por defecto 1-oct a 25-dic)."""
    if start and end and start >= end:
        raise HTTPException(422, "La fecha de inicio debe ser anterior a la de cierre.")
    return await season_close_report(
        session, start=start, end=end, markdown_days=markdown_days, match=(match or "").split(",") if match else None
    )
