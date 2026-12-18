"""Pronóstico de temporada: crecimiento, escenarios, compra, fechas y efectivo (números a mano y datos sintéticos)."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, OrderLine, Product, SalesHistory, SalesOrder
from app.season_forecast import (
    build_season_forecast,
    default_target_year,
    growth_factors,
    month_shape,
    norm_sku,
    season_forecast_report,
)
from app.season_forecast_api import router

TODAY = date(2026, 12, 18)


def test_norm_sku():
    assert norm_sku("FBA-XMAS-7702") == "XMAS-7702"
    assert norm_sku("xmas-7702-fbm") == "XMAS-7702"
    assert norm_sku("XMAS8027") == "XMAS-8027"
    assert norm_sku("XMAS-1184-NPK") == "XMAS-1184"


def test_growth_factors():
    g = growth_factors({2024: 100, 2025: 200})
    assert g["observed"] == pytest.approx(1.0) and g["years"] == [2024, 2025]
    assert (g["low"], g["base"], g["high"]) == (
        0.0,
        pytest.approx(0.5),
        pytest.approx(1.0),
    )
    huge = growth_factors({2024: 10, 2025: 100})  # +900 %: los escenarios tienen tope
    assert huge["base"] == 0.5 and huge["high"] == 1.0
    assert (
        growth_factors({2025: 50})["observed"] == 0.0
    )  # un solo año: sin crecimiento observado
    assert (
        growth_factors({2024: 100, 2025: 50})["high"] == 0.0
    )  # una caída no resta demanda


def test_month_shape_and_default_year():
    s = month_shape({11: 30, 12: 70})
    assert (
        s[11] == pytest.approx(0.3)
        and s[1] == 0
        and sum(s.values()) == pytest.approx(1)
    )
    assert month_shape({}) == {m: 0.0 for m in range(1, 13)}
    assert default_target_year(date(2026, 12, 18)) == 2027
    assert default_target_year(date(2026, 6, 1)) == 2026


def forecast(**kw):
    history = [
        (2024, 11, "A", 100, 1000.0),
        (2025, 11, "A", 200, 2000.0),
        (2025, 11, "B", 10, 100.0),
    ]
    stock = {
        "A": {
            "name": "Uno",
            "available": 100,
            "fob": 10.0,
            "landed": 5.0,
            "basis": "receipt",
        }
    }
    return build_season_forecast(
        history, {"A": 50}, stock, target_year=2027, today=kw.pop("today", TODAY), **kw
    )


def test_demand_buy_and_cash():
    out = forecast()
    a = next(r for r in out["rows"] if r["sku"] == "A")
    # Crecimiento 2024 -> 2025 de todo el historial: 210 / 100 - 1 = +110 %; topes: base 50 %, alto 100 %.
    assert out["assumptions"]["growth"]["observed"] == pytest.approx(1.1)
    # Base 200 u.; toda la venta cae en noviembre, así que la temporada (oct-dic) es el 100 %.
    assert a["demand"] == {
        "low": 240,
        "base": 350,
        "high": 465,
    }  # 200 x (1 + g) + 50 de TikTok x 0.8 / 1.0 / 1.3
    # Colchón = 14 / 92; se descuentan las 100 u. disponibles.
    assert a["buy"] == {"low": 177, "base": 304, "high": 436}
    assert a["cash"]["base"] == pytest.approx(304 * 15)
    s = out["summary"]["base"]
    assert s["cash_fob"] == pytest.approx(304 * 10) and s[
        "cash_landed"
    ] == pytest.approx(304 * 5)
    # FOB 30 días antes de la llegada (ago); arancel y flete al llegar (sep): llegada = 1-oct - 14 días.
    assert [(m["month"], m["amount"]) for m in s["cash_by_month"]] == [
        ("2027-08", pytest.approx(3040)),
        ("2027-09", pytest.approx(1520)),
    ]


def test_dates_and_late():
    d = forecast()["dates"]
    assert (d["season_start"], d["arrive_by"], d["order_by"], d["pay_fob"]) == (
        "2027-10-01",
        "2027-09-17",
        "2027-07-19",
        "2027-08-18",
    )
    assert d["late"] is False and d["days_to_order"] == 213
    assert forecast(today=date(2027, 8, 1))["dates"]["late"] is True
    assert forecast(lead_days=120)["dates"]["order_by"] == "2027-05-20"


def test_sku_without_cost_and_stock():
    out = forecast()
    b = next(r for r in out["rows"] if r["sku"] == "B")
    assert b["no_cost"] is True and b["cash"]["base"] == 0 and b["buy"]["base"] > 0
    assert out["totals"]["no_cost_skus"] == 1
    assert out["rows"][0]["sku"] == "A"  # lo que más se compra, primero


def test_enough_stock_buys_nothing():
    history = [(2025, 11, "A", 100, 1.0)]
    stock = {"A": {"available": 5000, "fob": 1.0, "landed": 1.0, "basis": "cost"}}
    out = build_season_forecast(history, {}, stock, target_year=2027, today=TODAY)
    assert out["rows"][0]["buy"] == {"low": 0, "base": 0, "high": 0}
    assert (
        out["summary"]["base"]["cash"] == 0
        and out["summary"]["base"]["skus_to_buy"] == 0
    )


def test_curve_and_empty():
    out = forecast()
    nov = out["curve"][10]
    assert nov["month"] == 11 and nov["history"] == {"2024": 100, "2025": 210}
    assert out["curve"][0]["base"] == 0  # enero no vendió
    empty = build_season_forecast([], {}, {}, target_year=2027, today=TODAY)
    assert empty["rows"] == [] and empty["summary"]["base"]["buy"] == 0


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tiktok = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        p = Product(sku="XMAS-7702", name="Santa")
        s.add_all([tiktok, p])
        await s.flush()
        s.add_all(
            [
                SalesHistory(
                    year=2024,
                    month=11,
                    channel="amazon",
                    sku="XMAS-7702",
                    units=100,
                    sales=Decimal(1000),
                ),
                SalesHistory(
                    year=2025,
                    month=11,
                    channel="amazon",
                    sku="FBA-XMAS-7702",
                    units=200,
                    sales=Decimal(2000),
                ),
                SalesHistory(
                    year=2025,
                    month=3,
                    channel="amazon",
                    sku="OTRA-MARCA",
                    units=999,
                    sales=Decimal(9),
                ),  # fuera de la familia
            ]
        )
        o = SalesOrder(
            account_id=tiktok.id, external_order_id="T1", order_date=date(2026, 11, 20)
        )
        s.add(o)
        await s.flush()
        s.add(
            OrderLine(
                order_id=o.id,
                account_id=tiktok.id,
                order_date=date(2026, 11, 20),
                product_id=p.id,
                channel_sku="XMAS-7702",
                units=40,
                gross_sales=Decimal(800),
                promo=Decimal(0),
                platform_fees=Decimal(0),
                shipping_cost=Decimal(0),
                refund_amount=Decimal(0),
            )
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await season_forecast_report(s, today=TODAY)
    assert out["target_year"] == 2027
    assert out["totals"]["history_units"] == {
        2024: 100,
        2025: 200,
    }  # sin el SKU de otra marca
    row = out["rows"][0]
    assert (
        row["sku"] == "XMAS-7702"
        and row["new_channel_units"] == 40
        and row["available"] == 0
    )
    assert row["demand"]["base"] == round(
        200 * 1.5 + 40
    )  # 2025 x (1 + 50 %) + TikTok del año anterior
    assert row["no_cost"] is True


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
        r = await c.get(
            "/api/season-forecast", params={"target_year": 2027, "lead_days": 90}
        )
        bad = await c.get("/api/season-forecast", params={"lead_days": -1})
    assert r.status_code == 200
    assert r.json()["assumptions"]["lead_days"] == 90
    assert bad.status_code == 422
