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

import polars as pl
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import time_intel as ti
from app.auth import CurrentUser, require
from app.config import settings
from app.db import get_session
from app.gold import load_gold_frame
from app.insights import build_comparison, parse_list, portfolio, top_by_bucket
from app.models import Channel, Product
from app.order_status import order_status_breakdown
from app.price_history import DEFAULT_THRESHOLD
from app.price_history import build as build_price_history
from app.price_history import list_skus as price_skus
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


class PeriodQuery:
    """Parámetros comunes de los endpoints de análisis: período, filtros de producto y cómo comparar."""

    def __init__(
        self,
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
    ) -> None:
        self.channel, self.account, self.skus, self.family = channel, account, parse_list(skus), family
        self.rolling = rolling
        try:
            self.resolved = ti.resolve(
                start, end, compare, _today(), cmp_start=cmp_start, cmp_end=cmp_end, event=event, event_year=event_year
            )
            if rolling is not None and rolling not in ti.ROLLING_WINDOWS:
                raise ti.PeriodError(f"La media móvil admite {', '.join(map(str, ti.ROLLING_WINDOWS))} días")
        except ti.PeriodError as exc:
            raise HTTPException(422, str(exc)) from exc
        if self.resolved.days > MAX_RANGE_DAYS or (self.resolved.cmp_days or 0) > MAX_RANGE_DAYS:
            raise HTTPException(422, "El rango es demasiado largo (máximo 3 años por consulta)")
        self.granularity: ti.Granularity = (
            ti.auto_granularity(self.resolved.start, self.resolved.end) if granularity == "auto" else granularity
        )

    async def load(self, session: AsyncSession) -> pl.DataFrame:
        """Una sola lectura que cubre los dos períodos y el arranque de la media móvil."""
        r = self.resolved
        first = min(d for d in (r.start, r.cmp_start) if d)
        if self.rolling:
            first = min(first, r.start - timedelta(days=self.rolling - 1))
        last = max(d for d in (r.end, r.cmp_end) if d)
        return await load_gold_frame(
            session, start=first, end=last, channel=self.channel, account=self.account, skus=self.skus, family=self.family
        )


Period = Annotated[PeriodQuery, Depends()]


@router.get("/compare")
async def compare(session: SessionDep, _user: Viewer, q: Period) -> dict:
    return build_comparison(await q.load(session), q.resolved, q.granularity, q.rolling)


@router.get("/portfolio")
async def get_portfolio(session: SessionDep, _user: Viewer, q: Period) -> dict:
    """Productos y familias con ventas, utilidad, margen, peso acumulado (Pareto) y variación contra el otro período."""
    return portfolio(await q.load(session), q.resolved)


@router.get("/top-products")
async def top_products(
    session: SessionDep,
    _user: Viewer,
    q: Period,
    metric: Literal["gross_sales", "net_profit", "units", "ad_spend"] = "gross_sales",
    n: Annotated[int, Query(ge=1, le=10)] = 3,
) -> dict:
    """Los productos que más pesan en cada cubo de tiempo, para el tooltip de la gráfica de evolución."""
    df = await q.load(session)
    r = q.resolved
    return {
        "granularity": q.granularity,
        "metric": metric,
        "buckets": top_by_bucket(df, r.start, r.end, q.granularity, metric, n),
    }


@router.get("/order-status")
async def order_status(
    session: SessionDep,
    _user: Viewer,
    start: date,
    end: date,
    account: str | None = None,
) -> dict:
    """Órdenes de TikTok Shop por estado (incluye canceladas, sin pagar y muestras), desde la foto de órdenes."""
    if end < start:
        raise HTTPException(422, "La fecha final no puede ser anterior a la inicial")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(422, "El rango es demasiado largo (máximo 3 años por consulta)")
    return await order_status_breakdown(session, start, end, account)


def _price_range(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(422, "La fecha final no puede ser anterior a la inicial")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(422, "El rango es demasiado largo (máximo 3 años por consulta)")


@router.get("/price-history/skus")
async def price_history_skus(session: SessionDep, _user: Viewer, start: date, end: date, account: str | None = None) -> list[dict]:
    """Productos de TikTok Shop vendidos en el período (con unidades y rango de precio), para el selector."""
    _price_range(start, end)
    return await price_skus(session, start, end, account)


@router.get("/price-history")
async def price_history(
    session: SessionDep,
    _user: Viewer,
    sku: Annotated[str, Query(min_length=1, max_length=80)],
    start: date,
    end: date,
    account: str | None = None,
    granularity: Literal["auto", "day", "week", "month", "quarter"] = "auto",
    step: Annotated[float | None, Query(gt=0, le=500, description="Ancho de cada nivel de precio en dólares")] = None,
    threshold: Annotated[float, Query(ge=0.01, le=0.5, description="Cambio mínimo de precio que cuenta (0.03 = 3 %)")] = DEFAULT_THRESHOLD,
    basis: Annotated[Literal["paid", "own"], Query(description="paid = neto de todo descuento; own = tu precio, antes del descuento de TikTok")] = "paid",
    promo: Annotated[Literal["all", "no_platform", "none"], Query(description="Qué unidades con promoción se dejan fuera")] = "all",
) -> dict:
    """A cuánto se vendió un producto de TikTok Shop, cuándo, y qué pasó con las unidades (desde la foto de órdenes).

    El precio nunca incluye impuesto (TikTok lo registra aparte). `basis` y `promo` controlan el efecto de las promociones.
    """
    _price_range(start, end)
    chosen = ti.auto_granularity(start, end) if granularity == "auto" else granularity
    return await build_price_history(session, sku, start, end, account, chosen, step, threshold, basis, promo)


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
