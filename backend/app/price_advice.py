"""Recomendaciones de precio por SKU y canal: el piso rentable (datos reales) cruzado con los días de stock del plan.

Solo RECOMIENDA: no escribe nada ni cambia precios en las plataformas.

Reglas, en este orden (la primera que aplica gana):

  1. `raise_to_floor`  el precio cobrado está bajo el piso (pierde dinero o no llega al margen mínimo): subir la
                       lista hasta el piso, sin importar el stock.
  2. `raise`           queda poco stock en toda la red (canales + bodega) -> subir un paso: vender más caro lo que
                       se va a agotar. Solo si el canal vende y no está ya bajo el piso.
  3. `lower`           sobra stock (cobertura total sobre `HIGH_DAYS`) -> bajar un paso para rotarlo, pero nunca
                       por debajo del piso con margen mínimo. Si no hay espacio: `hold_at_floor`.

El piso sale de `app.pricing` (comisión, reembolsos, envío, costo y publicidad reales de la ventana). El margen
mínimo es el `margin_floor`. No se modela elasticidad: un paso es una propuesta para probar, no una predicción de
ventas. Sin costo cargado o con pocas ventas no se recomienda nada (se cuentan aparte).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.planner import Params, planner_report
from app.pricing import DEFAULT_TARGET_MARGIN, price_floor_report

LOW_DAYS = 14  # menos de esto en toda la red: subir
HIGH_DAYS = 60  # más de esto en total: bajar
STEP = 0.05  # paso de ajuste, como fracción del precio de lista
PRICE_EPSILON = 0.005
SKIPPED = ("no_cost", "insufficient")
ACTION_ORDER = ("raise_to_floor", "raise", "lower", "hold_at_floor")


def _projection(row: dict[str, Any], new_list: float) -> dict[str, float | None]:
    """Utilidad y margen por unidad si el precio de lista pasa a `new_list`, con las mismas tasas y costos."""
    break_even = row["break_even_price"]
    if break_even is None:
        return {"unit_profit": None, "margin": None}
    keep = 1 - row["fee_rate"] - row["refund_rate"]
    realized = new_list * (1 - row["promo_rate"])
    fixed = break_even * keep  # costos por unidad que no dependen del precio (costo + envío + publicidad)
    profit = realized * keep - fixed
    return {"unit_profit": profit, "margin": profit / realized if realized > 0 else None}


def advise(price: dict[str, Any], plan: dict[str, Any] | None, *, low_days: int, high_days: int, step: float) -> dict[str, Any] | None:
    """Una recomendación para un (canal, SKU), o None si no hay nada que hacer."""
    if price["status"] in SKIPPED or not price["list_price"]:
        return None
    channel = price["channel"]
    list_price = price["list_price"]
    floor_list = price["suggested_list_price"]  # lista que deja el precio cobrado en el margen mínimo
    daily = plan["daily_by_channel"].get(channel, 0.0) if plan else 0.0
    network_days = plan["network_days"] if plan and daily > 0 else None
    total_days = plan["supply_total"] / plan["daily_units"] if plan and daily > 0 and plan["daily_units"] > 0 else None

    action: str | None = None
    target = list_price
    if price["status"] in ("loss", "below_target") and floor_list is not None and floor_list > list_price + PRICE_EPSILON:
        action, target = "raise_to_floor", floor_list
    elif network_days is not None and network_days < low_days:
        action, target = "raise", list_price * (1 + step)
    elif total_days is not None and total_days > high_days and floor_list is not None:
        lowered = max(list_price * (1 - step), floor_list)
        if lowered < list_price - PRICE_EPSILON:
            action, target = "lower", lowered
        else:
            action = "hold_at_floor"
    if action is None:
        return None
    return {
        "channel": channel,
        "sku": price["sku"],
        "product_name": price["product_name"],
        "action": action,
        "list_price": list_price,
        "realized_price": price["realized_price"],
        "suggested_list_price": target,
        "change_pct": (target / list_price - 1) if target != list_price else 0.0,
        "break_even_price": price["break_even_price"],
        "target_price": price["target_price"],
        "price_status": price["status"],
        "units": price["units"],
        "network_days": network_days,
        "total_days": total_days,
        "projected": _projection(price, target),
        "current": {"unit_profit": price["unit_profit"], "margin": price["margin"]},
    }


def build_advice(
    prices: dict[str, Any], plan: dict[str, Any], *, low_days: int = LOW_DAYS, high_days: int = HIGH_DAYS, step: float = STEP
) -> dict[str, Any]:
    plan_by_sku = {r["sku"].upper(): r for r in plan["rows"]}
    rows = []
    for p in prices["rows"]:
        advice = advise(p, plan_by_sku.get(p["sku"].upper()), low_days=low_days, high_days=high_days, step=step)
        if advice:
            rows.append(advice)
    rows.sort(key=lambda r: (ACTION_ORDER.index(r["action"]), r["network_days"] if r["network_days"] is not None else 1e9, r["sku"]))
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ACTION_ORDER}
    return {
        "params": {"margin_floor": prices["target_margin"], "low_days": low_days, "high_days": high_days, "step": step},
        "has_plan_data": bool(plan["snapshots"]) or any(r["sellable"] for r in plan["rows"]),
        "summary": {
            "rows": len(rows),
            **counts,
            "skipped": sum(1 for p in prices["rows"] if p["status"] in SKIPPED),
        },
        "rows": rows,
    }


async def price_advice_report(
    session: AsyncSession,
    *,
    days: int = 60,
    margin_floor: float = DEFAULT_TARGET_MARGIN,
    low_days: int = LOW_DAYS,
    high_days: int = HIGH_DAYS,
    step: float = STEP,
    today: date | None = None,
) -> dict[str, Any]:
    prices = await price_floor_report(session, days=days, target_margin=margin_floor, today=today)
    plan = await planner_report(session, Params(), today)
    return build_advice(prices, plan, low_days=low_days, high_days=high_days, step=step)
