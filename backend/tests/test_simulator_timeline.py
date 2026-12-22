"""Línea de tiempo de inventario por SKU: llegadas, stock por día, quiebres, ventanas y lo perdido."""

from __future__ import annotations

import itertools
from datetime import date, timedelta

import pytest

import app.inventory_simulator as sim
import app.inventory_simulator_supply as supply
from app.inventory_simulator_timeline import (
    daily_timeline,
    timeline_plan,
    windows,
)
from tests.test_inventory_simulator import _client, calibrated, maker, params  # noqa: F401

START = date(2027, 9, 1)


def _setup(units=200, **kw):
    cal = calibrated()
    p = params(cal, units=units, n_sims=300, **kw)
    return cal, p


def row(day, p_out, lost=1.0, money=10.0):
    return {"date": day, "p_out": p_out, "lost_mean": lost, "lost_revenue_mean": money}


# ------------------------------------------------------------------------------------------------ ventanas
def test_windows_groups_consecutive_days_at_or_above_the_threshold():
    rows = [row("a", 0.1), row("b", 0.5), row("c", 0.9), row("d", 0.2), row("e", 0.7)]
    out = windows(rows)
    assert [(w["start"], w["end"], w["days"]) for w in out] == [
        ("b", "c", 2),
        ("e", "e", 1),
    ]
    assert out[0]["lost_units"] == 2.0 and out[0]["lost_revenue"] == 20.0
    assert windows([row("a", 0.1)]) == []
    assert windows([]) == []


# ------------------------------------------------------------------------------------------------- por día
def test_timeline_rows_cover_the_horizon_and_match_the_staged_engine():
    cal, p = _setup(units=150)
    plan = [(START + timedelta(days=60), 200)]
    out = timeline_plan(cal, p, plan)
    q = supply._sims(p, supply.STAGED_SIMS, supply.MULTI_STAGED_SIMS)
    assert len(out["rows"]) == len(sim.horizon_days(q))
    # mismas trayectorias y mismo plan: lo perdido coincide con el plan escalonado
    staged = supply.staged_plan(cal, p, plan)["staged"]
    assert out["summary"]["lost_units"]["mean"] == pytest.approx(
        staged["lost_demand"]["mean"], rel=1e-6
    )
    assert out["summary"]["p_stockout"] == pytest.approx(staged["p_stockout"], abs=1e-9)
    assert sum(r["lost_mean"] for r in out["rows"]) == pytest.approx(
        out["summary"]["lost_units"]["mean"], rel=1e-6
    )
    assert sum(r["sold_mean"] for r in out["rows"]) == pytest.approx(
        staged["units_sold"]["mean"], rel=1e-6
    )


def test_arrivals_land_on_their_day_with_the_supplier_delay():
    cal, p = _setup(units=150)
    when = START + timedelta(days=40)
    out = timeline_plan(cal, p, [(when, 90)], delay_days=10, initial_delay_days=5)
    by_date = {r["date"]: r["arrivals"] for r in out["rows"]}
    assert by_date[(START + timedelta(days=5)).isoformat()] == 150
    assert by_date[(when + timedelta(days=10)).isoformat()] == 90
    assert (
        sum(by_date.values())
        == out["summary"]["units"]
        == out["params"]["total_units"]
        == 240
    )
    assert [lot["units"] for lot in out["lots"]] == [150, 90]


def test_stock_only_grows_on_arrival_days_and_the_range_is_ordered():
    cal, p = _setup(units=300)
    out = timeline_plan(cal, p, [(START + timedelta(days=30), 200)])
    rows = out["rows"]
    for prev, cur in itertools.pairwise(rows):
        assert cur["inv_p50"] <= prev["inv_p50"] + cur["arrivals"] + 1e-6
        assert cur["inv_p10"] <= cur["inv_p50"] <= cur["inv_p90"]
        assert 0.0 <= cur["p_out"] <= 1.0


# ---------------------------------------------------------------------------------------------- quiebre
def test_a_restock_before_the_gap_cuts_the_loss():
    cal, p = _setup(units=60)
    alone = timeline_plan(cal, p, [])
    topped = timeline_plan(cal, p, [(START + timedelta(days=20), 600)])
    assert (
        alone["summary"]["lost_units"]["mean"] > topped["summary"]["lost_units"]["mean"]
    )
    assert (
        alone["summary"]["lost_revenue"]["mean"]
        > topped["summary"]["lost_revenue"]["mean"]
    )
    assert alone["summary"]["windows"], (
        "con poco lote debe haber al menos una ventana de quiebre"
    )
    first = alone["summary"]["windows"][0]
    assert (
        first["days"] >= 1
        and first["lost_units"] > 0
        and first["start"] <= first["end"]
    )
    fo = alone["summary"]["first_stockout"]
    assert fo["p10"] <= fo["p50"] <= fo["p90"]


def test_a_huge_lot_never_runs_out():
    cal, p = _setup(units=10_000_000)
    out = timeline_plan(cal, p, [])
    s = out["summary"]
    assert s["p_stockout"] == 0 and s["first_stockout"] is None and s["windows"] == []
    assert (
        s["lost_units"]["mean"] == 0
        and s["lost_revenue"]["mean"] == 0
        and s["days_out"]["mean"] == 0
    )
    assert all(r["p_out"] == 0 and r["lost_mean"] == 0 for r in out["rows"])


def test_lost_money_is_positive_on_lost_days_and_zero_otherwise():
    cal, p = _setup(units=40)
    out = timeline_plan(cal, p, [])
    lost_days = [r for r in out["rows"] if r["lost_mean"] > 0]
    assert lost_days
    assert all(r["lost_revenue_mean"] > 0 for r in lost_days)
    assert all(r["lost_revenue_mean"] == 0 for r in out["rows"] if r["lost_mean"] == 0)


# ---------------------------------------------------------------------------------------------- eventos
def test_markers_include_fixed_dates_and_the_configured_events():
    cal = calibrated()
    p = sim.params_to_sim(
        cal,
        {
            "units": 200,
            "start": START.isoformat(),
            "n_sims": 100,
            "events": [
                {
                    "name": "Promo",
                    "start": "2027-11-20",
                    "end": "2027-11-25",
                    "lift": 1.5,
                }
            ],
        },
    )
    out = timeline_plan(cal, p, [])
    custom = [e for e in out["events"] if e["key"] == "custom"]
    assert custom == [
        {"date": "2027-11-20", "key": "custom", "name": "Promo", "end": "2027-11-25"}
    ]
    assert any(e["key"] != "custom" for e in out["events"])
    assert out["configured_events"][0]["name"] == "Promo"


def test_daily_timeline_clamps_out_of_range_arrival_days():
    cal, p = _setup(units=100)
    run = sim._run(cal, p, cal["price_ref"])
    out = daily_timeline(run, p, [(-5, 100), (10_000, 50)], date(2027, 12, 31))
    assert out["rows"][0]["arrivals"] == 100 and out["rows"][-1]["arrivals"] == 50


# ---------------------------------------------------------------------------------------------- endpoint
@pytest.mark.asyncio
async def test_timeline_endpoint_ok_validation_and_unknown_sku(maker):  # noqa: F811
    base = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        ok = await c.post(
            "/api/inventory-simulator/timeline",
            json={**base, "restocks": [{"day": "2027-11-01", "units": 200}]},
        )
        assert ok.status_code == 200, ok.text
        d = ok.json()
        assert d["scope"] == "XMAS-1" and d["rows"] and d["summary"]["units"] == 500
        assert {
            "arrivals",
            "inv_p50",
            "p_out",
            "lost_mean",
            "lost_revenue_mean",
        } <= set(d["rows"][0])
        too_many = await c.post(
            "/api/inventory-simulator/timeline",
            json={**base, "restocks": [{"day": "2027-11-01", "units": 1}] * 7},
        )
        assert too_many.status_code == 422
        missing = await c.post(
            "/api/inventory-simulator/timeline", json={**base, "sku": "NOPE"}
        )
        assert missing.status_code == 404
