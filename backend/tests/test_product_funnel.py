"""Embudo por producto de TikTok: tasas recalculadas, alertas relativas al catálogo y lectura de la foto (sintético)."""

from datetime import date

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import TikTokShopProduct, TikTokShopProductPerformance
from app.product_funnel import build_product_funnel, product_funnel_report
from app.product_funnel_api import router

SNAP = date(2026, 12, 18)


def _perf(pid, imp, views, orders, gmv=100.0, video=0.0, live=0.0, card=0.0):
    return {
        "product_id": pid,
        "impressions": imp,
        "page_views": views,
        "orders": orders,
        "units_sold": orders,
        "gmv": gmv,
        "gmv_video": video,
        "gmv_live": live,
        "gmv_product_card": card,
    }


def _flags(out, pid):
    return next(r["flags"] for r in out["products"] if r["product_id"] == pid)


# Catálogo base: "base" aporta casi todo el tráfico, así que el promedio ≈ su CTR (2 %) y su conversión (4 %).
BASE = _perf("base", 1_000_000, 20_000, 800)


def test_rates_are_recomputed_not_taken_from_api():
    out = build_product_funnel({}, [BASE])
    row = out["products"][0]
    assert row["ctr"] == 0.02 and row["conversion"] == 0.04
    assert out["summary"]["ctr"] == 0.02 and out["summary"]["conversion"] == 0.04
    assert row["flags"] == []


def test_low_conversion_flag():
    out = build_product_funnel(
        {}, [BASE, _perf("bad", 50_000, 1_000, 5)]
    )  # 0.5 % vs 4 %
    assert "low_conversion" in _flags(out, "bad")
    assert "low_conversion" not in _flags(out, "base")


def test_no_sales_flag_needs_enough_views():
    out = build_product_funnel(
        {},
        [BASE, _perf("zero", 50_000, 900, 0), _perf("tiny", 2_000, 100, 0)],
    )
    assert "no_sales" in _flags(out, "zero")
    assert _flags(out, "tiny") == []  # pocas visitas: no se juzga


def test_low_ctr_flag():
    out = build_product_funnel(
        {}, [BASE, _perf("dull", 200_000, 600, 30)]
    )  # 0.3 % vs ~2 %
    assert "low_ctr" in _flags(out, "dull")


def test_poor_listing_flag_uses_catalog_tier():
    products = {"p": {"title": "Poor one", "listing_quality_tier": "POOR"}}
    out = build_product_funnel(products, [BASE, _perf("p", 30_000, 700, 28)])
    assert "poor_listing" in _flags(out, "p")
    assert (
        next(r["title"] for r in out["products"] if r["product_id"] == "p")
        == "Poor one"
    )


def test_scale_flag_for_converting_product_with_little_reach():
    out = build_product_funnel(
        {},
        [
            BASE,
            _perf("a", 400_000, 8_000, 320),
            _perf("gem", 5_000, 200, 20),
        ],  # 10 % conv.
    )
    assert "scale" in _flags(out, "gem")
    assert "scale" not in _flags(out, "a")


def test_gmv_mix_shares_and_by_flag():
    out = build_product_funnel(
        {},
        [
            _perf("x", 100_000, 2_000, 80, video=60, live=10, card=30),
            _perf("y", 10_000, 600, 0),
        ],
    )
    mix = {m["source"]: m["share"] for m in out["mix"]}
    assert mix == {"video": 0.6, "live": 0.1, "card": 0.3}
    assert out["by_flag"] == [
        {"flag": "no_sales", "products": 1, "gmv": 100.0, "impressions": 10_000}
    ]


def test_missing_values_and_empty():
    out = build_product_funnel(
        {}, [{"product_id": "n", "impressions": None, "page_views": None, "orders": 0}]
    )
    row = out["products"][0]
    assert row["ctr"] is None and row["conversion"] is None and row["flags"] == []
    empty = build_product_funnel({}, [])
    assert empty["summary"]["products"] == 0 and empty["summary"]["ctr"] is None
    assert empty["mix"][0]["share"] == 0.0


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        s.add_all(
            [
                TikTokShopProduct(
                    product_id="p1", title="Santa", listing_quality_tier="GOOD"
                ),
                TikTokShopProduct(
                    product_id="p2", title="Press", listing_quality_tier="POOR"
                ),
            ]
        )

        def snap(day, pid, imp, views, orders):
            return TikTokShopProductPerformance(
                product_id=pid,
                snapshot_date=day,
                window_start=date(day.year, day.month, 1),
                window_end=day,
                gmv=orders * 10,
                orders=orders,
                units_sold=orders,
                impressions=imp,
                page_views=views,
            )

        s.add_all(
            [
                snap(
                    date(2026, 12, 17), "p1", 1_000, 50, 1
                ),  # foto vieja: no debe mezclarse
                snap(SNAP, "p1", 100_000, 2_000, 80),
                snap(SNAP, "p2", 20_000, 800, 0),
            ]
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_uses_only_latest_snapshot(maker):
    async with maker() as s:
        out = await product_funnel_report(s)
    assert out["summary"]["snapshot"] == "2026-12-18"
    assert out["summary"]["window_end"] == "2026-12-18"
    assert out["summary"]["products"] == 2
    assert out["summary"]["impressions"] == 120_000  # sin sumar la foto del día 17
    assert [h["snapshot"] for h in out["history"]] == ["2026-12-17", "2026-12-18"]
    by_id = {r["product_id"]: r for r in out["products"]}
    assert by_id["p1"]["title"] == "Santa" and by_id["p2"]["tier"] == "POOR"
    assert "poor_listing" in by_id["p2"]["flags"] and "no_sales" in by_id["p2"]["flags"]

    async with maker() as s:
        old = await product_funnel_report(s, snapshot=date(2026, 12, 17))
    assert old["summary"]["products"] == 1 and old["summary"]["impressions"] == 1_000

    async with maker() as s:
        none = await product_funnel_report(s, snapshot=date(2026, 1, 1))
    assert none["summary"]["products"] == 0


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
        ok = await c.get("/api/product-funnel")
        past = await c.get("/api/product-funnel", params={"snapshot": "2026-12-17"})
        bad = await c.get("/api/product-funnel", params={"snapshot": "nope"})
    assert ok.status_code == 200 and ok.json()["summary"]["products"] == 2
    assert past.json()["summary"]["products"] == 1
    assert bad.status_code == 422
