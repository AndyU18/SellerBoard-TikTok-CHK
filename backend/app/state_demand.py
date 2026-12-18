"""Demanda de TikTok Shop por estado de destino: ventas, ticket, cancelaciones y devoluciones.

Fuente: `sales.order_snapshot` (una fila por orden, con el estado de envío) y `sales.return_case` (devoluciones).
Complementa `shipping_profit` (cuánto cuesta el envío por estado) con el lado de la demanda.

Reglas:
  - Las muestras no cuentan como órdenes ni como venta.
  - Venta = total de la orden sin impuesto (`total_amount - tax`), solo de órdenes no canceladas.
  - Tasa de cancelación = canceladas / órdenes (sin muestras).
  - Tasa de devolución = órdenes entregadas o completadas con una devolución cerrada / órdenes entregadas o completadas.
  - Alerta `high_cancel` / `high_return`: la tasa del estado supera `ALERT_FACTOR` veces la nacional, con al menos
    `MIN_ORDERS` órdenes y `MIN_EVENTS` casos, para no señalar estados con 3 órdenes.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, OrderSnapshot, ReturnCase

CANCELLED = "CANCELLED"
DELIVERED_STATUSES = ("DELIVERED", "COMPLETED")
# Devoluciones que ya se cerraron con reembolso o cambio; las pedidas, canceladas o rechazadas no cuentan.
RETURN_DONE = (
    "RETURN_OR_REFUND_REQUEST_COMPLETE",
    "RETURN_OR_REFUND_REQUEST_SUCCESS",
    "REPLACEMENT_REQUEST_COMPLETE",
    "EXCHANGE_REQUEST_COMPLETE",
    "COMPLETED",
)
MIN_ORDERS = 20
MIN_EVENTS = 3
ALERT_FACTOR = 1.5
NO_STATE = "(sin dato)"


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _ratio(num: float, den: float) -> float | None:
    return num / den if den > 0 else None


def build_state_demand(
    orders: list[dict[str, Any]], returned: set[str]
) -> dict[str, Any]:
    """Una fila por estado más el resumen nacional. Función pura.

    orders: {id, state, status, is_sample, net} (net = total sin impuesto); returned: ids de orden con devolución cerrada.
    """
    states: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "orders": 0,
            "cancelled": 0,
            "delivered": 0,
            "returned": 0,
            "sales": 0.0,
            "samples": 0,
        }
    )
    for o in orders:
        s = states[o["state"] or NO_STATE]
        if o["is_sample"]:
            s["samples"] += 1
            continue
        s["orders"] += 1
        if o["status"] == CANCELLED:
            s["cancelled"] += 1
            continue
        s["sales"] += o["net"]
        if o["status"] in DELIVERED_STATUSES:
            s["delivered"] += 1
            if o["id"] in returned:
                s["returned"] += 1

    total_orders = sum(s["orders"] for s in states.values())
    total_cancelled = sum(s["cancelled"] for s in states.values())
    total_delivered = sum(s["delivered"] for s in states.values())
    total_returned = sum(s["returned"] for s in states.values())
    total_sales = sum(s["sales"] for s in states.values())
    fulfilled = total_orders - total_cancelled
    cancel_nat = _ratio(total_cancelled, total_orders)
    return_nat = _ratio(total_returned, total_delivered)

    rows = []
    for name, s in states.items():
        fulfilled_s = s["orders"] - s["cancelled"]
        cancel_rate = _ratio(s["cancelled"], s["orders"])
        return_rate = _ratio(s["returned"], s["delivered"])
        flags = []
        if (
            cancel_nat
            and cancel_rate is not None
            and s["orders"] >= MIN_ORDERS
            and s["cancelled"] >= MIN_EVENTS
            and cancel_rate > cancel_nat * ALERT_FACTOR
        ):
            flags.append("high_cancel")
        if (
            return_nat
            and return_rate is not None
            and s["delivered"] >= MIN_ORDERS
            and s["returned"] >= MIN_EVENTS
            and return_rate > return_nat * ALERT_FACTOR
        ):
            flags.append("high_return")
        rows.append(
            {
                "state": name,
                "orders": s["orders"],
                "samples": s["samples"],
                "cancelled": s["cancelled"],
                "delivered": s["delivered"],
                "returned": s["returned"],
                "sales": _r(s["sales"]),
                "share": _r(s["sales"] / total_sales, 4) if total_sales else 0.0,
                "ticket": _r(s["sales"] / fulfilled_s) if fulfilled_s else None,
                "cancel_rate": _r(cancel_rate, 4) if cancel_rate is not None else None,
                "return_rate": _r(return_rate, 4) if return_rate is not None else None,
                "flags": flags,
            }
        )
    rows.sort(key=lambda r: (-r["sales"], -r["orders"]))

    top3 = sum(r["share"] for r in rows[:3])
    return {
        "summary": {
            "states": sum(1 for r in rows if r["state"] != NO_STATE and r["orders"]),
            "orders": total_orders,
            "samples": sum(s["samples"] for s in states.values()),
            "sales": _r(total_sales),
            "ticket": _r(total_sales / fulfilled) if fulfilled else None,
            "cancel_rate": _r(cancel_nat, 4) if cancel_nat is not None else None,
            "return_rate": _r(return_nat, 4) if return_nat is not None else None,
            "top3_share": _r(top3, 4),
            "flagged": sum(1 for r in rows if r["flags"]),
            "min_orders": MIN_ORDERS,
            "alert_factor": ALERT_FACTOR,
        },
        "states": rows,
    }


async def state_demand_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Carga las órdenes de TikTok Shop del rango y arma el informe. Solo lectura."""
    acc = select(Account.id).where(Account.channel_code == "tiktok_shop")
    if account:
        acc = acc.where(Account.name == account)

    q = select(OrderSnapshot).where(OrderSnapshot.account_id.in_(acc))
    if start:
        q = q.where(OrderSnapshot.order_date >= start)
    if end:
        q = q.where(OrderSnapshot.order_date <= end)
    orders = [
        {
            "id": o.external_order_id,
            "state": (o.ship_state or "").strip() or None,
            "status": o.status or "",
            "is_sample": bool(o.is_sample),
            "net": _f(o.total_amount) - _f(o.tax),
        }
        for o in (await session.execute(q)).scalars()
    ]
    returned = set(
        (
            await session.execute(
                select(ReturnCase.external_order_id).where(
                    ReturnCase.account_id.in_(acc),
                    ReturnCase.kind == "return",
                    ReturnCase.status.in_(RETURN_DONE),
                )
            )
        ).scalars()
    )
    return build_state_demand(orders, returned)
