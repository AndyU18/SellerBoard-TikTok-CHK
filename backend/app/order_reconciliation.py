"""Conciliación por orden de TikTok Shop: lo que TikTok liquidó contra lo que dicen nuestras órdenes.

Complementa `app/reconciliation.py` (etiquetas, tasas de comisión por canal, estados de cuenta atascados) y el
cuadre de pagos contra estados de cuenta de `tiktok_extra_analytics`: aquí se compara ORDEN POR ORDEN.

Fuentes: `sales.order_snapshot` (lo que vendimos, con descuentos), `sales.settlement_fee` (cada concepto liquidado por
orden: venta bruta, descuentos, comisiones, reembolsos), `sales.settlement` (el estado de cuenta con su neto) y
`sales.return_case` (devoluciones y cancelaciones completadas).

Revisiones (cada hallazgo trae el importe en juego; el total es dinero a revisar, no dinero ya perdido):

    unpaid            orden entregada/completada hace más de `grace_days` que no aparece en ninguna liquidación
    stalled           orden aún sin entregar pasados `grace_days` (en tránsito, sin recolectar…): el cobro no llega
    fee_rate          comisión de referido por encima de la tarifa estándar (6 %) sobre la venta neta de descuento
    gross_mismatch    venta bruta liquidada distinta del valor de lista de la orden
    discount_mismatch descuento del vendedor liquidado distinto del de la orden
    refund_no_case    reembolso descontado en la liquidación sin devolución/cancelación registrada
    adjustment        ajuste de la plataforma sin orden (cargos o abonos manuales)
    statement_gap     estado de cuenta cuyo neto no cuadra con bruto − tarifas − envío + ajustes

Las muestras (`is_sample`) no se cobran y se excluyen. Los reversos (comisión devuelta al reembolsar) llegan como
filas de signo contrario: todo se netea por orden y concepto antes de comparar, así un reembolso total no se ve
como una comisión duplicada.

"Reclamable" = no liquidado + cobrado de más + reembolsos sin respaldo; el resto es para revisar.

Función pura (`build_order_reconciliation`) + cargador (`order_reconciliation_report`), como el resto de los reportes.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    OrderSnapshot,
    ReturnCase,
    Settlement,
    SettlementFee,
)

STANDARD_RATE = 0.06  # comisión de referido estándar (en promociones hay 3 %: eso no es un cobro de más)
RATE_TOLERANCE = 0.0005
TOL = 0.05  # centavos de diferencia que se ignoran por redondeo
GRACE_DAYS = 21
SETTLED_STATUSES = ("COMPLETED", "DELIVERED")
STALLED_STATUSES = (
    "IN_TRANSIT",
    "AWAITING_COLLECTION",
    "AWAITING_SHIPMENT",
    "PARTIALLY_SHIPPING",
)
CASE_DONE = ("CANCELLATION_REQUEST_COMPLETE", "RETURN_OR_REFUND_REQUEST_COMPLETE")
TYPES = (
    "unpaid",
    "stalled",
    "fee_rate",
    "gross_mismatch",
    "discount_mismatch",
    "refund_no_case",
    "adjustment",
    "statement_gap",
)
CLAIMABLE = ("unpaid", "fee_rate", "refund_no_case")


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _r(value: float) -> float:
    return round(value, 2)


def build_order_reconciliation(
    orders: list[dict[str, Any]],
    fees: dict[str, dict[str, float]],
    settlements: list[dict[str, Any]],
    cases: dict[str, float],
    *,
    today: date,
    grace_days: int = GRACE_DAYS,
) -> dict[str, Any]:
    """Arma el reporte.

    orders:      id, date, status, list_value, seller_discount, total (órdenes que no son muestra).
    fees:        id de orden -> {concepto: monto neto firmado} de lo liquidado.
    settlements: ext, date, status, gross, fees, shipping, adjustment, net.
    cases:       id de orden -> reembolso total de sus casos de devolución/cancelación completados.
    """
    findings: list[dict[str, Any]] = []

    def add(kind: str, order: dict[str, Any], amount: float, **extra: Any) -> None:
        findings.append(
            {
                "type": kind,
                "order": order["id"],
                "date": order["date"],
                "status": order["status"],
                "amount": _r(amount),
                **extra,
            }
        )

    settled = 0
    for o in orders:
        rows = fees.get(o["id"], {})
        age = (today - o["date"]).days

        if "gross_sales" not in rows:
            net_sales = o["list_value"] - o["seller_discount"]
            if o["total"] > 0 and age > grace_days:
                if o["status"] in SETTLED_STATUSES:
                    add(
                        "unpaid",
                        o,
                        net_sales * (1 - STANDARD_RATE),
                        expected=_r(net_sales),
                        age_days=age,
                    )
                elif o["status"] in STALLED_STATUSES:
                    add("stalled", o, o["total"], age_days=age)
            continue
        settled += 1

        gross = rows["gross_sales"]
        refunded = -rows.get("refunds", 0.0)
        has_refund = refunded > TOL

        # Venta bruta y descuento liquidados contra los de la orden (con reembolso se netean y no se comparan).
        if not has_refund and abs(gross - o["list_value"]) > TOL:
            add(
                "gross_mismatch",
                o,
                abs(gross - o["list_value"]),
                expected=_r(o["list_value"]),
                actual=_r(gross),
            )
        discount = -rows.get("seller_discount", 0.0)
        if (
            not has_refund
            and "seller_discount" in rows
            and abs(discount - o["seller_discount"]) > TOL
        ):
            add(
                "discount_mismatch",
                o,
                abs(discount - o["seller_discount"]),
                expected=_r(o["seller_discount"]),
                actual=_r(discount),
            )

        # Comisión de referido sobre la venta neta de descuento (ya neteada con sus reversos).
        base = gross + rows.get("seller_discount", 0.0)
        fee = -rows.get("referral_fee", 0.0)
        if base > TOL and fee > 0 and fee / base > STANDARD_RATE + RATE_TOLERANCE:
            add(
                "fee_rate",
                o,
                fee - STANDARD_RATE * base,
                expected=_r(STANDARD_RATE * base),
                actual=_r(fee),
                rate=round(fee / base, 4),
            )

        # Reembolsos liquidados contra los casos de devolución.
        # (No se compara el monto: el reembolso liquidado va a valor de lista y el caso a lo que pagó el comprador.)
        if has_refund and cases.get(o["id"], 0.0) <= 0:
            add("refund_no_case", o, refunded, actual=_r(refunded))

    adjustments = [
        {
            "settlement": s["ext"],
            "date": s["date"],
            "status": s["status"],
            "amount": _r(s["adjustment"]),
        }
        for s in settlements
        if abs(s["adjustment"]) > TOL
    ]
    statement_gaps = []
    for s in settlements:
        expected = s["gross"] - s["fees"] - s["shipping"] + s["adjustment"]
        diff = s["net"] - expected
        if abs(diff) > TOL:
            statement_gaps.append(
                {
                    "settlement": s["ext"],
                    "date": s["date"],
                    "status": s["status"],
                    "expected": _r(expected),
                    "actual": _r(s["net"]),
                    "amount": _r(abs(diff)),
                    "diff": _r(diff),
                }
            )

    by_type: dict[str, dict[str, Any]] = {
        t: {"type": t, "count": 0, "amount": 0.0} for t in TYPES
    }
    for f in findings:
        g = by_type[f["type"]]
        g["count"] += 1
        g["amount"] += f["amount"]
    for a in adjustments:
        g = by_type["adjustment"]
        g["count"] += 1
        g["amount"] += abs(a["amount"])
    for sg in statement_gaps:
        g = by_type["statement_gap"]
        g["count"] += 1
        g["amount"] += sg["amount"]

    pending = [s for s in settlements if (s["status"] or "").lower() != "paid"]
    paid = [s for s in settlements if (s["status"] or "").lower() == "paid"]
    findings.sort(key=lambda f: -f["amount"])

    return {
        "summary": {
            "orders": len(orders),
            "settled_orders": settled,
            "findings": sum(g["count"] for g in by_type.values()),
            "claimable": _r(sum(by_type[t]["amount"] for t in CLAIMABLE)),
            "at_stake": _r(sum(g["amount"] for g in by_type.values())),
            "paid_net": _r(sum(s["net"] for s in paid)),
            "pending_settlements": len(pending),
            "pending_net": _r(sum(s["net"] for s in pending)),
            "adjustments_total": _r(sum(a["amount"] for a in adjustments)),
            "grace_days": grace_days,
        },
        "by_type": [
            {**g, "amount": _r(g["amount"]), "claimable": g["type"] in CLAIMABLE}
            for g in by_type.values()
            if g["count"]
        ],
        "findings": findings,
        "adjustments": sorted(adjustments, key=lambda a: a["amount"]),
        "statement_gaps": sorted(statement_gaps, key=lambda g: -g["amount"]),
    }


async def order_reconciliation_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
    grace_days: int = GRACE_DAYS,
    today: date | None = None,
) -> dict[str, Any]:
    """Conciliación de TikTok Shop; el rango filtra las órdenes por su fecha y las liquidaciones por su estado de cuenta."""
    today = today or date.today()
    acc = select(Account.id).where(Account.channel_code == "tiktok_shop")
    if account:
        acc = acc.where(Account.name == account)

    order_q = select(OrderSnapshot).where(
        OrderSnapshot.account_id.in_(acc), OrderSnapshot.is_sample.is_(False)
    )
    if start:
        order_q = order_q.where(OrderSnapshot.order_date >= start)
    if end:
        order_q = order_q.where(OrderSnapshot.order_date <= end)
    orders = [
        {
            "id": o.external_order_id,
            "date": o.order_date,
            "status": o.status or "",
            "list_value": _f(o.list_value),
            "seller_discount": _f(o.seller_discount),
            "total": _f(o.total_amount),
        }
        for o in (await session.execute(order_q)).scalars()
    ]

    fees: dict[str, dict[str, float]] = defaultdict(dict)
    fee_q = (
        select(
            SettlementFee.external_order_id,
            SettlementFee.concept,
            func.sum(SettlementFee.amount),
        )
        .where(
            SettlementFee.account_id.in_(acc),
            SettlementFee.external_order_id.is_not(None),
        )
        .group_by(SettlementFee.external_order_id, SettlementFee.concept)
    )
    for oid, concept, amount in (await session.execute(fee_q)).all():
        fees[oid][concept] = _f(amount)

    settlements = []
    for s in (
        await session.execute(select(Settlement).where(Settlement.account_id.in_(acc)))
    ).scalars():
        day = s.statement_date or s.payout_date
        if (start and day and day < start) or (end and day and day > end):
            continue
        settlements.append(
            {
                "ext": s.external_id,
                "date": day,
                "status": s.status,
                "gross": _f(s.gross_amount),
                "fees": _f(s.fees_amount),
                "shipping": _f(s.shipping_amount),
                "adjustment": _f(s.adjustment_amount),
                "net": _f(s.net_payout),
            }
        )

    case_q = (
        select(ReturnCase.external_order_id, func.sum(ReturnCase.refund_total))
        .where(ReturnCase.account_id.in_(acc), ReturnCase.status.in_(CASE_DONE))
        .group_by(ReturnCase.external_order_id)
    )
    cases = {oid: _f(total) for oid, total in (await session.execute(case_q)).all()}
    return build_order_reconciliation(
        orders, fees, settlements, cases, today=today, grace_days=grace_days
    )
