"""Pronóstico de temporada (Navidad): cuánto comprar, cuándo pedirlo y cuánto dinero sale, por SKU.

Une lo que ya tenemos, sin inventar datos:

    historial        `ops.sales_history`: Amazon 2024-2025 y NetSuite (Walmart, Wix) 2025, por mes y SKU
    canal nuevo      TikTok Shop de la temporada anterior (`order_line`), que no existe en el historial
    existencias      Planificador: canales + bodega + tránsito + producción (`load_planner_data`)
    costos           recepciones de aterrizaje (FOB / arancel+flete) como en `purchases_cashflow`

Modelo (cada paso es un parámetro o una regla visible en `assumptions`):

  1. Base de cada SKU = sus unidades del último año con historial (si no vendió ese año, la mitad de su mejor año anterior).
  2. Crecimiento observado = unidades totales del último año / las del anterior - 1 (en 2024 -> 2025: +60 %). Escenarios
     sobre la base: bajo 0 %, base la mitad (tope 50 %), alto todo (tope 100 %). Se aplica una vez, no compuesto: no hay
     historial de 2026 en Amazon, así que no se puede observar ese año.
  3. Forma de la temporada = participación de cada mes en las unidades históricas; la demanda de la temporada (oct-dic)
     es la base x crecimiento x participación de esos meses.
  4. Canal nuevo (TikTok): sus unidades reales de oct-dic del año anterior x 0.8 / 1.0 / 1.3 según el escenario, sumadas.
     Walmart no se suma: ya está dentro del historial de 2025.
  5. Comprar = demanda x (1 + colchón) - existencias disponibles (nunca negativo). El colchón son los días de seguridad
     del Planificador repartidos en los 92 días de la temporada.
  6. Fechas: debe estar en bodega `safety_days` antes del inicio de la temporada; se pide `lead_days` antes de eso; el FOB se
     paga `fob_days_before` días antes de la llegada y arancel+flete al llegar (mismas condiciones que Compras en el flujo de
     caja). Un pedido cuya fecha ya pasó se marca `late`.

No incluye ventas de enero a septiembre (el 10-13 % del año) ni lo que se agote antes de octubre: las existencias de hoy se
toman como disponibles para la temporada. Solo lectura; es una proyección, no una orden de compra.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, InboundReceipt, OrderLine, Product, SalesHistory
from app.planner import load_planner_data
from app.purchases_cashflow import _split, latest_unit_costs
from app.reorder import DEFAULT_LEAD_TIME_DAYS, DEFAULT_SAFETY_DAYS

SCENARIOS = ("low", "base", "high")
SEASON_MONTHS = (10, 11, 12)
SEASON_DAYS = 92
NEW_CHANNEL = "tiktok_shop"
NEW_CHANNEL_FACTOR = {"low": 0.8, "base": 1.0, "high": 1.3}
BASE_GROWTH_CAP = 0.5
HIGH_GROWTH_CAP = 1.0
DEFAULT_FOB_DAYS_BEFORE = 30
FAMILY = "XMAS"


def norm_sku(sku: str) -> str:
    """SKU de cualquier canal -> SKU base (sin FBA-/FBM-, sin -NPK; XMAS8027 -> XMAS-8027)."""
    s = re.sub(r"^(FBA|FBM)-", "", str(sku).upper().strip())
    s = re.sub(r"-(FBM|FBA|NPK)$", "", s)
    return re.sub(r"^XMAS(\d)", r"XMAS-\1", s)


def growth_factors(units_by_year: dict[int, int]) -> dict[str, Any]:
    """Crecimiento observado entre los dos últimos años con historial y el de cada escenario."""
    years = sorted(y for y, u in units_by_year.items() if u > 0)
    observed = 0.0
    if len(years) >= 2 and units_by_year[years[-2]] > 0:
        observed = units_by_year[years[-1]] / units_by_year[years[-2]] - 1
    return {
        "observed": observed,
        "years": years[-2:],
        "low": 0.0,
        "base": min(max(observed / 2, 0.0), BASE_GROWTH_CAP),
        "high": min(max(observed, 0.0), HIGH_GROWTH_CAP),
    }


def month_shape(units_by_month: dict[int, int]) -> dict[int, float]:
    total = sum(max(u, 0) for u in units_by_month.values())
    return {
        m: (max(units_by_month.get(m, 0), 0) / total if total else 0.0)
        for m in range(1, 13)
    }


def _cash_by_month(
    fob: float, landed: float, pay_fob: date, arrive_by: date
) -> list[dict[str, Any]]:
    out: dict[str, float] = defaultdict(float)
    out[pay_fob.strftime("%Y-%m")] += fob
    out[arrive_by.strftime("%Y-%m")] += landed
    return [{"month": m, "amount": v} for m, v in sorted(out.items()) if v]


def build_season_forecast(
    history: list[tuple[int, int, str, int, float]],
    new_channel: dict[str, int],
    stock: dict[str, dict[str, Any]],
    *,
    target_year: int,
    today: date,
    lead_days: int = DEFAULT_LEAD_TIME_DAYS,
    safety_days: int = DEFAULT_SAFETY_DAYS,
    fob_days_before: int = DEFAULT_FOB_DAYS_BEFORE,
    season_start: date | None = None,
) -> dict[str, Any]:
    """Arma el pronóstico.

    history:     (año, mes, SKU base, unidades, ventas) de todos los canales con historial.
    new_channel: SKU base -> unidades reales de oct-dic del año anterior en el canal nuevo.
    stock:       SKU base -> {name, available, fob, landed, basis} (basis 'missing' = sin costo).
    """
    season_start = season_start or date(target_year, SEASON_MONTHS[0], 1)
    arrive_by = season_start - timedelta(days=safety_days)
    order_by = arrive_by - timedelta(days=lead_days)
    pay_fob = arrive_by - timedelta(days=fob_days_before)
    safety_pct = safety_days / SEASON_DAYS

    by_sku_year: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    year_total: dict[int, int] = defaultdict(int)
    month_total: dict[int, int] = defaultdict(int)
    for year, month, sku, units, _sales in history:
        by_sku_year[sku][year] += units
        year_total[year] += units
        month_total[month] += units
    growth = growth_factors(dict(year_total))
    shape = month_shape(dict(month_total))
    season_share = sum(shape[m] for m in SEASON_MONTHS)
    last_year = max(year_total) if year_total else None

    rows: list[dict[str, Any]] = []
    for sku in sorted(set(by_sku_year) | set(new_channel)):
        years = by_sku_year.get(sku, {})
        if last_year is not None and years.get(last_year, 0) > 0:
            base = float(years[last_year])
        else:
            earlier = [u for y, u in years.items() if y != last_year and u > 0]
            base = 0.5 * max(earlier) if earlier else 0.0
        info = stock.get(sku, {})
        available = int(info.get("available", 0))
        fob_u, landed_u = float(info.get("fob", 0.0)), float(info.get("landed", 0.0))
        basis = info.get("basis", "missing")
        new_units = new_channel.get(sku, 0)
        demand = {
            s: round(
                base * (1 + growth[s]) * season_share
                + new_units * NEW_CHANNEL_FACTOR[s]
            )
            for s in SCENARIOS
        }
        buy = {
            s: max(0, math.ceil(demand[s] * (1 + safety_pct)) - available)
            for s in SCENARIOS
        }
        rows.append(
            {
                "sku": sku,
                "name": info.get("name"),
                "history": {str(y): u for y, u in sorted(years.items())},
                "base_units": base,
                "new_channel_units": new_units,
                "available": available,
                "demand": demand,
                "buy": buy,
                "unit_cost": fob_u + landed_u,
                "fob_unit": fob_u,
                "landed_unit": landed_u,
                "cost_basis": basis,
                "no_cost": basis == "missing",
                "cash": {s: buy[s] * (fob_u + landed_u) for s in SCENARIOS},
            }
        )
    rows.sort(key=lambda r: -r["buy"]["base"])

    summary: dict[str, Any] = {}
    for s in SCENARIOS:
        fob = sum(r["buy"][s] * r["fob_unit"] for r in rows)
        landed = sum(r["buy"][s] * r["landed_unit"] for r in rows)
        summary[s] = {
            "demand": sum(r["demand"][s] for r in rows),
            "buy": sum(r["buy"][s] for r in rows),
            "skus_to_buy": sum(1 for r in rows if r["buy"][s] > 0),
            "cash_fob": fob,
            "cash_landed": landed,
            "cash": fob + landed,
            "cash_by_month": _cash_by_month(fob, landed, pay_fob, arrive_by),
        }

    base_total = sum(r["base_units"] for r in rows)
    new_total = sum(new_channel.values())
    curve = []
    for m in range(1, 13):
        point: dict[str, Any] = {"month": m, "history": {}}
        for s in SCENARIOS:
            extra = (
                new_total * NEW_CHANNEL_FACTOR[s] * shape[m] / season_share
                if m in SEASON_MONTHS and season_share
                else 0
            )
            point[s] = round(base_total * (1 + growth[s]) * shape[m] + extra)
        curve.append(point)
    for year, month, _sku, units, _sales in history:
        h = curve[month - 1]["history"]
        h[str(year)] = h.get(str(year), 0) + units

    return {
        "target_year": target_year,
        "assumptions": {
            "growth": growth,
            "season_share": season_share,
            "safety_pct": safety_pct,
            "new_channel": NEW_CHANNEL,
            "new_channel_factor": NEW_CHANNEL_FACTOR,
            "new_channel_partial": bool(new_channel)
            and today < date(target_year - 1, 12, 31),
            "lead_days": lead_days,
            "safety_days": safety_days,
            "fob_days_before": fob_days_before,
            "history_years": sorted(year_total),
        },
        "dates": {
            "season_start": season_start.isoformat(),
            "arrive_by": arrive_by.isoformat(),
            "order_by": order_by.isoformat(),
            "pay_fob": pay_fob.isoformat(),
            "late": order_by < today,
            "days_to_order": (order_by - today).days,
        },
        "summary": summary,
        "totals": {
            "skus": len(rows),
            "no_cost_skus": sum(
                1 for r in rows if r["no_cost"] and r["buy"]["base"] > 0
            ),
            "history_units": dict(sorted(year_total.items())),
        },
        "curve": curve,
        "rows": rows,
    }


def default_target_year(today: date) -> int:
    """La próxima temporada: desde octubre ya es la del año siguiente (la actual está en curso)."""
    return today.year + 1 if today.month >= 10 else today.year


async def load_history(session: AsyncSession) -> list[tuple[int, int, str, int, float]]:
    """(año, mes, SKU base, unidades, ventas) de `ops.sales_history` para la familia de Navidad."""
    return [
        (int(y), int(m), norm_sku(sku), int(u), float(s or 0))
        for y, m, sku, u, s in (
            await session.execute(
                select(
                    SalesHistory.year,
                    SalesHistory.month,
                    SalesHistory.sku,
                    SalesHistory.units,
                    SalesHistory.sales,
                ).where(func.upper(SalesHistory.sku).like(f"%{FAMILY}%"))
            )
        ).all()
    ]


async def load_new_channel(session: AsyncSession, prev_year: int) -> dict[str, int]:
    """SKU base -> unidades reales de oct-dic de `prev_year` en el canal nuevo (TikTok Shop)."""
    out: dict[str, int] = defaultdict(int)
    for sku, units in (
        await session.execute(
            select(Product.sku, func.sum(OrderLine.units))
            .join(OrderLine, OrderLine.product_id == Product.id)
            .join(Account, OrderLine.account_id == Account.id)
            .where(
                Account.channel_code == NEW_CHANNEL,
                OrderLine.order_date >= date(prev_year, SEASON_MONTHS[0], 1),
                OrderLine.order_date <= date(prev_year, 12, 31),
                func.upper(Product.sku).like(f"%{FAMILY}%"),
            )
            .group_by(Product.sku)
        )
    ).all():
        out[norm_sku(sku)] += int(units or 0)
    return dict(out)


async def load_stock(session: AsyncSession, today: date) -> dict[str, dict[str, Any]]:
    """SKU base -> {name, available, fob, landed, basis}: lo disponible (canales, bodega, tránsito y producción) y su costo."""
    data = await load_planner_data(session, today)
    costs = latest_unit_costs(
        list((await session.execute(select(InboundReceipt))).scalars().all())
    )
    stock: dict[str, dict[str, Any]] = {}
    for sku, inp in data.inputs.items():
        key = norm_sku(sku)
        if FAMILY not in key:
            continue
        fob_u, landed_u, basis = _split(sku, inp.unit_cost, costs, whole_as="fob")
        cur = stock.setdefault(
            key,
            {
                "name": inp.name,
                "available": 0,
                "fob": fob_u,
                "landed": landed_u,
                "basis": basis,
            },
        )
        cur["available"] += (
            sum(inp.stock.values()) + inp.wh + inp.transit + inp.production
        )
    return stock


async def season_forecast_report(
    session: AsyncSession,
    *,
    target_year: int | None = None,
    lead_days: int = DEFAULT_LEAD_TIME_DAYS,
    safety_days: int = DEFAULT_SAFETY_DAYS,
    fob_days_before: int = DEFAULT_FOB_DAYS_BEFORE,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    target_year = target_year or default_target_year(today)

    history = await load_history(session)
    new_channel = await load_new_channel(session, target_year - 1)

    stock = await load_stock(session, today)

    return build_season_forecast(
        history,
        new_channel,
        stock,
        target_year=target_year,
        today=today,
        lead_days=lead_days,
        safety_days=safety_days,
        fob_days_before=fob_days_before,
    )
