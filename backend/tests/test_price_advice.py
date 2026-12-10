"""Recomendaciones de precio: reglas con números a mano y el endpoint de punta a punta."""

from __future__ import annotations

import pytest
from test_planner import _seed, env  # noqa: F401  (fixture `env` y datos de ejemplo compartidos)

from app.price_advice import advise, build_advice


def _price(**kw) -> dict:
    # Costo+envío+publicidad 10, comisión 15 %, sin reembolsos ni promoción: piso de equilibrio = 10 / 0.85.
    base = {
        "channel": "amazon", "sku": "TOR-003", "product_name": "Prensa", "status": "ok", "units": 30,
        "list_price": 20.0, "realized_price": 20.0, "promo_rate": 0.0, "fee_rate": 0.15, "refund_rate": 0.0,
        "break_even_price": 10 / 0.85, "target_price": 10 / 0.7, "suggested_list_price": 10 / 0.7,
        "unit_profit": 7.0, "margin": 0.35,
    }
    return {**base, **kw}


def _plan(network_days=30.0, supply_total=300, daily_units=10.0, daily_amazon=10.0) -> dict:
    return {
        "sku": "TOR-003", "network_days": network_days, "supply_total": supply_total, "daily_units": daily_units,
        "daily_by_channel": {"amazon": daily_amazon, "tiktok_shop": 0.0, "walmart": 0.0},
    }


KW = {"low_days": 14, "high_days": 60, "step": 0.05}


def test_price_below_the_floor_is_raised_to_it_regardless_of_stock():
    p = _price(status="loss", realized_price=9.0, list_price=9.0, suggested_list_price=14.0)
    r = advise(p, _plan(network_days=90, supply_total=900), **KW)
    assert r["action"] == "raise_to_floor" and r["suggested_list_price"] == pytest.approx(14.0)


def test_low_stock_raises_one_step_and_projects_the_margin():
    r = advise(_price(), _plan(network_days=9.0, supply_total=90), **KW)
    assert r["action"] == "raise" and r["suggested_list_price"] == pytest.approx(21.0)
    # Con lista 21: utilidad = 21 × 0.85 − 10 = 7.85; margen = 7.85 / 21.
    assert r["projected"]["unit_profit"] == pytest.approx(7.85) and r["projected"]["margin"] == pytest.approx(7.85 / 21)


def test_excess_stock_lowers_one_step_but_never_below_the_floor():
    r = advise(_price(), _plan(supply_total=900), **KW)
    assert r["action"] == "lower" and r["suggested_list_price"] == pytest.approx(19.0)
    near_floor = _price(list_price=14.5, realized_price=14.5, suggested_list_price=14.3)
    r = advise(near_floor, _plan(supply_total=900), **KW)
    assert r["action"] == "lower" and r["suggested_list_price"] == pytest.approx(14.3)  # tope: el piso, no un 5 %
    at_floor = _price(list_price=14.3, realized_price=14.3, suggested_list_price=14.3)
    assert advise(at_floor, _plan(supply_total=900), **KW)["action"] == "hold_at_floor"


def test_nothing_to_do_without_signal_or_data():
    assert advise(_price(), _plan(), **KW) is None  # 30 días de stock: ni poco ni mucho
    assert advise(_price(), _plan(daily_amazon=0.0), **KW) is None  # el canal no vende: no hay señal de stock
    assert advise(_price(), None, **KW) is None  # el SKU no está en el plan
    assert advise(_price(status="no_cost"), _plan(network_days=3.0), **KW) is None
    assert advise(_price(status="insufficient"), _plan(network_days=3.0), **KW) is None


def test_build_advice_orders_by_urgency_and_counts_skipped():
    prices = {
        "target_margin": 0.15,
        "rows": [
            _price(sku="B", status="no_cost"),
            _price(sku="A", status="loss", realized_price=9.0, list_price=9.0, suggested_list_price=14.0),
            _price(sku="C"),
        ],
    }
    plan = {
        "snapshots": {},
        "rows": [
            {**_plan(network_days=5.0, supply_total=50), "sku": "C", "sellable": 50},
            {**_plan(), "sku": "A", "sellable": 300},
        ],
    }
    out = build_advice(prices, plan)
    assert [r["sku"] for r in out["rows"]] == ["A", "C"]
    assert out["summary"] == {"rows": 2, "raise_to_floor": 1, "raise": 1, "lower": 0, "hold_at_floor": 0, "skipped": 1}
    assert out["has_plan_data"] is True and out["params"]["step"] == 0.05


@pytest.mark.asyncio
async def test_advice_endpoint_returns_the_report(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    res = await client.get("/api/pricing/advice")
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"params", "has_plan_data", "summary", "rows"}
    assert body["params"] == {"margin_floor": 0.15, "low_days": 14, "high_days": 60, "step": 0.05}
    assert (await client.get("/api/pricing/advice?step=0.9")).status_code == 422
