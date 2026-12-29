"""Alerta de cobertura de etiquetas: ¿Redo sigue registrando el costo de los envíos del vendedor?

Redo dejó de registrar cargos a mitad de noviembre y nadie lo notó: el envío de semanas enteras quedó en cero. Esta
alerta compara las órdenes enviadas por el vendedor con las que ya tienen etiqueta, en una ventana que termina unos
días atrás (Redo tarda un par de días en cobrar). Función pura para probarla con datos a mano.

Categoría `logistics`, id `logistics:label-coverage`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.gold import _label_costs
from app.lang import DEFAULT_LANG, Lang, tr
from app.models import Shipment
from app.shipping_estimate import HISTORY_DAYS, ShipRow, _eligible

GRACE_DAYS: Final = 4  # retraso normal de Redo: las órdenes más recientes aún no deben tener etiqueta
WINDOW_DAYS: Final = 7
MIN_ORDERS: Final = 20  # con menos órdenes el porcentaje es ruido
WARN_BELOW: Final = 0.70
CRITICAL_BELOW: Final = 0.30


def label_coverage(rows: list[ShipRow], labels: dict[str, float], today: date) -> dict[str, Any]:
    """Órdenes del vendedor de la ventana, cuántas tienen etiqueta y la fecha de la última orden con etiqueta."""
    end = today - timedelta(days=GRACE_DAYS)
    start = end - timedelta(days=WINDOW_DAYS - 1)
    eligible = [r for r in rows if _eligible(r)]
    window = [r for r in eligible if start <= r.order_date <= end]
    labeled = [r for r in window if r.order_id in labels]
    last = max((r.order_date for r in eligible if r.order_id in labels), default=None)
    return {
        "orders": len(window),
        "labeled": len(labeled),
        "coverage": len(labeled) / len(window) if window else None,
        "from": start,
        "to": end,
        "last_labeled": last,
    }


def label_coverage_alerts_from(cov: dict[str, Any], lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    """Una alerta si la cobertura es baja (nada si hay pocas órdenes o todo va bien)."""
    coverage = cov["coverage"]
    if coverage is None or cov["orders"] < MIN_ORDERS or coverage >= WARN_BELOW:
        return []
    last = cov["last_labeled"]
    return [
        {
            "id": "logistics:label-coverage",
            "severity": "critical" if coverage < CRITICAL_BELOW else "warning",
            "category": "logistics",
            "title": tr(
                lang,
                "Redo no registra etiquetas: solo {pct} de los envíos tiene costo",
                pct=f"{coverage:.0%}",
            ),
            "detail": tr(
                lang,
                "{labeled} de {orders} órdenes enviadas por el vendedor del {start} al {end} tienen etiqueta{last}. "
                "El envío de las demás se estima con el promedio por transportista; revisa la facturación de Redo.",
                labeled=cov["labeled"],
                orders=cov["orders"],
                start=cov["from"].isoformat(),
                end=cov["to"].isoformat(),
                last=tr(lang, " (la última es del {date})", date=last.isoformat()) if last else "",
            ),
            "channel": "tiktok_shop",
            "sku": None,
        }
    ]


async def label_coverage_alerts(session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    q = select(
        Shipment.external_order_id, Shipment.order_date, Shipment.shipping_type, Shipment.carrier, Shipment.status
    ).where(Shipment.order_date >= today - timedelta(days=HISTORY_DAYS))
    rows = [ShipRow(*r) for r in (await session.execute(q)).all()]
    return label_coverage_alerts_from(label_coverage(rows, await _label_costs(session), today), lang)
