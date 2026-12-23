"""100 casos extremos: casos, retraso de entrega, puntos de quiebre, lote robusto y endpoint (ES/EN)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator_extremes import (
    CASES,
    DELAY_MAX,
    LEVERS,
    STALL_BELOW,
    _breaks,
    _crossing,
    _delayed,
    build,
    run_cases,
)
from tests.test_inventory_simulator import (  # noqa: F401
    _client,
    calibrated,
    maker,
    params,
)

URL = "/api/inventory-simulator/extreme-cases"


@pytest.fixture(scope="module")
def out():
    cal = calibrated()
    return run_cases(cal, params(cal, units=600, n_sims=200, ads_budget=150.0))


# ----------------------------------------------------------------------------------------------- retraso
def small_run():
    days = [date(2027, 9, 1) + timedelta(days=i) for i in range(5)]
    return {
        "days": days,
        "cums": [[0.0, 10.0, 20.0, 30.0, 40.0, 50.0]],
        "vals": [[0.0, 100.0, 200.0, 300.0, 400.0, 500.0]],
        "share": [0, 0.2, 0.4, 0.6, 0.8, 1.0],
    }


def test_a_delay_removes_the_demand_of_the_days_before_arrival_and_keeps_the_ads():
    r = small_run()
    d = _delayed(r, 2)
    assert d["cums"][0] == [0.0, 0.0, 0.0, 10.0, 20.0, 30.0]
    assert d["vals"][0] == [0.0, 0.0, 0.0, 100.0, 200.0, 300.0]
    assert d["share"] == r["share"]
    assert r["cums"][0][-1] == 50.0  # no modifica la entrada


def test_no_delay_returns_the_same_run_and_a_huge_delay_is_capped():
    r = small_run()
    assert _delayed(r, 0) is r
    assert _delayed(r, 999)["cums"][0][-1] == 10.0  # solo queda el último día


def test_breaks_say_loss_and_stall():
    ok = {"profit_mean": 5.0, "p_sold_deadline": 0.9}
    assert _breaks(ok) == []
    assert _breaks({**ok, "profit_mean": -1.0}) == ["loss"]
    assert _breaks({**ok, "p_sold_deadline": STALL_BELOW - 0.01}) == ["stall"]
    assert _breaks({"profit_mean": -1.0, "p_sold_deadline": 0.0}) == ["loss", "stall"]


def test_crossing_interpolates_the_value_where_the_key_changes_sign():
    pts = [{"value": v, "k": k} for v, k in ((0, -4.0), (1, -2.0), (2, 2.0), (3, 6.0))]
    assert _crossing(pts, 1, 1, "k", 0.0) == pytest.approx(1.5)
    assert _crossing(pts, 2, -1, "k", 0.0) == pytest.approx(1.5)
    assert _crossing(pts, 2, 1, "k", 0.0) is None
    assert _crossing(pts, 0, -1, "k", 0.0) is None


# ----------------------------------------------------------------------------------------------- los casos
def test_there_are_100_cases_with_unique_ids_and_the_base_first():
    cal = calibrated()
    cases = build(params(cal, units=600, n_sims=200), CASES, 7)
    assert len(cases) == CASES and [c["id"] for c in cases] == list(range(1, CASES + 1))
    assert cases[0]["kind"] == "baseline" and cases[0]["values"]["delay"] == 0
    assert any(
        c["param"] == "delay" and c["values"]["delay"] == DELAY_MAX for c in cases
    )
    assert {c["kind"] for c in cases} >= {
        "baseline",
        "single",
        "collapse",
        "boom",
        "mixed",
    }


def test_every_case_carries_a_delay_within_its_range_and_some_have_one():
    cal = calibrated()
    cases = build(params(cal, units=600, n_sims=200), CASES, 7)
    delays = [c["values"]["delay"] for c in cases]
    assert all(0 <= d <= DELAY_MAX for d in delays)
    assert sum(1 for d in delays if d > 0) >= 10
    assert all(0.0 <= c["severity"]["delay"] <= 1.0 for c in cases)
    storm = next(c for c in cases if c["kind"] == "collapse")
    assert storm["values"]["delay"] > 0


def test_the_cases_are_repeatable_for_a_seed_and_differ_with_another():
    cal = calibrated()
    p = params(cal, units=600, n_sims=200)
    assert build(p, CASES, 7) == build(p, CASES, 7)
    assert build(p, CASES, 7) != build(p, CASES, 8)


# ----------------------------------------------------------------------------------------------- el resultado
def test_the_summary_counts_add_up(out):
    s = out["summary"]
    n = out["n_cases"]
    assert n == CASES == len(out["cases"])
    assert s["n_broken"] == sum(1 for c in out["cases"] if c["breaks"])
    assert s["n_losing"] == sum(1 for c in out["cases"] if "loss" in c["breaks"])
    assert s["n_stalled"] == sum(1 for c in out["cases"] if "stall" in c["breaks"])
    assert s["share_broken"] == pytest.approx(s["n_broken"] / n)
    assert s["share_holding"] == pytest.approx(1 - s["share_broken"])
    assert (
        max(s["n_losing"], s["n_stalled"])
        <= s["n_broken"]
        <= s["n_losing"] + s["n_stalled"]
    )


def test_profit_quantiles_are_ordered_and_worst_and_best_match_the_cases(out):
    p = out["summary"]["profit"]
    ordered = [p[k] for k in ("worst", "p5", "p25", "p50", "p75", "p95", "best")]
    assert ordered == sorted(ordered)
    by_id = {c["id"]: c for c in out["cases"]}
    assert by_id[out["summary"]["worst_case"]]["metrics"]["profit_mean"] == p["worst"]
    assert by_id[out["summary"]["best_case"]]["metrics"]["profit_mean"] == p["best"]


def test_the_base_case_is_the_plan_without_changes(out):
    base = out["cases"][0]
    assert base["kind"] == "baseline"
    assert base["metrics"]["units"] == 600


def test_drivers_are_sorted_by_strength_and_higher_costs_push_profit_down(out):
    d = out["drivers"]
    strengths = [abs(x["corr"]) for x in d]
    assert strengths == sorted(strengths, reverse=True)
    assert {x["param"] for x in d} <= set(LEVERS)
    assert next(x for x in d if x["param"] == "cost")["corr"] < 0


def test_every_lever_has_a_sweep_around_its_base_value(out):
    assert [b["param"] for b in out["breakpoints"]] == list(LEVERS)
    for b in out["breakpoints"]:
        assert len(b["points"]) == 5
        assert b["min"] <= b["base"] <= b["max"]
        mid = next(p for p in b["points"] if p["severity"] == 0.0)
        assert mid["value"] == b["base"]
    delay = out["breakpoints"][-1]
    assert delay["min"] == 0 and delay["max"] == DELAY_MAX
    assert delay["loss_low"] is None and delay["stall_low"] is None


def test_a_break_point_lies_between_the_base_and_the_extreme(out):
    for b in out["breakpoints"]:
        for key, side in (
            ("loss_low", "min"),
            ("loss_high", "max"),
            ("stall_low", "min"),
            ("stall_high", "max"),
        ):
            v = b[key]
            if v is not None:
                lo, hi = sorted((b["base"], b[side]))
                assert lo - 1e-9 <= v <= hi + 1e-9


def test_the_lot_table_covers_the_plan_and_the_robust_lots_exist(out):
    sizes = [s["units"] for s in out["by_size"]]
    assert 600 in sizes and sum(1 for s in out["by_size"] if s["current"]) == 1
    assert out["robust"]["max_p10_units"] in sizes
    assert out["robust"]["min_broken_units"] in sizes
    for s in out["by_size"]:
        assert 0 <= s["share_losing"] <= s["share_broken"] <= 1
        assert s["profit_worst"] <= s["profit_p10"]


def test_ranges_and_neutral_values_include_the_delay(out):
    assert out["ranges"]["delay"] == [0, DELAY_MAX]
    assert out["neutral"]["delay"] == 0
    assert set(out["neutral"]) == set(out["ranges"])


def test_a_bigger_delay_never_helps_the_plan(out):
    profits = [p["profit_mean"] for p in out["breakpoints"][-1]["points"]]
    assert profits[0] >= profits[-1]


def test_it_is_repeatable():
    cal = calibrated()
    p = params(cal, units=600, n_sims=200)
    assert run_cases(cal, p, 40) == run_cases(cal, p, 40)


# ---------------------------------------------------------------------------------------------- endpoint
BODY = {
    "sku": "XMAS-1",
    "start": "2027-09-01",
    "units": 600,
    "n_sims": 200,
    "cases": 30,
}


@pytest.mark.asyncio
async def test_endpoint_returns_the_cases_for_the_mix_and_a_channel(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.post(URL, json=BODY)
        one = await c.post(URL, json={**BODY, "channel": "amazon"})
        none = await c.post(URL, json={**BODY, "channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert d["channel"] is None and d["n_cases"] == 30 and d["breakpoints"]
    assert one.status_code == 200 and one.json()["channel"] == "amazon"
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_rejects_the_channel_sum_in_both_languages(maker):  # noqa: F811
    async with _client(maker) as c:
        es = await c.post(URL, json={**BODY, "channel": "ALL"})
        en = await c.post(
            URL, json={**BODY, "channel": "ALL"}, headers={"Accept-Language": "en"}
        )
    assert es.status_code == en.status_code == 422
    assert "mezcla de canales" in es.json()["detail"]
    assert "channel mix" in en.json()["detail"]


@pytest.mark.asyncio
async def test_endpoint_validates_the_number_of_cases(maker):  # noqa: F811
    async with _client(maker) as c:
        few = await c.post(URL, json={**BODY, "cases": 5})
        many = await c.post(URL, json={**BODY, "cases": 500})
    assert few.status_code == many.status_code == 422
