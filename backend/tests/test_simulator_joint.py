"""Punto óptimo conjunto de precio, anuncios y lote: búsqueda, restricciones, cortes, mapas, frontera y endpoint (ES/EN)."""

from __future__ import annotations

import pytest

from app.inventory_simulator_joint import (
    ADS_STEPS,
    FRONTIER_MAX,
    OBJECTIVES,
    PRICE_STEPS,
    TOP_N,
    _pareto,
    _score,
    _z,
    search,
)
from tests.test_inventory_simulator import (  # noqa: F401
    _client,
    calibrated,
    maker,
    params,
)

URL = "/api/inventory-simulator/optimal-point"


def run(**kw):
    objective = kw.pop("objective", "mean")
    limits = {
        k: kw.pop(k) for k in ("max_p_loss", "min_p_deadline", "max_capital") if k in kw
    }
    cal = calibrated()
    kw.setdefault("units", 600)
    kw.setdefault("n_sims", 200)
    kw.setdefault("ads_budget", 150.0)
    return search(cal, params(cal, **kw), objective=objective, **limits)


@pytest.fixture(scope="module")
def mean_out():
    return run()


def cell(mean, p10, se=1.0, roi=0.5, **kw):
    return {
        "profit_mean": mean,
        "profit_p10": p10,
        "profit_se": se,
        "roi": roi,
        "p_loss": 0.0,
        "p_sold_deadline": 1.0,
        "capital": 100.0,
        **kw,
    }


# ----------------------------------------------------------------------------------------------- helpers puros
def test_score_picks_the_criterion_and_a_missing_roi_never_wins():
    c = cell(100.0, 40.0, roi=0.25)
    assert _score(c, "mean") == 100.0 and _score(c, "p10") == 40.0
    assert _score(c, "roi") == 0.25
    assert _score(cell(1.0, 1.0, roi=None), "roi") == float("-inf")


def test_z_is_the_difference_in_standard_errors():
    assert _z(cell(110, 0, se=3.0), cell(100, 0, se=4.0)) == pytest.approx(2.0)
    assert _z(cell(100, 0, se=0.0), cell(100, 0, se=0.0)) == 0.0
    assert _z(cell(101, 0, se=0.0), cell(100, 0, se=0.0)) == float("inf")


def test_the_frontier_keeps_only_points_no_other_beats_on_both_criteria():
    cells = [cell(100, 10), cell(90, 30), cell(80, 20), cell(70, 50), cell(60, 40)]
    assert [(c["profit_mean"], c["profit_p10"]) for c in _pareto(cells)] == [
        (100, 10),
        (90, 30),
        (70, 50),
    ]


# ----------------------------------------------------------------------------------------------- la búsqueda
def test_the_best_point_beats_or_ties_every_feasible_point_by_the_objective(mean_out):
    out = mean_out
    best = out["best"]["profit_mean"]
    assert all(best >= t["profit_mean"] - 1e-6 for t in out["top"])
    assert all(
        best >= s["profit_mean"] - 1e-6
        for key in ("price", "ads", "lot")
        for s in out["slices"][key]
    )
    assert out["top"][0]["profit_mean"] == pytest.approx(best)
    assert out["feasible_found"] and out["n_runs"] >= len(PRICE_STEPS) * len(ADS_STEPS)


def test_the_current_plan_is_the_unchanged_point_and_the_gain_is_against_it(mean_out):
    out = mean_out
    cur = out["current"]
    assert cur["price_factor"] == 1.0 and cur["ads_factor"] == 1.0
    assert cur["units"] == 600
    assert out["gain_mean"] == pytest.approx(
        out["best"]["profit_mean"] - cur["profit_mean"]
    )
    assert out["gain_mean"] >= -1e-6


def test_slices_go_through_the_best_point_and_cover_every_step(mean_out):
    out, best = mean_out, mean_out["best"]
    assert len(out["slices"]["price"]) == len(PRICE_STEPS)
    assert {s["units"] for s in out["slices"]["price"]} == {best["units"]}
    assert {s["ads_factor"] for s in out["slices"]["price"]} == {best["ads_factor"]}
    assert {s["price_factor"] for s in out["slices"]["ads"]} == {best["price_factor"]}
    assert {s["price_factor"] for s in out["slices"]["lot"]} == {best["price_factor"]}
    assert best["units"] in [s["units"] for s in out["slices"]["lot"]]
    assert any(
        s["profit_mean"] == pytest.approx(best["profit_mean"])
        for s in out["slices"]["lot"]
    )


def test_heat_maps_have_a_row_per_step_and_a_column_per_lot(mean_out):
    h = mean_out["heat"]["price_lot"]
    assert h["rows"] == list(PRICE_STEPS)
    assert len(h["cells"]) == len(PRICE_STEPS)
    assert all(len(row) == len(h["lots"]) for row in h["cells"])
    assert len(mean_out["heat"]["ads_lot"]["cells"]) == len(ADS_STEPS)


def test_top_is_bounded_ordered_and_without_repeats(mean_out):
    top = mean_out["top"]
    assert 1 <= len(top) <= TOP_N
    scores = [t["profit_mean"] for t in top]
    assert scores == sorted(scores, reverse=True)
    keys = [(t["price_factor"], t["ads_factor"], t["units"]) for t in top]
    assert len(set(keys)) == len(keys)
    for t in top:
        assert t["d_profit_mean"] == pytest.approx(
            t["profit_mean"] - mean_out["current"]["profit_mean"]
        )


def test_the_frontier_is_bounded_and_trades_mean_against_the_bad_scenario(mean_out):
    f = mean_out["frontier"]
    assert 1 <= len(f) <= FRONTIER_MAX
    means = [x["profit_mean"] for x in f]
    assert means == sorted(means, reverse=True)


def test_alternatives_are_the_best_feasible_by_each_criterion(mean_out):
    alts = mean_out["alternatives"]
    assert set(alts) == set(OBJECTIVES)
    assert alts["mean"]["profit_mean"] == pytest.approx(mean_out["best"]["profit_mean"])
    assert alts["p10"]["profit_p10"] >= mean_out["best"]["profit_p10"] - 1e-6


@pytest.mark.parametrize("objective", ["p10", "roi"])
def test_other_objectives_change_what_wins(objective):
    out = run(objective=objective)
    assert out["objective"] == objective
    alt = out["alternatives"][objective]
    assert out["best"]["units"] == alt["units"]
    assert out["best"]["price_factor"] == alt["price_factor"]


def test_constraints_filter_the_candidates():
    free = run()
    cap = free["best"]["capital"] * 0.5
    capped = run(max_capital=cap)
    assert capped["constraints"]["max_capital"] == cap
    assert all(t["capital"] <= cap + 1e-6 for t in capped["top"])
    if capped["feasible_found"]:
        assert capped["best"]["capital"] <= cap + 1e-6


def test_impossible_constraints_are_reported_and_still_answer():
    out = run(min_p_deadline=1.01)
    assert not out["feasible_found"] and "none_feasible" in out["notes"]
    assert out["top"] == [] and out["frontier"] == []
    assert out["best"]["units"] > 0


def test_without_ads_the_ads_lever_is_flagged_and_fixed():
    cal = calibrated()
    q = params(cal, units=600, n_sims=200, ads_budget=0.0)
    out = search(cal, q)
    if "no_ads_lever" in out["notes"]:
        assert {s["ads_factor"] for s in out["slices"]["ads"]} == {1.0}
        assert out["edges"]["ads"] is False


def test_edges_flag_a_best_point_on_the_limit_of_the_grid(mean_out):
    e, best = mean_out["edges"], mean_out["best"]
    assert e["price"] == (
        best["price_factor"] >= PRICE_STEPS[-1]
        or best["price_factor"] <= PRICE_STEPS[0]
    )
    lots = [s["units"] for s in mean_out["slices"]["lot"]]
    assert e["lot"] == (best["units"] in (min(lots), max(lots)))


def test_it_is_repeatable_and_does_not_modify_the_assumptions():
    cal = calibrated()
    q = params(cal, units=600, n_sims=200)
    before = (q.units, q.price, q.ads_budget)
    a, b = search(cal, q), search(cal, q)
    assert (q.units, q.price, q.ads_budget) == before
    assert a == b


# ---------------------------------------------------------------------------------------------- endpoint
BODY = {"sku": "XMAS-1", "start": "2027-09-01", "units": 600, "n_sims": 200}


@pytest.mark.asyncio
async def test_endpoint_returns_the_optimum_for_the_mix_and_a_channel(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.post(URL, json=BODY)
        one = await c.post(URL, json={**BODY, "channel": "amazon", "objective": "roi"})
        none = await c.post(URL, json={**BODY, "channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert d["channel"] is None and d["best"]["units"] > 0 and d["slices"]["lot"]
    assert one.status_code == 200 and one.json()["objective"] == "roi"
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
async def test_endpoint_validates_the_objective_and_the_limits(maker):  # noqa: F811
    async with _client(maker) as c:
        bad = await c.post(URL, json={**BODY, "objective": "max"})
        loss = await c.post(URL, json={**BODY, "max_p_loss": 2})
        cap = await c.post(URL, json={**BODY, "max_capital": 0})
    assert bad.status_code == loss.status_code == cap.status_code == 422
