"""Endpoints del simulador de inventario (ver app/inventory_simulator.py). Solo lectura: no guarda nada en la base."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.inventory_simulator import (
    ALL,
    DEFAULT_GROWTH_DAMPING,
    DEFAULT_SIGMA,
    simulation_report,
    simulator_defaults,
)
from app.inventory_simulator_backtest import BACKTEST_SIMS, backtest_report
from app.inventory_simulator_export import simulation_xlsx
from app.lang import LangDep, tr

router = APIRouter(prefix="/api/inventory-simulator")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class PricePoint(BaseModel):
    """Precio especial desde una fecha (p. ej. la semana del Black Friday)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    price: float = Field(gt=0, le=100_000)


class SimulateIn(BaseModel):
    """Lo que el usuario fija; todo lo omitido se toma calibrado del historial."""

    sku: str = Field(default=ALL, min_length=1, max_length=64)
    units: int = Field(ge=1, le=1_000_000)
    start: date | None = None
    deadline: date | None = None
    price: float | None = Field(default=None, gt=0, le=100_000)
    ads_budget: float | None = Field(default=None, ge=0, le=100_000_000)
    unit_cost: float | None = Field(default=None, ge=0, le=100_000)
    fee_rate: float | None = Field(default=None, ge=0, lt=0.95)
    refund_rate: float | None = Field(default=None, ge=0, le=0.5)
    growth: float | None = Field(default=None, ge=-0.9, le=5.0)
    growth_damping: float = Field(default=DEFAULT_GROWTH_DAMPING, ge=0, le=1)
    price_elasticity: float | None = Field(default=None, ge=-6, le=-0.1)
    ads_beta: float | None = Field(default=None, ge=0.05, le=1.0)
    organic_share: float | None = Field(default=None, ge=0, le=1)
    sigma: float | None = Field(default=None, ge=0, le=1.5)
    leftover_recovery: float | None = Field(default=None, ge=0, le=1)
    season_demand: float | None = Field(default=None, gt=0, le=10_000_000)
    price_plan: list[PricePoint] = Field(default_factory=list, max_length=6)
    n_sims: int = Field(default=2000, ge=200, le=5000)
    seed: int = Field(default=7, ge=0, le=2**31 - 1)

    def sim_params(self) -> dict[str, Any]:
        data = self.model_dump(exclude={"sku", "growth_damping", "price_plan"})
        data["price_plan"] = [
            {"from": x.from_, "price": x.price} for x in self.price_plan
        ]
        return data


def _check(report: dict[str, Any], lang: Any) -> dict[str, Any]:
    if report.get("error") == "unknown_sku":
        raise HTTPException(
            404, tr(lang, "Ese SKU no tiene historial de ventas diarias.")
        )
    if report.get("error") == "no_holdout":
        raise HTTPException(
            409,
            tr(
                lang,
                "Aún no hay una temporada completa de entrenamiento y otra posterior para probar el modelo.",
            ),
        )
    if report.get("error"):
        raise HTTPException(
            409,
            tr(
                lang,
                "Aún no hay historial de ventas diarias: aplica la migración del simulador.",
            ),
        )
    return report


@router.get("/defaults", dependencies=VIEW)
async def defaults(
    session: SessionDep,
    lang: LangDep,
    sku: Annotated[str, Query(min_length=1, max_length=64)] = ALL,
    growth_damping: Annotated[float, Query(ge=0, le=1)] = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Calibración del historial para un SKU (o la marca) y los valores iniciales del formulario."""
    return _check(
        await simulator_defaults(session, sku=sku, growth_damping=growth_damping), lang
    )


@router.get("/backtest", dependencies=VIEW)
async def backtest(
    session: SessionDep,
    lang: LangDep,
    sigma: Annotated[float, Query(ge=0, le=1.5)] = DEFAULT_SIGMA,
    growth_damping: Annotated[float, Query(ge=0, le=1)] = DEFAULT_GROWTH_DAMPING,
    n_sims: Annotated[int, Query(ge=300, le=5000)] = BACKTEST_SIMS,
) -> dict[str, Any]:
    """Pronóstico a ciegas de las temporadas pasadas contra lo vendido: cobertura, sesgo, crecimiento y canales nuevos."""
    return _check(
        await backtest_report(
            session, sigma=sigma, damping=growth_damping, n_sims=n_sims
        ),
        lang,
    )


@router.post("/run", dependencies=VIEW)
async def run(body: SimulateIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Simula el lote y devuelve probabilidades, curva de inventario, riesgo por tamaño de lote y sensibilidades."""
    report = await simulation_report(
        session,
        sku=body.sku,
        params=body.sim_params(),
        growth_damping=body.growth_damping,
    )
    return _check(report, lang)


@router.post("/export", dependencies=VIEW)
async def export(body: SimulateIn, session: SessionDep, lang: LangDep) -> Response:
    """La misma simulación en Excel (una hoja por tema)."""
    report = _check(
        await simulation_report(
            session,
            sku=body.sku,
            params=body.sim_params(),
            growth_damping=body.growth_damping,
        ),
        lang,
    )
    content = await asyncio.to_thread(simulation_xlsx, report, lang)
    name = f"simulacion_{body.sku}_{report['params']['start']}.xlsx"
    return Response(
        content,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
