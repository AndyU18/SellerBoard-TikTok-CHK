"""Oportunidades de Walmart por SKU: montos semanales, tipos y orden (funciones puras)."""

from __future__ import annotations

import pytest

from app.walmart_opportunities import AT_RISK, LEAKING, build_rows, issues_for

ITEM = {
    "product_name": "Widget",
    "publish_status": "PUBLISHED",
    "lifecycle_status": "ACTIVE",
    "buybox_eligible": True,
    "price": 20.0,
    "buybox_price": 20.0,
    "rating": 4.6,
}


def codes(issues):
    return {i["code"] for i in issues}


def test_healthy_sku_has_no_issues():
    out = issues_for(
        units_week=10,
        profit_week=50,
        item=ITEM,
        wfs={"avail": 80, "cover_days": 56},
        floor=None,
    )
    assert out == []


def test_out_of_stock_leaks_the_weekly_profit():
    out = issues_for(
        units_week=10,
        profit_week=50,
        item=ITEM,
        wfs={"avail": 0, "cover_days": None},
        floor=None,
    )
    assert out == [{"code": "out_of_stock", "kind": LEAKING, "amount": 50.0}]


def test_low_stock_is_a_share_of_the_profit_and_at_risk():
    out = issues_for(
        units_week=10,
        profit_week=70,
        item=ITEM,
        wfs={"avail": 20, "cover_days": 7.0},
        floor=None,
    )
    assert out[0]["code"] == "low_stock" and out[0]["kind"] == AT_RISK
    assert out[0]["amount"] == pytest.approx(35.0)  # 7 de 14 días sin cubrir


def test_selling_below_the_floor_leaks_gap_times_units():
    floor = {"status": "below", "min_price": 12.0, "realized_price": 10.5}
    out = issues_for(units_week=8, profit_week=-4, item=None, wfs=None, floor=floor)
    assert out == [{"code": "below_floor", "kind": LEAKING, "amount": 12.0, "gap": 1.5}]


def test_negative_profit_is_not_counted_as_lost_by_stockout():
    out = issues_for(
        units_week=5,
        profit_week=-30,
        item=None,
        wfs={"avail": 0, "cover_days": None},
        floor=None,
    )
    assert out[0]["amount"] == 0.0


def test_listing_problems_are_at_risk_and_exclusive_where_they_should_be():
    base = {"units_week": 10, "profit_week": 40, "wfs": None, "floor": None}
    assert codes(issues_for(item={**ITEM, "buybox_eligible": False}, **base)) == {
        "no_buybox"
    }
    assert codes(issues_for(item={**ITEM, "buybox_price": 17.0}, **base)) == {
        "buybox_cheaper"
    }
    assert codes(
        issues_for(item={**ITEM, "publish_status": "UNPUBLISHED"}, **base)
    ) == {"unpublished"}
    assert codes(issues_for(item={**ITEM, "rating": 3.4}, **base)) == {"low_rating"}
    # un ítem retirado a propósito no es un problema
    retired = {**ITEM, "publish_status": "UNPUBLISHED", "lifecycle_status": "RETIRED"}
    assert issues_for(item=retired, **base) == []


def test_slow_sellers_are_ignored():
    assert (
        issues_for(
            units_week=0.2,
            profit_week=3,
            item={**ITEM, "rating": 2.0},
            wfs=None,
            floor=None,
        )
        == []
    )


def test_rows_rank_leaks_first_and_do_not_double_count_risk():
    sales = {
        "A": {"units": 30, "profit": 150},
        "B": {"units": 30, "profit": 600},
        "C": {"units": 30, "profit": 90},
    }
    items = {
        "A": {**ITEM, "rating": 3.0, "buybox_eligible": False},
        "B": {**ITEM, "buybox_eligible": False},
        "C": ITEM,
    }
    wfs = {"C": {"avail": 0, "cover_days": None}}
    rows = build_rows(sales, items, wfs, {}, days=30)
    assert [r["sku"] for r in rows] == [
        "C",
        "B",
        "A",
    ]  # C pierde dinero hoy; luego mayor riesgo
    a = rows[2]
    assert a["at_risk_week"] == pytest.approx(
        35.0
    )  # 150/30*7: sin buybox y calificación baja cuentan una vez
    assert len(a["issues"]) == 2
    assert rows[0]["leaking_week"] == pytest.approx(21.0)


def test_out_of_stock_does_not_also_count_as_risk():
    sales = {"A": {"units": 30, "profit": 150}}
    items = {"A": {**ITEM, "rating": 3.0}}
    rows = build_rows(sales, items, {"A": {"avail": 0, "cover_days": None}}, {}, days=30)
    assert rows[0]["leaking_week"] == pytest.approx(35.0) and rows[0]["at_risk_week"] == 0.0
    assert {i["code"] for i in rows[0]["issues"]} == {"out_of_stock", "low_rating"}
