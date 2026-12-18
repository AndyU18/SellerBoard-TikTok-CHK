"""Utilidad por SKU y mes: cuenta, reparto de etiqueta, veredicto, SKU sin costo y filtros (datos sintéticos)."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.costs import product_cost_component_id
from app.db import create_dev_schema, get_session, make_engine
from app.models import (
    Account,
    Channel,
    OrderLine,
    Product,
    ProductCostHistory,
    SalesOrder,
    ShippingLabelCost,
)
from app.sku_profit import sku_profit_report, verdict
from app.sku_profit_api import router

OCT = date(2026, 10, 10)
NOV = date(2026, 11, 10)


def test_verdict():
    assert verdict(-1, -0.1) == "loss"
    assert verdict(2, 0.05) == "thin"
    assert verdict(20, 0.4) == "ok"
    assert verdict(0, None) == "ok"


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tiktok = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        walmart = Account(channel_code="walmart", name="walmart_1")
        good = Product(sku="GOOD", name="Bueno")
        bad = Product(sku="BAD", name="Malo")
        free = Product(sku="NOCOST", name="Sin costo")
        s.add_all([tiktok, walmart, good, bad, free])
        await s.flush()
        comp = await product_cost_component_id(s)
        for prod, amount in ((good, 5), (bad, 30)):
            s.add(
                ProductCostHistory(
                    product_id=prod.id,
                    component_type_id=comp,
                    amount=Decimal(amount),
                    valid_from=date(2026, 1, 1),
                )
            )

        async def order(acc, ext, day, lines):
            o = SalesOrder(account_id=acc.id, external_order_id=ext, order_date=day)
            s.add(o)
            await s.flush()
            for prod, units, gross, promo, fees, ship, refund in lines:
                s.add(
                    OrderLine(
                        order_id=o.id,
                        account_id=acc.id,
                        order_date=day,
                        product_id=prod.id,
                        channel_sku=prod.sku,
                        units=units,
                        gross_sales=Decimal(gross),
                        promo=Decimal(promo),
                        platform_fees=Decimal(fees),
                        shipping_cost=Decimal(ship),
                        refund_amount=Decimal(refund),
                    )
                )

        # GOOD: 2 un. a 50 en oct y 1 un. a 25 en nov; COGS 5 c/u.
        await order(tiktok, "T1", OCT, [(good, 2, 100, 0, 10, 4, 0)])
        await order(tiktok, "T2", NOV, [(good, 1, 25, 0, 2, 3, 0)])
        # BAD: vende 1 un. a 40 con COGS 30, comisión 8, envío 6 -> utilidad -4.
        await order(tiktok, "T3", NOV, [(bad, 1, 40, 0, 8, 6, 0)])
        # Orden de dos líneas con etiqueta de 10: se reparte por unidades (GOOD 1 un., NOCOST 3 un.).
        await order(
            walmart, "W1", NOV, [(good, 1, 20, 0, 2, 0, 0), (free, 3, 60, 0, 6, 0, 0)]
        )
        s.add(ShippingLabelCost(source="redo", external_order_id="W1", amount=Decimal(10)))
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report(maker):
    async with maker() as s:
        out = await sku_profit_report(s)
    rows = {r["sku"]: r for r in out["rows"]}
    assert out["months"] == ["2026-10", "2026-11"]

    bad = rows["BAD"]
    assert bad["profit"] == pytest.approx(-4)  # 40 - 8 - 6 - 30
    assert bad["verdict"] == "loss" and bad["driver"] == "cogs"

    good = rows["GOOD"]
    # oct: 100-10-4-10 = 76; nov T2: 25-2-3-5 = 15; nov W1: 20-2-2.5(etiqueta 10*1/4)-5 = 10.5
    assert good["months"]["2026-10"]["profit"] == pytest.approx(76)
    assert good["months"]["2026-11"]["profit"] == pytest.approx(25.5)
    assert good["units"] == 4 and good["profit"] == pytest.approx(101.5)
    assert good["verdict"] == "ok" and good["no_cost"] is False

    nocost = rows["NOCOST"]
    assert nocost["no_cost"] is True  # sin costo: la utilidad está inflada y se avisa
    assert nocost["shipping"] == pytest.approx(7.5)  # etiqueta 10 * 3/4

    s_ = out["summary"]
    assert s_["skus"] == 3 and s_["loss_skus"] == 1 and s_["no_cost_skus"] == 1
    assert s_["loss_total"] == pytest.approx(4)
    assert out["rows"][0]["sku"] == "BAD"  # lo peor primero
    assert [m["month"] for m in out["by_month"]] == ["2026-10", "2026-11"]


@pytest.mark.asyncio
async def test_filters(maker):
    async with maker() as s:
        only = await sku_profit_report(s, only_loss=True)
        tiktok = await sku_profit_report(s, channel=Channel.tiktok_shop)
        text = await sku_profit_report(s, q="malo")
        window = await sku_profit_report(s, start=NOV, end=NOV)
    assert [r["sku"] for r in only["rows"]] == ["BAD"]
    assert {r["sku"] for r in tiktok["rows"]} == {"GOOD", "BAD"}
    assert [r["sku"] for r in text["rows"]] == ["BAD"]
    assert window["months"] == ["2026-11"]


@pytest.mark.asyncio
async def test_endpoint(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        r = await c.get("/api/sku-profit", params={"only_loss": "true"})
    assert r.status_code == 200
    assert [x["sku"] for x in r.json()["rows"]] == ["BAD"]
