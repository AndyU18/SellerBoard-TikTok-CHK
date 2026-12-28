"""Modelos SQLAlchemy 2.0 de la capa plata (esquemas sales / catalog).

La base de datos real (Supabase) la crean las migraciones de supabase/migrations/. Estos modelos
declaran solo las columnas que el backend lee o escribe; el resto tiene valores por defecto en la
base. En desarrollo y tests con SQLite, db.py quita los esquemas (schema_translate_map) y crea
las tablas a partir de estos modelos. Costos SIEMPRE positivos.
"""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Money = Numeric(14, 4)
# En SQLite solo un INTEGER PRIMARY KEY se autoincrementa.
BigId = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


class Channel(str, enum.Enum):
    """Códigos válidos de sales.channel (se usa para validar parámetros de la API)."""

    amazon = "amazon"
    tiktok_shop = "tiktok_shop"
    walmart = "walmart"
    shopify = "shopify"


class ChannelRow(Base):
    __tablename__ = "channel"
    __table_args__ = ({"schema": "sales"},)

    code: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)


class Account(Base):
    """Una cuenta de venta (p. ej. amazon_1, amazon_2, tiktok_shop_us, walmart_1)."""

    __tablename__ = "account"
    __table_args__ = (UniqueConstraint("channel_code", "name"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    channel_code: Mapped[str] = mapped_column(ForeignKey("sales.channel.code"))
    name: Mapped[str] = mapped_column(String)


class Product(Base):
    """Producto maestro. El SKU maestro une los listados de todos los canales.

    El costo (COGS) vive en ProductCostHistory, con fecha de vigencia.
    """

    __tablename__ = "product"
    __table_args__ = ({"schema": "catalog"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    sku: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str | None] = mapped_column(String)

    listings: Mapped[list[ChannelListing]] = relationship(back_populates="product")


class ChannelListing(Base):
    """SKU/ID del producto en una cuenta concreta (ASIN, ID TikTok Shop, ID Walmart)."""

    __tablename__ = "channel_listing"
    __table_args__ = (
        UniqueConstraint("account_id", "channel_sku"),
        {"schema": "catalog"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("catalog.product.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    channel_sku: Mapped[str] = mapped_column(String)

    product: Mapped[Product] = relationship(back_populates="listings")


class CostComponentType(Base):
    __tablename__ = "cost_component_type"
    __table_args__ = ({"schema": "catalog"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)


class ProductCostHistory(Base):
    """Un componente del costo unitario con su fecha de vigencia (valid_from)."""

    __tablename__ = "product_cost_history"
    __table_args__ = (
        UniqueConstraint("product_id", "component_type_id", "valid_from"),
        {"schema": "catalog"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("catalog.product.id"))
    component_type_id: Mapped[int] = mapped_column(
        ForeignKey("catalog.cost_component_type.id")
    )
    amount: Mapped[Decimal] = mapped_column(Money)
    valid_from: Mapped[date] = mapped_column(Date)


class SalesOrder(Base):
    """Cabecera de la orden. Una orden tiene una línea por producto."""

    __tablename__ = "sales_order"
    __table_args__ = (
        UniqueConstraint("account_id", "external_order_id"),
        {"schema": "sales"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_order_id: Mapped[str] = mapped_column(String)
    order_date: Mapped[date] = mapped_column(Date)
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, default="imported")
    # Estado de destino (p. ej. "Florida"). Solo el estado: nunca se guarda la dirección.
    ship_state: Mapped[str | None] = mapped_column(String)


class OrderLine(Base):
    """Un producto dentro de una orden. account_id y order_date se copian de la cabecera."""

    __tablename__ = "order_line"
    __table_args__ = (UniqueConstraint("order_id", "product_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales.sales_order.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    order_date: Mapped[date] = mapped_column(Date, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("catalog.product.id"))
    channel_sku: Mapped[str] = mapped_column(String)
    units: Mapped[int]
    gross_sales: Mapped[Decimal] = mapped_column(Money)
    promo: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    platform_fees: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    shipping_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    refund_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    # Subsidio de la plataforma (no resta utilidad) y venta a precio de lista (0 = desconocida).
    platform_discount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    list_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class Settlement(Base):
    """Liquidación / pago de la plataforma (TikTok: estado de cuenta). Alimenta el flujo de caja."""

    __tablename__ = "settlement"
    __table_args__ = (UniqueConstraint("account_id", "external_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_id: Mapped[str] = mapped_column(String)
    statement_date: Mapped[date | None] = mapped_column(Date)
    payout_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str | None] = mapped_column(String)
    gross_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    fees_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    shipping_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    adjustment_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    net_payout: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class SettlementFee(Base):
    """Un concepto de una transacción de liquidación (comisión, descuento, envío...). Montos firmados."""

    __tablename__ = "settlement_fee"
    __table_args__ = (
        UniqueConstraint("account_id", "statement_id", "transaction_id", "concept"),
        {"schema": "sales"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey("sales.settlement.id"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    statement_id: Mapped[str] = mapped_column(String)
    transaction_id: Mapped[str] = mapped_column(String)
    external_order_id: Mapped[str | None] = mapped_column(String, index=True)
    concept: Mapped[str] = mapped_column(String, index=True)
    kind: Mapped[str] = mapped_column(String)  # revenue | fee | shipping | adjustment | memo
    amount: Mapped[Decimal] = mapped_column(Money)
    fee_date: Mapped[date | None] = mapped_column(Date)


class ReturnCase(Base):
    """Devolución o cancelación de la plataforma (RMA). Ver ..._returns_and_shipments.sql."""

    __tablename__ = "return_case"
    __table_args__ = (UniqueConstraint("account_id", "external_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_id: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)  # return | cancellation
    case_type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    reason: Mapped[str | None] = mapped_column(String)
    reason_code: Mapped[str | None] = mapped_column(String)
    initiated_by: Mapped[str | None] = mapped_column(String)
    external_order_id: Mapped[str] = mapped_column(String, index=True)
    case_date: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refund_total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class ReturnCaseLine(Base):
    __tablename__ = "return_case_line"
    __table_args__ = ({"schema": "sales"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("sales.return_case.id"), index=True)
    sku: Mapped[str] = mapped_column(String)
    product_name: Mapped[str | None] = mapped_column(String)
    units: Mapped[int] = mapped_column(default=1)
    refund_total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class Shipment(Base):
    """Tiempos de una orden (pago, listo para enviar, recolección, entrega, fecha límite)."""

    __tablename__ = "shipment"
    __table_args__ = (UniqueConstraint("account_id", "external_order_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_order_id: Mapped[str] = mapped_column(String)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str | None] = mapped_column(String)
    shipping_type: Mapped[str | None] = mapped_column(String)
    fulfillment_type: Mapped[str | None] = mapped_column(String)
    delivery_option: Mapped[str | None] = mapped_column(String)
    carrier: Mapped[str | None] = mapped_column(String)
    tracking_number: Mapped[str | None] = mapped_column(String)
    is_sample: Mapped[bool] = mapped_column(default=False)
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderSnapshot(Base):
    """Toda orden de TikTok Shop, liquidada o no (GMV como Seller Center). Ver ..._order_snapshot.sql.

    Sin datos del comprador: solo estado de destino, carrier, importes y las unidades (items)."""

    __tablename__ = "order_snapshot"
    __table_args__ = (UniqueConstraint("account_id", "external_order_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_order_id: Mapped[str] = mapped_column(String)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str | None] = mapped_column(String)
    is_sample: Mapped[bool] = mapped_column(default=False)
    ship_state: Mapped[str | None] = mapped_column(String)
    carrier: Mapped[str | None] = mapped_column(String)
    sub_total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    list_value: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    seller_discount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    platform_discount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    shipping_fee: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    tax: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    total_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    items: Mapped[list] = mapped_column(JSON, default=list)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SampleApplication(Base):
    """Solicitud de muestra de un creador (embudo). Ver ..._creator_samples.sql."""

    __tablename__ = "sample_application"
    __table_args__ = (UniqueConstraint("account_id", "external_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_id: Mapped[str] = mapped_column(String)
    creator_username: Mapped[str | None] = mapped_column(String, index=True)
    follower_count: Mapped[int | None]
    creator_gmv: Mapped[Decimal | None] = mapped_column(Money)
    status: Mapped[str | None] = mapped_column(String)
    external_order_id: Mapped[str | None] = mapped_column(String, index=True)
    product_title: Mapped[str | None] = mapped_column(String)
    commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))


class SampleLine(Base):
    """Producto enviado en una orden de muestra (para costearla aunque nunca se liquide)."""

    __tablename__ = "sample_line"
    __table_args__ = (
        UniqueConstraint("account_id", "external_order_id", "sku"),
        {"schema": "sales"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_order_id: Mapped[str] = mapped_column(String)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    sku: Mapped[str] = mapped_column(String)
    product_name: Mapped[str | None] = mapped_column(String)
    units: Mapped[int] = mapped_column(default=1)


class AffiliateOrder(Base):
    """Venta atribuida a un creador. La comisión ya está en platform_fees de la utilidad."""

    __tablename__ = "affiliate_order"
    __table_args__ = (
        UniqueConstraint("account_id", "external_order_id", "sku_id"),
        {"schema": "sales"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_order_id: Mapped[str] = mapped_column(String, index=True)
    sku_id: Mapped[str] = mapped_column(String)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    creator_username: Mapped[str | None] = mapped_column(String, index=True)
    content_type: Mapped[str | None] = mapped_column(String)
    content_id: Mapped[str | None] = mapped_column(String)
    sku: Mapped[str | None] = mapped_column(String)
    units: Mapped[int] = mapped_column(default=1)
    commission_base: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    commission: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    settlement_status: Mapped[str | None] = mapped_column(String)


class TrafficDaily(Base):
    """Embudo de tráfico por día y origen (ALL | LIVE | VIDEO | PRODUCT_CARD)."""

    __tablename__ = "traffic_daily"
    __table_args__ = (UniqueConstraint("account_id", "day", "source"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    day: Mapped[date] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String)
    impressions: Mapped[int | None]
    page_views: Mapped[int | None]
    visitors: Mapped[int | None]
    buyers: Mapped[int | None]
    orders: Mapped[int | None]
    units: Mapped[int | None]
    gmv: Mapped[Decimal | None] = mapped_column(Money)


class SkuAlias(Base):
    """SKU que llega de una plataforma y el producto maestro al que pertenece (catalog.sku_alias)."""

    __tablename__ = "sku_alias"
    __table_args__ = ({"schema": "catalog"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    alias: Mapped[str] = mapped_column(String, unique=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("catalog.product.id"), index=True)
    reason: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class NotificationLog(Base):
    """Un intento de envío del resumen (diario, semanal o de prueba) por un canal (ops.notification_log)."""

    __tablename__ = "notification_log"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    kind: Mapped[str] = mapped_column(String)  # daily | weekly | test
    channel: Mapped[str] = mapped_column(String)  # email | slack | webhook
    status: Mapped[str] = mapped_column(String)  # sent | failed | skipped
    detail: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ExpenseCategory(Base):
    """Categoría de gasto indirecto (software, nómina, bodega...). Tabla finance.expense_category."""

    __tablename__ = "expense_category"
    __table_args__ = ({"schema": "finance"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(default=True)


class Expense(Base):
    """Gasto indirecto, puntual o recurrente. El estado de resultados lo prorratea por mes."""

    __tablename__ = "expense"
    __table_args__ = ({"schema": "finance"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("finance.expense_category.id"))
    description: Mapped[str] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String, default="USD")
    recurrence: Mapped[str] = mapped_column(String, default="one_time")  # one_time | monthly | annual
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    channel_code: Mapped[str | None] = mapped_column(ForeignKey("sales.channel.code"))
    is_active: Mapped[bool] = mapped_column(default=True)


class InboundReceipt(Base):
    """Recepción de un contenedor: costo de fábrica, aranceles y flete por unidad de un SKU."""

    __tablename__ = "inbound_receipt"
    __table_args__ = (UniqueConstraint("container", "po", "sku"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    source: Mapped[str] = mapped_column(String, default="landed_cost_report")
    container: Mapped[str] = mapped_column(String)
    received_date: Mapped[date] = mapped_column(Date, index=True)
    po: Mapped[str] = mapped_column(String, default="")
    sku: Mapped[str] = mapped_column(String, index=True)
    description: Mapped[str | None] = mapped_column(String)
    qty: Mapped[int]
    fob_unit: Mapped[Decimal] = mapped_column(Money)
    duty_unit: Mapped[Decimal] = mapped_column(Numeric(14, 6), default=Decimal(0))
    freight_unit: Mapped[Decimal] = mapped_column(Numeric(14, 6), default=Decimal(0))


class WarehouseStock(Base):
    """Foto de la bodega (descarga de NetSuite): existencias por SKU. Cada importación reemplaza la anterior."""

    __tablename__ = "warehouse_stock"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    sku: Mapped[str] = mapped_column(String, unique=True)
    description: Mapped[str | None] = mapped_column(String)
    vendor: Mapped[str | None] = mapped_column(String)
    pack_size: Mapped[int | None]
    on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    on_po: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    committed: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    back_ordered: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    to_order: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    in_transit: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    source: Mapped[str] = mapped_column(String, default="inventory_tracker")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SupplyLine(Base):
    """Unidades que todavía no están en bodega: en producción (orden de compra) o en tránsito (embarque)."""

    __tablename__ = "supply_line"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    kind: Mapped[str] = mapped_column(String, index=True)  # production | transit
    sku: Mapped[str] = mapped_column(String, index=True)
    qty: Mapped[int]
    reference: Mapped[str] = mapped_column(String, default="")  # orden de compra (producción) o embarque (tránsito)
    container: Mapped[str | None] = mapped_column(String)
    vendor_po: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    eta_warehouse: Mapped[date | None] = mapped_column(Date)
    eta_fba: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String, default="inventory_tracker")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class DistributionPlan(Base):
    """Plan de distribución: unidades de la bodega que el usuario fija para una tienda, por SKU maestro."""

    __tablename__ = "distribution_plan"
    __table_args__ = (UniqueConstraint("sku", "channel", "account"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    sku: Mapped[str] = mapped_column(String, index=True)
    channel: Mapped[str] = mapped_column(String)
    account: Mapped[str] = mapped_column(String)
    qty: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SalesHistory(Base):
    """Ventas históricas por año, mes, canal y SKU de temporadas sin datos en el sistema (Amazon y NetSuite 2024-2025).

    Alimenta el pronóstico de temporada; las ventas actuales salen de order_line. Ver ..._sales_history.sql."""

    __tablename__ = "sales_history"
    __table_args__ = (UniqueConstraint("year", "month", "channel", "sku"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    year: Mapped[int]
    month: Mapped[int]
    channel: Mapped[str] = mapped_column(String)
    sku: Mapped[str] = mapped_column(String, index=True)
    units: Mapped[int]
    sales: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    source: Mapped[str | None] = mapped_column(String)


class SalesHistoryDaily(Base):
    """Ventas diarias por canal y SKU (Tinsel and Elves, 2024 a dic-2026): forma de la temporada para el simulador.

    `units` y `sales` son de las filas de venta; `refunds`, `fees` y `cogs` suman venta y reembolso (netos). Costos
    positivos. Ver 20261221000100_sales_history_daily.sql."""

    __tablename__ = "sales_history_daily"
    __table_args__ = (UniqueConstraint("day", "channel", "sku"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String)
    sku: Mapped[str] = mapped_column(String, index=True)
    units: Mapped[int]
    sales: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    refunds: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    fees: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    cogs: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class AmazonPromoDaily(Base):
    """Descuento de promoción de Amazon por día y SKU, del reporte de órdenes: `list_sales` a precio de lista y `promo`
    el descuento del vendedor (la venta neta es list_sales - promo). Ver 20261223000100_amazon_promo_daily.sql."""

    __tablename__ = "amazon_promo_daily"
    __table_args__ = (UniqueConstraint("day", "sku"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    sku: Mapped[str] = mapped_column(String, index=True)
    units: Mapped[int]
    list_sales: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    promo: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class SimulatorScenario(Base):
    """Escenario guardado del simulador de inventario: el plan que el usuario armó (`body`, lo que se manda a /run) y un
    resumen de sus resultados al guardarlo (`summary`), para compararlos lado a lado. Ver ..._simulator_scenarios.sql."""

    __tablename__ = "simulator_scenario"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    sku: Mapped[str] = mapped_column(String, index=True)
    channel: Mapped[str | None] = mapped_column(String)
    body: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AdsCampaignHistory(Base):
    """Gasto en anuncios y lo que vendieron, por campaña y producto en el período del reporte (Amazon Ads 2026) y por
    día de TikTok Ads (sin SKU: 'ALL'). Calibra la respuesta de las ventas al presupuesto del simulador."""

    __tablename__ = "ads_campaign_history"
    __table_args__ = (UniqueConstraint("period_start", "period_end", "channel", "campaign", "sku"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String)
    campaign: Mapped[str] = mapped_column(String)
    sku: Mapped[str] = mapped_column(String, index=True)
    impressions: Mapped[int] = mapped_column(default=0)
    clicks: Mapped[int] = mapped_column(default=0)
    spend: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    orders: Mapped[int] = mapped_column(default=0)
    units: Mapped[int] = mapped_column(default=0)
    sales: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class Goal(Base):
    """Meta mensual (ventas, utilidad o unidades), global o de un canal."""

    __tablename__ = "goal"
    __table_args__ = ({"schema": "finance"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    month: Mapped[date] = mapped_column(Date, index=True)
    metric: Mapped[str] = mapped_column(String)  # gross_sales | net_profit | units
    channel_code: Mapped[str | None] = mapped_column(ForeignKey("sales.channel.code"))
    target: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class ActionStatus(Base):
    """Estado que el usuario le da a una acción del Centro de acciones (ops.action_status)."""

    __tablename__ = "action_status"
    __table_args__ = ({"schema": "ops"},)

    item_key: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String)  # done | dismissed | snoozed
    note: Mapped[str | None] = mapped_column(String)
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_by_email: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ReportTemplate(Base):
    """Plantilla guardada de un reporte: filtros y selección (ops.report_template, ..._report_template.sql)."""

    __tablename__ = "report_template"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    report_type: Mapped[str] = mapped_column(String, default="tiktok_monthly", index=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String)
    config: Mapped[dict] = mapped_column(JSON)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    owner_email: Mapped[str | None] = mapped_column(String)
    is_shared: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AdsActionLog(Base):
    """Bitácora de toda escritura en TikTok Ads (también las bloqueadas y fallidas). ops.ads_action_log."""

    __tablename__ = "ads_action_log"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    user_email: Mapped[str | None] = mapped_column(String)
    advertiser_id: Mapped[str] = mapped_column(String, index=True)
    action: Mapped[str] = mapped_column(String)
    target_type: Mapped[str | None] = mapped_column(String)
    target_ids: Mapped[list] = mapped_column(JSON, default=list)
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    before_state: Mapped[dict | list | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String)  # ok | error | blocked
    error: Mapped[str | None] = mapped_column(String)
    source: Mapped[str] = mapped_column(String, default="manual")  # manual | rule


class AdsCampaignSnapshot(Base):
    """Foto de la configuración de una campaña GMV Max cada vez que cambia (presupuesto, ROAS objetivo, productos,
    estado, nombre, calendario). TikTok no guarda historial de cambios: de estas fotos sale el "qué se hizo".
    ops.ads_campaign_snapshot."""

    __tablename__ = "ads_campaign_snapshot"
    __table_args__ = (Index("ads_campaign_snapshot_campaign_idx", "campaign_id", "captured_at"), {"schema": "ops"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    advertiser_id: Mapped[str] = mapped_column(String)
    campaign_id: Mapped[str] = mapped_column(String)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    state: Mapped[dict] = mapped_column(JSON, default=dict)


class AdsRule(Base):
    """Regla de automatización de TikTok Ads: condiciones sobre métricas -> acción propuesta. ops.ads_rule."""

    __tablename__ = "ads_rule"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String)
    level: Mapped[str] = mapped_column(String)  # campaign | adgroup | ad
    lookback_days: Mapped[int] = mapped_column(default=3)
    min_spend: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    conditions: Mapped[list] = mapped_column(JSON)
    action: Mapped[str] = mapped_column(String)  # pause | enable | budget_pct | notify
    action_value: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    max_budget: Mapped[Decimal | None] = mapped_column(Money)
    enabled: Mapped[bool] = mapped_column(default=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    owner_email: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AdsSavedReport(Base):
    """Definición de un reporte de TikTok Ads guardado por un usuario. ops.ads_saved_report."""

    __tablename__ = "ads_saved_report"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    definition: Mapped[dict] = mapped_column(JSON)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    owner_email: Mapped[str | None] = mapped_column(String)
    is_shared: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SyncRun(Base):
    """Una ejecución de sincronización (manual o programada). Tabla ops.sync_run."""

    __tablename__ = "sync_run"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    job_type: Mapped[str] = mapped_column(String)  # tiktok_shop | walmart | redo
    triggered_by: Mapped[str] = mapped_column(String, default="schedule")  # schedule | manual | import
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, default="running")  # running | success | partial | failed
    error: Mapped[str | None] = mapped_column(String)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)


class SellerPerformance(Base):
    """Foto diaria de los indicadores del vendedor por ventana (7/14/30/60/90 días), en %."""

    __tablename__ = "seller_performance"
    __table_args__ = (
        UniqueConstraint("account_id", "snapshot_date", "window_days"),
        {"schema": "sales"},
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    window_days: Mapped[int]
    ots: Mapped[Decimal | None] = mapped_column(Money)
    otd: Mapped[Decimal | None] = mapped_column(Money)
    vtr: Mapped[Decimal | None] = mapped_column(Money)
    refund_rate_seller_fault: Mapped[Decimal | None] = mapped_column(Money)
    refund_rate_customer_fault: Mapped[Decimal | None] = mapped_column(Money)
    cancellation_seller_fault: Mapped[Decimal | None] = mapped_column(Money)
    cancellation_customer_fault: Mapped[Decimal | None] = mapped_column(Money)


class ListingStock(Base):
    """Estado actual de un SKU publicado: precio, publicación y existencias."""

    __tablename__ = "listing_stock"
    __table_args__ = (UniqueConstraint("account_id", "sku"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    sku: Mapped[str] = mapped_column(String)
    product_name: Mapped[str | None] = mapped_column(String)
    price: Mapped[Decimal | None] = mapped_column(Money)
    availability: Mapped[str | None] = mapped_column(String)
    published_status: Mapped[str | None] = mapped_column(String)
    lifecycle_status: Mapped[str | None] = mapped_column(String)
    unpublished_reasons: Mapped[str | None] = mapped_column(String)
    avail_to_sell: Mapped[int | None]
    reserved: Mapped[int | None]
    input_qty: Mapped[int | None]


class LiveSession(Base):
    """Transmisión LIVE (propia o de un creador) con sus ventas."""

    __tablename__ = "live_session"
    __table_args__ = (UniqueConstraint("account_id", "external_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    external_id: Mapped[str] = mapped_column(String)
    username: Mapped[str | None] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gmv: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    gmv_24h: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    orders: Mapped[int] = mapped_column(default=0)
    customers: Mapped[int] = mapped_column(default=0)
    units: Mapped[int] = mapped_column(default=0)
    products_added: Mapped[int] = mapped_column(default=0)
    products_sold: Mapped[int] = mapped_column(default=0)
    click_to_order_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    avg_price: Mapped[Decimal | None] = mapped_column(Money)


class VideoPerformance(Base):
    """Vistas, CTR y ventas de un video en la ventana sincronizada (máx. 60 días)."""

    __tablename__ = "video_performance"
    __table_args__ = (UniqueConstraint("account_id", "video_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    video_id: Mapped[str] = mapped_column(String)
    username: Mapped[str | None] = mapped_column(String, index=True)
    title: Mapped[str | None] = mapped_column(String)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    views: Mapped[int | None]
    click_through_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    gmv: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    orders: Mapped[int] = mapped_column(default=0)
    units: Mapped[int] = mapped_column(default=0)
    window_start: Mapped[date | None] = mapped_column(Date)
    window_end: Mapped[date | None] = mapped_column(Date)


class AdSpendDaily(Base):
    """Gasto publicitario diario (Amazon Ads, TikTok Ads, Walmart Connect)."""

    __tablename__ = "ad_spend_daily"
    __table_args__ = ({"schema": "sales"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("catalog.product.id"))
    spend_date: Mapped[date] = mapped_column(Date, index=True)
    spend: Mapped[Decimal] = mapped_column(Money)


class GoldDailyProfit(Base):
    """Capa oro: utilidad por día, cuenta y producto. El dashboard lee SOLO de aquí.

    net_profit es una columna generada por la base (misma fórmula que profit.py), así la tabla
    nunca queda inconsistente. product_id nulo = publicidad sin SKU asignado.
    """

    __tablename__ = "daily_profit"
    __table_args__ = ({"schema": "gold"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    profit_date: Mapped[date] = mapped_column(Date, index=True)
    channel_code: Mapped[str] = mapped_column(ForeignKey("sales.channel.code"))
    account_id: Mapped[int] = mapped_column(ForeignKey("sales.account.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("catalog.product.id"))
    orders: Mapped[int] = mapped_column(default=0)
    units: Mapped[int] = mapped_column(default=0)
    gross_sales: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    promo: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    platform_fees: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    shipping_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    refund_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    ad_spend: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    cogs: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    allocated_expenses: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    net_profit: Mapped[Decimal] = mapped_column(
        Money,
        Computed(
            "gross_sales - promo - platform_fees - shipping_cost - refund_amount"
            " - ad_spend - cogs - allocated_expenses",
            persisted=True,
        ),
    )
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GoldRefreshLog(Base):
    """Bitácora de refrescos de la capa oro."""

    __tablename__ = "refresh_log"
    __table_args__ = ({"schema": "gold"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    rows_written: Mapped[int] = mapped_column(default=0)
    reason: Mapped[str | None] = mapped_column(String)


# ---------------------------------------------------------------- esquema app (usuarios y permisos)
class Profile(Base):
    """Perfil de un usuario de Supabase Auth (lo crea un trigger al registrarse)."""

    __tablename__ = "profile"
    __table_args__ = ({"schema": "app"},)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str | None] = mapped_column(String)
    full_name: Mapped[str | None] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(default=True)


class Role(Base):
    __tablename__ = "role"
    __table_args__ = ({"schema": "app"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String)
    is_system: Mapped[bool] = mapped_column(default=False)  # los 4 roles de fábrica; no se borran


class Permission(Base):
    __tablename__ = "permission"
    __table_args__ = ({"schema": "app"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True)
    category: Mapped[str] = mapped_column(String, default="")
    description: Mapped[str] = mapped_column(String, default="")


class UserInvite(Base):
    """Correo pre-aprobado con un rol: al registrarse (o si ya existe) recibe ese rol sin quedar pendiente."""

    __tablename__ = "user_invite"
    __table_args__ = ({"schema": "app"},)

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True)  # siempre en minúsculas
    role_id: Mapped[int] = mapped_column(ForeignKey("app.role.id"))
    invited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class RolePermission(Base):
    __tablename__ = "role_permission"
    __table_args__ = ({"schema": "app"},)

    role_id: Mapped[int] = mapped_column(ForeignKey("app.role.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("app.permission.id"), primary_key=True)


class UserRole(Base):
    __tablename__ = "user_role"
    __table_args__ = ({"schema": "app"},)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app.profile.user_id"), primary_key=True
    )
    role_id: Mapped[int] = mapped_column(ForeignKey("app.role.id"), primary_key=True)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class ShippingLabelCost(Base):
    """Costo de etiquetas por orden (Redo...). Ver supabase/migrations/..._shipping_label_cost.sql."""

    __tablename__ = "shipping_label_cost"
    __table_args__ = (UniqueConstraint("source", "external_order_id"), {"schema": "sales"})

    id: Mapped[int] = mapped_column(BigId, primary_key=True)
    source: Mapped[str] = mapped_column(String)
    external_order_id: Mapped[str] = mapped_column(String, index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    charges: Mapped[int] = mapped_column(default=1)
    first_charged: Mapped[date | None] = mapped_column(Date)
    last_charged: Mapped[date | None] = mapped_column(Date)


class RedoCharge(Base):
    """Un cargo del libro de Redo (etiqueta, corrección, anulación, comisión). Tabla ops.redo_charge."""

    __tablename__ = "redo_charge"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    order_name: Mapped[str | None] = mapped_column(String, index=True)
    subtype: Mapped[str] = mapped_column(String, index=True)
    type: Mapped[str | None] = mapped_column(String)
    product: Mapped[str | None] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String, default="USD")
    note: Mapped[str | None] = mapped_column(String)
    fulfillment_group_id: Mapped[str | None] = mapped_column(String)
    shipment_id: Mapped[str | None] = mapped_column(String)
    reverses_charge_id: Mapped[str | None] = mapped_column(String)
    order_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class RedoBill(Base):
    """Factura mensual de Redo con saldo de apertura y cierre. Tabla ops.redo_bill."""

    __tablename__ = "redo_bill"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    charge_total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    opening_balance: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    closing_balance: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    billed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RedoTopup(Base):
    """Recarga de saldo en Redo (financiamiento, no costo). Tabla ops.redo_topup."""

    __tablename__ = "redo_topup"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str | None] = mapped_column(String)
    failure_message: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class WalmartListingQuality(Base):
    """Foto diaria del puntaje de calidad de los listados de Walmart. Tabla ops.walmart_listing_quality."""

    __tablename__ = "walmart_listing_quality"
    __table_args__ = ({"schema": "ops"},)

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    listing_quality: Mapped[Decimal | None] = mapped_column(Money)
    offer_score: Mapped[Decimal | None] = mapped_column(Money)
    rating_review_score: Mapped[Decimal | None] = mapped_column(Money)
    content_score: Mapped[Decimal | None] = mapped_column(Money)
    price_score: Mapped[Decimal | None] = mapped_column(Money)
    shipping_score: Mapped[Decimal | None] = mapped_column(Money)
    transactibility_score: Mapped[Decimal | None] = mapped_column(Money)
    item_defect_count: Mapped[int | None]
    defect_ratio: Mapped[Decimal | None] = mapped_column(Money)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class WalmartWfsInventory(Base):
    """Última foto de existencias WFS por (sku, nodo). Tabla ops.walmart_wfs_inventory."""

    __tablename__ = "walmart_wfs_inventory"
    __table_args__ = ({"schema": "ops"},)

    sku: Mapped[str] = mapped_column(String, primary_key=True)
    node: Mapped[str] = mapped_column(String, primary_key=True)
    offer_id: Mapped[str | None] = mapped_column(String)
    node_type: Mapped[str | None] = mapped_column(String)
    avail_to_sell: Mapped[int] = mapped_column(default=0)
    on_hand: Mapped[int] = mapped_column(default=0)
    first_in_stock_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class WalmartWfsInventoryHistory(Base):
    """Historial diario acotado de existencias WFS. Tabla ops.walmart_wfs_inventory_history."""

    __tablename__ = "walmart_wfs_inventory_history"
    __table_args__ = ({"schema": "ops"},)

    sku: Mapped[str] = mapped_column(String, primary_key=True)
    node: Mapped[str] = mapped_column(String, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    avail_to_sell: Mapped[int] = mapped_column(default=0)
    on_hand: Mapped[int] = mapped_column(default=0)


class WalmartFeed(Base):
    """Carga (feed) enviada a Walmart y su resultado. Tabla ops.walmart_feed."""

    __tablename__ = "walmart_feed"
    __table_args__ = ({"schema": "ops"},)

    feed_id: Mapped[str] = mapped_column(String, primary_key=True)
    feed_type: Mapped[str | None] = mapped_column(String)
    feed_source: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    items_received: Mapped[int] = mapped_column(default=0)
    items_succeeded: Mapped[int] = mapped_column(default=0)
    items_failed: Mapped[int] = mapped_column(default=0)
    items_processing: Mapped[int] = mapped_column(default=0)
    data_error_count: Mapped[int] = mapped_column(default=0)
    system_error_count: Mapped[int] = mapped_column(default=0)
    feed_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WalmartRepricerStrategy(Base):
    """Estrategia del repricer de Walmart con sus reglas en JSON. Tabla ops.walmart_repricer_strategy."""

    __tablename__ = "walmart_repricer_strategy"
    __table_args__ = ({"schema": "ops"},)

    collection_id: Mapped[str] = mapped_column(String, primary_key=True)
    strategy: Mapped[str] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_count: Mapped[int] = mapped_column(default=0)
    enable_for_promotion: Mapped[bool | None] = mapped_column(Boolean)
    restore_seller_price_without_target: Mapped[bool | None] = mapped_column(Boolean)
    enable_buybox_meet_external: Mapped[bool | None] = mapped_column(Boolean)
    compare_with_3p_offer_only: Mapped[bool | None] = mapped_column(Boolean)
    strategies: Mapped[list] = mapped_column(JSON, default=list)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class WalmartShippingTemplate(Base):
    """Plantilla de envío de Walmart con su detalle. Tabla ops.walmart_shipping_template."""

    __tablename__ = "walmart_shipping_template"
    __table_args__ = ({"schema": "ops"},)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    type: Mapped[str | None] = mapped_column(String)
    rate_model_type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    detail: Mapped[dict | None] = mapped_column(JSON)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class WalmartReportRequest(Base):
    """Solicitud de reporte de Walmart (ITEM, BUYBOX...). Tabla ops.walmart_report_request."""

    __tablename__ = "walmart_report_request"
    __table_args__ = ({"schema": "ops"},)

    request_id: Mapped[str] = mapped_column(String, primary_key=True)
    report_type: Mapped[str] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    report_version: Mapped[str | None] = mapped_column(String)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WalmartItemSnapshot(Base):
    """Foto por SKU tomada del último reporte ITEM. Tabla ops.walmart_item_snapshot."""

    __tablename__ = "walmart_item_snapshot"
    __table_args__ = ({"schema": "ops"},)

    sku: Mapped[str] = mapped_column(String, primary_key=True)
    item_id: Mapped[str | None] = mapped_column(String)
    product_name: Mapped[str | None] = mapped_column(String)
    publish_status: Mapped[str | None] = mapped_column(String)
    lifecycle_status: Mapped[str | None] = mapped_column(String)
    status_change_reason: Mapped[str | None] = mapped_column(String)
    fulfillment_type: Mapped[str | None] = mapped_column(String)
    price: Mapped[Decimal | None] = mapped_column(Money)
    buybox_price: Mapped[Decimal | None] = mapped_column(Money)
    buybox_eligible: Mapped[bool | None] = mapped_column(Boolean)
    repricer_strategy: Mapped[str | None] = mapped_column(String)
    repricer_status: Mapped[str | None] = mapped_column(String)
    min_allowed_price: Mapped[Decimal | None] = mapped_column(Money)
    max_allowed_price: Mapped[Decimal | None] = mapped_column(Money)
    reviews_count: Mapped[int | None]
    average_rating: Mapped[Decimal | None] = mapped_column(Money)
    report_request_id: Mapped[str | None] = mapped_column(String)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokOrganicAccount(Base):
    """Foto diaria de la cuenta de TikTok orgánico (NO TikTok Shop). Tabla ops.tiktok_organic_account."""

    __tablename__ = "tiktok_organic_account"
    __table_args__ = ({"schema": "ops"},)

    # Una foto por cuenta y día. account_key = @usuario en minúsculas (estable entre sandbox y producción).
    account_key: Mapped[str] = mapped_column(String, primary_key=True, default="legacy")
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open_id: Mapped[str | None] = mapped_column(String)
    username: Mapped[str | None] = mapped_column(String)
    display_name: Mapped[str | None] = mapped_column(String)
    avatar_url: Mapped[str | None] = mapped_column(String)
    bio: Mapped[str | None] = mapped_column(String)
    profile_url: Mapped[str | None] = mapped_column(String)
    is_verified: Mapped[bool | None] = mapped_column(Boolean)
    follower_count: Mapped[int | None] = mapped_column(BigInteger)
    following_count: Mapped[int | None] = mapped_column(BigInteger)
    likes_count: Mapped[int | None] = mapped_column(BigInteger)
    video_count: Mapped[int | None]
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokOrganicVideo(Base):
    """Datos estables de un video orgánico. Tabla ops.tiktok_organic_video."""

    __tablename__ = "tiktok_organic_video"
    __table_args__ = ({"schema": "ops"},)

    video_id: Mapped[str] = mapped_column(String, primary_key=True)
    account_key: Mapped[str] = mapped_column(String, default="legacy", index=True)  # cuenta dueña del video
    title: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String)
    cover_url: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    duration_seconds: Mapped[int | None]
    share_url: Mapped[str | None] = mapped_column(String)
    embed_link: Mapped[str | None] = mapped_column(String)
    width: Mapped[int | None]
    height: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokOrganicVideoMetric(Base):
    """Foto diaria de las métricas de un video (la API solo da el valor actual). ops.tiktok_organic_video_metric."""

    __tablename__ = "tiktok_organic_video_metric"
    __table_args__ = ({"schema": "ops"},)

    video_id: Mapped[str] = mapped_column(
        String, ForeignKey("ops.tiktok_organic_video.video_id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    views: Mapped[int] = mapped_column(BigInteger, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, default=0)
    shares: Mapped[int] = mapped_column(BigInteger, default=0)


# --- TikTok Shop: datos extra (catálogo, rendimiento, promociones, cupones, paquetes, pagos...) ---------------
# Tablas del esquema ops. Claves naturales = ids de TikTok (texto), así cada sincronización es idempotente.
# Solo lectura de la API: nada de esto se escribe de vuelta en TikTok.


class TikTokShopProduct(Base):
    """Producto del catálogo de TikTok Shop con su imagen principal (solo la URL). ops.tiktok_shop_product."""

    __tablename__ = "tiktok_shop_product"
    __table_args__ = ({"schema": "ops"},)

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String, index=True)
    audit_status: Mapped[str | None] = mapped_column(String)
    audit_reasons: Mapped[list | None] = mapped_column(JSON)
    listing_quality_tier: Mapped[str | None] = mapped_column(String)
    is_not_for_sale: Mapped[bool] = mapped_column(Boolean, default=False)
    main_image_url: Mapped[str | None] = mapped_column(String)
    thumb_url: Mapped[str | None] = mapped_column(String)
    image_count: Mapped[int] = mapped_column(default=0)
    brand_name: Mapped[str | None] = mapped_column(String)
    categories: Mapped[list | None] = mapped_column(JSON)
    sales_regions: Mapped[list | None] = mapped_column(JSON)
    min_price: Mapped[Decimal | None] = mapped_column(Money)
    max_price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String)
    sku_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokShopProductSku(Base):
    """SKU de un producto: une el id de TikTok con el SKU del vendedor (seller_sku). ops.tiktok_shop_product_sku."""

    __tablename__ = "tiktok_shop_product_sku"
    __table_args__ = ({"schema": "ops"},)

    sku_id: Mapped[str] = mapped_column(String, primary_key=True)
    product_id: Mapped[str] = mapped_column(String, index=True)
    seller_sku: Mapped[str | None] = mapped_column(String, index=True)
    price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String)
    quantity: Mapped[int] = mapped_column(default=0)


class TikTokShopProductPerformance(Base):
    """Foto diaria del rendimiento de un producto en una ventana. ops.tiktok_shop_product_performance."""

    __tablename__ = "tiktok_shop_product_performance"
    __table_args__ = ({"schema": "ops"},)

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    gmv: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    orders: Mapped[int] = mapped_column(default=0)
    units_sold: Mapped[int] = mapped_column(default=0)
    impressions: Mapped[int | None] = mapped_column(BigInteger)
    page_views: Mapped[int | None] = mapped_column(BigInteger)
    page_visitors: Mapped[int | None] = mapped_column(BigInteger)
    click_through_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    conversion_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    gmv_video: Mapped[Decimal | None] = mapped_column(Money)
    gmv_live: Mapped[Decimal | None] = mapped_column(Money)
    gmv_product_card: Mapped[Decimal | None] = mapped_column(Money)


class TikTokShopSkuPerformance(Base):
    """Foto diaria del rendimiento de un SKU en una ventana. ops.tiktok_shop_sku_performance."""

    __tablename__ = "tiktok_shop_sku_performance"
    __table_args__ = ({"schema": "ops"},)

    sku_id: Mapped[str] = mapped_column(String, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    product_id: Mapped[str | None] = mapped_column(String)
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    gmv: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    orders: Mapped[int] = mapped_column(default=0)
    units_sold: Mapped[int] = mapped_column(default=0)


class TikTokShopPromotion(Base):
    """Actividad de promoción (precio fijo, flash sale, envío...). ops.tiktok_shop_promotion."""

    __tablename__ = "tiktok_shop_promotion"
    __table_args__ = ({"schema": "ops"},)

    activity_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str | None] = mapped_column(String)
    activity_type: Mapped[str | None] = mapped_column(String)
    product_level: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String, index=True)
    duration_type: Mapped[str | None] = mapped_column(String)
    begin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    product_count: Mapped[int] = mapped_column(default=0)
    discount: Mapped[dict | None] = mapped_column(JSON)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokShopPromotionProduct(Base):
    """Producto incluido en una actividad y su precio promocional. ops.tiktok_shop_promotion_product."""

    __tablename__ = "tiktok_shop_promotion_product"
    __table_args__ = ({"schema": "ops"},)

    activity_id: Mapped[str] = mapped_column(String, primary_key=True)
    product_id: Mapped[str] = mapped_column(String, primary_key=True, index=True)
    activity_price: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String)
    discount: Mapped[dict | None] = mapped_column(JSON)
    quantity_limit: Mapped[int | None]
    quantity_per_user: Mapped[int | None]


class TikTokShopCoupon(Base):
    """Cupón del vendedor. ops.tiktok_shop_coupon."""

    __tablename__ = "tiktok_shop_coupon"
    __table_args__ = ({"schema": "ops"},)

    coupon_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String, index=True)
    display_type: Mapped[str | None] = mapped_column(String)
    promo_code: Mapped[str | None] = mapped_column(String)
    product_scope: Mapped[str | None] = mapped_column(String)
    target_segment: Mapped[str | None] = mapped_column(String)
    discount_type: Mapped[str | None] = mapped_column(String)
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    discount_amount: Mapped[Decimal | None] = mapped_column(Money)
    max_discount: Mapped[Decimal | None] = mapped_column(Money)
    threshold_type: Mapped[str | None] = mapped_column(String)
    min_spend: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String)
    claim_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redeem_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redeem_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redemption_limit: Mapped[int | None]
    per_buyer_limit: Mapped[int | None]
    claimed_count: Mapped[int | None]
    redeemed_count: Mapped[int | None]
    product_ids: Mapped[list | None] = mapped_column(JSON)
    creation_source: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokShopPackage(Base):
    """Paquete de fulfillment: estados y tiempos, sin datos del comprador. ops.tiktok_shop_package."""

    __tablename__ = "tiktok_shop_package"
    __table_args__ = ({"schema": "ops"},)

    package_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str | None] = mapped_column(String, index=True)
    tracking_number: Mapped[str | None] = mapped_column(String)
    order_ids: Mapped[list | None] = mapped_column(JSON)
    order_count: Mapped[int] = mapped_column(default=0)
    unit_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event: Mapped[str | None] = mapped_column(String)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokShopPayment(Base):
    """Pago de TikTok al banco del vendedor (solo los últimos 4 dígitos de la cuenta). ops.tiktok_shop_payment."""

    __tablename__ = "tiktok_shop_payment"
    __table_args__ = ({"schema": "ops"},)

    payment_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str | None] = mapped_column(String, index=True)
    currency: Mapped[str | None] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    settlement_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    reserve_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    amount_before_exchange: Mapped[Decimal | None] = mapped_column(Money)
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bank_last4: Mapped[str | None] = mapped_column(String)
    statement_ids: Mapped[list | None] = mapped_column(JSON)


class TikTokShopWithdrawal(Base):
    """Retiro de saldo. ops.tiktok_shop_withdrawal."""

    __tablename__ = "tiktok_shop_withdrawal"
    __table_args__ = ({"schema": "ops"},)

    withdrawal_id: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String, index=True)
    currency: Mapped[str | None] = mapped_column(String)
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class TikTokShopWarehouse(Base):
    """Almacén (sin líneas de calle ni contacto). ops.tiktok_shop_warehouse."""

    __tablename__ = "tiktok_shop_warehouse"
    __table_args__ = ({"schema": "ops"},)

    warehouse_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    type: Mapped[str | None] = mapped_column(String)
    sub_type: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    city: Mapped[str | None] = mapped_column(String)
    state: Mapped[str | None] = mapped_column(String)
    region_code: Mapped[str | None] = mapped_column(String)
    postal_code: Mapped[str | None] = mapped_column(String)


class TikTokShopWebhook(Base):
    """Suscripción a eventos (webhook) del vendedor. ops.tiktok_shop_webhook."""

    __tablename__ = "tiktok_shop_webhook"
    __table_args__ = ({"schema": "ops"},)

    event_type: Mapped[str] = mapped_column(String, primary_key=True)
    address: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TikTokCreatorProfile(Base):
    """Foto diaria del perfil de la cuenta de creador propia (sin tokens). ops.tiktok_creator_profile."""

    __tablename__ = "tiktok_creator_profile"
    __table_args__ = ({"schema": "ops"},)

    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    creator_user_id: Mapped[str | None] = mapped_column(String)
    username: Mapped[str | None] = mapped_column(String)
    avatar_url: Mapped[str | None] = mapped_column(String)
    user_type: Mapped[str | None] = mapped_column(String)
    seller_type: Mapped[str | None] = mapped_column(String)
    register_region: Mapped[str | None] = mapped_column(String)
    selection_region: Mapped[str | None] = mapped_column(String)
    permissions: Mapped[list | None] = mapped_column(JSON)
    catalog_total: Mapped[int | None] = mapped_column(Integer)  # total_count que reporta TikTok (tope 10.000)
    showcase_total: Mapped[int | None] = mapped_column(Integer)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokCreatorProduct(Base):
    """Producto del catálogo de afiliados (colaboración abierta). ops.tiktok_creator_product."""

    __tablename__ = "tiktok_creator_product"
    __table_args__ = ({"schema": "ops"},)

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str | None] = mapped_column(String)
    image_url: Mapped[str | None] = mapped_column(String)
    detail_link: Mapped[str | None] = mapped_column(String)
    category: Mapped[str | None] = mapped_column(String)  # cadena "Hogar > Cocina > Utensilios"
    category_leaf: Mapped[str | None] = mapped_column(String, index=True)
    currency: Mapped[str | None] = mapped_column(String)
    original_price_min: Mapped[Decimal | None] = mapped_column(Money)
    original_price_max: Mapped[Decimal | None] = mapped_column(Money)
    sale_price_min: Mapped[Decimal | None] = mapped_column(Money)
    sale_price_max: Mapped[Decimal | None] = mapped_column(Money)
    commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))  # fracción: 0.10 = 10 %
    commission_amount: Mapped[Decimal | None] = mapped_column(Money)  # por unidad
    units_sold: Mapped[int] = mapped_column(BigInteger, default=0)
    has_inventory: Mapped[bool] = mapped_column(Boolean, default=False)
    shop_name: Mapped[str | None] = mapped_column(String)  # la API no expone el id de la tienda
    sale_region: Mapped[str | None] = mapped_column(String)
    suspect: Mapped[bool] = mapped_column(Boolean, default=False)  # importes o unidades imposibles (datos de prueba)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class TikTokCreatorProductHistory(Base):
    """Foto semanal de precio, comisión y unidades de un producto (26 semanas). ops.tiktok_creator_product_history."""

    __tablename__ = "tiktok_creator_product_history"
    __table_args__ = ({"schema": "ops"},)

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    price: Mapped[Decimal | None] = mapped_column(Money)
    commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    commission_amount: Mapped[Decimal | None] = mapped_column(Money)
    units_sold: Mapped[int] = mapped_column(BigInteger, default=0)


class TikTokCreatorShowcaseProduct(Base):
    """Producto de la vitrina propia del creador. ops.tiktok_creator_showcase_product."""

    __tablename__ = "tiktok_creator_showcase_product"
    __table_args__ = ({"schema": "ops"},)

    product_id: Mapped[str] = mapped_column(String, primary_key=True)
    origin: Mapped[str] = mapped_column(String, primary_key=True)  # SHOWCASE | LIVE
    title: Mapped[str | None] = mapped_column(String)
    image_url: Mapped[str | None] = mapped_column(String)
    source: Mapped[str | None] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String)
    original_price_min: Mapped[Decimal | None] = mapped_column(Money)
    original_price_max: Mapped[Decimal | None] = mapped_column(Money)
    discount_price_min: Mapped[Decimal | None] = mapped_column(Money)
    discount_price_max: Mapped[Decimal | None] = mapped_column(Money)
    added_status: Mapped[str | None] = mapped_column(String)
    inventory_status: Mapped[str | None] = mapped_column(String)
    review_status: Mapped[str | None] = mapped_column(String)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    shop_name: Mapped[str | None] = mapped_column(String)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class TikTokCreatorOrder(Base):
    """Pedido de afiliado propio (estructura sin verificar: se guarda el crudo). ops.tiktok_creator_order."""

    __tablename__ = "tiktok_creator_order"
    __table_args__ = ({"schema": "ops"},)

    order_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    commission_amount: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None] = mapped_column(String)
    payload: Mapped[dict | None] = mapped_column(JSON)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class CredentialRotation(Base):
    """Plataforma cuyas credenciales ya se rotaron (sin fila = pendiente). ops.credential_rotation."""

    __tablename__ = "credential_rotation"
    __table_args__ = ({"schema": "ops"},)

    platform: Mapped[str] = mapped_column(String, primary_key=True)
    rotated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    rotated_by_email: Mapped[str | None] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(String)


class CredentialScopeSnapshot(Base):
    """Un permiso (scope) concedido a una plataforma; solo el NOMBRE, nunca un valor. ops.credential_scope_snapshot."""

    __tablename__ = "credential_scope_snapshot"
    __table_args__ = ({"schema": "ops"},)

    platform: Mapped[str] = mapped_column(String, primary_key=True)
    scope: Mapped[str] = mapped_column(String, primary_key=True)
    level: Mapped[str] = mapped_column(String)  # read | write | delete
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokCsConversation(Base):
    """Conversación de servicio al cliente de TikTok Shop: SOLO cifras y metadatos, nunca texto ni personas.

    Sin nombres, ids de comprador, mensajes, teléfonos ni direcciones. `category` se derivó del texto en memoria
    y el texto se descartó. ops.tiktok_cs_conversation.
    """

    __tablename__ = "tiktok_cs_conversation"
    __table_args__ = ({"schema": "ops"},)

    conversation_id: Mapped[str] = mapped_column(String, primary_key=True)  # id opaco de TikTok
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_sender_role: Mapped[str | None] = mapped_column(String)  # buyer | seller | bot | system
    last_message_type: Mapped[str | None] = mapped_column(String)
    unread_count: Mapped[int] = mapped_column(Integer, default=0)
    can_send_message: Mapped[bool] = mapped_column(Boolean, default=True)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    buyer_messages: Mapped[int] = mapped_column(Integer, default=0)
    seller_messages: Mapped[int] = mapped_column(Integer, default=0)
    bot_messages: Mapped[int] = mapped_column(Integer, default=0)
    system_messages: Mapped[int] = mapped_column(Integer, default=0)
    type_counts: Mapped[dict | None] = mapped_column(JSON)  # {"TEXT": 3, "ORDER_CARD": 1}
    day_counts: Mapped[dict | None] = mapped_column(JSON)  # {"2026-11-20": {"b": 2, "s": 1}} en la zona del reporte
    category: Mapped[str] = mapped_column(String, default="other", index=True)
    first_buyer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_response_seconds: Mapped[int | None] = mapped_column(Integer)
    waiting_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, default="closed", index=True)  # waiting_seller | waiting_buyer | closed
    messages_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokCsDaily(Base):
    """Historial diario del servicio al cliente: volumen, tiempos y métricas oficiales de TikTok. ops.tiktok_cs_daily."""

    __tablename__ = "tiktok_cs_daily"
    __table_args__ = ({"schema": "ops"},)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    new_conversations: Mapped[int] = mapped_column(Integer, default=0)
    buyer_messages: Mapped[int] = mapped_column(Integer, default=0)
    seller_messages: Mapped[int] = mapped_column(Integer, default=0)
    responded_conversations: Mapped[int] = mapped_column(Integer, default=0)
    avg_response_seconds: Mapped[int | None] = mapped_column(Integer)
    median_response_seconds: Mapped[int | None] = mapped_column(Integer)
    pending_at_close: Mapped[int | None] = mapped_column(Integer)  # solo se conoce el día en que se sincronizó
    official_sessions: Mapped[int | None] = mapped_column(Integer)
    official_response_percentage: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    official_response_seconds: Mapped[int | None] = mapped_column(Integer)
    official_satisfaction_percentage: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    official_conversion_percentage: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    official_guided_gmv: Mapped[Decimal | None] = mapped_column(Money)
    official_currency: Mapped[str | None] = mapped_column(String)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokCsState(Base):
    """Estado pequeño del módulo (cursor de la carga inicial, ajustes de agentes). ops.tiktok_cs_state."""

    __tablename__ = "tiktok_cs_state"
    __table_args__ = ({"schema": "ops"},)

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class TikTokMarketCreator(Base):
    """Creador PÚBLICO del mercado de creadores del vendedor. ops.tiktok_market_creator."""

    __tablename__ = "tiktok_market_creator"
    __table_args__ = ({"schema": "ops"},)

    creator_open_id: Mapped[str] = mapped_column(String, primary_key=True)  # id opaco: la API no da el numérico
    username: Mapped[str | None] = mapped_column(String, index=True)
    nickname: Mapped[str | None] = mapped_column(String)
    avatar_url: Mapped[str | None] = mapped_column(String)
    region: Mapped[str | None] = mapped_column(String)
    follower_count: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    creator_level: Mapped[int | None] = mapped_column(Integer)
    category_ids: Mapped[list | None] = mapped_column(JSON)  # ids de categorías de primer nivel de TikTok
    gmv_amount: Mapped[Decimal | None] = mapped_column(Money)
    video_gmv_amount: Mapped[Decimal | None] = mapped_column(Money)
    gmv_range: Mapped[str | None] = mapped_column(String)  # texto de TikTok: "$25K-$60K"
    gmv_range_min: Mapped[Decimal | None] = mapped_column(Money)
    units_sold_range: Mapped[str | None] = mapped_column(String)
    units_sold_min: Mapped[int | None] = mapped_column(BigInteger)
    avg_video_views: Mapped[int | None] = mapped_column(BigInteger)
    avg_live_viewers: Mapped[int | None] = mapped_column(BigInteger)
    demographics: Mapped[dict | None] = mapped_column(JSON)
    currency: Mapped[str | None] = mapped_column(String)
    engagement_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))  # fracción (unidad de TikTok sin documentar)
    live_engagement_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    gpm_amount: Mapped[Decimal | None] = mapped_column(Money)
    avg_gmv_per_buyer: Mapped[Decimal | None] = mapped_column(Money)
    avg_commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    rating: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    promoted_product_num: Mapped[int | None] = mapped_column(Integer)
    brand_collaboration_count: Mapped[int | None] = mapped_column(Integer)
    units_sold_total: Mapped[int | None] = mapped_column(BigInteger)
    detail_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # cuándo se leyó su ficha
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class TikTokMarketCreatorSnapshot(Base):
    """Foto semanal (lunes) de seguidores y GMV de un creador del mercado. ops.tiktok_market_creator_snapshot."""

    __tablename__ = "tiktok_market_creator_snapshot"
    __table_args__ = ({"schema": "ops"},)

    creator_open_id: Mapped[str] = mapped_column(String, primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    follower_count: Mapped[int] = mapped_column(BigInteger, default=0)
    gmv_amount: Mapped[Decimal | None] = mapped_column(Money)
    gmv_range_min: Mapped[Decimal | None] = mapped_column(Money)


class TikTokOpenCollaboration(Base):
    """Colaboración abierta propia: producto y comisión ofrecida. ops.tiktok_open_collaboration."""

    __tablename__ = "tiktok_open_collaboration"
    __table_args__ = ({"schema": "ops"},)

    collaboration_id: Mapped[str] = mapped_column(String, primary_key=True)
    product_id: Mapped[str | None] = mapped_column(String, index=True)
    product_title: Mapped[str | None] = mapped_column(String)
    image_url: Mapped[str | None] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String)
    price_min: Mapped[Decimal | None] = mapped_column(Money)
    price_max: Mapped[Decimal | None] = mapped_column(Money)
    inventory: Mapped[int | None] = mapped_column(BigInteger)
    product_status: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    commission_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))  # fracción: 0.145 = 14,5 %
    commission_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    commission_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creator_count: Mapped[int | None] = mapped_column(Integer)
    showcase_creator_count: Mapped[int | None] = mapped_column(Integer)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class TikTokTargetCollaboration(Base):
    """Colaboración dirigida propia (invitación a creadores concretos). ops.tiktok_target_collaboration."""

    __tablename__ = "tiktok_target_collaboration"
    __table_args__ = ({"schema": "ops"},)

    collaboration_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    kind: Mapped[str | None] = mapped_column(String)
    status: Mapped[str | None] = mapped_column(String)
    product_count: Mapped[int | None] = mapped_column(Integer)
    creator_count: Mapped[int | None] = mapped_column(Integer)
    invited_count: Mapped[int | None] = mapped_column(Integer)
    showcase_creator_count: Mapped[int | None] = mapped_column(Integer)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    has_free_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    sample_approval_exempt: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
