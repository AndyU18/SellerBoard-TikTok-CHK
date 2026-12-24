"""Cancelaciones de TikTok Shop: cuántas, por qué, cuánto se dejó de vender y qué parte se pudo evitar.

Fuente: `sales.return_case` (kind='cancellation', solo las completadas) con su línea (SKU, unidades, importe) y
`sales.order_snapshot` como denominador (todas las órdenes, para la tasa) y para fechar la cancelación en el
día de la orden. El motivo lo da la plataforma; aquí solo se agrupa en causas:

    stock        sin inventario ("Out of stock", "inventory shortage")          -> evitable
    fulfillment  no se pudo surtir / no se envió a tiempo / no llegó la recolección -> evitable
    payment      pago pendiente o cambio de método de pago
    buyer        el comprador cambió de opinión (cualquier otro motivo iniciado por él)
    other        el resto

"Evitable" = stock + fulfillment: lo que depende de nosotros. La tasa es cancelaciones / órdenes del mes de la
orden (las muestras no cuentan). El stock actual por SKU sale de `ops.tiktok_shop_product_sku` (el mismo que
usa Distribución de inventario) y sirve para marcar los SKU que ya se cancelaron por falta de inventario y hoy
siguen sin existencias.

Función pura (`build_cancellations`) + cargador (`cancellations_report`), como el resto de los reportes.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    OrderSnapshot,
    ReturnCase,
    ReturnCaseLine,
    TikTokShopProductSku,
)

COMPLETE = "CANCELLATION_REQUEST_COMPLETE"
CAUSES = ("stock", "fulfillment", "payment", "buyer", "other")
AVOIDABLE = ("stock", "fulfillment")

# Frases del motivo (en mayúsculas) -> causa. Gana la primera que coincida; el orden importa:
# "Item wasn't shipped on time" lo inicia el comprador pero es culpa de la operación.
_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("OUT OF STOCK", "OUT_OF_STOCK", "INVENTORY"), "stock"),
    (
        (
            "UNABLE TO FULFILL",
            "WASN'T SHIPPED",
            "NOT SHIPPED",
            "COLLECTION TIME",
            "DELIVERY FAILED",
        ),
        "fulfillment",
    ),
    (("PAY",), "payment"),
)


def classify(reason: str | None, initiated_by: str | None) -> str:
    """Causa de una cancelación a partir del motivo de la plataforma y de quién la inició."""
    text = (reason or "").upper()
    for words, cause in _RULES:
        if any(w in text for w in words):
            return cause
    return "buyer" if (initiated_by or "").lower() == "buyer" else "other"


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _month(day: date) -> str:
    return day.strftime("%Y-%m")


def build_cancellations(
    orders: list[tuple[str, date, list[str]]],
    cases: list[dict[str, Any]],
    stock: dict[str, int],
    names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Arma el reporte.

    orders: (id de orden, fecha, [SKU de cada unidad]) de todas las órdenes que no son muestra.
    cases:  una fila por línea cancelada: order, date, sku, units, amount, reason, by.
    stock:  existencias actuales por SKU del vendedor.
    """
    names = names or {}
    order_ids = {oid for oid, _d, _s in orders}

    month_orders: dict[str, int] = defaultdict(int)
    day_orders: dict[str, int] = defaultdict(int)
    sku_units: dict[str, int] = defaultdict(int)
    for _oid, day, skus in orders:
        month_orders[_month(day)] += 1
        day_orders[day.isoformat()] += 1
        for sku in skus:
            sku_units[sku] += 1

    by_cause: dict[str, dict[str, Any]] = {
        c: {"orders": set(), "units": 0, "amount": 0.0} for c in CAUSES
    }
    by_reason: dict[tuple[str, str], dict[str, Any]] = {}
    by_month: dict[str, dict[str, Any]] = {}
    by_sku: dict[str, dict[str, Any]] = {}
    cancelled_orders: set[str] = set()
    cancelled_month_orders: dict[str, set[str]] = defaultdict(set)
    by_day: dict[str, dict[str, Any]] = {}
    cancelled_day_orders: dict[str, set[str]] = defaultdict(set)

    def empty_day(d: str) -> dict[str, Any]:
        return {
            "day": d,
            **{k: 0 for k in CAUSES},
            "amount": 0.0,
            "avoidable_amount": 0.0,
        }

    def empty_month(m: str) -> dict[str, Any]:
        return {
            "month": m,
            **{k: 0 for k in CAUSES},
            "amount": 0.0,
            "avoidable_amount": 0.0,
        }

    for c in cases:
        cause = classify(c["reason"], c["by"])
        units = int(c["units"] or 0)
        amount = _f(c["amount"])
        m = _month(c["date"])
        cancelled_orders.add(c["order"])
        cancelled_month_orders[m].add(c["order"])

        g = by_cause[cause]
        g["orders"].add(c["order"])
        g["units"] += units
        g["amount"] += amount

        r = by_reason.setdefault(
            (cause, c["reason"] or ""),
            {
                "cause": cause,
                "reason": c["reason"] or "",
                "by": c["by"],
                "orders": set(),
                "units": 0,
                "amount": 0.0,
            },
        )
        r["orders"].add(c["order"])
        r["units"] += units
        r["amount"] += amount

        mo = by_month.setdefault(m, empty_month(m))
        mo[cause] += 1
        mo["amount"] += amount
        if cause in AVOIDABLE:
            mo["avoidable_amount"] += amount

        d = c["date"].isoformat()
        cancelled_day_orders[d].add(c["order"])
        dy = by_day.setdefault(d, empty_day(d))
        dy[cause] += 1
        dy["amount"] += amount
        if cause in AVOIDABLE:
            dy["avoidable_amount"] += amount

        s = by_sku.setdefault(
            c["sku"],
            {
                "sku": c["sku"],
                "units": 0,
                "amount": 0.0,
                **{f"{k}_units": 0 for k in CAUSES},
            },
        )
        s["units"] += units
        s["amount"] += amount
        s[f"{cause}_units"] += units

    total_orders = len(order_ids)
    avoidable_orders: set[str] = set()
    for c in AVOIDABLE:
        avoidable_orders |= by_cause[c]["orders"]
    total_amount = sum(g["amount"] for g in by_cause.values())
    avoidable_amount = sum(by_cause[c]["amount"] for c in AVOIDABLE)

    months = []
    for m in sorted(set(month_orders) | set(by_month)):
        mo = by_month.get(m) or empty_month(m)
        n = month_orders.get(m, 0)
        cancelled = len(cancelled_month_orders.get(m, ()))
        avoidable = mo["stock"] + mo["fulfillment"]
        months.append(
            {
                **mo,
                "orders": n,
                "cancelled": cancelled,
                "rate": cancelled / n if n else None,
                "avoidable": avoidable,
                "avoidable_rate": avoidable / n if n else None,
            }
        )

    # Por día, para que la pantalla agrupe como quiera (día, semana, mes, trimestre, año). Las tasas se calculan allá.
    days = [
        {
            **(by_day.get(d) or empty_day(d)),
            "orders": day_orders.get(d, 0),
            "cancelled": len(cancelled_day_orders.get(d, ())),
        }
        for d in sorted(set(day_orders) | set(by_day))
    ]

    skus = []
    for s in by_sku.values():
        sold = sku_units.get(s["sku"], 0)
        now = stock.get(s["sku"])
        skus.append(
            {
                **s,
                "name": names.get(s["sku"]),
                "ordered_units": sold,
                "rate": s["units"] / sold if sold else None,
                "avoidable_units": s["stock_units"] + s["fulfillment_units"],
                "stock_now": now,
                # Ya se canceló por falta de inventario y hoy sigue sin existencias: reponer primero.
                "restock": s["stock_units"] > 0 and now is not None and now <= 0,
            }
        )
    skus.sort(key=lambda r: (-r["avoidable_units"], -r["amount"]))

    return {
        "summary": {
            "orders": total_orders,
            "cancelled": len(cancelled_orders),
            "rate": len(cancelled_orders) / total_orders if total_orders else None,
            "amount": total_amount,
            "avoidable_orders": len(avoidable_orders),
            "avoidable_amount": avoidable_amount,
            "avoidable_share": avoidable_amount / total_amount
            if total_amount
            else None,
            "stock_amount": by_cause["stock"]["amount"],
        },
        "by_cause": [
            {
                "cause": c,
                "orders": len(g["orders"]),
                "units": g["units"],
                "amount": g["amount"],
                "avoidable": c in AVOIDABLE,
            }
            for c, g in by_cause.items()
            if g["orders"]
        ],
        "by_reason": sorted(
            (
                {**r, "orders": len(r["orders"]), "avoidable": r["cause"] in AVOIDABLE}
                for r in by_reason.values()
            ),
            key=lambda r: -r["orders"],
        ),
        "by_month": months,
        "by_day": days,
        "by_sku": skus,
    }


async def cancellations_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Cancelaciones completadas de TikTok Shop en el rango de fechas de la ORDEN."""
    snap_q = (
        select(
            OrderSnapshot.external_order_id,
            OrderSnapshot.order_date,
            OrderSnapshot.items,
        )
        .join(Account, OrderSnapshot.account_id == Account.id)
        .where(OrderSnapshot.is_sample.is_(False))
    )
    if account:
        snap_q = snap_q.where(Account.name == account)
    if start:
        snap_q = snap_q.where(OrderSnapshot.order_date >= start)
    if end:
        snap_q = snap_q.where(OrderSnapshot.order_date <= end)
    snaps = (await session.execute(snap_q)).all()
    dates = {oid: day for oid, day, _items in snaps}
    orders = [
        (oid, day, [str(i.get("seller_sku") or "(sin sku)") for i in (items or [])])
        for oid, day, items in snaps
    ]

    case_q = (
        select(
            ReturnCase.external_order_id,
            ReturnCase.case_date,
            ReturnCase.reason,
            ReturnCase.initiated_by,
            ReturnCaseLine.sku,
            ReturnCaseLine.units,
            ReturnCaseLine.refund_total,
        )
        .join(ReturnCaseLine, ReturnCaseLine.case_id == ReturnCase.id)
        .join(Account, ReturnCase.account_id == Account.id)
        .where(ReturnCase.kind == "cancellation", ReturnCase.status == COMPLETE)
    )
    if account:
        case_q = case_q.where(Account.name == account)
    cases: list[dict[str, Any]] = []
    for oid, case_day, reason, by, sku, units, amount in (
        await session.execute(case_q)
    ).all():
        # La cancelación se fecha en el día de la orden. Con rango, solo cuentan las órdenes del snapshot
        # ya filtrado; sin orden en el snapshot cae en el día del caso (solo si no hay rango).
        day = dates.get(oid)
        if day is None:
            if start or end:
                continue
            day = case_day
        cases.append(
            {
                "order": oid,
                "date": day,
                "sku": sku,
                "units": units,
                "amount": amount,
                "reason": reason,
                "by": by,
            }
        )

    stock = {
        sku: int(q or 0)
        for sku, q in (
            await session.execute(
                select(
                    TikTokShopProductSku.seller_sku, TikTokShopProductSku.quantity
                ).where(TikTokShopProductSku.seller_sku.is_not(None))
            )
        ).all()
    }
    return build_cancellations(orders, cases, stock)
