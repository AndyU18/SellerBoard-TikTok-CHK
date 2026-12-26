"""Convierte órdenes + liquidaciones de TikTok Shop al esquema canónico y las guarda.

Solo se cuentan órdenes LIQUIDADAS (con transacción de finanzas): ahí las comisiones,
el envío y los reembolsos son exactos. Las pendientes de liquidar se reportan aparte
para no inflar la utilidad con ventas sin sus costos.
Los montos de la orden se reparten entre sus SKUs en proporción al precio original.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import polars as pl
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.tiktok_shop import TikTokShopClient, TikTokShopError
from app.connectors.tiktok_shop_ops import (
    build_affiliate_orders,
    build_live_sessions,
    build_order_snapshots,
    build_return_cases,
    build_sample_applications,
    build_sample_lines,
    build_shipments,
    build_traffic,
    build_video_performance,
    sku_by_order_line,
)
from app.importers.persist import ImportResult, import_orders
from app.models import OrderSnapshot, SalesOrder
from app.ops_data import (
    upsert_affiliate_orders,
    upsert_live_sessions,
    upsert_order_snapshots,
    upsert_return_cases,
    upsert_sample_applications,
    upsert_sample_lines,
    upsert_shipments,
    upsert_traffic,
    upsert_video_performance,
)
from app.settlement_fees import (
    build_settlement_fees,
    smart_promotion_amounts,
    upsert_settlement_fees,
)
from app.settlements import upsert_settlements

CHANNEL = "tiktok_shop"
DEFAULT_ACCOUNT = "tiktok_shop_us"
EXCLUDED_STATUSES = {"UNPAID", "CANCELLED"}
LAG_DAYS = 75  # hasta cuántos días atrás se siguen refrescando las órdenes que aún no se liquidan

OUT_SCHEMA = {
    "date": pl.Date,
    "channel": pl.Utf8,
    "account": pl.Utf8,
    "order_id": pl.Utf8,
    "sku": pl.Utf8,
    "product_name": pl.Utf8,
    "units": pl.Int64,
    "gross_sales": pl.Float64,
    "promo": pl.Float64,
    "platform_fees": pl.Float64,
    "shipping_cost": pl.Float64,
    "refund_amount": pl.Float64,
    "platform_discount": pl.Float64,
    "list_amount": pl.Float64,
    "ordered_at": pl.Datetime(time_zone="UTC"),
    "ship_state": pl.Utf8,
}


def _ship_state(order: dict[str, Any]) -> str | None:
    """Estado de destino (nivel L1 de la dirección). Solo el estado: nunca se guarda la dirección."""
    for level in (order.get("recipient_address") or {}).get("district_info") or []:
        if level.get("address_level") == "L1" and level.get("address_name"):
            return str(level["address_name"]).strip() or None
    return None


def _f(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _sum_transactions(
    transactions: list[dict[str, Any]],
) -> dict[str, dict[str, float]]:
    """Suma por orden (una orden puede tener varias transacciones: venta + reembolso)."""
    totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for tx in transactions:
        order = totals[tx["order_id"]]
        for key in (
            "gross_sales_amount",
            "seller_discount_amount",
            "fee_amount",
            "shipping_cost_amount",
            "gross_sales_refund_amount",
        ):
            order[key] += _f(tx.get(key))
    return totals


def build_order_lines(
    orders: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
    account: str = DEFAULT_ACCOUNT,
) -> tuple[pl.DataFrame, dict[str, int]]:
    """Devuelve (líneas canónicas, estadísticas)."""
    tx_by_order = _sum_transactions(transactions)
    rows: list[dict[str, Any]] = []
    stats = {
        "orders_seen": 0,
        "orders_settled": 0,
        "orders_pending_settlement": 0,
        "orders_excluded": 0,
    }

    for order in orders:
        stats["orders_seen"] += 1
        if order.get("status") in EXCLUDED_STATUSES:
            stats["orders_excluded"] += 1
            continue
        tx = tx_by_order.get(order["id"])
        if tx is None:
            stats["orders_pending_settlement"] += 1
            continue
        stats["orders_settled"] += 1

        groups: dict[str, dict[str, Any]] = {}
        for item in order.get("line_items", []):
            sku = item.get("seller_sku") or item.get("sku_id") or "(sin sku)"
            g = groups.setdefault(
                sku,
                {
                    "units": 0,
                    "weight": 0.0,
                    "platform": 0.0,
                    "name": item.get("product_name"),
                },
            )
            g["units"] += 1
            g["weight"] += _f(item.get("original_price"))
            # El descuento de plataforma viene por unidad, así que no hace falta repartirlo.
            g["platform"] += _f(item.get("platform_discount"))
        if not groups:
            continue
        total_weight = sum(g["weight"] for g in groups.values())
        total_units = sum(g["units"] for g in groups.values())
        ordered_at = datetime.fromtimestamp(int(order["create_time"]), tz=UTC)
        day = ordered_at.date()

        for sku, g in groups.items():
            share = (
                g["weight"] / total_weight if total_weight else g["units"] / total_units
            )
            rows.append(
                {
                    "date": day,
                    "channel": CHANNEL,
                    "account": account,
                    "order_id": order["id"],
                    "sku": sku,
                    "product_name": g["name"],
                    "units": g["units"],
                    "gross_sales": tx["gross_sales_amount"] * share,
                    "promo": abs(tx["seller_discount_amount"]) * share,
                    "platform_fees": abs(tx["fee_amount"]) * share,
                    "shipping_cost": abs(tx["shipping_cost_amount"]) * share,
                    "refund_amount": abs(tx["gross_sales_refund_amount"]) * share,
                    "platform_discount": g["platform"],
                    "list_amount": g["weight"],
                    "ordered_at": ordered_at,
                    "ship_state": _ship_state(order),
                }
            )
    return pl.DataFrame(rows, schema=OUT_SCHEMA), stats


def _epoch_date(value: Any) -> date | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC).date()
    except (TypeError, ValueError, OverflowError):
        return None


def build_settlements(statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Estados de cuenta de TikTok -> filas de liquidación (montos como positivos, estado en minúscula)."""
    return [
        {
            "external_id": str(s["id"]),
            "statement_date": _epoch_date(s.get("statement_time")),
            "payout_date": _epoch_date(s.get("payment_time")),
            "status": str(s.get("payment_status") or "").lower() or None,
            "gross_amount": _f(s.get("revenue_amount")),
            "fees_amount": abs(_f(s.get("fee_amount"))),
            "shipping_amount": abs(_f(s.get("shipping_cost_amount"))),
            "adjustment_amount": _f(s.get("adjustment_amount")),
            "net_payout": _f(s.get("settlement_amount")),
        }
        for s in statements
    ]


@dataclass
class SyncReport:
    days: int
    stats: dict[str, int] = field(default_factory=dict)
    imported: ImportResult = field(default_factory=ImportResult)


@dataclass
class Window:
    """Todo lo que se descarga de TikTok Shop en una sincronización."""

    orders: list[dict[str, Any]] = field(default_factory=list)
    lagging: list[dict[str, Any]] = field(default_factory=list)  # órdenes viejas sin liquidar (ya incluidas en `orders`)
    transactions: list[dict[str, Any]] = field(default_factory=list)
    # Todas las transacciones de cada liquidación (con `statement_id`), para el desglose por concepto.
    fee_transactions: list[dict[str, Any]] = field(default_factory=list)
    statements: list[dict[str, Any]] = field(default_factory=list)
    returns: list[dict[str, Any]] = field(default_factory=list)
    cancellations: list[dict[str, Any]] = field(default_factory=list)
    applications: list[dict[str, Any]] = field(default_factory=list)
    affiliate_orders: list[dict[str, Any]] = field(default_factory=list)
    traffic: list[dict[str, Any]] = field(default_factory=list)
    lives: list[dict[str, Any]] = field(default_factory=list)
    videos: list[dict[str, Any]] = field(default_factory=list)
    video_window: tuple[date, date] = field(default_factory=lambda: (date.today(), date.today()))
    analytics_errors: list[str] = field(default_factory=list)


def _fetch_analytics(client: TikTokShopClient, w: Window, days: int) -> None:
    """Tráfico, LIVE y videos. Un fallo aquí (permisos, límites) no debe tumbar la sincronización."""
    today = date.today()
    # Límites de TikTok: tráfico 90 días, LIVE 90, videos 60.
    traffic_start = today - timedelta(days=min(days, 89))
    video_start = today - timedelta(days=min(days, 59))
    w.video_window = (video_start, today)
    for label, load in (
        ("traffic", lambda: w.traffic.extend(client.shop_traffic(traffic_start, today))),
        ("lives", lambda: w.lives.extend(client.iter_live_sessions(traffic_start, today))),
        ("videos", lambda: w.videos.extend(client.iter_video_performance(video_start, today))),
    ):
        try:
            load()
        except TikTokShopError as exc:
            w.analytics_errors.append(f"{label}: {exc}")


def tx_key(tx: dict[str, Any]) -> str:
    """Une una transacción de la API 202309 con la del desglose 202501: sus `id` difieren, la orden y el tipo no."""
    return f"{tx.get('order_id')}|{tx.get('type')}"


def smart_promotion_by_transaction(client: TikTokShopClient, statement_id: str) -> dict[str, dict[str, float]]:
    """Smart Promotion por transacción (API 202501). Si TikTok falla, queda vacío: ese monto sigue en "otras comisiones"
    y se corrige en la siguiente sincronización; no debe tumbar la lectura de órdenes y liquidaciones."""
    out: dict[str, dict[str, float]] = {}
    try:
        for b in client.iter_statement_fee_breakdown(statement_id):
            amounts = smart_promotion_amounts(b)
            slot = out.setdefault(tx_key(b), dict.fromkeys(amounts, 0.0))
            for code, value in amounts.items():
                slot[code] += value
    except TikTokShopError:
        return {}
    return out


def fetch_window(
    client: TikTokShopClient,
    days: int,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    analytics: bool = True,
    statements_tail: timedelta = timedelta(0),
    lagging_ids: list[str] | None = None,
) -> Window:
    """Descarga órdenes, liquidaciones, devoluciones, muestras y ventas de afiliados de la ventana.

    Por omisión la ventana son los últimos `days` días. Para cargas históricas por tramos se pasan `start` y
    `end` explícitos, `analytics=False` (tráfico, LIVE y videos solo existen para los últimos 60-90 días) y
    `statements_tail`: las liquidaciones de un tramo suelen caer días después, así que se buscan hasta ahí
    para que cada orden conserve sus comisiones reales.
    """
    end = end or datetime.now(UTC)
    start = start or end - timedelta(days=days)
    w = Window()
    w.orders = list(client.iter_orders(start, end))
    # Órdenes anteriores a la ventana que siguen sin liquidar: se leen por id para refrescar su estado y para que sus
    # transacciones (que caen en las liquidaciones de la ventana) entren a la utilidad.
    seen = {o["id"] for o in w.orders}
    w.lagging = [o for o in client.orders_by_ids([i for i in lagging_ids or [] if i not in seen]) if o["id"] not in seen]
    w.orders.extend(w.lagging)
    w.returns = list(client.iter_returns(start, end))
    w.cancellations = list(client.iter_cancellations(start, end))
    w.applications = list(client.iter_sample_applications())
    w.affiliate_orders = list(client.iter_affiliate_orders(start, end))
    if analytics:
        _fetch_analytics(client, w, days)
    window = {o["id"] for o in w.orders}
    w.statements = list(client.iter_statements(start, min(end + statements_tail, datetime.now(UTC))))
    for statement in w.statements:
        smart = smart_promotion_by_transaction(client, statement["id"])
        for tx in client.iter_statement_transactions(statement["id"]):
            w.fee_transactions.append({**tx, **smart.get(tx_key(tx), {}), "statement_id": statement["id"]})
            if tx.get("order_id") in window:
                w.transactions.append(tx)
    return w


async def lagging_order_ids(session: AsyncSession, window_start: date, today: date | None = None) -> list[str]:
    """Órdenes de las últimas LAG_DAYS (anteriores a la ventana) que no se cancelaron y aún no tienen orden liquidada.

    La sincronización normal solo relee `auto_sync_days`: sin esto una orden creada hace 3 semanas quedaría con su estado
    congelado y, al liquidarse después de salir de la ventana, nunca entraría a la utilidad."""
    today = today or datetime.now(UTC).date()
    settled = select(SalesOrder.id).where(
        SalesOrder.account_id == OrderSnapshot.account_id, SalesOrder.external_order_id == OrderSnapshot.external_order_id
    )
    q = select(OrderSnapshot.external_order_id).where(
        OrderSnapshot.order_date < window_start,
        OrderSnapshot.order_date >= today - timedelta(days=LAG_DAYS),
        OrderSnapshot.is_sample.is_(False),
        OrderSnapshot.status.notin_(EXCLUDED_STATUSES),
        ~exists(settled),
    )
    return [str(i) for i in (await session.scalars(q)).all()]


async def sync_tiktok_shop(
    session: AsyncSession,
    client: TikTokShopClient,
    days: int = 30,
    account: str = DEFAULT_ACCOUNT,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    historical: bool = False,
) -> SyncReport:
    """`historical=True` (con `start`/`end`) carga un tramo del pasado: sin analítica y con cola de liquidaciones."""
    window_start = start or datetime.now(UTC) - timedelta(days=days)
    lagging = [] if historical else await lagging_order_ids(session, window_start.date())
    w = await asyncio.to_thread(
        lambda: fetch_window(
            client,
            days,
            start=start,
            end=end,
            analytics=not historical,
            statements_tail=timedelta(days=21) if historical else timedelta(0),
            lagging_ids=lagging,
        )
    )
    frame, stats = build_order_lines(w.orders, w.transactions, account)
    imported = await import_orders(session, frame) if frame.height else ImportResult()
    stats["settlements"] = await upsert_settlements(
        session, CHANNEL, account, build_settlements(w.statements)
    )
    stats["settlement_fees"] = await upsert_settlement_fees(
        session, CHANNEL, account, build_settlement_fees(w.fee_transactions)
    )
    cases = build_return_cases(w.returns, w.cancellations, sku_by_order_line(w.orders))
    stats["return_cases"] = await upsert_return_cases(session, CHANNEL, account, cases)
    stats["shipments"] = await upsert_shipments(session, CHANNEL, account, build_shipments(w.orders))
    stats["order_snapshots"] = await upsert_order_snapshots(
        session, CHANNEL, account, build_order_snapshots(w.orders)
    )
    stats["sample_lines"] = await upsert_sample_lines(
        session, CHANNEL, account, build_sample_lines(w.orders)
    )
    stats["sample_applications"] = await upsert_sample_applications(
        session, CHANNEL, account, build_sample_applications(w.applications)
    )
    stats["affiliate_orders"] = await upsert_affiliate_orders(
        session, CHANNEL, account, build_affiliate_orders(w.affiliate_orders)
    )
    stats["traffic_days"] = await upsert_traffic(session, CHANNEL, account, build_traffic(w.traffic))
    stats["live_sessions"] = await upsert_live_sessions(
        session, CHANNEL, account, build_live_sessions(w.lives)
    )
    stats["videos"] = await upsert_video_performance(
        session, CHANNEL, account, build_video_performance(w.videos, *w.video_window)
    )
    stats["analytics_errors"] = len(w.analytics_errors)
    stats["lagging_orders"] = len(w.lagging)
    await session.commit()
    return SyncReport(days=days, stats=stats, imported=imported)
