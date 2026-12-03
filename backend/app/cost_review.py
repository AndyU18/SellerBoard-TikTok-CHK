"""Revisión de costos: qué productos no tienen costo, de dónde se puede sacar y dónde el costo se desvió.

Con los datos que ya hay en la base (historial de costos, recepciones de contenedor y ventas) clasifica cada
producto en cuatro grupos de revisión:

- `fillable`: sin costo, pero hay una recepción con costo puesto en bodega. Se resuelve aplicando las recepciones
  (`landed.apply_receipts_to_costs`), que solo escribe donde falta costo o hay una recepción nueva.
- `variant`: sin costo ni recepción, pero otra variante del mismo SKU (`XMAS8027` / `XMAS-8027`, `-1PK`, sufijo `E`)
  sí tiene costo. Se propone ese costo; unificar los duplicados lo resuelve de raíz.
- `no_source`: se vendió en la ventana y no hay de dónde sacar el costo: hay que cargarlo a mano.
- `drift`: tiene costo y la última recepción dice otra cosa (más de `DRIFT_TOLERANCE`): conviene revisarlo.

`review_costs` es una función pura sobre estructuras simples (se prueba sin base de datos); `cost_review` solo
carga los datos y la llama. El módulo no escribe nada: aplicar los cambios es una acción explícita aparte.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import PRODUCT_COST
from app.gold import UNASSIGNED_SKU
from app.landed import match_key, receipt_cost_history
from app.models import CostComponentType, InboundReceipt, Product, ProductCostHistory
from app.sku_manager import product_sales, sku_key

SALES_DAYS = 30
DRIFT_TOLERANCE = 0.02  # diferencia relativa a partir de la cual se avisa
DRIFT_MIN_ABS = 0.05  # y diferencia mínima en dólares: evita avisos por centavos de redondeo
GROUPS = ("fillable", "variant", "no_source", "drift")


class SalesLike(Protocol):
    units: int
    sales: float


def _sibling_cost(
    pid: int, key: str, by_key: dict[str, list[tuple[int, str]]], current: dict[int, float]
) -> tuple[str, float] | None:
    """Costo de otra variante del mismo SKU: (su SKU, su costo), la de menor SKU si hay varias."""
    for other_id, other_sku in sorted(by_key[key], key=lambda x: x[1]):
        if other_id != pid and other_id in current:
            return other_sku, current[other_id]
    return None


def review_costs(
    products: list[tuple[int, str]],
    current: dict[int, float],
    receipt_latest: dict[str, float],
    sales: dict[int, SalesLike],
) -> dict[str, list[dict[str, Any]]]:
    """Clasifica los productos. Cada fila: sku, units, sales y, según el grupo, suggested/current/from_sku.

    Orden de cada grupo: más ventas primero (donde el costo faltante más distorsiona la utilidad).
    """
    by_key: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for pid, sku in products:
        by_key[sku_key(sku)].append((pid, sku))

    out: dict[str, list[dict[str, Any]]] = {g: [] for g in GROUPS}
    for pid, sku in products:
        if sku == UNASSIGNED_SKU:
            continue
        s = sales.get(pid)
        row: dict[str, Any] = {"sku": sku, "units": s.units if s else 0, "sales": round(s.sales, 2) if s else 0.0}
        receipt = receipt_latest.get(match_key(sku))
        have = current.get(pid)
        if have is None:
            if receipt is not None:
                out["fillable"].append({**row, "suggested": round(receipt, 4)})
            elif (sibling := _sibling_cost(pid, sku_key(sku), by_key, current)) is not None:
                out["variant"].append({**row, "suggested": round(sibling[1], 4), "from_sku": sibling[0]})
            elif row["units"] > 0:
                out["no_source"].append(row)
        elif receipt is not None and abs(have - receipt) > max(DRIFT_MIN_ABS, DRIFT_TOLERANCE * have):
            out["drift"].append({**row, "current": round(have, 4), "suggested": round(receipt, 4)})
    for rows in out.values():
        rows.sort(key=lambda r: (-r["sales"], -r["units"], r["sku"]))
    return out


async def _current_costs(session: AsyncSession, today: date) -> dict[int, float]:
    """Costo vigente hoy de cada producto (el último con `valid_from` <= hoy). Sin costo: no aparece."""
    rows = await session.execute(
        select(ProductCostHistory.product_id, ProductCostHistory.amount, ProductCostHistory.valid_from)
        .join(CostComponentType, CostComponentType.id == ProductCostHistory.component_type_id)
        .where(CostComponentType.code == PRODUCT_COST, ProductCostHistory.valid_from <= today)
        .order_by(ProductCostHistory.valid_from)
    )
    return {pid: float(amount) for pid, amount, _ in rows.all()}  # el último por fecha pisa a los anteriores


async def cost_review(session: AsyncSession, today: date | None = None, days: int = SALES_DAYS) -> dict[str, Any]:
    """Los cuatro grupos de revisión con sus totales; solo lectura."""
    today = today or datetime.now(UTC).date()
    products = [(p.id, p.sku) for p in await session.scalars(select(Product))]
    receipts = list(await session.scalars(select(InboundReceipt)))
    latest = {key: points[-1][1] for key, points in receipt_cost_history(receipts).items()}
    groups = review_costs(
        products,
        await _current_costs(session, today),
        latest,
        await product_sales(session, today - timedelta(days=days)),
    )
    return {
        "days": days,
        "products": len(products),
        "counts": {g: len(rows) for g, rows in groups.items()},
        "sales": {g: round(sum(r["sales"] for r in rows), 2) for g, rows in groups.items()},
        **groups,
    }
