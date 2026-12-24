"""Promociones por canal: TikTok registrado, Walmart inferido del precio publicado, Amazon sin dato."""

from datetime import date
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, make_engine
from app.models import (
    Account,
    AmazonPromoDaily,
    ListingStock,
    OrderLine,
    Product,
    SalesHistoryDaily,
    SalesOrder,
    Settlement,
    SettlementFee,
)
from app.promo_channels import promo_channels

DAY = date(2026, 12, 1)


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _line(s, account, product, n, units, gross, **kw):
    order = SalesOrder(
        account_id=account.id, external_order_id=f"O{n}", order_date=kw.pop("day", DAY)
    )
    s.add(order)
    await s.flush()
    s.add(
        OrderLine(
            order_id=order.id,
            account_id=account.id,
            order_date=order.order_date,
            product_id=product.id,
            channel_sku=product.sku,
            units=units,
            gross_sales=Decimal(gross),
            **kw,
        )
    )


@pytest.mark.asyncio
async def test_each_channel_reports_its_own_source(maker):
    async with maker() as s:
        tiktok = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        walmart = Account(channel_code="walmart", name="walmart_1")
        p = Product(sku="XMAS-1", name="Elf")
        s.add_all([tiktok, walmart, p])
        await s.flush()
        # TikTok: 2 unidades, lista 100, descuento vendedor 20, subsidio 10, cobrado 70.
        await _line(
            s,
            tiktok,
            p,
            1,
            2,
            "70",
            promo=Decimal(20),
            platform_discount=Decimal(10),
            list_amount=Decimal(100),
        )
        settlement = Settlement(account_id=tiktok.id, external_id="ST1")
        s.add(settlement)
        await s.flush()
        for concept, amount in (
            ("smart_promotion_fee", "-3"),
            ("smart_promotion_campaign_fee", "-1.5"),
            ("referral_fee", "-9"),
        ):
            s.add(
                SettlementFee(
                    settlement_id=settlement.id,
                    account_id=tiktok.id,
                    statement_id="ST1",
                    transaction_id="T1",
                    concept=concept,
                    kind="fee",
                    amount=Decimal(amount),
                    fee_date=DAY,
                )
            )
        # Walmart: publicado a 50, vendido 3 unidades a 45 c/u (135) -> descuento inferido 15.
        s.add(ListingStock(account_id=walmart.id, sku="XMAS-1", price=Decimal(50)))
        await _line(s, walmart, p, 2, 3, "135")
        await s.commit()
        result = await promo_channels(s)

    rows = {r["channel"]: r for r in result["channels"]}
    tk = rows["tiktok_shop"]
    assert tk["source"] == "recorded"
    assert (tk["seller_discount"], tk["platform_subsidy"], tk["platform_fees"]) == (
        20,
        10,
        4.5,
    )
    assert tk["discount_rate"] == 0.3
    wm = rows["walmart"]
    assert wm["source"] == "implied"
    assert (wm["list_sales"], wm["seller_discount"], wm["discount_rate"]) == (
        150,
        15,
        0.1,
    )
    assert wm["platform_subsidy"] is None and wm["platform_fees"] is None
    az = rows["amazon"]
    assert az["source"] == "missing" and az["seller_discount"] is None


@pytest.mark.asyncio
async def test_amazon_uses_the_captured_discount_and_reports_its_coverage(maker):
    async with maker() as s:
        s.add_all(
            [
                SalesHistoryDaily(
                    day=date(2026, 11, 1),
                    channel="amazon",
                    sku="A",
                    units=10,
                    sales=Decimal(500),
                ),
                SalesHistoryDaily(
                    day=DAY, channel="amazon", sku="A", units=4, sales=Decimal(76)
                ),
                AmazonPromoDaily(
                    day=DAY, sku="A", units=4, list_sales=Decimal(80), promo=Decimal(4)
                ),
            ]
        )
        await s.commit()
        result = await promo_channels(s)
        before = await promo_channels(s, end=date(2026, 11, 30))

    az = {r["channel"]: r for r in result["channels"]}["amazon"]
    assert (
        az["source"] == "recorded" and az["units"] == 14
    )  # unidades y venta: todo el período; descuento: lo capturado
    assert (az["seller_discount"], az["list_sales"], az["discount_rate"]) == (
        4,
        80,
        0.05,
    )
    assert (az["covered_from"], az["covered_to"]) == (DAY.isoformat(), DAY.isoformat())
    assert {r["channel"]: r for r in before["channels"]}["amazon"][
        "source"
    ] == "missing"  # nada capturado antes


@pytest.mark.asyncio
async def test_period_filter_and_walmart_without_published_price(maker):
    async with maker() as s:
        walmart = Account(channel_code="walmart", name="walmart_1")
        p = Product(sku="A-1", name="A")
        s.add_all([walmart, p])
        await s.flush()
        await _line(s, walmart, p, 1, 1, "10", day=DAY)
        await s.commit()
        no_price = await promo_channels(s)
        empty = await promo_channels(s, start=date(2027, 1, 1))

    wm = {r["channel"]: r for r in no_price["channels"]}["walmart"]
    assert (
        wm["units"] == 1 and wm["source"] == "missing"
    )  # sin precio publicado no se puede inferir
    assert {r["channel"]: r for r in empty["channels"]}["walmart"]["units"] == 0
