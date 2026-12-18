"""Tiempos de entrega de TikTok Shop por transportista y por estado de destino.

Fuente: `ops.tiktok_shop_package` (fecha de creación y de entrega del paquete) unido a `sales.order_snapshot`
(transportista y estado de la orden, por el primer id de `order_ids`) y `sales.return_case` (devoluciones).
`tiktok_extra_analytics.packages` ya da la distribución global; aquí se compara entre transportistas.

Reglas:
  - Días de entrega = `delivered_at - created_at` de paquetes con fecha de entrega (negativos se descartan).
  - A tiempo = entregado en `ON_TIME_DAYS` días o menos; tardío = más de `LATE_DAYS`.
  - Abierto = sin entrega y no cancelado; "demorado" si lleva más de `OPEN_LATE_DAYS` días abierto.
  - El nombre del transportista se normaliza (sin ®, espacios) para unir "USPS" y "USPS®".
  - Se comparan solo transportistas con al menos `MIN_DELIVERED` entregas; el resto se lista sin alerta.
  - Alerta `slow` si la mediana supera `SLOW_FACTOR` veces la mediana global; `stalled` si más del
    `STALLED_SHARE` de sus paquetes abiertos están demorados (con mínimo de `MIN_OPEN` abiertos).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, OrderSnapshot, ReturnCase, TikTokShopPackage

CANCELLED = "CANCELLED"
RETURN_DONE = (
    "RETURN_OR_REFUND_REQUEST_COMPLETE",
    "RETURN_OR_REFUND_REQUEST_SUCCESS",
    "REPLACEMENT_REQUEST_COMPLETE",
    "EXCHANGE_REQUEST_COMPLETE",
    "COMPLETED",
)
ON_TIME_DAYS = 7
LATE_DAYS = 14
OPEN_LATE_DAYS = 10
MIN_DELIVERED = 30
MIN_STATE_DELIVERED = 10
MIN_OPEN = 10
SLOW_FACTOR = 1.25
STALLED_SHARE = 0.25
NO_CARRIER = "(sin transportista)"
NO_STATE = "(sin dato)"


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def normalize_carrier(name: str | None) -> str:
    """'USPS®' y ' usps ' son el mismo transportista; vacío = sin transportista."""
    clean = (name or "").replace("®", "").replace("™", "").strip()
    return clean or NO_CARRIER


def quantile(values: list[float], q: float) -> float | None:
    """Cuantil por interpolación lineal; None si no hay valores."""
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def _stats(days: list[float]) -> dict[str, float | None]:
    return {
        "avg_days": _r(sum(days) / len(days), 1) if days else None,
        "median_days": _r(quantile(days, 0.5), 1) if days else None,
        "p90_days": _r(quantile(days, 0.9), 1) if days else None,
    }


def build_carrier_delivery(
    packages: list[dict[str, Any]],
    orders: dict[str, dict[str, Any]],
    returned: set[str],
    now: datetime,
) -> dict[str, Any]:
    """Informe por transportista y por estado. Función pura.

    packages: {id, status, order_id, created_at, delivered_at}; orders: id -> {carrier, state};
    returned: ids de orden con devolución cerrada.
    """
    carriers: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "packages": 0,
            "cancelled": 0,
            "days": [],
            "open": 0,
            "open_late": 0,
            "returned": 0,
            "orders": 0,
        }
    )
    states: dict[str, list[float]] = defaultdict(list)
    all_days: list[float] = []
    linked = 0
    for p in packages:
        order = orders.get(p["order_id"]) if p["order_id"] else None
        if order:
            linked += 1
        carrier = normalize_carrier(order["carrier"] if order else None)
        c = carriers[carrier]
        c["packages"] += 1
        created = _aware(p["created_at"])
        delivered = _aware(p["delivered_at"])
        if p["status"] == CANCELLED and not delivered:
            c["cancelled"] += 1
            continue
        if delivered and created:
            days = (delivered - created).total_seconds() / 86400
            if days < 0:
                continue
            c["days"].append(days)
            all_days.append(days)
            if order:
                states[(order["state"] or "").strip() or NO_STATE].append(days)
                c["orders"] += 1
                if p["order_id"] in returned:
                    c["returned"] += 1
        elif not delivered:
            c["open"] += 1
            if created and (now - created).total_seconds() / 86400 > OPEN_LATE_DAYS:
                c["open_late"] += 1

    overall_median = quantile(all_days, 0.5)
    rows = []
    for name, c in carriers.items():
        days = c["days"]
        delivered_n = len(days)
        enough = delivered_n >= MIN_DELIVERED
        median = quantile(days, 0.5)
        flags = []
        if (
            enough
            and overall_median
            and median is not None
            and median > overall_median * SLOW_FACTOR
        ):
            flags.append("slow")
        if c["open"] >= MIN_OPEN and c["open_late"] / c["open"] > STALLED_SHARE:
            flags.append("stalled")
        valid = c["packages"] - c["cancelled"]
        rows.append(
            {
                "carrier": name,
                "packages": c["packages"],
                "delivered": delivered_n,
                "open": c["open"],
                "open_late": c["open_late"],
                "cancelled": c["cancelled"],
                "delivery_rate": _r(delivered_n / valid, 4) if valid else None,
                **_stats(days),
                "on_time_rate": _r(
                    sum(1 for d in days if d <= ON_TIME_DAYS) / delivered_n, 4
                )
                if delivered_n
                else None,
                "late_rate": _r(sum(1 for d in days if d > LATE_DAYS) / delivered_n, 4)
                if delivered_n
                else None,
                "return_rate": _r(c["returned"] / c["orders"], 4)
                if c["orders"]
                else None,
                "enough_data": enough,
                "flags": flags,
            }
        )
    rows.sort(key=lambda r: (-r["packages"], r["carrier"]))

    state_rows = sorted(
        (
            {"state": s, "delivered": len(d), **_stats(d)}
            for s, d in states.items()
            if len(d) >= MIN_STATE_DELIVERED
        ),
        key=lambda r: -(r["median_days"] or 0),
    )

    on_time = sum(1 for d in all_days if d <= ON_TIME_DAYS)
    ranked = [r for r in rows if r["enough_data"] and r["median_days"] is not None]
    return {
        "summary": {
            "packages": len(packages),
            "linked": linked,
            "delivered": len(all_days),
            "open": sum(c["open"] for c in carriers.values()),
            "open_late": sum(c["open_late"] for c in carriers.values()),
            "on_time_rate": _r(on_time / len(all_days), 4) if all_days else None,
            **_stats(all_days),
            "fastest": min(ranked, key=lambda r: r["median_days"])["carrier"]
            if ranked
            else None,
            "slowest": max(ranked, key=lambda r: r["median_days"])["carrier"]
            if ranked
            else None,
            "flagged": sum(1 for r in rows if r["flags"]),
            "on_time_days": ON_TIME_DAYS,
            "late_days": LATE_DAYS,
            "open_late_days": OPEN_LATE_DAYS,
            "min_delivered": MIN_DELIVERED,
            "slow_factor": SLOW_FACTOR,
        },
        "carriers": rows,
        "states": state_rows,
    }


async def carrier_delivery_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Carga paquetes del rango (por fecha de creación) y arma el informe. Solo lectura."""
    moment = now or datetime.now(UTC)
    acc = select(Account.id).where(Account.channel_code == "tiktok_shop")
    if account:
        acc = acc.where(Account.name == account)

    q = select(TikTokShopPackage)
    if start:
        q = q.where(
            TikTokShopPackage.created_at >= datetime.combine(start, time.min, UTC)
        )
    if end:
        q = q.where(
            TikTokShopPackage.created_at <= datetime.combine(end, time.max, UTC)
        )
    packages = [
        {
            "id": p.package_id,
            "status": p.status,
            "order_id": (p.order_ids or [None])[0],
            "created_at": p.created_at,
            "delivered_at": p.delivered_at,
        }
        for p in (await session.execute(q)).scalars()
    ]
    ids = {p["order_id"] for p in packages if p["order_id"]}
    orders: dict[str, dict[str, Any]] = {}
    if ids:
        oq = select(OrderSnapshot).where(OrderSnapshot.account_id.in_(acc))
        for o in (await session.execute(oq)).scalars():
            if o.external_order_id in ids:
                orders[o.external_order_id] = {
                    "carrier": o.carrier,
                    "state": o.ship_state,
                }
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
    if account:  # con cuenta filtrada, solo paquetes de sus órdenes
        packages = [p for p in packages if p["order_id"] in orders]
    return build_carrier_delivery(packages, orders, returned, moment)
