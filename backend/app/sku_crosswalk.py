"""Cruce de SKU entre canales: qué producto maestro vende en Amazon, TikTok Shop y Walmart, y dónde faltan datos.

Fuente de ventas: `ops.sales_history_daily` (la mantienen al día `sim_history` para TikTok/Walmart y `amazon_sales` para
Amazon), porque es la única tabla con los TRES canales. Cada SKU de esa tabla se asocia a un producto maestro por, en
este orden: SKU exacto, alias registrado (`catalog.sku_alias`) o clave normalizada única (`sku_key`: "XMAS-8027" y
"XMAS8027" son el mismo). Lo que no se asocia queda en `unmapped`, con los maestros candidatos si la clave coincide con
más de uno (para resolverlo en Duplicados o con un alias).

Solo lectura y sin texto para la persona usuaria: devuelve códigos y cifras; el frontend arma las frases con `t()`.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.gold import UNASSIGNED_SKU
from app.models import (
    Account,
    ChannelListing,
    Product,
    ProductCostHistory,
    SalesHistoryDaily,
    SkuAlias,
)
from app.sku_manager import sku_key

CHANNELS: tuple[str, ...] = ("amazon", "tiktok_shop", "walmart")


@dataclass
class _Cell:
    units: int = 0
    sales: float = 0.0


@dataclass
class _Row:
    product: Product
    cells: dict[str, _Cell] = field(default_factory=lambda: defaultdict(_Cell))
    aliases: list[str] = field(default_factory=list)


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


class _Resolver:
    """Asocia un SKU recibido de un canal con su producto maestro."""

    def __init__(self, products: list[Product], aliases: dict[str, int]) -> None:
        self.by_sku = {p.sku: p for p in products}
        self.by_id = {p.id: p for p in products}
        self.by_alias = aliases
        self.by_key: dict[str, list[Product]] = defaultdict(list)
        for p in products:
            self.by_key[sku_key(p.sku)].append(p)

    def resolve(self, sku: str) -> Product | None:
        if sku in self.by_sku:
            return self.by_sku[sku]
        if sku in self.by_alias:
            return self.by_id.get(self.by_alias[sku])
        same_key = self.by_key.get(sku_key(sku), [])
        return same_key[0] if len(same_key) == 1 else None

    def candidates(self, sku: str) -> list[str]:
        return sorted(p.sku for p in self.by_key.get(sku_key(sku), []))


async def crosswalk(session: AsyncSession, days: int = 90, today: date | None = None) -> dict[str, Any]:
    """Matriz producto × canal de los últimos `days` días, con los huecos que conviene resolver."""
    today = today or datetime.now(UTC).date()
    since = today - timedelta(days=days)

    products = [p for p in (await session.scalars(select(Product))).all() if p.sku != UNASSIGNED_SKU]
    alias_rows = (await session.execute(select(SkuAlias.alias, SkuAlias.product_id))).all()
    resolver = _Resolver(products, {alias: pid for alias, pid in alias_rows})
    with_cost = {pid for (pid,) in (await session.execute(select(ProductCostHistory.product_id).distinct())).all()}

    listings: dict[int, set[str]] = defaultdict(set)
    listing_rows = await session.execute(
        select(ChannelListing.product_id, Account.channel_code).join(Account, ChannelListing.account_id == Account.id)
    )
    for pid, channel in listing_rows.all():
        listings[pid].add(channel)

    sold = await session.execute(
        select(SalesHistoryDaily.sku, SalesHistoryDaily.channel, func.sum(SalesHistoryDaily.units), func.sum(SalesHistoryDaily.sales))
        .where(SalesHistoryDaily.day >= since)
        .group_by(SalesHistoryDaily.sku, SalesHistoryDaily.channel)
    )

    rows: dict[int, _Row] = {}
    unmapped: dict[str, dict[str, Any]] = {}
    for sku, channel, units, sales in sold.all():
        product = resolver.resolve(sku)
        if product is None:
            entry = unmapped.setdefault(
                sku, {"sku": sku, "units": 0, "sales": 0.0, "channels": [], "candidates": resolver.candidates(sku)}
            )
            entry["units"] += int(units or 0)
            entry["sales"] += _f(sales)
            entry["channels"].append(channel)
            continue
        row = rows.setdefault(product.id, _Row(product))
        cell = row.cells[channel]
        cell.units += int(units or 0)
        cell.sales += _f(sales)
        if sku != product.sku and sku not in row.aliases:
            row.aliases.append(sku)

    active = [ch for ch in CHANNELS if any(r.cells.get(ch) and r.cells[ch].units > 0 for r in rows.values())]
    out_rows: list[dict[str, Any]] = []
    for row in rows.values():
        selling = [ch for ch in CHANNELS if row.cells.get(ch) and row.cells[ch].units > 0]
        out_rows.append(
            {
                "sku": row.product.sku,
                "name": row.product.name,
                "has_cost": row.product.id in with_cost,
                "units": sum(c.units for c in row.cells.values()),
                "sales": round(sum(c.sales for c in row.cells.values()), 2),
                "channels": {
                    ch: {
                        "units": row.cells[ch].units,
                        "sales": round(row.cells[ch].sales, 2),
                        "listed": ch in listings.get(row.product.id, set()),
                    }
                    for ch in CHANNELS
                    if ch in row.cells
                },
                "selling": selling,
                "missing": [ch for ch in active if ch not in selling],
                "aliases": sorted(row.aliases),
            }
        )
    out_rows.sort(key=lambda r: (-r["units"], r["sku"]))

    by_channel_count: dict[int, int] = defaultdict(int)
    for r in out_rows:
        by_channel_count[len(r["selling"])] += 1
    unmapped_rows = sorted(unmapped.values(), key=lambda u: -u["units"])

    return {
        "days": days,
        "channels": list(CHANNELS),
        "active_channels": active,
        "summary": {
            "products": len(out_rows),
            "units": sum(r["units"] for r in out_rows),
            "single_channel": by_channel_count.get(1, 0),
            "all_channels": by_channel_count.get(len(active), 0) if active else 0,
            "no_cost_products": sum(1 for r in out_rows if not r["has_cost"]),
            "no_cost_units": sum(r["units"] for r in out_rows if not r["has_cost"]),
            "unmapped": len(unmapped_rows),
            "unmapped_units": sum(u["units"] for u in unmapped_rows),
        },
        "rows": out_rows,
        "unmapped": unmapped_rows,
    }
