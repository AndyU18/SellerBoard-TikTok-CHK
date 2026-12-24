"""Promociones por canal: qué descuentos y costos de promoción tiene cada plataforma y cuánto pesan.

Cada canal registra las promociones de forma distinta, y esa diferencia es lo que se compara aquí:

  TikTok Shop  descuento del vendedor (`promo`), subsidio de TikTok (`platform_discount`) y comisiones de promoción de la
               plataforma (Smart Promotion y su cuota de campaña, desde las liquidaciones). Todo registrado.
  Walmart      las órdenes solo traen el precio cobrado: no hay descuentos ni comisiones de promoción. Se INFIERE el
               descuento comparando el precio cobrado por unidad con el precio publicado (`listing_stock.price`).
  Amazon       sus cupones y ofertas viajan en el reporte de órdenes; el sync de ventas los guarda por día y SKU en
               `ops.amazon_promo_daily`, solo desde el último día sembrado (`covered_from`/`covered_to`). Sin filas: sin dato.

`source` dice de dónde sale la cifra de cada canal: `recorded` (registrada), `implied` (inferida) o `missing` (no hay).
Solo lectura. Devuelve cifras y códigos; el frontend arma las frases con `t()`.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    AmazonPromoDaily,
    ListingStock,
    OrderLine,
    Product,
    SalesHistoryDaily,
    SettlementFee,
)

CHANNELS: tuple[str, ...] = ("amazon", "tiktok_shop", "walmart")
PROMO_FEE_CONCEPTS = ("smart_promotion_fee", "smart_promotion_campaign_fee")


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _rate(part: float, whole: float) -> float | None:
    return round(part / whole, 4) if whole else None


async def _recorded(
    session: AsyncSession, start: date | None, end: date | None
) -> dict[str, dict[str, float]]:
    query = (
        select(
            Account.channel_code,
            func.sum(OrderLine.units),
            func.sum(OrderLine.gross_sales),
            func.sum(OrderLine.promo),
            func.sum(OrderLine.platform_discount),
            func.sum(OrderLine.list_amount),
        )
        .join(Account, OrderLine.account_id == Account.id)
        .group_by(Account.channel_code)
    )
    if start:
        query = query.where(OrderLine.order_date >= start)
    if end:
        query = query.where(OrderLine.order_date <= end)
    return {
        ch: {
            "units": _f(units),
            "gross": _f(gross),
            "promo": _f(promo),
            "platform": _f(platform),
            "list": _f(listed),
        }
        for ch, units, gross, promo, platform, listed in (
            await session.execute(query)
        ).all()
    }


async def _history_totals(
    session: AsyncSession, channel: str, start: date | None, end: date | None
) -> tuple[int, float]:
    """Unidades y venta del canal desde el historial diario (Amazon no tiene líneas de orden)."""
    query = select(
        func.sum(SalesHistoryDaily.units), func.sum(SalesHistoryDaily.sales)
    ).where(SalesHistoryDaily.channel == channel)
    if start:
        query = query.where(SalesHistoryDaily.day >= start)
    if end:
        query = query.where(SalesHistoryDaily.day <= end)
    units, sales = (await session.execute(query)).one()
    return int(units or 0), _f(sales)


async def _amazon_promo(session: AsyncSession, start: date | None, end: date | None) -> dict[str, Any] | None:
    """Descuento de Amazon capturado del reporte de órdenes (solo desde el último día sembrado). None si no hay nada."""
    query = select(
        func.sum(AmazonPromoDaily.list_sales),
        func.sum(AmazonPromoDaily.promo),
        func.min(AmazonPromoDaily.day),
        func.max(AmazonPromoDaily.day),
    )
    if start:
        query = query.where(AmazonPromoDaily.day >= start)
    if end:
        query = query.where(AmazonPromoDaily.day <= end)
    listed, promo, first, last = (await session.execute(query)).one()
    if first is None:
        return None
    return {"list": _f(listed), "promo": _f(promo), "from": first.isoformat(), "to": last.isoformat()}


async def _promo_fees(
    session: AsyncSession, start: date | None, end: date | None
) -> dict[str, float]:
    """Comisiones de promoción de la plataforma (positivas) por canal, de las liquidaciones."""
    query = (
        select(Account.channel_code, func.sum(SettlementFee.amount))
        .join(Account, SettlementFee.account_id == Account.id)
        .where(SettlementFee.concept.in_(PROMO_FEE_CONCEPTS))
        .group_by(Account.channel_code)
    )
    if start:
        query = query.where(SettlementFee.fee_date >= start)
    if end:
        query = query.where(SettlementFee.fee_date <= end)
    return {ch: -_f(total) for ch, total in (await session.execute(query)).all()}


async def _implied_discount(
    session: AsyncSession, channel: str, start: date | None, end: date | None
) -> tuple[float, float]:
    """(venta a precio publicado, descuento inferido) del canal: unidades vendidas x precio publicado contra lo cobrado.

    Solo cuentan los SKU con precio publicado; un SKU vendido más caro que su precio publicado no suma descuento.
    """
    prices: dict[str, float] = {}
    price_rows = await session.execute(
        select(ListingStock.sku, ListingStock.price)
        .join(Account, ListingStock.account_id == Account.id)
        .where(Account.channel_code == channel, ListingStock.price.is_not(None))
    )
    for sku, price in price_rows.all():
        prices[sku.strip().upper()] = _f(price)
    query = (
        select(Product.sku, func.sum(OrderLine.units), func.sum(OrderLine.gross_sales))
        .join(Product, OrderLine.product_id == Product.id)
        .join(Account, OrderLine.account_id == Account.id)
        .where(Account.channel_code == channel)
        .group_by(Product.sku)
    )
    if start:
        query = query.where(OrderLine.order_date >= start)
    if end:
        query = query.where(OrderLine.order_date <= end)
    listed = discount = 0.0
    for sku, units, gross in (await session.execute(query)).all():
        price = prices.get((sku or "").strip().upper())
        if not price or not units:
            continue
        at_list = price * _f(units)
        listed += at_list
        discount += max(0.0, at_list - _f(gross))
    return listed, discount


async def promo_channels(
    session: AsyncSession, start: date | None = None, end: date | None = None
) -> dict[str, Any]:
    """Una fila por canal con lo que se sabe de sus promociones en el período."""
    recorded = await _recorded(session, start, end)
    fees = await _promo_fees(session, start, end)
    rows: list[dict[str, Any]] = []
    for channel in CHANNELS:
        data = recorded.get(channel)
        row: dict[str, Any] = {
            "channel": channel,
            "units": int(data["units"]) if data else 0,
            "gross_sales": data["gross"] if data else 0.0,
            "list_sales": None,
            "seller_discount": None,
            "platform_subsidy": None,
            "platform_fees": None,
            "discount_rate": None,
            "source": "missing",
        }
        if data and channel == "tiktok_shop":
            row.update(
                list_sales=data["list"],
                seller_discount=data["promo"],
                platform_subsidy=data["platform"],
                platform_fees=fees.get(channel, 0.0),
                discount_rate=_rate(data["promo"] + data["platform"], data["list"]),
                source="recorded",
            )
        elif data and channel == "walmart":
            listed, discount = await _implied_discount(session, channel, start, end)
            if listed:
                row.update(
                    list_sales=listed,
                    seller_discount=discount,
                    discount_rate=_rate(discount, listed),
                    source="implied",
                )
        elif channel == "amazon" and not data:
            row["units"], row["gross_sales"] = await _history_totals(
                session, channel, start, end
            )
            captured = await _amazon_promo(session, start, end)
            if captured:
                row.update(
                    list_sales=captured["list"],
                    seller_discount=captured["promo"],
                    discount_rate=_rate(captured["promo"], captured["list"]),
                    source="recorded",
                    covered_from=captured["from"],
                    covered_to=captured["to"],
                )
        rows.append(row)
    return {
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "channels": rows,
    }
