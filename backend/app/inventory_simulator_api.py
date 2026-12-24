"""Endpoints del simulador de inventario (ver app/inventory_simulator.py). Solo lectura: no guarda nada en la base."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.db import get_session
from app.inventory_simulator import (
    ALL,
    DEFAULT_GROWTH_DAMPING,
    DEFAULT_SIGMA,
)
from app.inventory_simulator_ads import TOP_PRODUCTS as ADS_TOP_PRODUCTS
from app.inventory_simulator_ads import ads_report
from app.inventory_simulator_backtest import BACKTEST_SIMS, backtest_report
from app.inventory_simulator_base import (
    COST_MIN,
    PRICE_MIN,
    VOLUME_MIN,
    base_report,
)
from app.inventory_simulator_base import TOP_PRODUCTS as BASE_TOP_PRODUCTS
from app.inventory_simulator_budget import MAX_SKUS, budget_for
from app.inventory_simulator_cannibalization import cannibalization_report
from app.inventory_simulator_channels import defaults_for, report_for
from app.inventory_simulator_events import (
    DISCOUNT_MAX,
    LIFT_MAX,
    LIFT_MIN,
    MAX_EVENTS,
    NAME_MAX,
)
from app.inventory_simulator_export import simulation_xlsx
from app.inventory_simulator_extremes import CASES as EXTREME_CASES
from app.inventory_simulator_extremes import extremes_for
from app.inventory_simulator_history import TOP_PRODUCTS, history_report
from app.inventory_simulator_joint import joint_for
from app.inventory_simulator_lab import (
    STRESS_CASES,
    optimize_for,
    stress_for,
    variables_for,
)
from app.inventory_simulator_lab_export import optimization_xlsx, stress_xlsx
from app.inventory_simulator_monitor import reliability_report
from app.inventory_simulator_order import order_plan_for
from app.inventory_simulator_peaks import TOP_N, peaks_report
from app.inventory_simulator_plans import MAX_PLANS, MIN_PLANS, compare_for
from app.inventory_simulator_pricing import (
    MAX_SCENARIOS,
    MAX_SWEEP_PRICES,
    pricing_report,
    sweep_for,
)
from app.inventory_simulator_supply import (
    GOAL_KEYS,
    MAX_RESTOCKS,
    goals_for,
    staged_for,
    suggest_for,
)
from app.inventory_simulator_timeline import timeline_for
from app.inventory_simulator_validation import channel_validation_report
from app.inventory_simulator_whatif import MAX_RANGE_DAYS, whatif_report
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


class EventIn(BaseModel):
    """Un evento propio: promoción, pico o caída entre dos fechas (ver inventory_simulator_events.py)."""

    name: str = Field(default="", max_length=NAME_MAX)
    start: date
    end: date
    lift: float = Field(default=1.0, ge=LIFT_MIN, le=LIFT_MAX)  # factor de demanda: 1.5 = +50 %
    discount: float = Field(default=0.0, ge=0, le=DISCOUNT_MAX)  # descuento de precio en esos días

    @model_validator(mode="after")
    def _dates(self) -> EventIn:
        if self.end < self.start:
            raise ValueError("end must not be before start")
        return self


class ChannelInput(BaseModel):
    """Lo que el usuario fija de un canal en la vista de suma de canales; lo omitido sale calibrado de ese canal."""

    price: float | None = Field(default=None, gt=0, le=100_000)
    ads_budget: float | None = Field(default=None, ge=0, le=100_000_000)
    fee_rate: float | None = Field(default=None, ge=0, lt=0.95)
    refund_rate: float | None = Field(default=None, ge=0, le=0.5)
    growth: float | None = Field(default=None, ge=-0.9, le=5.0)
    price_elasticity: float | None = Field(default=None, ge=-6, le=-0.1)


class SimulateIn(BaseModel):
    """Lo que el usuario fija; todo lo omitido se toma calibrado del historial."""

    sku: str = Field(default=ALL, min_length=1, max_length=64)
    # vista: omitido = mezcla de canales (la de siempre); un canal (amazon, tiktok_shop, walmart); "ALL" = suma de canales
    channel: str | None = Field(default=None, min_length=1, max_length=32)
    channels: dict[str, ChannelInput] = Field(default_factory=dict, max_length=8)
    channel_corr: float = Field(default=0.5, ge=0, le=1)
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
    ads_curvature: float | None = Field(default=None, ge=-0.5, le=0.0)
    freight_per_unit: float | None = Field(default=None, ge=0, le=10_000)
    duty_rate: float | None = Field(default=None, ge=0, le=2)
    lot_fixed_cost: float | None = Field(default=None, ge=0, le=100_000_000)
    storage_per_unit_month: float | None = Field(default=None, ge=0, le=10_000)
    organic_share: float | None = Field(default=None, ge=0, le=1)
    sigma: float | None = Field(default=None, ge=0, le=1.5)
    leftover_recovery: float | None = Field(default=None, ge=0, le=1)
    season_demand: float | None = Field(default=None, gt=0, le=10_000_000)
    price_plan: list[PricePoint] = Field(default_factory=list, max_length=6)
    events: list[EventIn] = Field(default_factory=list, max_length=MAX_EVENTS)
    n_sims: int = Field(default=2000, ge=200, le=5000)
    seed: int = Field(default=7, ge=0, le=2**31 - 1)

    def sim_params(self) -> dict[str, Any]:
        data = self.model_dump(
            exclude={
                "sku",
                "growth_damping",
                "price_plan",
                "channel",
                "channels",
                "channel_corr",
                "objective",
                "max_p_loss",
                "min_p_deadline",
                "max_capital",
                "cases",
                "use_optimum",
                "name",
                "plans",
                "lead_time_days",
                "restocks",
                "delay_days",
                "initial_delay_days",
                "max_restocks",
                "earliest",
                *GOAL_KEYS,
            }
        )
        data["price_plan"] = [
            {"from": x.from_, "price": x.price} for x in self.price_plan
        ]
        data["events"] = [e.model_dump() for e in self.events]
        return data

    def channel_inputs(self) -> dict[str, dict[str, Any]]:
        return {c: v.model_dump() for c, v in self.channels.items()}


class PlanIn(BaseModel):
    """Un plan por comparar: su lote, su precio (o precios por fecha) y sus anuncios; lo omitido sale del supuesto común."""

    name: str = Field(default="", max_length=NAME_MAX)
    units: int = Field(ge=1, le=1_000_000)
    price: float | None = Field(default=None, gt=0, le=100_000)
    ads_budget: float | None = Field(default=None, ge=0, le=100_000_000)
    price_plan: list[PricePoint] = Field(default_factory=list, max_length=6)


class ComparePlansIn(SimulateIn):
    """Compara planes de precio y lote con los mismos supuestos. Los campos comunes de `SimulateIn` aplican a todos; su
    `units`, `price`, `ads_budget` y `price_plan` no se usan: cada plan trae los suyos."""

    units: int = Field(default=1, ge=1, le=1_000_000)
    n_sims: int = Field(default=800, ge=200, le=2000)
    plans: list[PlanIn] = Field(min_length=MIN_PLANS, max_length=MAX_PLANS)

    def plan_dicts(self) -> list[dict[str, Any]]:
        return [
            {
                "name": x.name,
                "units": x.units,
                "price": x.price,
                "ads_budget": x.ads_budget,
                "price_plan": [(p.from_, p.price) for p in x.price_plan],
            }
            for x in self.plans
        ]


class PriceSweepIn(SimulateIn):
    """Barrido de precio para el próximo lote: los supuestos comunes de `SimulateIn` (su `units` es el lote) y, además de la
    rejilla de precios, los precios z que se quieran ver."""

    n_sims: int = Field(default=400, ge=200, le=2000)
    prices: list[Annotated[float, Field(gt=0, le=100_000)]] = Field(
        default_factory=list, max_length=MAX_SWEEP_PRICES
    )


class OptimizeIn(SimulateIn):
    """Optimización de precio x anuncios x lote. `units` es el lote de referencia (la rejilla va de 0.25x a 2.5x)."""

    objective: Literal["mean", "p10"] = (
        "mean"  # utilidad promedio o la del escenario malo (10 %)
    )
    max_p_loss: float = Field(
        default=1.0, ge=0, le=1
    )  # tope de probabilidad de pérdida
    min_p_deadline: float = Field(
        default=0.0, ge=0, le=1
    )  # mínimo de probabilidad de agotarse a tiempo


class OptimalPointIn(SimulateIn):
    """Punto óptimo conjunto de precio, anuncios y lote. `units` es el lote de referencia (la rejilla va de 0.25x a 2.5x)."""

    objective: Literal["mean", "p10", "roi"] = (
        "mean"  # utilidad promedio, utilidad del escenario malo (10 %) o retorno sobre el capital
    )
    max_p_loss: float = Field(default=1.0, ge=0, le=1)
    min_p_deadline: float = Field(default=0.0, ge=0, le=1)
    max_capital: float | None = Field(default=None, gt=0, le=1_000_000_000)
    n_sims: int = Field(default=250, ge=200, le=2000)


class OrderPlanIn(OptimizeIn):
    """Lote (el óptimo o el del plan) contra lo que ya tiene el planificador: pedido neto y fecha límite."""

    use_optimum: bool = True
    lead_time_days: int = Field(
        default=60, ge=1, le=365
    )  # plazo de entrega: el mismo que el planificador


class RestockIn(BaseModel):
    """Una reposición: llega a la bodega el día `day` y desde ahí se puede vender."""

    day: date
    units: int = Field(ge=1, le=1_000_000)


class StagedIn(SimulateIn):
    """Plan escalonado: `units` es el lote inicial (llega el día de inicio) y `restocks` las reposiciones."""

    restocks: list[RestockIn] = Field(default_factory=list, max_length=MAX_RESTOCKS)
    delay_days: int = Field(default=0, ge=0, le=120)  # retraso de cada reposición (riesgo de proveedor)
    initial_delay_days: int = Field(default=0, ge=0, le=120)  # retraso del lote inicial


class SuggestRestocksIn(SimulateIn):
    """Pide al simulador cuándo y cuánto reponer; `units` es el lote inicial (fijo)."""

    max_restocks: int = Field(default=3, ge=1, le=MAX_RESTOCKS)
    earliest: date | None = None  # primera fecha en que puede llegar una reposición (hoy + plazo de entrega)
    delay_days: int = Field(default=0, ge=0, le=120)


class GoalsIn(SimulateIn):
    """Metas que debe cumplir el lote; `units` es solo el lote de referencia. Al menos una meta."""

    service_level: float | None = Field(
        default=None, ge=0.5, le=0.999
    )  # prob. de NO agotarse en toda la temporada
    fill_rate: float | None = Field(
        default=None, ge=0.5, le=1.0
    )  # demanda atendida / demanda total
    min_profit: float | None = Field(default=None, ge=-1e9, le=1e9)
    min_profit_p10: float | None = Field(default=None, ge=-1e9, le=1e9)
    max_loss_prob: float | None = Field(default=None, ge=0, le=1)
    min_deadline_prob: float | None = Field(default=None, ge=0, le=1)

    def goals(self) -> dict[str, float]:
        return {
            k: getattr(self, k) for k in GOAL_KEYS if getattr(self, k) is not None
        }


class StressIn(SimulateIn):
    """Casos extremos: el lote y el plan de `units`, `price`, etc. se prueban contra `cases` escenarios adversos."""

    cases: int = Field(default=STRESS_CASES, ge=20, le=200)


class ExtremeCasesIn(SimulateIn):
    """100 casos extremos contra el plan de `units`, `price` y `ads_budget`: demanda, precio, anuncios, costos y retraso."""

    cases: int = Field(default=EXTREME_CASES, ge=20, le=200)


class BudgetIn(BaseModel):
    """Plan de compra con tope de efectivo. Cada SKU usa sus valores calibrados; aquí solo se fija lo común."""

    skus: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=MAX_SKUS
    )
    channel: str | None = Field(default=None, min_length=1, max_length=32)
    channel_corr: float = Field(default=0.5, ge=0, le=1)
    cash_cap: float = Field(gt=0, le=1_000_000_000)
    objective: Literal["mean", "p10"] = "mean"
    max_p_loss: float = Field(default=0.25, ge=0, le=1)
    start: date | None = None
    deadline: date | None = None
    growth_damping: float = Field(default=DEFAULT_GROWTH_DAMPING, ge=0, le=1)
    n_sims: int = Field(default=600, ge=200, le=2000)
    seed: int = Field(default=7, ge=0, le=2**31 - 1)


def _check(report: dict[str, Any], lang: Any) -> dict[str, Any]:
    if report.get("error") == "nothing_to_plan":
        raise HTTPException(
            409,
            tr(
                lang,
                "Ninguno de esos SKU tiene historial y costo para planear la compra.",
            ),
        )
    if report.get("error") == "unknown_sku":
        raise HTTPException(
            404, tr(lang, "Ese SKU no tiene historial de ventas diarias.")
        )
    if report.get("error") == "unknown_channel":
        raise HTTPException(
            404, tr(lang, "Ese canal no tiene historial de ventas diarias.")
        )
    if report.get("error") == "no_sales_in_channel":
        raise HTTPException(404, tr(lang, "Ese producto no tiene ventas en ese canal."))
    if report.get("error") == "no_holdout":
        raise HTTPException(
            409,
            tr(
                lang,
                "Aún no hay una temporada completa de entrenamiento y otra posterior para probar el modelo.",
            ),
        )
    if report.get("error") == "bad_range":
        raise HTTPException(
            422, tr(lang, "La fecha de inicio no puede ser posterior a la de fin.")
        )
    if report.get("error") == "range_too_long":
        raise HTTPException(
            422,
            tr(lang, "El rango no puede pasar de {n} días.", n=report.get("max_days")),
        )
    if report.get("error") == "price_needs_sku":
        raise HTTPException(
            422,
            tr(
                lang,
                "Un precio en dólares necesita un solo producto: elige un producto o usa cambios en %.",
            ),
        )
    if report.get("error") == "price_out_of_range":
        raise HTTPException(
            422,
            tr(
                lang,
                "Ese precio está muy lejos del precio real del producto (entre 0.2 y 5 veces).",
            ),
        )
    if report.get("error") == "no_data_in_range":
        raise HTTPException(
            404,
            tr(
                lang,
                "No hay ventas en ese rango de fechas (el historial llega al {date}).",
                date=report.get("last_day"),
            ),
        )
    if report.get("error") == "no_ads":
        raise HTTPException(404, tr(lang, "Aún no hay campañas de anuncios cargadas."))
    if report.get("error") == "no_ads_in_channel":
        raise HTTPException(404, tr(lang, "Ese canal no tiene campañas de anuncios."))
    if report.get("error") == "no_ads_for_sku":
        raise HTTPException(404, tr(lang, "Ese producto no tiene campañas de anuncios."))
    if report.get("error") == "no_ads_in_range":
        raise HTTPException(
            404,
            tr(
                lang,
                "No hay campañas en ese rango de fechas (las campañas llegan al {date}).",
                date=report.get("last_day"),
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
    channel: Annotated[str | None, Query(max_length=32)] = None,
    growth_damping: Annotated[float, Query(ge=0, le=1)] = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Calibración del historial para un SKU (o la marca), por canal o sumando canales, y los valores iniciales."""
    return _check(
        await defaults_for(
            session, sku=sku, channel=channel, growth_damping=growth_damping
        ),
        lang,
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


@router.get("/channel-validation", dependencies=VIEW)
async def channel_validation(session: SessionDep) -> dict[str, Any]:
    """Pronósticos de 7 y 14 días de cada canal (TikTok, Walmart, Amazon) contra lo que de verdad vendieron, semana a semana."""
    return await channel_validation_report(session)


@router.get("/whatif", dependencies=VIEW)
async def whatif(
    session: SessionDep,
    lang: LangDep,
    start: date,
    end: date,
    sku: str = "ALL",
    channel: str | None = None,
) -> dict[str, Any]:
    """¿Qué hubiera pasado con stock ilimitado en ese rango? Real contra real + lo que se perdió por quiebres, por canal o general."""
    if end < start:
        raise HTTPException(
            422, tr(lang, "La fecha de inicio no puede ser posterior a la de fin.")
        )
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(
            422, tr(lang, "El rango no puede pasar de {n} días.", n=MAX_RANGE_DAYS)
        )
    return _check(
        await whatif_report(session, start=start, end=end, sku=sku, channel=channel),
        lang,
    )


@router.get("/sales-history", dependencies=VIEW)
async def sales_history(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    sku: str = "ALL",
    channel: str | None = None,
    grain: Literal["auto", "day", "week", "month", "quarter", "year"] = "auto",
    top: Annotated[int, Query(ge=5, le=100)] = TOP_PRODUCTS,
) -> dict[str, Any]:
    """Histórico de ventas por día, semana o mes, por producto y por canal, contra el rango anterior de la misma duración.
    Sin fechas, el último año de historia."""
    return _check(
        await history_report(
            session, start=start, end=end, sku=sku, channel=channel, grain=grain, top=top
        ),
        lang,
    )


@router.get("/base-simulator", dependencies=VIEW)
async def base_simulator(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    sku: str = "ALL",
    channel: str | None = None,
    price: Annotated[float, Query(ge=PRICE_MIN, le=3)] = 0.0,
    volume: Annotated[float, Query(ge=VOLUME_MIN, le=10)] = 0.0,
    cost: Annotated[float, Query(ge=COST_MIN, le=5)] = 0.0,
    elasticity: Annotated[float, Query(ge=-5, le=1)] = 0.0,
    top: Annotated[int, Query(ge=5, le=100)] = BASE_TOP_PRODUCTS,
) -> dict[str, Any]:
    """Simulador base: el estado de resultados de un rango con el precio, el costo por unidad y el volumen cambiados a mano
    (fracciones: 0.1 = +10 %), por producto, canal o general. Sin fechas, el último año de historia."""
    return _check(
        await base_report(
            session,
            start=start,
            end=end,
            sku=sku,
            channel=channel,
            price=price,
            volume=volume,
            cost=cost,
            elasticity=elasticity,
            top=top,
        ),
        lang,
    )


@router.get("/ads-elasticity", dependencies=VIEW)
async def ads_elasticity(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    sku: str = "ALL",
    channel: str | None = None,
    grain: Literal["auto", "day", "week", "month", "quarter", "year"] = "auto",
    top: Annotated[int, Query(ge=5, le=100)] = ADS_TOP_PRODUCTS,
) -> dict[str, Any]:
    """Elasticidad de anuncios: resumen de campañas, respuesta de las ventas al gasto y curva de gasto con su utilidad,
    por producto, canal o general. Sin fechas, todo el periodo con campañas."""
    return _check(
        await ads_report(
            session, start=start, end=end, sku=sku, channel=channel, grain=grain, top=top
        ),
        lang,
    )


@router.get("/peaks", dependencies=VIEW)
async def peaks(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    sku: str = "ALL",
    channel: str | None = None,
    top: Annotated[int, Query(ge=3, le=30)] = TOP_N,
) -> dict[str, Any]:
    """Los días de más ventas y su precio: picos por unidades y por venta, por temporada y por producto, por canal o general.
    Sin fechas, el último año de historia."""
    return _check(
        await peaks_report(
            session, start=start, end=end, sku=sku, channel=channel, top=top
        ),
        lang,
    )


def _numbers(text: str | None, lang: Any) -> list[float]:
    """Números separados por comas de un parámetro de la URL (vacío = ninguno)."""
    try:
        return [float(x) for x in (text or "").split(",") if x.strip()]
    except ValueError:
        raise HTTPException(
            422, tr(lang, "Escribe números separados por comas.")
        ) from None


@router.get("/price-point", dependencies=VIEW)
async def price_point(
    session: SessionDep,
    lang: LangDep,
    start: date | None = None,
    end: date | None = None,
    sku: str = "ALL",
    channel: str | None = None,
    prices: Annotated[str | None, Query(max_length=200)] = None,
    changes: Annotated[str | None, Query(max_length=200)] = None,
    elasticity: Annotated[float | None, Query(ge=-6.0, le=-0.1)] = None,
) -> dict[str, Any]:
    """Cuánto se hubiera vendido a otro precio (precios fijos z o cambios en %), la curva de precios y el precio que más
    utilidad deja, por canal o general. `changes` va en % (por ejemplo -10,15). Sin fechas, el último año de historia."""
    scenarios = [{"price": z} for z in _numbers(prices, lang)]
    for pct in _numbers(changes, lang):
        if not -80.0 <= pct <= 400.0:
            raise HTTPException(
                422, tr(lang, "El cambio de precio debe estar entre -80 % y 400 %.")
            )
        scenarios.append({"change": pct / 100})
    if any(z["price"] <= 0 for z in scenarios if "price" in z):
        raise HTTPException(422, tr(lang, "Escribe números separados por comas."))
    if len(scenarios) > MAX_SCENARIOS:
        raise HTTPException(
            422, tr(lang, "Máximo {n} precios por vez.", n=MAX_SCENARIOS)
        )
    return _check(
        await pricing_report(
            session,
            start=start,
            end=end,
            sku=sku,
            channel=channel,
            scenarios=scenarios or None,
            elasticity=elasticity,
        ),
        lang,
    )


@router.post("/price-sweep", dependencies=VIEW)
async def price_sweep(
    body: PriceSweepIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Utilidad, unidades y riesgo del próximo lote a cada precio de una rejilla (y a los precios z pedidos)."""
    if body.channel == ALL:
        raise HTTPException(
            422,
            tr(
                lang,
                "Para barrer precios elige la mezcla de canales o un canal, no la suma de canales.",
            ),
        )
    return _check(
        await sweep_for(session, prices=body.prices, **_run_args(body)), lang
    )


@router.get("/cannibalization", dependencies=VIEW)
async def cannibalization(session: SessionDep) -> dict[str, Any]:
    """Cuánto vende cada producto a costa de otros cuando se promociona (observado en el historial, con descuento >= 10 %)."""
    return await cannibalization_report(session)


@router.get("/reliability", dependencies=VIEW)
async def reliability(session: SessionDep) -> dict[str, Any]:
    """Qué tan fiable es el pronóstico de cada producto: puntaje, motivos y cómo le fue en el último backtest semanal."""
    return await reliability_report(session)


@router.post("/run", dependencies=VIEW)
async def run(body: SimulateIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Simula el lote y devuelve probabilidades, curva de inventario, riesgo por tamaño de lote y sensibilidades."""
    report = await report_for(
        session,
        sku=body.sku,
        channel=body.channel,
        params=body.sim_params(),
        channel_inputs=body.channel_inputs(),
        channel_corr=body.channel_corr,
        growth_damping=body.growth_damping,
    )
    return _check(report, lang)


@router.post("/export", dependencies=VIEW)
async def export(body: SimulateIn, session: SessionDep, lang: LangDep) -> Response:
    """La misma simulación en Excel (una hoja por tema)."""
    report = _check(
        await report_for(
            session,
            sku=body.sku,
            channel=body.channel,
            params=body.sim_params(),
            channel_inputs=body.channel_inputs(),
            channel_corr=body.channel_corr,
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


def _run_args(
    body: SimulateIn,
) -> dict[str, Any]:
    return {
        "sku": body.sku,
        "channel": body.channel,
        "params": body.sim_params(),
        "channel_inputs": body.channel_inputs(),
        "channel_corr": body.channel_corr,
        "growth_damping": body.growth_damping,
    }


@router.get("/variables", dependencies=VIEW)
async def variables(
    session: SessionDep,
    lang: LangDep,
    sku: Annotated[str, Query(min_length=1, max_length=64)] = ALL,
    growth_damping: Annotated[float, Query(ge=0, le=1)] = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Todas las variables calibradas de la marca y de cada canal por separado."""
    return _check(
        await variables_for(session, sku=sku, growth_damping=growth_damping), lang
    )


@router.post("/optimize", dependencies=VIEW)
async def optimize(
    body: OptimizeIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Punto óptimo de precio, anuncios y lote, con las curvas de elasticidad al precio y a los anuncios."""
    return _check(
        await optimize_for(
            session,
            objective=body.objective,
            max_p_loss=body.max_p_loss,
            min_p_deadline=body.min_p_deadline,
            **_run_args(body),
        ),
        lang,
    )


@router.post("/optimal-point", dependencies=VIEW)
async def optimal_point(
    body: OptimalPointIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """La mejor combinación de precio, anuncios y lote a la vez, con sus cortes, mapas y la frontera de riesgo."""
    if body.channel == ALL:
        raise HTTPException(
            422,
            tr(
                lang,
                "Para buscar el punto óptimo elige la mezcla de canales o un canal, no la suma de canales.",
            ),
        )
    return _check(
        await joint_for(
            session,
            objective=body.objective,
            max_p_loss=body.max_p_loss,
            min_p_deadline=body.min_p_deadline,
            max_capital=body.max_capital,
            **_run_args(body),
        ),
        lang,
    )


@router.post("/extreme-cases", dependencies=VIEW)
async def extreme_cases(
    body: ExtremeCasesIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Dónde se rompe el plan: `cases` escenarios límite (incluido el retraso de entrega), puntos de quiebre por palanca y
    el lote que más aguanta."""
    if body.channel == ALL:
        raise HTTPException(
            422,
            tr(
                lang,
                "Para probar casos extremos elige la mezcla de canales o un canal, no la suma de canales.",
            ),
        )
    return _check(
        await extremes_for(session, cases=body.cases, **_run_args(body)), lang
    )


@router.post("/compare-plans", dependencies=VIEW)
async def compare_plans(
    body: ComparePlansIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Planes de lote y precio lado a lado: utilidad, riesgo, capital, curva de ventas y distribución de la utilidad."""
    if body.channel == ALL:
        raise HTTPException(
            422,
            tr(
                lang,
                "Para comparar planes elige la mezcla de canales o un canal, no la suma de canales.",
            ),
        )
    return _check(
        await compare_for(session, plans=body.plan_dicts(), **_run_args(body)), lang
    )


@router.post("/staged", dependencies=VIEW)
async def staged(body: StagedIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Lote inicial más reposiciones con fecha de llegada, contra traer todo junto al inicio."""
    return _check(
        await staged_for(
            session,
            restocks=[(r.day, r.units) for r in body.restocks],
            delay_days=body.delay_days,
            initial_delay_days=body.initial_delay_days,
            **_run_args(body),
        ),
        lang,
    )


@router.post("/timeline", dependencies=VIEW)
async def timeline(body: StagedIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Día a día del plan (lote inicial y reposiciones): llegadas, stock, probabilidad de quiebre y lo que se pierde."""
    return _check(
        await timeline_for(
            session,
            restocks=[(r.day, r.units) for r in body.restocks],
            delay_days=body.delay_days,
            initial_delay_days=body.initial_delay_days,
            **_run_args(body),
        ),
        lang,
    )


@router.post("/restocks/suggest", dependencies=VIEW)
async def restocks_suggest(
    body: SuggestRestocksIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Propone cuándo y cuánto reponer para subir la utilidad esperada, con el lote inicial fijo."""
    return _check(
        await suggest_for(
            session,
            max_restocks=body.max_restocks,
            earliest=body.earliest,
            delay_days=body.delay_days,
            **_run_args(body),
        ),
        lang,
    )


@router.post("/budget", dependencies=VIEW)
async def budget(body: BudgetIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Reparte un tope de efectivo entre varios SKU para maximizar la utilidad esperada (o la del escenario malo)."""
    return _check(
        await budget_for(
            session,
            skus=body.skus,
            channel=body.channel,
            cash_cap=body.cash_cap,
            objective=body.objective,
            max_p_loss=body.max_p_loss,
            params={
                "start": body.start,
                "deadline": body.deadline,
                "n_sims": body.n_sims,
                "seed": body.seed,
            },
            growth_damping=body.growth_damping,
            channel_corr=body.channel_corr,
        ),
        lang,
    )


@router.post("/goals", dependencies=VIEW)
async def goals(body: GoalsIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Lote más chico que cumple las metas (servicio, cumplimiento, utilidad, pérdida) y lo que exige cada una."""
    wanted = body.goals()
    if not wanted:
        raise HTTPException(422, tr(lang, "Fija al menos una meta."))
    return _check(await goals_for(session, goals=wanted, **_run_args(body)), lang)


@router.post("/stress", dependencies=VIEW)
async def stress(body: StressIn, session: SessionDep, lang: LangDep) -> dict[str, Any]:
    """Prueba de estrés: `cases` escenarios extremos (demanda, elasticidad, anuncios, costos, ruido) contra el lote."""
    return _check(await stress_for(session, cases=body.cases, **_run_args(body)), lang)


def _xlsx(content: bytes, name: str) -> Response:
    return Response(
        content,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/optimize/export", dependencies=VIEW)
async def optimize_export(
    body: OptimizeIn, session: SessionDep, lang: LangDep
) -> Response:
    """El punto óptimo y sus elasticidades en Excel."""
    report = _check(
        await optimize_for(
            session,
            objective=body.objective,
            max_p_loss=body.max_p_loss,
            min_p_deadline=body.min_p_deadline,
            **_run_args(body),
        ),
        lang,
    )
    content = await asyncio.to_thread(optimization_xlsx, report, lang)
    return _xlsx(content, f"optimo_{body.sku}.xlsx")


@router.post("/stress/export", dependencies=VIEW)
async def stress_export(body: StressIn, session: SessionDep, lang: LangDep) -> Response:
    """Los casos extremos en Excel."""
    report = _check(
        await stress_for(session, cases=body.cases, **_run_args(body)), lang
    )
    content = await asyncio.to_thread(stress_xlsx, report, lang)
    return _xlsx(content, f"estres_{body.sku}.xlsx")


@router.post("/order-plan", dependencies=VIEW)
async def order_plan(
    body: OrderPlanIn, session: SessionDep, lang: LangDep
) -> dict[str, Any]:
    """Cuánto pedir y para cuándo: el lote del simulador menos lo que ya hay y viene en camino (planificador)."""
    if body.sku == ALL:
        raise HTTPException(
            422, tr(lang, "El pedido se calcula por producto: elige un SKU.")
        )
    report = await order_plan_for(
        session,
        use_optimum=body.use_optimum,
        objective=body.objective,
        max_p_loss=body.max_p_loss,
        min_p_deadline=body.min_p_deadline,
        lead_time_days=body.lead_time_days,
        **_run_args(body),
    )
    return _check(report, lang)
