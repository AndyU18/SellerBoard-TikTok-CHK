"""Actualización manual de datos por plataforma (ver app/sync_manual.py): ruta que lanza la lectura en segundo plano.

Exige `sync.run` (escritura). Responde al instante con las fuentes que arrancaron y las que se saltó (sin configurar o ya
en curso); el avance se sigue en `GET /api/sync/status`. Las plataformas leídas son solo lectura; se escribe la base propia.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import require
from app.db import SessionLocal
from app.sync_manual import MAX_DAYS, start

router = APIRouter(prefix="/api/sync")
RUN = [Depends(require("sync.run", writes=True))]

Platform = Literal[
    "tiktok_shop",
    "tiktok_ads",
    "tiktok_organic",
    "walmart",
    "amazon",
    "redo",
    "simulator",
]


class RunBody(BaseModel):
    platforms: Annotated[list[Platform], Field(min_length=1, max_length=7)]
    days: Annotated[int | None, Field(ge=1, le=MAX_DAYS)] = (
        None  # None: desde la última lectura de cada fuente
    )


@router.post("/run", status_code=202, dependencies=RUN)
async def run(body: RunBody) -> dict[str, Any]:
    """Lanza ya la lectura de las plataformas elegidas; `skipped` trae el motivo de cada fuente que no arrancó."""
    return await start(SessionLocal, list(dict.fromkeys(body.platforms)), body.days)
