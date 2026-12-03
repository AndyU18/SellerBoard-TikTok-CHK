"""Reporte mensual de TikTok Shop: catálogo, opciones de filtro, vista previa, exportación y plantillas.

- GET    /api/reports/tiktok-monthly/catalog          hojas, tablas, métricas, familias, canales y pendientes
- GET    /api/reports/tiktok-monthly/skus             SKU vendidos en una ventana (opciones del filtro de SKU)
- POST   /api/reports/tiktok-monthly/preview          el reporte con las primeras `rows` filas de cada tabla
- POST   /api/reports/tiktok-monthly/export           el reporte completo: ?format=xlsx (Excel) o csv (ZIP)
- GET    /api/reports/tiktok-monthly/templates        plantillas de fábrica + propias + compartidas
- POST   /api/reports/tiktok-monthly/templates        guarda una plantilla
- PUT    /api/reports/tiktok-monthly/templates/{id}   la cambia (dueño o administrador)
- DELETE /api/reports/tiktok-monthly/templates/{id}   la borra (dueño o administrador)

Todas exigen `profit.view`; las que escriben marcan al usuario en la auditoría. Las reglas de las
plantillas viven en app.report_templates y la validación en app.tiktok_report_schemas. El nombre del
archivo sale solo de las fechas validadas.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser, require
from app.db import get_session
from app.lang import LangDep
from app.report_templates import (
    TemplateError,
    create_template,
    delete_template,
    list_templates,
    update_template,
)
from app.tiktok_monthly_report import build_report, catalog, sku_options
from app.tiktok_report_export import to_csv_zip, to_xlsx
from app.tiktok_report_schemas import MAX_DAYS, ReportRequest, TemplateIn, TemplateOut

router = APIRouter(prefix="/api/reports/tiktok-monthly")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
Viewer = Annotated[CurrentUser, Depends(require("profit.view"))]
Editor = Annotated[CurrentUser, Depends(require("profit.view", writes=True))]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PACIFIC = ZoneInfo("America/Los_Angeles")  # el reporte fecha en hora del Pacífico, como Seller Center


def _today() -> date:
    return datetime.now(PACIFIC).date()


def _http(exc: TemplateError) -> HTTPException:
    return HTTPException(exc.status, exc.message)


# --------------------------------------------------------------------------------------- reporte
@router.get("/catalog", dependencies=VIEW)
async def get_catalog() -> dict:
    return catalog()


@router.get("/skus", dependencies=VIEW)
async def get_skus(session: SessionDep, start: date, end: date) -> list[dict]:
    if start > end or (end - start).days + 1 > MAX_DAYS:
        raise HTTPException(422, f"Ventana inválida: la inicial va antes de la final y no pasa de {MAX_DAYS} días")
    return await sku_options(session, start, end)


@router.post("/preview", dependencies=VIEW)
async def preview(
    req: ReportRequest, session: SessionDep, lang: LangDep, rows: Annotated[int, Query(ge=1, le=500)] = 25
) -> dict:
    report = await build_report(session, req.to_params(), lang)
    for s in report["sections"]:
        for t in s["tables"]:
            t["total_rows"] = len(t["rows"])
            t["rows"] = t["rows"][:rows]
    return report


@router.post("/export", dependencies=VIEW)
async def export(
    req: ReportRequest, session: SessionDep, lang: LangDep, format: Literal["xlsx", "csv"] = "xlsx"
) -> Response:
    params = req.to_params()
    report = await build_report(session, params, lang)
    stem = f"tiktok_mensual_{params.start.isoformat()}_{params.end.isoformat()}"
    if format == "xlsx":
        body, media, ext = to_xlsx(report, lang), XLSX, "xlsx"
    else:
        body, media, ext = to_csv_zip(report, lang), "application/zip", "zip"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'})


# --------------------------------------------------------------------------------------- plantillas
@router.get("/templates")
async def get_templates(session: SessionDep, user: Viewer) -> list[TemplateOut]:
    return await list_templates(session, user, _today())


@router.post("/templates", status_code=status.HTTP_201_CREATED)
async def post_template(data: TemplateIn, session: SessionDep, user: Editor) -> TemplateOut:
    try:
        out = await create_template(session, user, data, _today())
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return out


@router.put("/templates/{template_id}")
async def put_template(template_id: str, data: TemplateIn, session: SessionDep, user: Editor) -> TemplateOut:
    try:
        out = await update_template(session, user, template_id, data, _today())
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return out


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_template(template_id: str, session: SessionDep, user: Editor) -> Response:
    try:
        await delete_template(session, user, template_id)
    except TemplateError as exc:
        raise _http(exc) from exc
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
