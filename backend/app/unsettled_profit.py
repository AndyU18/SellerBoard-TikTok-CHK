"""Utilidad PROVISIONAL de las órdenes de TikTok que aún no se liquidan.

TikTok liquida después de entregar, así que las órdenes recientes (y alguna rezagada) todavía no tienen sus
comisiones reales y no entran a `sales.order_line` ni a la utilidad. Aquí se estiman aparte, sin mezclarlas con la
utilidad real: ventas (`sub_total` de la orden), comisión con la tasa observada en lo ya liquidado, costo del producto
y etiqueta estimada por transportista. A diferencia de `settlement_aging` (dinero atorado, con ticket promedio), usa
los importes reales de cada orden (`order_snapshot`) y mide utilidad. Función pura para probarla con datos a mano.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import load_cost_history
from app.gold import _label_costs
from app.models import Account, OrderLine, OrderSnapshot, Product, SalesOrder, SkuAlias
from app.shipping_estimate import carrier_key, load_estimate

EXCLUDED_STATUSES = {"CANCELLED", "UNPAID"}
FEE_RATE_DAYS = 60
CHANNEL = "tiktok_shop"


@dataclass(frozen=True)
class PendingOrder:
    order_id: str
    order_date: date
    sub_total: float
    carrier: str | None
    skus: tuple[str | None, ...]  # un SKU por unidad (None = sin SKU de vendedor)


def estimate_unsettled(
    orders: Iterable[PendingOrder],
    fee_rate: float,
    unit_cost: Callable[[str | None, date], float | None],
    label_by_carrier: dict[str, float],
) -> dict[str, Any]:
    """Ventas y utilidad estimada de las órdenes dadas; cuenta aparte las unidades sin costo conocido."""
    sales = fees = cogs = labels = 0.0
    n = units_without_cost = 0
    for o in orders:
        n += 1
        sales += o.sub_total
        fees += o.sub_total * fee_rate
        labels += label_by_carrier.get(carrier_key(o.carrier) or "", 0.0)
        for sku in o.skus:
            cost = unit_cost(sku, o.order_date)
            if cost is None:
                units_without_cost += 1
            else:
                cogs += cost
    return {
        "orders": n,
        "sales": round(sales, 2),
        "fees": round(fees, 2),
        "cogs": round(cogs, 2),
        "shipping": round(labels, 2),
        "profit": round(sales - fees - cogs - labels, 2),
        "units_without_cost": units_without_cost,
        "fee_rate": round(fee_rate, 4),
    }


async def _fee_rate(session: AsyncSession, today: date) -> float:
    """Comisión observada: comisiones / (ventas - descuento del vendedor) de lo ya liquidado en los últimos 60 días."""
    fees, base = (
        await session.execute(
            select(
                func.coalesce(func.sum(OrderLine.platform_fees), 0),
                func.coalesce(func.sum(OrderLine.gross_sales - OrderLine.promo), 0),
            )
            .join(Account, OrderLine.account_id == Account.id)
            .where(Account.channel_code == CHANNEL, OrderLine.order_date >= today - timedelta(days=FEE_RATE_DAYS))
        )
    ).one()
    return float(fees) / float(base) if float(base) > 0 else 0.0


async def unsettled_profit(session: AsyncSession, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    settled = select(SalesOrder.id).where(
        SalesOrder.account_id == OrderSnapshot.account_id, SalesOrder.external_order_id == OrderSnapshot.external_order_id
    )
    q = (
        select(
            OrderSnapshot.external_order_id,
            OrderSnapshot.order_date,
            OrderSnapshot.sub_total,
            OrderSnapshot.carrier,
            OrderSnapshot.items,
        )
        .join(Account, OrderSnapshot.account_id == Account.id)
        .where(
            Account.channel_code == CHANNEL,
            OrderSnapshot.is_sample.is_(False),
            OrderSnapshot.status.notin_(EXCLUDED_STATUSES),
            OrderSnapshot.sub_total > 0,
            ~settled.exists(),
        )
    )
    orders = [
        PendingOrder(oid, day, float(sub), carrier, tuple(i.get("seller_sku") for i in items or []))
        for oid, day, sub, carrier, items in (await session.execute(q)).all()
    ]
    costs = await load_cost_history(session)
    products = {sku: pid for sku, pid in (await session.execute(select(Product.sku, Product.id))).all()}
    products.update({a: pid for a, pid in (await session.execute(select(SkuAlias.alias, SkuAlias.product_id))).all()})

    def unit_cost(sku: str | None, day: date) -> float | None:
        pid = products.get(sku or "")
        return costs.unit_cost(pid, day) if pid else None

    estimate = await load_estimate(session, await _label_costs(session), today)
    label_by_carrier = {k: avg for k, (avg, _n) in estimate.by_carrier.items()}
    out = estimate_unsettled(orders, await _fee_rate(session, today), unit_cost, label_by_carrier)
    since = min((o.order_date for o in orders), default=None)
    out["since"] = since.isoformat() if since else None
    return out
