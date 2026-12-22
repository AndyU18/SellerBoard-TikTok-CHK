"""Precio z y precio óptimo: contrafactual histórico, curva, óptimo, barrido para el próximo lote y endpoints (ES/EN)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow
from app.inventory_simulator_pricing import (
    MANUAL_E_RANGE,
    MAX_SCENARIOS,
    SWEEP_MULTS,
    analyze,
    elasticity_for,
    sweep,
    sweep_prices,
)
from tests.test_inventory_simulator import (  # noqa: F401
    _client,
    calibrated,
    maker,
    params,
)

START = date(2026, 11, 1)
DAYS = 40
LAST = START + timedelta(days=DAYS - 1)
E = -2.0  # elasticidad fija para que las cuentas sean exactas


def row(day, units, price, *, sku="A", channel="amazon", cost=5.0, fee=0.2):
    sales = units * price
    return HistoryRow(day, channel, sku, units, sales, 0.0, fee * sales, cost * units)


def flat(price=20.0, **kw):
    """Un producto con 10 unidades al día a un precio fijo."""
    return [row(START + timedelta(days=i), 10, price, **kw) for i in range(DAYS)]


def run(rows=None, **kw):
    kw.setdefault("elasticity", E)
    return analyze(rows or flat(), start=START, end=LAST, **kw)


def scenario(out, i=0):
    return out["scenarios"][i]


def test_a_price_change_scales_units_by_the_elasticity_and_sales_follow():
    out = run(scenarios=[{"change": 0.10}])
    s, a = scenario(out), out["actual"]
    assert a["units"] == pytest.approx(400) and a["sales"] == pytest.approx(8000)
    assert s["units"] == pytest.approx(400 * 1.1**E)
    assert s["price"] == pytest.approx(22.0)
    assert s["sales"] == pytest.approx(s["units"] * 22.0)
    assert s["d_units"] == pytest.approx(s["units"] - 400)


def test_fees_follow_sales_and_cost_follows_units():
    out = run(scenarios=[{"change": 0.10}])
    s = scenario(out)
    assert s["fees"] == pytest.approx(0.2 * s["sales"])
    assert s["cogs"] == pytest.approx(5.0 * s["units"])
    assert s["profit"] == pytest.approx(s["sales"] - s["fees"] - s["cogs"])
    base = out["actual"]
    assert base["profit"] == pytest.approx(8000 - 1600 - 2000)
    assert s["d_profit"] == pytest.approx(s["profit"] - base["profit"])


def test_a_fixed_price_z_equals_the_same_change():
    z = run(sku="A", scenarios=[{"price": 22.0}])
    c = run(scenarios=[{"change": 0.10}])
    assert scenario(z)["units"] == pytest.approx(scenario(c)["units"])
    assert scenario(z)["profit"] == pytest.approx(scenario(c)["profit"])
    assert scenario(z)["kind"] == "price" and scenario(z)["value"] == 22.0
    assert scenario(z)["change"] == pytest.approx(0.10)


def test_default_scenarios_are_two_discounts_and_two_increases():
    out = run()
    assert [round(s["value"], 2) for s in out["scenarios"]] == [-0.2, -0.1, 0.1, 0.2]
    assert all(s["kind"] == "change" for s in out["scenarios"])


def test_the_scenario_range_brackets_the_central_value():
    out = run(scenarios=[{"change": 0.20}])
    s = scenario(out)
    lo_u, hi_u = s["range"]["units"]
    lo_p, hi_p = s["range"]["profit"]
    assert lo_u <= s["units"] <= hi_u and lo_p <= s["profit"] <= hi_p
    assert lo_u < hi_u  # ± la dispersión de la elasticidad: el rango no es un punto


def test_the_curve_runs_from_minus_to_plus_forty_percent_and_zero_is_the_actual():
    out = run()
    changes = [c["change"] for c in out["curve"]]
    assert changes[0] == -0.4 and changes[-1] == 0.4 and len(changes) == 17
    assert changes == sorted(changes)
    zero = next(c for c in out["curve"] if c["change"] == 0)
    assert zero["profit"] == pytest.approx(out["actual"]["profit"])
    assert zero["units"] == pytest.approx(out["actual"]["units"])


def test_an_elastic_product_with_a_high_margin_has_an_interior_optimum():
    # costo 5, comisión 20 %, e = -2.5: el óptimo teórico es e/(1+e) x costo / 0.8 = $10.4, abajo del precio real de $12
    out = run(flat(12.0), elasticity=-2.5)
    best = out["best"]["profit"]
    assert not best["at_edge"] and -0.20 < best["change"] < -0.05
    assert best["d_profit"] > 0 and best["profit"] > out["actual"]["profit"]
    assert best["price"] < 12.0
    assert (
        out["best"]["sales"]["change"] <= best["change"]
    )  # más ingresos cuesta bajar más que ganar más


def test_an_inelastic_product_keeps_gaining_with_price_so_the_best_sits_on_the_edge():
    out = run(elasticity=-0.5)
    best = out["best"]["profit"]
    assert best["at_edge"] and best["change"] == 0.4


def test_the_optimum_is_reported_under_a_stronger_and_a_weaker_elasticity():
    out = run(flat(12.0), elasticity=-2.5)
    sens = out["best"]["sensitivity"]
    assert sens["strong"] <= out["best"]["profit"]["change"] <= sens["weak"]


def test_elasticity_manual_source_and_band():
    cal_rows = flat()
    e = elasticity_for(cal_rows, cal_rows, "A", -2.0)
    assert e["source"] == "manual" and e["value"] == -2.0
    assert e["low"] < e["value"] < e["high"]
    assert MANUAL_E_RANGE[0] <= e["low"] and e["high"] <= MANUAL_E_RANGE[1]
    assert run()["elasticity"]["source"] == "manual"


def test_with_little_history_the_typical_elasticity_is_used_and_said():
    e = elasticity_for(flat(), flat(), "A")
    assert e["source"] == "typical" and e["level"] in {"scope", "family"}
    assert e["low"] <= e["value"] <= e["high"]


def test_prices_outside_what_the_history_saw_are_marked_as_extrapolation():
    rows = [
        row(START + timedelta(days=i), 10, 20.0 + (1.0 if i % 2 else -1.0))
        for i in range(DAYS)
    ]
    out = run(
        rows,
        sku="A",
        scenarios=[{"change": 0.04}, {"change": 0.40}, {"price": 32.0}],
    )
    near, far, z = out["scenarios"]
    assert not near["extrapolated"] and far["extrapolated"] and z["extrapolated"]
    assert out["observed"]["low"] < 0 < out["observed"]["high"]


def test_the_observed_range_compares_each_product_with_its_own_typical_price():
    # dos productos con precios muy distintos pero cada uno fijo: no hay variación de precio que ya se haya visto
    rows = flat(10.0, sku="A") + flat(100.0, sku="B")
    out = run(rows)
    assert out["observed"]["low"] == pytest.approx(0) == out["observed"]["high"]
    assert all(s["extrapolated"] for s in out["scenarios"])


def test_a_fixed_price_needs_a_single_product():
    rows = flat(sku="A") + flat(sku="B")
    assert run(rows, scenarios=[{"price": 22.0}]) == {"error": "price_needs_sku"}
    assert "error" not in run(rows, sku="A", scenarios=[{"price": 22.0}])


def test_a_price_far_from_the_real_one_is_rejected():
    assert run(sku="A", scenarios=[{"price": 2.0}]) == {"error": "price_out_of_range"}
    assert run(sku="A", scenarios=[{"price": 500.0}]) == {"error": "price_out_of_range"}


def test_the_general_view_breaks_down_by_product_and_by_channel():
    rows = (
        flat(12.0, sku="A")
        + flat(40.0, sku="B", channel="tiktok_shop", cost=8.0)
        + flat(25.0, sku="C", channel="walmart", cost=20.0)
    )
    out = run(rows, elasticity=-2.5)
    assert {s["name"] for s in out["skus"]} == {"A", "B", "C"}
    assert {c["name"] for c in out["channels"]} == {"amazon", "tiktok_shop", "walmart"}
    sales = [s["sales"] for s in out["skus"]]
    assert sales == sorted(sales, reverse=True)
    best = {s["name"]: s["best"] for s in out["skus"]}
    # cada producto tiene su propio cambio: el de margen alto baja el precio y el de costo casi igual al precio lo sube
    assert best["A"]["change"] < 0 < best["C"]["change"]
    assert sum(s["units"] for s in out["skus"]) == pytest.approx(out["actual"]["units"])


def test_a_single_product_has_no_product_table_and_a_single_channel_has_no_channel_table():
    out = run(flat(), sku="A", channel="amazon")
    assert out["skus"] == [] and out["channels"] == []


def test_a_channel_view_only_counts_that_channel():
    rows = flat(sku="A") + flat(30.0, sku="A", channel="walmart")
    mix = run(rows)
    one = run(rows, channel="walmart")
    assert one["actual"]["units"] == pytest.approx(400)
    assert mix["actual"]["units"] == pytest.approx(800)
    assert one["params"]["channel"] == "walmart"


def test_costs_missing_are_reported():
    rows = [row(d.day, d.units, d.sales / d.units, cost=0.0) for d in flat()]
    assert run(rows)["cogs_missing_share"] == pytest.approx(1.0)
    assert run()["cogs_missing_share"] == 0.0


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"sku": "ZZ"}, "unknown_sku"),
        ({"channel": "walmart"}, "unknown_channel"),
        ({"start": LAST + timedelta(days=5), "end": START}, "bad_range"),
        (
            {"start": LAST + timedelta(days=5), "end": LAST + timedelta(days=9)},
            "no_data_in_range",
        ),
        ({"start": date(2020, 1, 1), "end": date(2026, 12, 31)}, "range_too_long"),
    ],
)
def test_error_codes(kw, code):
    args = {"start": START, "end": LAST, "elasticity": E, **kw}
    assert analyze(flat(), **args)["error"] == code


def test_without_history_there_is_nothing_to_analyze():
    assert analyze([], elasticity=E) == {"error": "no_history"}


def test_default_range_is_the_last_year_and_the_end_is_cut_to_the_history():
    out = analyze(flat(), elasticity=E)
    assert out["params"]["end_effective"] == LAST.isoformat()
    cut = analyze(flat(), start=START, end=LAST + timedelta(days=30), elasticity=E)
    assert cut["params"]["end_effective"] == LAST.isoformat()


def test_same_input_gives_the_same_result():
    assert run() == run()


# ----------------------------------------------------------------------------------------- barrido del próximo lote
def test_the_price_grid_merges_close_prices_and_keeps_the_custom_ones():
    grid = sweep_prices(40.0, [40.1, 99.0, 12.0])
    prices = [g["price"] for g in grid]
    assert prices == sorted(prices)
    assert len(grid) == len(SWEEP_MULTS) + 2  # 40.1 se funde con el precio base
    assert sum(g["custom"] for g in grid) == 3
    assert next(g for g in grid if g["mult"] == pytest.approx(1.0))["custom"]
    assert min(prices) == pytest.approx(12.0) and max(prices) == pytest.approx(99.0)


def test_sweep_sells_less_at_a_higher_price_and_marks_the_reference():
    cal = calibrated()
    base = params(cal, units=8000, n_sims=200)
    out = sweep(cal, base, [cal["price_ref"] * 1.25])
    pts = out["points"]
    assert pts[out["reference"]]["price"] == pytest.approx(base.price, rel=1e-6)
    sold = [p["units_sold"] for p in pts]
    assert sold[0] > sold[-1]
    assert [p["price"] for p in pts] == sorted(p["price"] for p in pts)
    assert any(p["custom"] for p in pts)
    for p in pts:
        assert p["profit"]["p10"] <= p["profit"]["p50"] <= p["profit"]["p90"]
        assert p["demand"] >= p["units_sold"] - 1e-9
        assert 0 <= p["p_sold_deadline"] <= p["p_sold_out"] <= 1


def test_sweep_best_indices_point_at_the_best_points():
    cal = calibrated()
    out = sweep(cal, params(cal, units=600, n_sims=200), [])
    pts, b = out["points"], out["best"]
    means = [p["profit"]["mean"] for p in pts]
    p10s = [p["profit"]["p10"] for p in pts]
    assert means[b["profit_mean"]] == max(means)
    assert p10s[b["profit_p10"]] == max(p10s)
    assert b["gain"] == pytest.approx(means[b["profit_mean"]] - means[out["reference"]])
    assert b["at_edge"] == (b["profit_mean"] in (0, len(pts) - 1))


def test_sweep_does_not_modify_the_common_assumptions_and_is_repeatable():
    cal = calibrated()
    base = params(cal, units=600, n_sims=200)
    before = (base.units, base.price, list(base.price_plan))
    a = sweep(cal, base, [50.0])
    b = sweep(cal, base, [50.0])
    assert (base.units, base.price, list(base.price_plan)) == before
    assert a == b


# ---------------------------------------------------------------------------------------------- endpoints
POINT = "/api/inventory-simulator/price-point"
SWEEP = "/api/inventory-simulator/price-sweep"


@pytest.mark.asyncio
async def test_endpoint_price_point_for_the_mix_and_a_channel(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.get(POINT, params={"sku": "XMAS-1", "changes": "-10,15"})
        one = await c.get(
            POINT, params={"sku": "XMAS-1", "channel": "amazon", "prices": "44"}
        )
        none = await c.get(POINT, params={"sku": "XMAS-1", "channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert [s["value"] for s in d["scenarios"]] == pytest.approx([-0.10, 0.15])
    assert len(d["curve"]) == 17 and "elasticity" in d and "best" in d
    assert one.status_code == 200
    assert one.json()["scenarios"][0]["kind"] == "price"
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_a_manual_elasticity_is_used(maker):  # noqa: F811
    async with _client(maker) as c:
        r = await c.get(POINT, params={"sku": "XMAS-1", "elasticity": "-2.2"})
        bad = await c.get(POINT, params={"sku": "XMAS-1", "elasticity": "0.5"})
    assert r.json()["elasticity"]["source"] == "manual"
    assert r.json()["elasticity"]["value"] == -2.2
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_endpoint_errors_come_in_the_request_language(maker):  # noqa: F811
    cases = [
        ({"prices": "30"}, "un solo producto", "a single product"),
        ({"sku": "XMAS-1", "prices": "1"}, "muy lejos", "too far"),
        (
            {"sku": "XMAS-1", "prices": "abc"},
            "separados por comas",
            "separated by commas",
        ),
        ({"sku": "XMAS-1", "changes": "900"}, "-80 % y 400 %", "-80 % and 400 %"),
        (
            {"sku": "XMAS-1", "changes": ",".join(["5"] * (MAX_SCENARIOS + 1))},
            f"Máximo {MAX_SCENARIOS}",
            f"At most {MAX_SCENARIOS}",
        ),
    ]
    async with _client(maker) as c:
        for q, es_text, en_text in cases:
            es = await c.get(POINT, params=q)
            en = await c.get(POINT, params=q, headers={"Accept-Language": "en"})
            assert es.status_code == en.status_code == 422, q
            assert es_text in es.json()["detail"], q
            assert en_text in en.json()["detail"], q


@pytest.mark.asyncio
async def test_endpoint_price_sweep_for_the_mix_and_a_channel(maker):  # noqa: F811
    body = {
        "sku": "XMAS-1",
        "start": "2027-09-01",
        "units": 600,
        "n_sims": 200,
        "prices": [55],
    }
    async with _client(maker) as c:
        mix = await c.post(SWEEP, json=body)
        one = await c.post(SWEEP, json={**body, "channel": "amazon"})
        none = await c.post(SWEEP, json={**body, "channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert d["channel"] is None and d["params"]["units"] == 600
    assert any(p["custom"] for p in d["points"])
    assert one.status_code == 200 and one.json()["channel"] == "amazon"
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_price_sweep_rejects_the_channel_sum_and_too_many_prices(maker):  # noqa: F811
    body = {"sku": "XMAS-1", "start": "2027-09-01", "units": 600, "n_sims": 200}
    async with _client(maker) as c:
        es = await c.post(SWEEP, json={**body, "channel": "ALL"})
        en = await c.post(
            SWEEP, json={**body, "channel": "ALL"}, headers={"Accept-Language": "en"}
        )
        many = await c.post(
            SWEEP, json={**body, "prices": [10, 20, 30, 40, 50, 60, 70]}
        )
    assert es.status_code == en.status_code == 422
    assert "mezcla de canales" in es.json()["detail"]
    assert "channel mix" in en.json()["detail"]
    assert many.status_code == 422
