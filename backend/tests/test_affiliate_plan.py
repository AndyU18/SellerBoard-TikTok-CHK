"""Plan de afiliados: reglas puras con números a mano, el plan completo con datos sintéticos (SQLite en memoria),
la API y la alerta de vitrina en español e inglés. Ninguna prueba toca la red ni los tokens reales."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_planner import env  # noqa: F401  (fixture con la base y el cliente para el flujo de alertas)

from app import affiliate_plan as plan
from app.affiliate_alerts import affiliate_alerts_from
from app.alerts import build_alerts
from app.db import create_dev_schema, get_session, make_engine
from app.models import (
    TikTokCreatorOrder,
    TikTokCreatorProduct,
    TikTokCreatorProductHistory,
    TikTokCreatorShowcaseProduct,
    TikTokShopProduct,
)
from app.tiktok_creator_api import router

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
PREVIOUS, LATEST = date(2026, 11, 23), date(2026, 11, 30)


# --- reglas puras -------------------------------------------------------------------------------------------


def _item(**kw: Any) -> dict:
    base = {
        "has_inventory": True, "relation": {"equivalent": None}, "commission_per_unit": 4.0, "score": 70.0,
        "affinity_groups": ["hogar"], "units_sold": 600,
    }
    return {**base, **kw}


def test_decide_promotes_only_when_everything_lines_up():
    assert plan.decide(_item(), plan.PlanParams()) == ("promote", [])


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"has_inventory": False}, ("skip", [plan.NO_INVENTORY])),
        ({"relation": {"equivalent": {"title": "x"}}}, ("skip", [plan.OVERLAP])),
        ({"commission_per_unit": 0.5}, ("skip", [plan.LOW_COMMISSION])),
        ({"commission_per_unit": None}, ("skip", [plan.LOW_COMMISSION])),
        ({"score": 10.0}, ("skip", [plan.LOW_SCORE])),
        ({"units_sold": 3}, ("watch", [plan.UNPROVEN_DEMAND])),
        ({"affinity_groups": []}, ("watch", [plan.NO_FIT])),
        ({"score": 30.0}, ("watch", [plan.LOW_SCORE])),
        ({"affinity_groups": [], "units_sold": 0, "score": 20.0}, ("watch", [plan.NO_FIT, plan.UNPROVEN_DEMAND, plan.LOW_SCORE])),
    ],
)
def test_decide_rules_and_their_order(changes, expected):
    assert plan.decide(_item(**changes), plan.PlanParams()) == expected


def test_out_of_stock_wins_over_every_other_reason():
    item = _item(has_inventory=False, commission_per_unit=0.0, score=0.0, relation={"equivalent": {"title": "x"}})
    assert plan.decide(item, plan.PlanParams())[1] == [plan.NO_INVENTORY]


def test_thresholds_are_editable_and_the_watch_floor_never_exceeds_the_promote_score():
    low = plan.PlanParams(min_score=10.0)
    assert low.watch_score == 10.0 and plan.decide(_item(score=12.0), low) == ("promote", [])
    assert plan.PlanParams().watch_score == plan.WATCH_SCORE
    assert plan.decide(_item(commission_per_unit=2.0), plan.PlanParams(min_commission=3.0))[0] == "skip"
    assert plan.decide(_item(units_sold=50), plan.PlanParams(min_units=100)) == ("watch", [plan.UNPROVEN_DEMAND])


def test_estimated_commission_uses_monthly_demand_a_floor_and_the_share():
    item = {"commission_per_unit": 4.0, "units_sold": 6000}
    assert plan.estimated_monthly_commission(item) == pytest.approx(4.0 * 500 * 0.02)
    assert plan.estimated_monthly_commission(item, share=0.1) == pytest.approx(4.0 * 500 * 0.1)
    assert plan.estimated_monthly_commission({"commission_per_unit": 2.0, "units_sold": 0}) == pytest.approx(2.0 * 1.0 * 0.02)
    assert plan.estimated_monthly_commission({"commission_per_unit": None, "units_sold": 100}) == 0.0


def test_commission_drop_only_reports_real_cuts():
    assert plan.commission_drop_pct(0.20, 0.10) == 50.0
    assert plan.commission_drop_pct(0.10, 0.10) is None and plan.commission_drop_pct(0.10, 0.20) is None
    assert plan.commission_drop_pct(None, 0.1) is None and plan.commission_drop_pct(0.1, None) is None
    assert plan.commission_drop_pct(0.0, 0.0) is None


def test_showcase_issues_by_signal():
    healthy = {"inventory_status": "IN_STOCK", "review_status": "APPROVED", "is_hidden": False, "catalog_has_inventory": True, "drop_pct": None}
    assert plan.showcase_issues(**healthy) == []
    assert plan.showcase_issues(**{**healthy, "inventory_status": "out_of_stock"}) == [plan.ISSUE_OUT_OF_STOCK]
    assert plan.showcase_issues(**{**healthy, "catalog_has_inventory": False}) == [plan.ISSUE_OUT_OF_STOCK]
    assert plan.showcase_issues(**{**healthy, "catalog_has_inventory": None}) == []  # fuera del catálogo cargado: no se acusa
    assert plan.showcase_issues(**{**healthy, "review_status": "FAILED", "is_hidden": True}) == [plan.ISSUE_REJECTED, plan.ISSUE_HIDDEN]
    assert plan.showcase_issues(**{**healthy, "drop_pct": 19.9}) == []
    assert plan.showcase_issues(**{**healthy, "drop_pct": 20.0}) == [plan.ISSUE_COMMISSION_DROP]


# --- datos ----------------------------------------------------------------------------------------------------


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _product(pid: str, title: str, category: str, *, amount: str, units: int, inventory: bool = True, rate: str = "0.10") -> TikTokCreatorProduct:
    return TikTokCreatorProduct(
        product_id=pid, title=title, category=category, category_leaf=category.split(" > ")[-1], currency="USD",
        original_price_min=Decimal(25), commission_rate=Decimal(rate), commission_amount=Decimal(amount), units_sold=units,
        has_inventory=inventory, suspect=False, active=True, first_seen_at=NOW, last_seen_at=NOW,
    )


def _showcase(pid: str, title: str, *, origin: str = "SHOWCASE", inventory: str = "IN_STOCK", review: str = "APPROVED", hidden: bool = False):
    return TikTokCreatorShowcaseProduct(
        product_id=pid, origin=origin, title=title, inventory_status=inventory, review_status=review, is_hidden=hidden, active=True,
    )


async def _seed(maker) -> None:
    async with maker() as s:
        s.add_all(
            [
                TikTokShopProduct(product_id="OURS", title="Lavender Scented Candle", status="ACTIVATE", categories=["Home & Kitchen", "Candles"], min_price=Decimal(20)),
                _product("P1", "Christmas Garland Decor Set", "Home & Kitchen > Christmas Decor", amount="4.00", units=6000),
                _product("P2", "Wooden Spoon Set", "Home & Kitchen > Kitchen Utensils", amount="4.00", units=500, inventory=False),
                _product("P3", "Scented Lavender Candle Soy", "Home & Kitchen > Candles", amount="4.00", units=3000),
                _product("P4", "Kitchen Towel Pack", "Home & Kitchen > Towels", amount="0.50", units=3000),
                _product("P5", "Holiday Gift Bag Set", "Home & Kitchen > Gift Wrap", amount="5.00", units=5),
                _product("P6", "Wireless Phone Charger", "Phones > Chargers", amount="5.00", units=9000),
                _product("P7", "Dog Toy", "Pets > Toys", amount="1.50", units=1),
                _product("S1", "Showcase Candle", "Home & Kitchen > Candles", amount="3.00", units=2000),
                _showcase("S1", "Showcase Candle", inventory="OUT_OF_STOCK"),
                _showcase("S2", "Showcase Healthy Item"),
                _showcase("S3", "Showcase Rejected Item", review="REJECTED", hidden=True),
                _showcase("S3", "Showcase Rejected Item", origin="LIVE", review="REJECTED", hidden=True),
                TikTokCreatorProductHistory(product_id="S1", snapshot_date=PREVIOUS, commission_rate=Decimal("0.20")),
                TikTokCreatorProductHistory(product_id="S1", snapshot_date=LATEST, commission_rate=Decimal("0.10")),
                TikTokCreatorProductHistory(product_id="S2", snapshot_date=PREVIOUS, commission_rate=Decimal("0.10")),
                TikTokCreatorProductHistory(product_id="S2", snapshot_date=LATEST, commission_rate=Decimal("0.10")),
                TikTokCreatorOrder(order_id="O1", status="PAID", created_at=NOW, commission_amount=Decimal("12.50"), currency="USD"),
            ]
        )
        await s.commit()


@pytest.mark.asyncio
async def test_plan_decides_each_product_and_summarizes(maker):
    await _seed(maker)
    async with maker() as s:
        body = await plan.build_plan(s, plan.PlanParams(), now=NOW)
    summary = body["summary"]
    assert (summary["products"], summary["promote"], summary["watch"], summary["skip"]) == (7, 1, 2, 4)  # S1 sale: ya está en la vitrina
    assert summary["skip_reasons"] == {plan.NO_INVENTORY: 1, plan.OVERLAP: 1, plan.LOW_COMMISSION: 1, plan.LOW_SCORE: 1}
    assert summary["promote_monthly_estimate"] == 40.0  # 4,00 x (6000/12) x 2 %
    assert (summary["showcase_products"], summary["showcase_issues"]) == (3, 2)
    assert (summary["earned_commission"], summary["earned_orders"], summary["earned_days"]) == (12.5, 1, plan.EARNED_DAYS)
    (best,) = body["items"]
    assert best["product_id"] == "P1" and best["action"] == "promote" and best["reasons"] == []
    assert best["estimated_monthly_commission"] == 40.0 and best["monthly_units"] == 500.0 and best["affinity_groups"]
    assert body["params"]["watch_score"] == plan.WATCH_SCORE and body["action"] == "promote"


@pytest.mark.asyncio
async def test_plan_lists_each_action_ranked_with_reasons_and_the_overlap(maker):
    await _seed(maker)
    async with maker() as s:
        watch = (await plan.build_plan(s, plan.PlanParams(), action="watch", now=NOW))["items"]
        skip = (await plan.build_plan(s, plan.PlanParams(), action="skip", now=NOW))["items"]
    by_id = {r["product_id"]: r for r in watch}
    assert set(by_id) == {"P5", "P6"}
    assert plan.UNPROVEN_DEMAND in by_id["P5"]["reasons"] and plan.NO_FIT in by_id["P6"]["reasons"]
    assert [r["estimated_monthly_commission"] for r in watch] == sorted((r["estimated_monthly_commission"] for r in watch), reverse=True)
    skipped = {r["product_id"]: r for r in skip}
    assert skipped["P3"]["reasons"] == [plan.OVERLAP] and skipped["P3"]["equivalent"]["title"] == "Lavender Scented Candle"
    assert skipped["P2"]["reasons"] == [plan.NO_INVENTORY] and skipped["P4"]["reasons"] == [plan.LOW_COMMISSION]
    assert {"S1", "S2", "S3"}.isdisjoint(skipped | by_id)  # lo que ya promovemos no se recomienda


@pytest.mark.asyncio
async def test_showcase_review_merges_rows_and_ranks_by_number_of_problems(maker):
    await _seed(maker)
    async with maker() as s:
        total, review = await plan.showcase_review(s)
    assert total == 3  # S3 aparece en vitrina y LIVE: cuenta una vez
    assert [r["product_id"] for r in review] == ["S1", "S3"] or [r["product_id"] for r in review] == ["S3", "S1"]
    by_id = {r["product_id"]: r for r in review}
    assert set(by_id) == {"S1", "S3"}  # S2, sano, no sale
    assert by_id["S3"]["issues"] == [plan.ISSUE_REJECTED, plan.ISSUE_HIDDEN]
    assert by_id["S1"]["issues"] == [plan.ISSUE_OUT_OF_STOCK, plan.ISSUE_COMMISSION_DROP] and by_id["S1"]["commission_drop_pct"] == 50.0
    assert [r["title"] for r in review] == sorted(r["title"] for r in review)  # mismo número de problemas: por título


@pytest.mark.asyncio
async def test_empty_database_gives_an_empty_plan(maker):
    async with maker() as s:
        body = await plan.build_plan(s, plan.PlanParams(), now=NOW)
        assert await plan.showcase_review(s) == (0, [])
    assert body["items"] == [] and body["showcase_review"] == []
    assert body["summary"]["products"] == 0 and body["summary"]["promote_monthly_estimate"] == 0


@pytest.mark.asyncio
async def test_commission_drop_needs_two_snapshots(maker):
    async with maker() as s:
        s.add_all([_showcase("S1", "Only one snapshot"), TikTokCreatorProductHistory(product_id="S1", snapshot_date=LATEST, commission_rate=Decimal("0.1"))])
        await s.commit()
        assert await plan.showcase_review(s) == (1, [])


# --- API ------------------------------------------------------------------------------------------------------


def _http(maker) -> httpx.AsyncClient:
    async def override():
        async with maker() as s:
            yield s

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = override
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_plan_endpoint_filters_paginates_and_validates(maker):
    await _seed(maker)
    async with _http(maker) as c:
        default = (await c.get("/api/tiktok-creator/plan")).json()
        assert default["summary"]["promote"] == 1 and [i["product_id"] for i in default["items"]] == ["P1"]
        watch = (await c.get("/api/tiktok-creator/plan?action=watch&limit=1&offset=1")).json()
        assert watch["total"] == 2 and len(watch["items"]) == 1 and watch["offset"] == 1
        strict = (await c.get("/api/tiktok-creator/plan?min_commission=5")).json()
        assert strict["summary"]["promote"] == 0  # P1 paga 4,00 < 5,00
        generous = (await c.get("/api/tiktok-creator/plan?share=0.1")).json()
        assert generous["summary"]["promote_monthly_estimate"] == 200.0 and generous["params"]["share"] == 0.1
        for bad in ("action=nope", "share=0", "share=0.9", "min_score=101", "min_units=-1", "limit=0", "limit=999", "offset=-1"):
            assert (await c.get(f"/api/tiktok-creator/plan?{bad}")).status_code == 422, bad


@pytest.mark.asyncio
async def test_plan_endpoint_works_on_an_empty_database(maker):
    async with _http(maker) as c:
        response = await c.get("/api/tiktok-creator/plan")
    assert response.status_code == 200 and response.json()["total"] == 0


# --- alerta de vitrina ----------------------------------------------------------------------------------------


REVIEW = [
    {"product_id": "S3", "title": "Rejected Item", "issues": [plan.ISSUE_REJECTED, plan.ISSUE_HIDDEN], "commission_drop_pct": None},
    {"product_id": "S1", "title": None, "issues": [plan.ISSUE_OUT_OF_STOCK, plan.ISSUE_COMMISSION_DROP], "commission_drop_pct": 50.0},
]


def test_showcase_alert_in_both_languages():
    (es,) = affiliate_alerts_from(REVIEW)
    assert es["id"] == "affiliate:showcase" and es["category"] == "affiliate" and es["severity"] == "warning"
    assert es["title"].startswith("2 productos de tu vitrina")
    assert "Rejected Item (rechazado por TikTok, oculto)" in es["detail"] and "S1 (sin inventario, comisión −50 %)" in es["detail"]
    (en,) = affiliate_alerts_from(REVIEW, "en")
    assert en["title"] == "2 products in your affiliate showcase need review"
    assert "Rejected Item (rejected by TikTok, hidden)" in en["detail"] and "S1 (out of stock, commission −50 %)" in en["detail"]
    assert "vitrina" not in en["title"] + en["detail"] and "Plan de afiliados" not in en["detail"]
    assert affiliate_alerts_from([]) == []


def test_showcase_alert_cuts_long_lists_and_long_titles():
    many = [{"product_id": f"S{i}", "title": "T" * 80, "issues": [plan.ISSUE_HIDDEN], "commission_drop_pct": None} for i in range(9)]
    (alert,) = affiliate_alerts_from(many)
    assert alert["detail"].count("T" * 40) == 6 and "T" * 41 not in alert["detail"] and "y 3 más" in alert["detail"]


@pytest.mark.asyncio
async def test_showcase_alert_flows_into_build_alerts(env):  # noqa: F811
    _client, env_maker = env
    await _seed(env_maker)
    async with env_maker() as s:
        es = [a for a in (await build_alerts(s))["alerts"] if a["id"].startswith("affiliate:")]
        en = [a for a in (await build_alerts(s, lang="en"))["alerts"] if a["id"].startswith("affiliate:")]
    assert [a["id"] for a in es] == [a["id"] for a in en] == ["affiliate:showcase"]
    assert "2 products in your affiliate showcase" in en[0]["title"]
