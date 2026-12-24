"""Guarda datos normalizados en la base de datos de forma idempotente.

- Órdenes: clave única (cuenta, orden) en la cabecera y (orden, producto) en la línea.
  Reimportar actualiza, no duplica.
- Publicidad: se reemplaza el rango de fechas de cada cuenta presente en el archivo.
- Costos: cada cambio es una fila con vigencia en catalog.product_cost_history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import polars as pl
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import product_cost_component_id, set_product_cost
from app.models import (
    Account,
    AdSpendDaily,
    ChannelListing,
    OrderLine,
    Product,
    ProductCostHistory,
    SalesOrder,
    SkuAlias,
)


async def _alias_products(
    session: AsyncSession, products: dict[str, Product]
) -> dict[str, Product]:
    """alias -> producto maestro (una sola consulta por importación).

    Un SKU registrado como alias (p. ej. tras fusionar duplicados) debe caer en el producto maestro
    y no crear uno nuevo. `products` es el catálogo ya cargado, por SKU.
    """
    by_id = {p.id: p for p in products.values()}
    return {
        alias: by_id[product_id]
        for alias, product_id in (
            await session.execute(select(SkuAlias.alias, SkuAlias.product_id))
        ).all()
        if product_id in by_id
    }


@dataclass
class ImportResult:
    inserted: int = 0
    updated: int = 0
    accounts_created: int = 0
    products_created: int = 0
    # Rango de fechas tocado (incluye las fechas ANTERIORES de órdenes que cambiaron de día);
    # lo usa la API para refrescar la capa oro. No se devuelve al cliente.
    touched_from: date | None = None
    touched_to: date | None = None


def _dec(value: float) -> Decimal:
    return Decimal(str(round(value, 4)))


CHUNK = 500  # tamaño de los IN (...) para no mandar listas enormes
OPTIONAL_MONEY = ("platform_discount", "list_amount")  # columnas que solo traen los conectores


def _chunks(items: list, size: int = CHUNK):
    for i in range(0, len(items), size):
        yield items[i : i + size]


class _Resolver:
    """Resuelve cuentas y productos con caché, creándolos si no existen.

    Cuentas, productos y listings se cargan UNA vez (son tablas chicas): con la base en la nube
    cada consulta por fila costaría un viaje de red.
    """

    def __init__(self, session: AsyncSession, result: ImportResult):
        self.session = session
        self.result = result
        self._loaded = False
        self._accounts: dict[tuple[str, str], Account] = {}
        self._products: dict[str, Product] = {}
        self._aliases: dict[str, Product] = {}
        self._listings: dict[tuple[int, str], int] = {}

    async def _load(self) -> None:
        if self._loaded:
            return
        self._accounts = {
            (a.channel_code, a.name): a
            for a in (await self.session.scalars(select(Account))).all()
        }
        self._products = {
            p.sku: p for p in (await self.session.scalars(select(Product))).all()
        }
        self._aliases = await _alias_products(self.session, self._products)
        self._listings = {
            (li.account_id, li.channel_sku): li.product_id
            for li in (await self.session.scalars(select(ChannelListing))).all()
        }
        self._loaded = True

    async def account(self, channel: str, name: str) -> Account:
        await self._load()
        key = (channel, name)
        if key not in self._accounts:
            acc = Account(channel_code=channel, name=name)
            self.session.add(acc)
            await self.session.flush()
            self.result.accounts_created += 1
            self._accounts[key] = acc
        return self._accounts[key]

    async def product_id(self, account: Account, sku: str, name: str | None) -> int:
        await self._load()
        key = (account.id, sku)
        if key in self._listings:
            return self._listings[key]
        product = self._aliases.get(sku) or self._products.get(sku)
        if product is None:
            product = Product(sku=sku, name=name)
            self.session.add(product)
            await self.session.flush()
            self.result.products_created += 1
            self._products[sku] = product
        elif name and not product.name:
            product.name = name
        self.session.add(
            ChannelListing(
                product_id=product.id, account_id=account.id, channel_sku=sku
            )
        )
        self._listings[key] = product.id
        return product.id


async def _load_orders(
    session: AsyncSession, prepared: list[tuple[Account, int, dict]]
) -> tuple[dict[tuple[int, str], SalesOrder], list[date]]:
    """Trae las cabeceras existentes en lote y crea (en un solo flush) las que falten.

    Devuelve también las fechas anteriores de las órdenes que cambian de día.
    """
    wanted: dict[int, dict[str, object]] = {}
    stamps: dict[tuple[int, str], object] = {}
    states: dict[tuple[int, str], str] = {}
    for account, _, row in prepared:
        wanted.setdefault(account.id, {}).setdefault(row["order_id"], row["date"])
        if row.get("ordered_at") is not None:
            stamps[(account.id, row["order_id"])] = row["ordered_at"]
        if row.get("ship_state"):
            states[(account.id, row["order_id"])] = row["ship_state"]

    orders: dict[tuple[int, str], SalesOrder] = {}
    old_dates: list[date] = []
    for account_id, by_external in wanted.items():
        for part in _chunks(list(by_external)):
            found = await session.scalars(
                select(SalesOrder).where(
                    SalesOrder.account_id == account_id,
                    SalesOrder.external_order_id.in_(part),
                )
            )
            for order in found:
                old_dates.append(order.order_date)
                order.order_date = by_external[order.external_order_id]
                orders[(account_id, order.external_order_id)] = order
        for external_id, day in by_external.items():
            if (account_id, external_id) not in orders:
                order = SalesOrder(
                    account_id=account_id, external_order_id=external_id, order_date=day
                )
                session.add(order)
                orders[(account_id, external_id)] = order
    for key, stamp in stamps.items():
        orders[key].ordered_at = stamp  # type: ignore[assignment]
    for key, state in states.items():
        orders[key].ship_state = state
    await session.flush()
    return orders, old_dates


async def import_cogs(session: AsyncSession, df: pl.DataFrame) -> ImportResult:
    """`df` viene de `normalize_cogs`. Fija el costo; crea el producto si aún no existe."""
    result = ImportResult()
    products = {p.sku: p for p in (await session.scalars(select(Product))).all()}
    products.update(await _alias_products(session, products))  # un alias fija el costo del maestro
    component_id = await product_cost_component_id(session)
    history: dict[int, list[ProductCostHistory]] = {}
    for h in (
        await session.scalars(
            select(ProductCostHistory).where(
                ProductCostHistory.component_type_id == component_id
            )
        )
    ).all():
        history.setdefault(h.product_id, []).append(h)
    for row in df.iter_rows(named=True):
        product = products.get(row["sku"])
        created = product is None
        if created:
            product = Product(sku=row["sku"], name=row["product_name"])
            session.add(product)
            await session.flush()
            products[row["sku"]] = product
            result.products_created += 1
        elif row["product_name"] and not product.name:
            product.name = row["product_name"]
        changed = await set_product_cost(
            session,
            product.id,
            _dec(row["cogs_unit"]),
            row.get("valid_from"),
            component_id=component_id,
            existing=history.setdefault(product.id, []),
        )
        if created:
            result.inserted += 1
        elif changed:
            result.updated += 1
    await session.flush()
    return result


async def import_orders(session: AsyncSession, df: pl.DataFrame) -> ImportResult:
    """`df` debe venir de `normalize_orders`."""
    result = ImportResult()
    resolver = _Resolver(session, result)

    # Una misma orden+SKU repetida en el archivo se suma en una sola línea.
    # Columnas opcionales (solo los conectores las traen): si faltan no se tocan en la base.
    optional_money = [c for c in OPTIONAL_MONEY if c in df.columns]
    extra = [pl.col(c).sum() for c in optional_money]
    if "ordered_at" in df.columns:
        extra.append(pl.col("ordered_at").min())
    if "ship_state" in df.columns:
        extra.append(pl.col("ship_state").drop_nulls().first())
    lines = df.group_by(
        ["channel", "account", "order_id", "sku"], maintain_order=True
    ).agg(
        pl.col("date").min(),
        pl.col("product_name").drop_nulls().first(),
        pl.col("units").sum(),
        pl.col("gross_sales").sum(),
        pl.col("promo").sum(),
        pl.col("platform_fees").sum(),
        pl.col("shipping_cost").sum(),
        pl.col("refund_amount").sum(),
        *extra,
    )

    prepared: list[tuple[Account, int, dict]] = []
    for row in lines.iter_rows(named=True):
        account = await resolver.account(row["channel"], row["account"])
        product_id = await resolver.product_id(account, row["sku"], row["product_name"])
        prepared.append((account, product_id, row))
    await session.flush()  # listings y productos nuevos

    orders, old_dates = await _load_orders(session, prepared)
    existing_lines: dict[tuple[int, int], OrderLine] = {}
    order_ids = [o.id for o in orders.values()]
    for part in _chunks(order_ids):
        for line in await session.scalars(
            select(OrderLine).where(OrderLine.order_id.in_(part))
        ):
            existing_lines[(line.order_id, line.product_id)] = line

    for account, product_id, row in prepared:
        order = orders[(account.id, row["order_id"])]
        existing = existing_lines.get((order.id, product_id))
        values = {
            "order_date": row["date"],
            "channel_sku": row["sku"],
            "units": int(row["units"]),
            "gross_sales": _dec(row["gross_sales"]),
            "promo": _dec(row["promo"]),
            "platform_fees": _dec(row["platform_fees"]),
            "shipping_cost": _dec(row["shipping_cost"]),
            "refund_amount": _dec(row["refund_amount"]),
            **{c: _dec(row[c]) for c in optional_money},
        }
        if existing is None:
            session.add(
                OrderLine(
                    order_id=order.id,
                    account_id=account.id,
                    product_id=product_id,
                    **values,
                )
            )
            result.inserted += 1
        else:
            for k, v in values.items():
                setattr(existing, k, v)
            result.updated += 1

    touched = [*old_dates, *lines["date"].to_list()]
    if touched:
        result.touched_from, result.touched_to = min(touched), max(touched)
    await session.flush()
    return result


async def import_ad_spend(session: AsyncSession, df: pl.DataFrame) -> ImportResult:
    """`df` debe venir de `normalize_ad_spend`. Reemplaza el rango de cada cuenta."""
    result = ImportResult()
    resolver = _Resolver(session, result)

    ranges = df.group_by(["channel", "account"]).agg(
        pl.col("date").min().alias("start"), pl.col("date").max().alias("end")
    )
    if ranges.height:  # la utilidad diaria se recalcula desde el primer día reemplazado
        result.touched_from, result.touched_to = ranges["start"].min(), ranges["end"].max()
    for r in ranges.iter_rows(named=True):
        account = await resolver.account(r["channel"], r["account"])
        await session.execute(
            delete(AdSpendDaily).where(
                AdSpendDaily.account_id == account.id,
                AdSpendDaily.spend_date >= r["start"],
                AdSpendDaily.spend_date <= r["end"],
            )
        )

    # La tabla admite una fila por cuenta, día y SKU: las repetidas del archivo se suman.
    daily = df.group_by(["channel", "account", "date", "sku"], maintain_order=True).agg(
        pl.col("amount").sum()
    )
    for row in daily.iter_rows(named=True):
        account = await resolver.account(row["channel"], row["account"])
        product_id = (
            await resolver.product_id(account, row["sku"], None) if row["sku"] else None
        )
        session.add(
            AdSpendDaily(
                account_id=account.id,
                product_id=product_id,
                spend_date=row["date"],
                spend=_dec(row["amount"]),
            )
        )
        result.inserted += 1

    await session.flush()
    return result
