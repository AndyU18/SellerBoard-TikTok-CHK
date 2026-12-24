"""Existencias FBA de Amazon (SP-API, FBA Inventory) para el planificador.

El planificador suma las existencias de los canales desde `sales.listing_stock`. Para Walmart ya se llenaba; Amazon (FBA)
no tenía nada, así que el planificador veía cero en ese canal. Esta fuente lee `getInventorySummaries` (solo lectura) y
deja una fila por SKU en la cuenta `amazon_1`:

  avail_to_sell = fulfillableQuantity                    lo vendible hoy en FBA
  reserved      = reservedQuantity.totalReservedQuantity
  input_qty     = lo que viene en camino a FBA (trabajando + enviado + recibiéndose)

Es una FOTO del inventario: lo que ya no aparece en Amazon se pone en cero (no se borra la fila). Si Amazon falla se
registra un problema y no se toca nada. No escribe nada en Amazon.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.amazon_sp import MARKETPLACE_US, AmazonClient, AmazonError
from app.models import Account, ListingStock
from app.ops_data import upsert_listing_stock

FBA_PATH = "/fba/inventory/v1/summaries"
ACCOUNT_NAME = "amazon_1"
CHANNEL = "amazon"
MAX_PAGES = 50  # 50 páginas de 50 SKU: muy por encima del catálogo real
INBOUND_KEYS = ("inboundWorkingQuantity", "inboundShippedQuantity", "inboundReceivingQuantity")


def _int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def build_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una fila de `listing_stock` por SKU de vendedor (si un SKU llega repetido, se suman sus cantidades)."""
    by_sku: dict[str, dict[str, Any]] = {}
    for item in items:
        sku = str(item.get("sellerSku") or "").strip()
        if not sku:
            continue
        details = item.get("inventoryDetails") or {}
        row = by_sku.setdefault(
            sku,
            {"sku": sku, "product_name": item.get("productName"), "availability": "FBA", "avail_to_sell": 0, "reserved": 0, "input_qty": 0},
        )
        row["avail_to_sell"] += _int(details.get("fulfillableQuantity"))
        row["reserved"] += _int((details.get("reservedQuantity") or {}).get("totalReservedQuantity"))
        row["input_qty"] += sum(_int(details.get(key)) for key in INBOUND_KEYS)
    return list(by_sku.values())


def fetch_inventory(client: AmazonClient) -> list[dict[str, Any]]:
    """Todas las páginas de resúmenes de inventario FBA del marketplace de EE. UU. (síncrono: se llama en un hilo)."""
    items: list[dict[str, Any]] = []
    token = ""
    for _ in range(MAX_PAGES):
        params = {
            "details": "true",
            "granularityType": "Marketplace",
            "granularityId": MARKETPLACE_US,
            "marketplaceIds": MARKETPLACE_US,
            **({"nextToken": token} if token else {}),
        }
        body = client._request("GET", FBA_PATH, params=params).json()
        items.extend((body.get("payload") or {}).get("inventorySummaries") or [])
        token = str((body.get("pagination") or {}).get("nextToken") or "")
        if not token:
            break
    return items


async def refresh_fba_stock(session: AsyncSession, client: AmazonClient) -> dict[str, Any]:
    """Foto del inventario FBA en `listing_stock`. Devuelve `{"days", "stats", "problems"}` como las demás fuentes."""
    try:
        items = await asyncio.to_thread(fetch_inventory, client)
    except AmazonError as exc:
        return {"days": 0, "stats": {}, "problems": [f"FBA: {exc}"]}
    rows = build_rows(items)
    if not rows:  # una respuesta vacía no debe borrar la foto anterior
        return {"days": 0, "stats": {"skus": 0}, "problems": ["FBA: Amazon no devolvió inventario"]}
    saved = await upsert_listing_stock(session, CHANNEL, ACCOUNT_NAME, rows)
    account = await session.scalar(select(Account).where(Account.channel_code == CHANNEL, Account.name == ACCOUNT_NAME))
    zeroed = 0
    if account is not None:
        result = await session.execute(
            update(ListingStock)
            .where(ListingStock.account_id == account.id, ListingStock.sku.not_in([r["sku"] for r in rows]), ListingStock.avail_to_sell > 0)
            .values(avail_to_sell=0, reserved=0, input_qty=0)
        )
        zeroed = int(getattr(result, "rowcount", 0) or 0)
    await session.commit()
    stats = {
        "skus": saved,
        "fulfillable_units": sum(r["avail_to_sell"] for r in rows),
        "inbound_units": sum(r["input_qty"] for r in rows),
        "zeroed": zeroed,
    }
    return {"days": 0, "stats": stats, "problems": []}
