"""Cancelaciones de TikTok Shop cruzadas con los paquetes: ¿hasta dónde llegó la orden antes de cancelarse?

Une `sales.return_case` (cancelaciones completadas) con `ops.tiktok_shop_package` por el id de la orden (`order_ids`):

    sin paquete            se canceló antes de armar el envío: no costó fulfillment ni flete.
    paquete cancelado      el paquete se armó y TikTok lo canceló junto con la orden.
    salió igual            la orden está cancelada pero hay un paquete que NO está cancelado. Es lo que hay que mirar:
        en curso           (PROCESSING, FULFILLING...) todavía se puede detener antes de que salga.
        entregado          (COMPLETED) se envió pese a la cancelación: producto y flete perdidos salvo que vuelva.

Aparte se cuentan los paquetes cancelados cuyas órdenes NO están canceladas: son envíos que se rehicieron (la orden
siguió y salió en otro paquete), no ventas perdidas. Solo lectura; devuelve cifras y códigos, el frontend arma las frases.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cancellations import COMPLETE, classify
from app.models import OrderSnapshot, ReturnCase, TikTokShopPackage

PKG_CANCELLED = "CANCELLED"
PKG_DONE = "COMPLETED"
STAGES = ("no_package", "package_cancelled", "shipped_anyway")
MAX_ROWS = 100


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def stage_of(packages: list[dict[str, Any]]) -> str:
    """Hasta dónde llegó una orden cancelada según el estado de sus paquetes."""
    if not packages:
        return "no_package"
    if all(p["status"] == PKG_CANCELLED for p in packages):
        return "package_cancelled"
    return "shipped_anyway"


def build_cancellation_packages(
    cases: list[dict[str, Any]],
    packages: list[dict[str, Any]],
    orders: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """cases: una fila por orden cancelada (order, reason, by, date). packages: package_id, status, tracking, order_ids.
    orders: por id de orden, su importe (solo las del rango)."""
    by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in packages:
        for oid in p["order_ids"]:
            by_order[oid].append(p)
    cancelled = {c["order"] for c in cases}

    by_cause: dict[str, Counter[str]] = defaultdict(Counter)
    stages: Counter[str] = Counter()
    shipped: list[dict[str, Any]] = []
    for c in cases:
        pkgs = by_order.get(c["order"], [])
        stage = stage_of(pkgs)
        cause = classify(c["reason"], c["by"])
        stages[stage] += 1
        by_cause[cause][stage] += 1
        if stage != "shipped_anyway":
            continue
        for p in pkgs:
            if p["status"] == PKG_CANCELLED:
                continue
            shipped.append(
                {
                    "order_id": c["order"],
                    "package_id": p["package_id"],
                    "package_status": p["status"],
                    "tracking_number": p["tracking_number"],
                    "cause": cause,
                    "reason": c["reason"],
                    "case_date": c["date"].isoformat() if c["date"] else None,
                    "amount": orders.get(c["order"], {}).get("amount", 0.0),
                    "action": "recover" if p["status"] == PKG_DONE else "stop",
                }
            )
    shipped.sort(key=lambda r: (r["action"] != "stop", -r["amount"]))

    rebuilt = [p for p in packages if p["status"] == PKG_CANCELLED and not cancelled.intersection(p["order_ids"])]
    total = len(cases)
    return {
        "summary": {
            "cancelled_orders": total,
            **{s: stages.get(s, 0) for s in STAGES},
            "in_progress": sum(1 for r in shipped if r["action"] == "stop"),
            "delivered": sum(1 for r in shipped if r["action"] == "recover"),
            # Una orden con dos paquetes cuenta su importe una sola vez.
            "shipped_amount": round(sum({r["order_id"]: r["amount"] for r in shipped}.values()), 2),
            "stoppable_amount": round(sum({r["order_id"]: r["amount"] for r in shipped if r["action"] == "stop"}.values()), 2),
            "before_shipping_share": stages.get("no_package", 0) / total if total else None,
            "cancelled_packages": sum(1 for p in packages if p["status"] == PKG_CANCELLED),
            "rebuilt_packages": len(rebuilt),
        },
        "by_cause": [
            {"cause": cause, "total": sum(c.values()), **{s: c.get(s, 0) for s in STAGES}}
            for cause, c in sorted(by_cause.items(), key=lambda kv: -sum(kv[1].values()))
        ],
        "shipped_anyway": shipped[:MAX_ROWS],
    }


async def cancellation_packages(
    session: AsyncSession, *, start: date | None = None, end: date | None = None
) -> dict[str, Any]:
    """Cancelaciones completadas con la etapa de sus paquetes. El rango es el de la fecha de la ORDEN (como el reporte
    de cancelaciones); los paquetes se leen todos porque una orden puede tener paquetes fuera del rango."""
    snap_q = select(OrderSnapshot.external_order_id, OrderSnapshot.order_date, OrderSnapshot.total_amount)
    if start:
        snap_q = snap_q.where(OrderSnapshot.order_date >= start)
    if end:
        snap_q = snap_q.where(OrderSnapshot.order_date <= end)
    snaps = {oid: {"date": day, "amount": _f(total)} for oid, day, total in (await session.execute(snap_q)).all()}

    case_rows = (
        await session.execute(
            select(
                ReturnCase.external_order_id,
                ReturnCase.reason,
                ReturnCase.initiated_by,
                ReturnCase.case_date,
            ).where(ReturnCase.kind == "cancellation", ReturnCase.status == COMPLETE)
        )
    ).all()
    ranged = bool(start or end)
    seen: set[str] = set()
    cases: list[dict[str, Any]] = []
    for oid, reason, by, case_day in case_rows:
        if oid in seen or (ranged and oid not in snaps):
            continue
        seen.add(oid)
        cases.append({"order": oid, "reason": reason, "by": by, "date": case_day})

    packages = [
        {
            "package_id": p.package_id,
            "status": p.status,
            "tracking_number": p.tracking_number,
            "order_ids": list(p.order_ids or []),
        }
        for p in await session.scalars(select(TikTokShopPackage))
    ]
    return build_cancellation_packages(cases, packages, snaps)
