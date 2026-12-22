"""Endpoint de solo lectura: confianza de las cifras (insignias de calidad) para el rango y filtros activos."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.data_trust import data_trust_report
from app.db import get_session
from app.insights import parse_list
from app.lang import LangDep, tr
from app.models import Channel

router = APIRouter(prefix="/api/data-trust")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 366


@router.get("", dependencies=VIEW)
async def data_trust(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    channel: Channel | None = None,
    account: str | None = None,
    skus: str | None = None,
    family: Literal["victoria", "navidad"] | None = None,
) -> dict[str, Any]:
    """Nivel de confianza de cada KPI del encabezado: parcial, atrasado, sin costo, sin comisión o con reembolsos abiertos."""
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(
            422, tr(lang, "El rango de fechas no es válido (máximo un año).")
        )
    return await data_trust_report(
        session,
        start=start,
        end=end,
        channel=channel,
        account=account,
        skus=parse_list(skus),
        family=family,
    )
