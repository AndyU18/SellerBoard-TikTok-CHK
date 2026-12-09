"""Importador del Excel del tracker de inventario: bodega (descarga de NetSuite) y órdenes en producción / tránsito.

Lee tres hojas (todas opcionales, pero debe venir al menos una; el resto de las hojas del libro se ignora):

    WH                 descarga de NetSuite: Item, descripción, proveedor y, por almacén, On Hand / On PO / Committed /
                       Back Ordered / To Order / In Transit. Se usa el primer bloque de columnas (el almacén general).
    POs in production  órdenes de compra aprobadas: REFERENCIA (SKU), Cant. pendiente, fechas de entrada y ETA FBA.
    POs in transit     embarques en camino: Items - Item (SKU), Items - Quantity Expected, fecha esperada y llegada a FBA.

Cada importación reemplaza solo la foto de las hojas que trae el archivo (si falta una hoja, lo que había queda igual).
El parseo es puro (bytes → filas); guardar en la base es aparte, para poder probar cada parte por separado.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SupplyLine, WarehouseStock

SHEET_WH = "wh"
SHEET_PRODUCTION = "pos in production"
SHEET_TRANSIT = "pos in transit"
SOURCE = "inventory_tracker"
NOT_A_SKU = re.compile(r"pallet", re.IGNORECASE)  # las filas de tarimas de las órdenes no son producto vendible


class PlannerFileError(ValueError):
    """El archivo no es el tracker esperado (se responde 422 con el motivo)."""


@dataclass(frozen=True)
class WarehouseRow:
    sku: str
    description: str | None
    vendor: str | None
    pack_size: int | None
    on_hand: Decimal
    on_po: Decimal
    committed: Decimal
    back_ordered: Decimal
    to_order: Decimal
    in_transit: Decimal


@dataclass(frozen=True)
class SupplyRow:
    kind: str  # production | transit
    sku: str
    qty: int
    reference: str
    container: str | None
    vendor_po: str | None
    status: str | None
    eta_warehouse: date | None
    eta_fba: date | None


@dataclass
class ParsedPlanner:
    warehouse: list[WarehouseRow] | None = None  # None = el archivo no traía la hoja
    production: list[SupplyRow] | None = None
    transit: list[SupplyRow] | None = None
    skipped: dict[str, int] = field(default_factory=dict)  # filas descartadas por hoja (sin SKU, cantidad 0…)


# ---------------------------------------------------------------------------------------------- celdas


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value)).lower()


def _num(value: Any) -> Decimal:
    if value is None or isinstance(value, bool):
        return Decimal(0)
    try:
        return Decimal(str(value).replace(",", "").strip() or 0)
    except ArithmeticError:
        return Decimal(0)


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = _text(value)
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return None


def _clean_sku(value: Any) -> str:
    return _text(value).upper()


def _header_index(row: tuple[Any, ...], *names: str) -> dict[str, int]:
    """Posición de cada columna pedida (por su encabezado, sin importar mayúsculas ni espacios)."""
    found: dict[str, int] = {}
    wanted = {n.lower(): n for n in names}
    for i, cell in enumerate(row):
        key = _norm(cell)
        if key in wanted and wanted[key] not in found:
            found[wanted[key]] = i
    return found


def _cell(row: tuple[Any, ...], idx: dict[str, int], name: str) -> Any:
    i = idx.get(name)
    return row[i] if i is not None and i < len(row) else None


# ---------------------------------------------------------------------------------------------- hojas


def _parse_warehouse(rows: list[tuple[Any, ...]]) -> tuple[list[WarehouseRow], int]:
    """Descarga de NetSuite. Encabezado: «Item | Description | Pref. Vendor | …»; la fila siguiente trae los campos."""
    head = next((i for i, r in enumerate(rows) if _norm(r[0] if r else None) == "item" and len(r) > 1), None)
    if head is None or head + 1 >= len(rows):
        raise PlannerFileError("La hoja WH no tiene el encabezado «Item» de la descarga de NetSuite")
    fields = rows[head + 1]
    first: dict[str, int] = {}
    for i, cell in enumerate(fields):
        key = _norm(cell)
        if key and key not in first:  # el primer bloque es el almacén general; el resto repite o totaliza
            first[key] = i
    if "on hand" not in first:
        raise PlannerFileError("La hoja WH no trae la columna «On Hand»")

    out: list[WarehouseRow] = []
    skipped = 0
    seen: set[str] = set()
    for r in rows[head + 2 :]:
        sku = _clean_sku(r[0] if r else None)
        if not sku or _norm(sku) in {"inventory item", "total"} or sku.startswith("TOTAL"):
            continue
        if sku in seen:  # la descarga no debería repetir un ítem; se queda con el primero
            skipped += 1
            continue
        seen.add(sku)

        def n(name: str, r: tuple[Any, ...] = r) -> Decimal:
            i = first.get(name)
            return _num(r[i]) if i is not None and i < len(r) else Decimal(0)

        pack = n("pack size")
        out.append(
            WarehouseRow(
                sku=sku,
                description=_text(r[1] if len(r) > 1 else None) or None,
                vendor=_text(r[2] if len(r) > 2 else None) or None,
                pack_size=int(pack) if pack > 0 else None,
                on_hand=n("on hand"),
                on_po=n("on po"),
                committed=n("committed"),
                back_ordered=n("back ordered"),
                to_order=n("to order"),
                in_transit=n("in transit"),
            )
        )
    return out, skipped


def _parse_production(rows: list[tuple[Any, ...]]) -> tuple[list[SupplyRow], int]:
    if not rows:
        return [], 0
    idx = _header_index(
        rows[0],
        "Orden de compra",
        "REFERENCIA",
        "Desc. item",
        "Cant. pedida",
        "Cant. pendiente",
        "Estado movto.",
        "FECHA ENTRADA MAX ALMACEN",
        "Fecha entrega",
        "ETA FBA",
    )
    if "REFERENCIA" not in idx or "Cant. pendiente" not in idx:
        raise PlannerFileError("La hoja «POs in production» no trae REFERENCIA / Cant. pendiente")
    out: list[SupplyRow] = []
    skipped = 0
    for r in rows[1:]:
        if not any(c is not None for c in r):
            continue
        sku = _clean_sku(_cell(r, idx, "REFERENCIA"))
        if not sku or NOT_A_SKU.search(_text(_cell(r, idx, "Desc. item"))):
            skipped += 1
            continue
        pending = _cell(r, idx, "Cant. pendiente")
        qty = int(_num(pending if pending is not None else _cell(r, idx, "Cant. pedida")))
        if qty <= 0:
            skipped += 1
            continue
        out.append(
            SupplyRow(
                kind="production",
                sku=sku,
                qty=qty,
                reference=_text(_cell(r, idx, "Orden de compra")),
                container=None,
                vendor_po=None,
                status=_text(_cell(r, idx, "Estado movto.")) or None,
                eta_warehouse=_date(_cell(r, idx, "FECHA ENTRADA MAX ALMACEN")) or _date(_cell(r, idx, "Fecha entrega")),
                eta_fba=_date(_cell(r, idx, "ETA FBA")),
            )
        )
    return out, skipped


def _parse_transit(rows: list[tuple[Any, ...]]) -> tuple[list[SupplyRow], int]:
    if not rows:
        return [], 0
    idx = _header_index(
        rows[0],
        "Shipment Number",
        "Container Number",
        "Status",
        "Expected Delivery Date",
        "Items - Item",
        "Items - Quantity Expected",
        "Vendor PO#",
        "FBA arrival",
    )
    if "Items - Item" not in idx or "Items - Quantity Expected" not in idx:
        raise PlannerFileError("La hoja «POs in transit» no trae «Items - Item» / «Items - Quantity Expected»")
    out: list[SupplyRow] = []
    skipped = 0
    for r in rows[1:]:
        if not any(c is not None for c in r):
            continue
        sku = _clean_sku(_cell(r, idx, "Items - Item"))
        qty = int(_num(_cell(r, idx, "Items - Quantity Expected")))
        if not sku and qty <= 0:
            continue  # fila vacía que solo arrastra fórmulas: no es un dato descartado
        if not sku or qty <= 0:
            skipped += 1
            continue
        out.append(
            SupplyRow(
                kind="transit",
                sku=sku,
                qty=qty,
                reference=_text(_cell(r, idx, "Shipment Number")),
                container=_text(_cell(r, idx, "Container Number")) or None,
                vendor_po=_text(_cell(r, idx, "Vendor PO#")) or None,
                status=_text(_cell(r, idx, "Status")) or None,
                eta_warehouse=_date(_cell(r, idx, "Expected Delivery Date")),
                eta_fba=_date(_cell(r, idx, "FBA arrival")),
            )
        )
    return out, skipped


def parse_planner_workbook(data: bytes) -> ParsedPlanner:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lanza tipos distintos según el archivo
        raise PlannerFileError("No se pudo leer el archivo: sube el Excel del tracker de inventario (.xlsx)") from exc
    try:
        sheets = {_norm(ws.title): ws for ws in wb.worksheets}
        if not sheets.keys() & {SHEET_WH, SHEET_PRODUCTION, SHEET_TRANSIT}:
            raise PlannerFileError("El archivo no trae las hojas WH, POs in production ni POs in transit")
        parsed = ParsedPlanner()

        def rows_of(name: str) -> list[tuple[Any, ...]]:
            return [tuple(r) for r in sheets[name].iter_rows(values_only=True)]

        if SHEET_WH in sheets:
            parsed.warehouse, parsed.skipped["wh"] = _parse_warehouse(rows_of(SHEET_WH))
        if SHEET_PRODUCTION in sheets:
            parsed.production, parsed.skipped["production"] = _parse_production(rows_of(SHEET_PRODUCTION))
        if SHEET_TRANSIT in sheets:
            parsed.transit, parsed.skipped["transit"] = _parse_transit(rows_of(SHEET_TRANSIT))
        return parsed
    finally:
        wb.close()


# ---------------------------------------------------------------------------------------------- guardar


async def save_planner_snapshot(session: AsyncSession, parsed: ParsedPlanner) -> dict[str, Any]:
    """Reemplaza la foto de lo que trae el archivo. No hace commit: lo hace quien llama (misma transacción)."""
    now = datetime.now(UTC)
    result: dict[str, Any] = {"skipped": parsed.skipped}
    if parsed.warehouse is not None:
        await session.execute(delete(WarehouseStock))
        session.add_all(
            WarehouseStock(
                sku=r.sku,
                description=r.description,
                vendor=r.vendor,
                pack_size=r.pack_size,
                on_hand=r.on_hand,
                on_po=r.on_po,
                committed=r.committed,
                back_ordered=r.back_ordered,
                to_order=r.to_order,
                in_transit=r.in_transit,
                source=SOURCE,
                imported_at=now,
            )
            for r in parsed.warehouse
        )
        result["warehouse"] = len(parsed.warehouse)
    for kind, rows in (("production", parsed.production), ("transit", parsed.transit)):
        if rows is None:
            continue
        await session.execute(delete(SupplyLine).where(SupplyLine.kind == kind))
        session.add_all(
            SupplyLine(
                kind=r.kind,
                sku=r.sku,
                qty=r.qty,
                reference=r.reference,
                container=r.container,
                vendor_po=r.vendor_po,
                status=r.status,
                eta_warehouse=r.eta_warehouse,
                eta_fba=r.eta_fba,
                source=SOURCE,
                imported_at=now,
            )
            for r in rows
        )
        result[kind] = len(rows)
    await session.flush()
    return result
