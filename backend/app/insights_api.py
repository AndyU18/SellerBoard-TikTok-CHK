"""Motor de períodos y filtros del tablero.

Lectura (permiso `profit.view`):
  GET  /api/insights/compare          período actual contra otro justo (por día de la semana, mismo tramo del mes,
                                      rango libre o evento móvil), con granularidad automática, media móvil,
                                      proyección de cierre y promedios diarios si los períodos duran distinto
  GET  /api/insights/filter-options   familias y SKU disponibles para los selectores
  GET  /api/insights/events           fechas de los eventos móviles (Black Friday, Navidad, Semana Santa...)
  GET  /api/insights/views            vistas guardadas (propias y compartidas)

Escritura de vistas (mismo permiso, queda en la auditoría): POST / PUT /{id} / DELETE /{id}.
Las reglas de comparación y su porqué están en app/time_intel.py.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import time_intel as ti
from app.auth import CurrentUser, require
from app.config import settings
from app.db import get_session
from app.gold import load_gold_frame
from app.insights import build_comparison, parse_list
from app.models import Channel, Product
from app.report_templates import TemplateError
from app.scope_views import (
    ViewIn,
    ViewOut,
    create_view,
    delete_view,
    list_views,
    update_view,
)
from app.tiktok_monthly_report import FAMILIES, fam_of

router = APIRouter(prefix="/api/insights")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
Viewer = Annotated[CurrentUser, Depends(require("profit.view"))]
Editor = Annotated[CurrentUser, Depends(require("profit.view", writes=True))]
MAX_RANGE_DAYS = 3 * 366  # tope de seguridad: tres años por consulta


def _today() -> date:
    return datetime.now(ZoneInfo(settings.report_timezone)).date()


@router.get("/compare")
async def compare(
    session: SessionDep,
    _user: Viewer,
    start: date,
    end: date,
    channel: Channel | None = None,
    account: str | None = None,
    skus: str | None = None,
    family: Literal["victoria", "navidad"] | None = None,
    granularity: Literal["auto", "day", "week", "month", "quarter"] = "auto",
    compare: ti.CompareMode = "none",
    cmp_start: date | None = None,
    cmp_end: date | None = None,
    event: str | None = None,
    event_year: Annotated[int | None, Query(ge=2020, le=2100)] = None,
    rolling: Annotated[int | None, Query(description="Media móvil en días: 7, 28 o 90")] = None,
) -> dict:
    try:
        resolved = ti.resolve(
            start, end, compare, _today(), cmp_start=cmp_start, cmp_end=cmp_end, event=event, event_year=event_year
        )
        if rolling is not None and rolling not in ti.ROLLING_WINDOWS:
            raise ti.PeriodError(f"La media móvil admite {', '.join(map(str, ti.ROLLING_WINDOWS))} días")
    except ti.PeriodError as exc:
        raise HTTPException(422, str(exc)) from exc
    if resolved.days > MAX_RANGE_DAYS or (resolved.cmp_days or 0) > MAX_RANGE_DAYS:
        raise HTTPException(422, "El rango es demasiado largo (máximo 3 años por consulta)")

    chosen = ti.auto_granularity(resolved.start, resolved.end) if granularity == "auto" else granularity
    # Una sola lectura que cubre los dos períodos y el arranque de la media móvil.
    first = min(d for d in (resolved.start, resolved.cmp_start) if d)
    if rolling:
        first = min(first, resolved.start - timedelta(days=rolling - 1))
    last = max(d for d in (resolved.end, resolved.cmp_end) if d)
    df = await load_gold_frame(
        session, start=first, end=last, channel=channel, account=account, skus=parse_list(skus), family=family
    )
    return build_comparison(df, resolved, chosen, rolling)


@router.get("/filter-options")
async def filter_options(session: SessionDep, _user: Viewer) -> dict:
    products = (await session.execute(select(Product.sku, Product.name).order_by(Product.sku))).all()
    return {
        "families": [{"key": key, "label": label} for key, label in FAMILIES.items()],
        "skus": [{"sku": sku, "name": name, "family": fam_of(sku, name)} for sku, name in products if sku],
        "granularities": list(ti.GRANULARITIES),
        "compare_modes": list(ti.COMPARE_MODES),
        "rolling_windows": list(ti.ROLLING_WINDOWS),
    }


@router.get("/events")
async def events(_user: Viewer, year: Annotated[int | None, Query(ge=2020, le=2100)] = None) -> dict:
    y = year or _today().year
    return {"year": y, "events": ti.event_catalog(y), "previous": ti.event_catalog(y - 1)}


def _http(exc: TemplateError) -> HTTPException:
    return HTTPException(exc.status, exc.message)


@router.get("/views")
async def get_views(session: SessionDep, user: Viewer) -> list[ViewOut]:
    return await list_views(session, user)


@router.post("/views", status_code=status.HTTP_201_CREATED)
async def post_view(data: ViewIn, session: SessionDep, user: Editor) -> ViewOut:
    try:
        out = await create_view(session, user, data)
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return out


@router.put("/views/{view_id}")
async def put_view(view_id: str, data: ViewIn, session: SessionDep, user: Editor) -> ViewOut:
    try:
        out = await update_view(session, user, view_id, data)
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return out


@router.delete("/views/{view_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_view(view_id: str, session: SessionDep, user: Editor) -> Response:
    try:
        await delete_view(session, user, view_id)
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
