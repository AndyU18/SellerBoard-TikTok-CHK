"""Costo de etiqueta ESTIMADO para las órdenes enviadas por el vendedor que aún no tienen etiqueta de Redo.

Redo factura con retraso (y a veces deja de registrar cargos): sin esto, el envío de las últimas semanas queda en
cero y la utilidad se infla. La estimación solo rellena huecos y desaparece sola cuando llega la etiqueta real.

- Solo órdenes de envío del vendedor (no TikTok Shipping, que ya viene en el estado de cuenta, ni Amazon MCF) y no
  canceladas, con un transportista del que haya historial de etiquetas reales.
- Se estima desde `margin_days` antes de la última orden con etiqueta: ese margen cubre el retraso normal de Redo.
- Monto = promedio de etiquetas reales de ese transportista en los `window_days` previos al corte.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SalesOrder, SampleLine, Shipment

WINDOW_DAYS = 30
MARGIN_DAYS = 7
MIN_HISTORY = 30
HISTORY_DAYS = 150
EXCLUDED_STATUSES = {"CANCELLED", "UNPAID"}


@dataclass(frozen=True)
class ShipRow:
    order_id: str
    order_date: date
    shipping_type: str | None
    carrier: str | None
    status: str | None


@dataclass
class Estimate:
    amounts: dict[str, float] = field(default_factory=dict)  # id externo de la orden -> etiqueta estimada
    since: date | None = None  # desde cuándo se estima
    by_carrier: dict[str, tuple[float, int]] = field(default_factory=dict)  # transportista -> (promedio, historial)
    carriers: dict[str, str] = field(default_factory=dict)  # orden estimada -> transportista


def carrier_key(carrier: str | None) -> str | None:
    """Transportista normalizado ("USPS®" y "usps" son el mismo); None si no hay."""
    key = (carrier or "").replace("®", "").strip().lower()
    return key or None


def _eligible(r: ShipRow) -> bool:
    key = carrier_key(r.carrier)
    return (
        (r.shipping_type or "").upper() == "SELLER"
        and (r.status or "") not in EXCLUDED_STATUSES
        and key is not None
        and "amazon" not in key
    )


def estimate_labels(
    rows: Iterable[ShipRow],
    labels: dict[str, float],
    *,
    window_days: int = WINDOW_DAYS,
    margin_days: int = MARGIN_DAYS,
    min_history: int = MIN_HISTORY,
) -> Estimate:
    """Etiqueta estimada por orden sin etiqueta real. Función pura: no toca la base."""
    eligible = [r for r in rows if _eligible(r)]
    labeled = [r for r in eligible if r.order_id in labels]
    if not labeled:
        return Estimate()
    cutoff = max(r.order_date for r in labeled) - timedelta(days=margin_days)
    history: dict[str, list[float]] = defaultdict(list)
    for r in labeled:
        if cutoff - timedelta(days=window_days) <= r.order_date <= cutoff:
            history[carrier_key(r.carrier) or ""].append(labels[r.order_id])
    averages = {k: (sum(v) / len(v), len(v)) for k, v in history.items() if len(v) >= min_history}
    amounts = {
        r.order_id: averages[carrier_key(r.carrier) or ""][0]
        for r in eligible
        if r.order_id not in labels and r.order_date >= cutoff and carrier_key(r.carrier) in averages
    }
    carriers = {r.order_id: carrier_key(r.carrier) or "" for r in eligible if r.order_id in amounts}
    return Estimate(amounts=amounts, since=cutoff, by_carrier=averages, carriers=carriers)


async def load_estimate(session: AsyncSession, labels: dict[str, float], today: date | None = None) -> Estimate:
    today = today or date.today()
    q = select(
        Shipment.external_order_id, Shipment.order_date, Shipment.shipping_type, Shipment.carrier, Shipment.status
    ).where(Shipment.order_date >= today - timedelta(days=HISTORY_DAYS))
    rows = [ShipRow(*r) for r in (await session.execute(q)).all()]
    return estimate_labels(rows, labels)


async def ids_in_profit(session: AsyncSession, order_ids: Collection[str]) -> set[str]:
    """Cuáles de estas órdenes cuentan en la utilidad: con venta liquidada o muestras sin liquidar."""
    ids = list(order_ids)
    found: set[str] = set()
    for i in range(0, len(ids), 500):
        part = ids[i : i + 500]
        found.update((await session.scalars(select(SalesOrder.external_order_id).where(SalesOrder.external_order_id.in_(part)))).all())
        found.update((await session.scalars(select(SampleLine.external_order_id).where(SampleLine.external_order_id.in_(part)))).all())
    return found


async def estimate_summary(session: AsyncSession, labels: dict[str, float]) -> dict:
    """Cuánto de la utilidad es estimado: órdenes que cuentan en la utilidad y su etiqueta aún sin dato real."""
    est = await load_estimate(session, labels)
    counted = await ids_in_profit(session, est.amounts)
    by_carrier: dict[str, dict] = {}
    for oid in counted:
        row = by_carrier.setdefault(est.carriers[oid], {"carrier": est.carriers[oid], "orders": 0, "amount": 0.0})
        row["orders"] += 1
        row["amount"] += est.amounts[oid]
    return {
        "orders": len(counted),
        "amount": round(sum(est.amounts[o] for o in counted), 2),
        "since": est.since.isoformat() if est.since else None,
        "by_carrier": sorted(
            ({**r, "amount": round(r["amount"], 2), "average": round(est.by_carrier[r["carrier"]][0], 2)} for r in by_carrier.values()),
            key=lambda r: -r["amount"],
        ),
    }
