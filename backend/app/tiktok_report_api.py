"""Reporte mensual de TikTok Shop: catálogo de indicadores, vista previa y exportación.

- GET  /api/reports/tiktok-monthly/catalog   secciones (hojas), tablas, métricas del resumen y pendientes
- POST /api/reports/tiktok-monthly/preview   el reporte con las primeras `rows` filas de cada tabla
- POST /api/reports/tiktok-monthly/export    el reporte completo: ?format=xlsx (Excel) o csv (ZIP)

Todas exigen `profit.view`. El nombre del archivo sale solo de las fechas validadas.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.tiktok_monthly_report import (
    GLANCE_METRICS,
    SECTION_BY_ID,
    ReportParams,
    build_report,
    catalog,
    previous_window,
)
from app.tiktok_report_export import to_csv_zip, to_xlsx

router = APIRouter(prefix="/api/reports/tiktok-monthly")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
MAX_DAYS = 366
TABLE_IDS = {f"{s.id}.{t.id}" for s in SECTION_BY_ID.values() for t in s.tables}
METRIC_IDS = {m[0] for m in GLANCE_METRICS}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ReportRequest(BaseModel):
    start: date
    end: date
    prev_start: date | None = None
    prev_end: date | None = None
    family: Literal["victoria", "navidad"] | None = None
    include_cancelled: bool = True
    sections: list[str] | None = Field(default=None, max_length=50)
    tables: list[str] | None = Field(default=None, max_length=200)
    metrics: list[str] | None = Field(default=None, max_length=100)


def _check_window(a: date, b: date, label: str) -> None:
    if a > b:
        raise HTTPException(422, f"{label}: la fecha inicial no puede ser posterior a la final")
    if (b - a).days + 1 > MAX_DAYS:
        raise HTTPException(422, f"{label}: la ventana no puede pasar de {MAX_DAYS} días")


def _subset(values: list[str] | None, allowed: set[str], label: str) -> frozenset[str] | None:
    if values is None:
        return None
    unknown = set(values) - allowed
    if unknown:
        raise HTTPException(422, f"{label} desconocido(s): {', '.join(sorted(unknown))}")
    return frozenset(values)


def to_params(req: ReportRequest) -> ReportParams:
    _check_window(req.start, req.end, "Ventana del reporte")
    if (req.prev_start is None) != (req.prev_end is None):
        raise HTTPException(422, "La ventana de comparación necesita fecha inicial y final")
    if req.prev_start and req.prev_end:
        prev_start, prev_end = req.prev_start, req.prev_end
        _check_window(prev_start, prev_end, "Ventana de comparación")
    else:
        prev_start, prev_end = previous_window(req.start, req.end)
    return ReportParams(
        start=req.start, end=req.end, prev_start=prev_start, prev_end=prev_end, family=req.family,
        include_cancelled=req.include_cancelled,
        sections=_subset(req.sections, set(SECTION_BY_ID), "Sección"),
        tables=_subset(req.tables, TABLE_IDS, "Tabla"),
        metrics=_subset(req.metrics, METRIC_IDS, "Métrica"),
    )


@router.get("/catalog", dependencies=VIEW)
async def get_catalog() -> dict:
    return catalog()


@router.post("/preview", dependencies=VIEW)
async def preview(
    req: ReportRequest, session: SessionDep, rows: Annotated[int, Query(ge=1, le=500)] = 25
) -> dict:
    report = await build_report(session, to_params(req))
    for s in report["sections"]:
        for t in s["tables"]:
            t["total_rows"] = len(t["rows"])
            t["rows"] = t["rows"][:rows]
    return report


@router.post("/export", dependencies=VIEW)
async def export(
    req: ReportRequest, session: SessionDep, format: Literal["xlsx", "csv"] = "xlsx"
) -> Response:
    params = to_params(req)
    report = await build_report(session, params)
    stem = f"tiktok_mensual_{params.start.isoformat()}_{params.end.isoformat()}"
    if format == "xlsx":
        body, media, ext = to_xlsx(report), XLSX, "xlsx"
    else:
        body, media, ext = to_csv_zip(report), "application/zip", "zip"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'})
