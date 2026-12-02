"""Estado de las órdenes de TikTok Shop (canceladas, sin pagar, por enviar, en tránsito, entregadas, muestras).

Sale de `sales.order_snapshot` (todas las órdenes, liquidadas o no), NO de la capa oro: la capa oro solo guarda lo ya
liquidado, y un filtro de estado ahí dejaría fuera justo lo que se quiere ver. Por eso es un panel propio, solo de
TikTok Shop, y no un filtro de las demás pantallas. El GMV es `payment.sub_total`, como Seller Center.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, OrderSnapshot

# Estado crudo de TikTok -> categoría que entiende quien mira el tablero.
CATEGORY_OF = {
    "CANCELLED": "cancelled",
    "UNPAID": "unpaid",
    "ON_HOLD": "to_ship",
    "AWAITING_SHIPMENT": "to_ship",
    "PARTIALLY_SHIPPING": "to_ship",
    "AWAITING_COLLECTION": "to_ship",
    "IN_TRANSIT": "in_transit",
    "DELIVERED": "delivered",
    "COMPLETED": "delivered",
}
LABELS = {
    "delivered": "Entregadas / completadas",
    "in_transit": "En tránsito",
    "to_ship": "Por enviar",
    "unpaid": "Sin pagar",
    "cancelled": "Canceladas",
    "sample": "Muestras",
    "other": "Otro estado",
}
ORDER = ("delivered", "in_transit", "to_ship", "unpaid", "cancelled", "sample", "other")


def category(status: str | None, is_sample: bool) -> str:
    """Las muestras van aparte, sin importar su estado: no son venta."""
    if is_sample:
        return "sample"
    return CATEGORY_OF.get((status or "").upper(), "other")


async def order_status_breakdown(
    session: AsyncSession, start: date, end: date, account: str | None = None
) -> dict[str, Any]:
    stmt = (
        select(
            OrderSnapshot.status,
            OrderSnapshot.is_sample,
            func.count(OrderSnapshot.id),
            func.coalesce(func.sum(OrderSnapshot.sub_total), 0),
        )
        .join(Account, Account.id == OrderSnapshot.account_id)
        .where(OrderSnapshot.order_date >= start, OrderSnapshot.order_date <= end)
        .group_by(OrderSnapshot.status, OrderSnapshot.is_sample)
    )
    if account:
        stmt = stmt.where(Account.name == account)

    cats: dict[str, dict[str, Any]] = {k: {"orders": 0, "gmv": 0.0, "statuses": {}} for k in ORDER}
    for status, is_sample, orders, gmv in (await session.execute(stmt)).all():
        c = cats[category(status, bool(is_sample))]
        c["orders"] += int(orders)
        c["gmv"] += float(gmv or 0)
        key = (status or "SIN_ESTADO").upper()
        c["statuses"][key] = c["statuses"].get(key, 0) + int(orders)

    total_orders = sum(c["orders"] for c in cats.values())
    sellable = [cats[k] for k in ("delivered", "in_transit", "to_ship", "unpaid")]
    rows = [
        {
            "key": k,
            "label": LABELS[k],
            "orders": cats[k]["orders"],
            "gmv": round(cats[k]["gmv"], 2),
            "share": round(cats[k]["orders"] / total_orders, 4) if total_orders else 0.0,
            "statuses": cats[k]["statuses"],
        }
        for k in ORDER
        if cats[k]["orders"]
    ]
    non_sample = total_orders - cats["sample"]["orders"]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": rows,
        "total_orders": total_orders,
        # Cuánto GMV sigue vivo (no cancelado ni muestra) y qué parte de las órdenes reales se canceló.
        "live_gmv": round(sum(c["gmv"] for c in sellable), 2),
        "cancel_rate": round(cats["cancelled"]["orders"] / non_sample, 4) if non_sample else None,
    }
