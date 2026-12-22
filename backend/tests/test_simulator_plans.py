"""Comparador de planes de precio: cada plan con su lote y precio, veredicto, curvas, distribución y endpoint (ES/EN)."""

from __future__ import annotations

from datetime import date

import pytest

from app.inventory_simulator import SimParams
from app.inventory_simulator_plans import (
    HIST_BINS,
    MAX_PLANS,
    apply_plan,
    compare,
)
from tests.test_inventory_simulator import (  # noqa: F401
    _client,
    calibrated,
    maker,
    params,
)

START = "2027-09-01"
URL = "/api/inventory-simulator/compare-plans"


def plan(units, price=None, **kw):
    return {"name": f"P{units}", "units": units, "price": price, **kw}


def run(plans, **kw):
    cal = calibrated()
    return compare(cal, params(cal, **kw), plans), cal


def test_each_plan_uses_its_own_lot_price_and_ads_over_the_common_assumptions():
    cal = calibrated()
    base = params(cal, unit_cost=8.0, ads_budget=100.0)
    q = apply_plan(base, plan(900, 55.0, ads_budget=250.0))
    assert (q.units, q.price, q.ads_budget) == (900, 55.0, 250.0)
    assert q.unit_cost == 8.0 and q.fee_rate == base.fee_rate and q.start == base.start
    same = apply_plan(base, plan(900))
    assert same.price == base.price and same.ads_budget == 100.0
    assert not same.detail


def test_a_plan_price_plan_replaces_the_common_one():
    cal = calibrated()
    base = params(cal, price_plan=[(date(2027, 11, 1), 10.0)])
    q = apply_plan(base, plan(300, price_plan=[(date(2027, 11, 20), 30.0)]))
    assert q.price_plan == [(date(2027, 11, 20), 30.0)]
    assert apply_plan(base, plan(300)).price_plan == []


def test_result_shape_curves_and_histogram_are_consistent():
    out, _ = run([plan(300), plan(900), plan(2500)])
    assert [p["index"] for p in out["plans"]] == [0, 1, 2]
    assert [p["units"] for p in out["plans"]] == [300, 900, 2500]
    for i in range(3):
        sold = [c["sold"][i] for c in out["curve"]]
        assert sold == sorted(sold)  # acumulado: nunca baja
        assert max(sold) <= out["plans"][i]["units"] + 1e-9
    h = out["histogram"]
    assert len(h["edges"]) == HIST_BINS + 1 and len(h["share"]) == 3
    assert all(sum(row) == pytest.approx(1.0) for row in h["share"])
    for p in out["plans"]:
        assert p["profit"]["p10"] <= p["profit"]["p50"] <= p["profit"]["p90"]
        assert 0 <= p["p_sold_deadline"] <= p["p_sold_out"] <= 1


def test_an_oversized_lot_leaves_stock_and_ties_up_capital():
    out, _ = run([plan(200), plan(8000)])
    small, big = out["plans"]
    assert big["capital"] > small["capital"]
    assert big["leftover"] > small["leftover"]
    assert big["p_sold_deadline"] < small["p_sold_deadline"]
    assert big["profit"]["mean"] < small["profit"]["mean"]
    assert out["verdict"]["winner"] == 0 and out["verdict"]["clear"]


def test_a_higher_price_sells_fewer_units_of_the_same_lot():
    cal = calibrated()
    ref = cal["price_ref"]
    out = compare(cal, params(cal), [plan(8000, ref), plan(8000, ref * 1.5)])
    a, b = out["plans"]
    assert b["units_sold"] < a["units_sold"]
    assert b["price"] == pytest.approx(ref * 1.5)


def test_identical_plans_tie_and_are_not_a_clear_win():
    out, _ = run([plan(300), plan(300)])
    v = out["verdict"]
    assert not v["clear"] and v["margin"] == pytest.approx(0)
    assert out["plans"][1]["vs_first"]["profit_mean"] == pytest.approx(0)
    assert "vs_first" not in out["plans"][0]


def test_vs_first_is_the_difference_against_the_first_plan():
    out, _ = run([plan(300), plan(600)])
    a, b = out["plans"]
    d = b["vs_first"]
    assert d["profit_mean"] == pytest.approx(b["profit"]["mean"] - a["profit"]["mean"])
    assert d["capital"] == pytest.approx(b["capital"] - a["capital"])


def test_verdict_names_the_best_by_mean_and_by_bad_scenario():
    out, _ = run([plan(200), plan(400), plan(1200)])
    means = [p["profit"]["mean"] for p in out["plans"]]
    p10s = [p["profit"]["p10"] for p in out["plans"]]
    v = out["verdict"]
    assert v["winner"] == means.index(max(means)) == out["best"]["profit_mean"]
    assert v["safest"] == p10s.index(max(p10s)) == out["best"]["profit_p10"]
    assert v["agree"] == (v["winner"] == v["safest"])


def test_same_input_gives_the_same_comparison():
    a, _ = run([plan(300), plan(700, 50.0)])
    b, _ = run([plan(300), plan(700, 50.0)])
    assert a == b


def test_the_comparison_does_not_modify_the_common_assumptions():
    cal = calibrated()
    base = params(cal)
    before = (base.units, base.price, list(base.price_plan))
    compare(cal, base, [plan(300), plan(900)])
    assert (base.units, base.price, list(base.price_plan)) == before
    assert isinstance(base, SimParams)


# ---------------------------------------------------------------------------------------------- endpoint
def body(**kw):
    return {
        "sku": "XMAS-1",
        "start": START,
        "n_sims": 200,
        "plans": [
            {"name": "A", "units": 300},
            {"name": "B", "units": 600, "price": 50},
        ],
        **kw,
    }


@pytest.mark.asyncio
async def test_endpoint_compares_the_mix_and_a_single_channel(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.post(URL, json=body())
        one = await c.post(URL, json=body(channel="amazon"))
        none = await c.post(URL, json=body(channel="walmart"))
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert [p["name"] for p in d["plans"]] == ["A", "B"] and d["channel"] is None
    assert one.status_code == 200 and one.json()["channel"] == "amazon"
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_rejects_the_channel_sum_in_both_languages(maker):  # noqa: F811
    async with _client(maker) as c:
        es = await c.post(URL, json=body(channel="ALL"))
        en = await c.post(
            URL, json=body(channel="ALL"), headers={"Accept-Language": "en"}
        )
    assert es.status_code == en.status_code == 422
    assert "mezcla de canales" in es.json()["detail"]
    assert "channel mix" in en.json()["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [1, MAX_PLANS + 1])
async def test_endpoint_needs_between_two_and_the_maximum_plans(maker, count):  # noqa: F811
    plans = [{"units": 100 + i} for i in range(count)]
    async with _client(maker) as c:
        r = await c.post(URL, json=body(plans=plans))
    assert r.status_code == 422
