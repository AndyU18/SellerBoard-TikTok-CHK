"""Simulador de inventario: forma de la temporada, crecimiento, anuncios, probabilidades de agotamiento y Excel (sintético)."""

import io
import math
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.inventory_simulator as sim
import app.inventory_simulator_backtest as bt
from app.db import create_dev_schema, get_session, make_engine
from app.inventory_simulator import (
    AdsRow,
    HistoryRow,
    SimParams,
    build_calibration,
    build_shape,
    evaluate,
    fit_ads,
    observed_growth,
    price_on,
    run_simulation,
    thanksgiving,
)
from app.inventory_simulator_api import router
from app.inventory_simulator_scenarios_api import router as scenarios_router
from app.models import AdsCampaignHistory, SalesHistoryDaily

TODAY = date(2026, 12, 21)


def season_rows(
    year, scale, sku="XMAS-1", channel="amazon", last=None, price=40.0, cost=8.0
):
    """Una temporada sintética: ritmo base, el doble en la semana previa y un pico de 6x el Cyber Monday."""
    t = thanksgiving(year)
    out = []
    for k in range(-60, 41):
        d = t + timedelta(days=k)
        if last and d > last:
            break
        units = scale * (1 + (1.0 if -7 <= k <= 0 else 0.0) + (5.0 if k == 4 else 0.0))
        n = round(units)
        out.append(
            HistoryRow(d, channel, sku, n, n * price, 0.0, n * price * 0.2, n * cost)
        )
    return out


def history(last=date(2026, 12, 17)):
    return (
        season_rows(2024, 2) + season_rows(2025, 4) + season_rows(2026, 10, last=last)
    )


def test_thanksgiving_is_the_fourth_thursday():
    assert thanksgiving(2026) == date(2026, 11, 26)
    assert thanksgiving(2025) == date(2025, 11, 27)
    assert thanksgiving(2024) == date(2024, 11, 28)
    assert all(thanksgiving(y).weekday() == 3 for y in range(2020, 2031))


def test_shape_sums_to_one_and_peaks_on_cyber_monday():
    shape = build_shape(history())["shape"]
    assert math.isclose(sum(shape.values()), 1.0, abs_tol=1e-9)
    assert max(shape, key=shape.get) == 4  # Thanksgiving + 4 = Cyber Monday
    assert shape[4] > 2 * shape[-30]


def test_open_season_is_completed_with_the_tail_of_complete_years():
    out = build_shape(history())
    assert out["partial"] and out["base_year"] == 2026
    assert out["base_total"] > sum(r.units for r in history() if r.day.year == 2026)
    assert not build_shape(history(last=date(2027, 1, 31)))["partial"]


def test_observed_growth_uses_the_last_two_complete_years():
    g = observed_growth(history())
    assert g["pair"] == [2024, 2025]
    assert g["observed"] == pytest.approx(1.0, abs=0.02)  # 2 -> 4 de escala: el doble
    assert observed_growth([])["pair"] is None


def test_growth_ignores_channels_missing_in_one_of_the_years():
    rows = history() + season_rows(2025, 50, channel="tiktok_shop")
    assert observed_growth(rows)["observed"] == pytest.approx(1.0, abs=0.02)


def ads_rows(n, beta=0.5):
    out = []
    for i in range(n):
        spend_day, days = 1.0 + i * 0.7, 20
        units = 3.0 * spend_day**beta * days
        start = date(2026, 11, 1)
        out.append(
            AdsRow(
                start,
                start + timedelta(days=days - 1),
                "amazon",
                "XMAS-1",
                100,
                10,
                spend_day * days,
                round(units),
                99.0,
            )
        )
    return out


def test_ads_beta_is_recovered_from_campaigns():
    out = fit_ads(ads_rows(30, beta=0.5), 100, 100, "XMAS-1")
    assert out["beta_source"] == "campaigns"
    assert out["beta"] == pytest.approx(0.5, abs=0.05)
    assert out["rho_ref"] > 0


def test_ads_beta_falls_back_to_a_prior_with_few_campaigns():
    out = fit_ads(ads_rows(5), 100, 100, "XMAS-1")
    assert out["beta_source"] == "prior" and out["beta"] == sim.ADS_BETA_PRIOR


def test_ads_intensity_uses_own_campaigns_then_the_brand():
    ads = [
        AdsRow(
            date(2026, 11, 1), date(2026, 11, 30), "amazon", "A", 0, 0, 100.0, 10, 0.0
        ),
        AdsRow(
            date(2026, 11, 1), date(2026, 11, 30), "amazon", "B", 0, 0, 300.0, 10, 0.0
        ),
    ]
    assert fit_ads(ads, 50, 200, "A")["rho_ref"] == pytest.approx(2.0)  # 100 / 50
    assert fit_ads(ads, 50, 200, "C")["rho_ref"] == pytest.approx(
        400 * 0.25 / 50
    )  # parte de la marca


def calibrated(**kw):
    return build_calibration(history(), ads_rows(30), sku="XMAS-1", today=TODAY, **kw)


def test_calibration_reads_price_cost_and_fees():
    cal = calibrated()
    assert cal["price_ref"] == pytest.approx(40.0)
    assert cal["unit_cost"] == pytest.approx(8.0)
    assert cal["fee_rate"] == pytest.approx(0.2)
    assert cal["target_year"] == 2027 and cal["partial"]
    assert cal["growth"]["applied"] == pytest.approx(cal["growth"]["observed"] * 0.5)


def test_calibration_without_history_reports_the_error():
    assert build_calibration([], [], today=TODAY) == {"error": "no_history"}


def params(cal, **kw):
    base = {
        "units": 400,
        "start": date(2027, 9, 1),
        "price": cal["price_ref"],
        "unit_cost": cal["unit_cost"],
        "fee_rate": cal["fee_rate"],
        "growth": 0.0,
        "n_sims": 300,
    }
    return SimParams(**{**base, **kw})


def total_demand(cal, p):
    return sum(sim.expected_daily(cal, p, sim.horizon_days(p), cal["price_ref"])[0])


def test_price_plan_applies_from_its_date():
    p = SimParams(
        units=1,
        start=date(2027, 9, 1),
        price=40.0,
        price_plan=[(date(2027, 11, 20), 30.0), (date(2027, 12, 1), 35.0)],
    )
    assert price_on(p, date(2027, 11, 19)) == 40.0
    assert price_on(p, date(2027, 11, 25)) == 30.0
    assert price_on(p, date(2027, 12, 5)) == 35.0


def test_higher_price_lowers_expected_demand_and_more_ads_raise_it():
    cal = calibrated()
    ref = total_demand(cal, params(cal))
    assert total_demand(
        cal, params(cal, price=cal["price_ref"] * 1.2)
    ) == pytest.approx(ref * 1.2**-1.7, rel=1e-6)
    none = total_demand(cal, params(cal, ads_budget=0))
    low = total_demand(cal, params(cal, ads_budget=100))
    high = total_demand(cal, params(cal, ads_budget=5000))
    assert none < low < high


def test_growth_scales_the_expected_demand():
    cal = calibrated()
    flat = total_demand(cal, params(cal))
    assert total_demand(cal, params(cal, growth=0.3)) == pytest.approx(
        flat * 1.3, rel=1e-6
    )


def test_manual_season_demand_overrides_the_history():
    cal = calibrated()
    # sin anuncios solo queda la parte orgánica (40 %) de la demanda manual
    assert total_demand(
        cal, params(cal, season_demand=5000, ads_budget=0)
    ) == pytest.approx(5000 * 0.4, rel=0.02)


def test_same_seed_same_result_and_a_different_seed_differs():
    cal = calibrated()
    a = run_simulation(cal, params(cal, seed=1))["result"]["profit"]["mean"]
    b = run_simulation(cal, params(cal, seed=1))["result"]["profit"]["mean"]
    c = run_simulation(cal, params(cal, seed=2))["result"]["profit"]["mean"]
    assert a == b and a != c


def test_bigger_lots_sell_out_later_and_less_often():
    cal = calibrated()
    rep = run_simulation(cal, params(cal, units=300))
    risk = rep["risk_by_units"]
    probs = [r["p_sold_deadline"] for r in risk]
    assert probs == sorted(
        probs, reverse=True
    )  # mismas trayectorias: nunca sube con un lote mayor
    assert probs[0] > probs[-1]
    leftovers = [r["leftover_mean"] for r in risk]
    assert leftovers == sorted(leftovers)
    assert any(r["current"] and r["units"] == 300 for r in risk)
    assert rep["best"]["max_profit_units"] in {r["units"] for r in risk}


def test_result_shapes_and_quantile_order():
    cal = calibrated()
    rep = run_simulation(cal, params(cal, units=250))
    r = rep["result"]
    assert 0 <= r["p_sold_deadline"] <= r["p_sold_out"] <= 1
    s = r["sellout"]
    if s["p10"] and s["p50"]:
        assert s["p10"] <= s["p50"]
    assert r["profit"]["p10"] <= r["profit"]["p50"] <= r["profit"]["p90"]
    curve = rep["curve"]
    assert (
        curve[0]["date"] == "2027-09-01"
        and curve[-1]["date"] == rep["params"]["horizon_end"]
    )
    assert all(c["sold_p10"] <= c["sold_p50"] <= c["sold_p90"] <= 250 for c in curve)
    assert [c["sold_p50"] for c in curve] == sorted(c["sold_p50"] for c in curve)
    assert {"thanksgiving", "black_friday", "cyber_monday"} <= {
        e["key"] for e in rep["events"]
    }
    assert [x["factor"] for x in rep["price_sweep"]] == list(sim.PRICE_STEPS)
    assert [x["scenario"] for x in rep["growth_sweep"]] == list(sim.GROWTH_SCENARIOS)
    assert rep["checkpoints"][-1]["key"] == "horizon_end"
    cps = [c["p"] for c in rep["checkpoints"]]
    assert cps == sorted(cps)


def test_evaluate_profit_accounting_on_a_hand_made_path():
    days = [date(2027, 9, 1) + timedelta(days=i) for i in range(3)]
    p = SimParams(
        units=25,
        start=days[0],
        price=10.0,
        ads_budget=100.0,
        unit_cost=2.0,
        fee_rate=0.1,
        refund_rate=0.0,
    )
    cums = [
        [0.0, 10.0, 20.0, 30.0]
    ]  # 10 por día: el lote de 25 se agota a mitad del día 3
    vals = [[0.0, 100.0, 200.0, 300.0]]
    share = [0.0, 1 / 3, 2 / 3, 1.0]
    ev = evaluate(cums, vals, share, [10.0] * 3, days, p, 25, days[-1])
    spend = 100.0 * (2 / 3 + (1 / 3) * 0.5)  # los anuncios paran al agotarse
    assert ev["ads_spent"]["mean"] == pytest.approx(spend)
    assert ev["profit"]["mean"] == pytest.approx(250.0 * 0.9 - 25 * 2.0 - spend)
    assert (
        ev["leftover"]["mean"] == 0
        and ev["p_sold_out"] == 1.0
        and ev["lost_demand"]["mean"] == 5.0
    )
    ev15 = evaluate(
        cums, vals, share, [10.0] * 3, days, p, 15, days[-1]
    )  # se agota a mitad del día 2
    assert ev15["ads_spent"]["mean"] == pytest.approx(100.0 * (1 / 3 + (1 / 3) * 0.5))


def test_unsold_units_cost_money_unless_recovered():
    days = [date(2027, 9, 1) + timedelta(days=i) for i in range(2)]
    cums, vals, share = [[0.0, 5.0, 10.0]], [[0.0, 50.0, 100.0]], [0.0, 0.5, 1.0]
    base = SimParams(units=40, start=days[0], price=10.0, unit_cost=4.0)
    lost = evaluate(cums, vals, share, [10.0] * 2, days, base, 40, days[-1])
    kept = evaluate(
        cums,
        vals,
        share,
        [10.0] * 2,
        days,
        SimParams(**{**base.__dict__, "leftover_recovery": 1.0}),
        40,
        days[-1],
    )
    assert lost["p_sold_out"] == 0 and lost["leftover"]["mean"] == 30
    assert lost["profit"]["mean"] == pytest.approx(100.0 - 160.0)
    assert kept["profit"]["mean"] == pytest.approx(100.0 - 160.0 + 30 * 4.0)
    assert lost["p_loss"] == 1.0


def test_warnings_flag_the_weak_assumptions():
    cal = calibrated()
    codes = {w["code"] for w in sim.warnings_for(cal, params(cal))}
    assert {"partial_season", "elasticity_prior"} <= codes
    assert "no_cost" in {
        w["code"] for w in sim.warnings_for(cal, params(cal, unit_cost=0.0))
    }
    two_years = build_calibration(
        season_rows(2024, 2) + season_rows(2025, 4), [], sku="XMAS-1", today=TODAY
    )
    assert "few_years" in {
        w["code"] for w in sim.warnings_for(two_years, params(two_years))
    }


# ----------------------------------------------------------------------------------------------- base de datos y API
@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        for r in history():
            s.add(
                SalesHistoryDaily(
                    day=r.day,
                    channel=r.channel,
                    sku=r.sku,
                    units=r.units,
                    sales=r.sales,
                    refunds=r.refunds,
                    fees=r.fees,
                    cogs=r.cogs,
                )
            )
        for a in ads_rows(20):
            s.add(
                AdsCampaignHistory(
                    period_start=a.start,
                    period_end=a.end,
                    channel=a.channel,
                    campaign=f"c{a.spend}",
                    sku=a.sku,
                    impressions=a.impressions,
                    clicks=a.clicks,
                    spend=a.spend,
                    orders=1,
                    units=a.units,
                    sales=a.sales,
                )
            )
        await s.commit()
    return m


def _client(maker):
    app = FastAPI()
    app.include_router(router)
    app.include_router(scenarios_router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    )


@pytest.mark.asyncio
async def test_loader_reads_the_tables(maker):
    async with maker() as s:
        rows, ads = await sim.load_history(s)
    assert len(rows) == len(history()) and len(ads) == 20
    assert isinstance(rows[0].day, date) and isinstance(rows[0].units, int)
    assert sim.sku_list(rows)[0]["sku"] == "XMAS-1"


@pytest.mark.asyncio
async def test_defaults_endpoint_prefills_the_form(maker):
    async with _client(maker) as c:
        ok = await c.get("/api/inventory-simulator/defaults", params={"sku": "XMAS-1"})
        missing = await c.get(
            "/api/inventory-simulator/defaults", params={"sku": "NOPE"}
        )
    body = ok.json()
    assert ok.status_code == 200
    assert body["defaults"]["price"] == 40.0 and body["defaults"]["unit_cost"] == 8.0
    assert (
        body["calibration"]["scope"] == "XMAS-1" and body["skus"][0]["sku"] == "XMAS-1"
    )
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_run_endpoint_and_validation(maker):
    async with _client(maker) as c:
        ok = await c.post(
            "/api/inventory-simulator/run",
            json={
                "sku": "XMAS-1",
                "units": 300,
                "start": "2027-09-01",
                "n_sims": 200,
                "price_plan": [{"from": "2027-11-20", "price": 30}],
            },
        )
        bad_units = await c.post("/api/inventory-simulator/run", json={"units": 0})
        bad_elasticity = await c.post(
            "/api/inventory-simulator/run", json={"units": 10, "price_elasticity": 0.5}
        )
        unknown = await c.post(
            "/api/inventory-simulator/run", json={"sku": "NOPE", "units": 10}
        )
    body = ok.json()
    assert ok.status_code == 200
    assert body["params"]["units"] == 300 and body["params"]["price_plan"] == [
        {"from": "2027-11-20", "price": 30.0}
    ]
    assert (
        body["result"]["p_sold_deadline"] >= 0
        and body["calibration"]["base_year"] == 2026
    )
    assert body["warnings"] and "shape" in body
    assert bad_units.status_code == 422 and bad_elasticity.status_code == 422
    assert unknown.status_code == 404


@pytest.mark.asyncio
async def test_export_is_a_workbook_in_the_requested_language(maker):
    payload = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        es = await c.post("/api/inventory-simulator/export", json=payload)
        en = await c.post(
            "/api/inventory-simulator/export",
            json=payload,
            headers={"Accept-Language": "en"},
        )
    assert es.status_code == 200 and es.content[:2] == b"PK"
    assert "attachment" in es.headers["content-disposition"]
    wb_es = load_workbook(io.BytesIO(es.content))
    wb_en = load_workbook(io.BytesIO(en.content))
    assert wb_es.sheetnames == [
        "Resumen",
        "Probabilidades",
        "Curva diaria",
        "Riesgo por lote",
        "Sensibilidad",
        "Supuestos",
    ]
    assert len(wb_en.sheetnames) == 6 and wb_en.sheetnames != wb_es.sheetnames
    labels = {
        row[0].value
        for row in wb_en[wb_en.sheetnames[0]].iter_rows(min_row=3, max_col=1)
    }
    assert "Lot units" in labels and "Season profit (average)" in labels
    assert wb_en[wb_en.sheetnames[3]].max_row >= 4 + 5


@pytest.mark.asyncio
async def test_simulation_report_without_history_says_so():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        out = await sim.simulation_report(
            s, sku="ALL", params={"units": 10}, today=datetime.now(UTC).date()
        )
    assert out == {"error": "no_history"}


# ----------------------------------------------------------------------------------------------- backtest
def multi_history(scales, last=date(2026, 12, 17), n_skus=10):
    """Misma historia sintética para varios SKU; `scales` = escala de 2024, 2025 y 2026."""
    rows = []
    for i in range(n_skus):
        sku = f"S{i}"
        rows += season_rows(2024, scales[0], sku=sku)
        rows += season_rows(2025, scales[1], sku=sku)
        rows += season_rows(2026, scales[2], sku=sku, last=last)
    return rows


def test_share_to_covers_the_whole_window_and_is_monotonic():
    cal = calibrated()
    full, sq = bt.share_to(cal["shape"], sim.WINDOW_AFTER)
    part, _ = bt.share_to(cal["shape"], 4)
    assert full == pytest.approx(1.0) and 0 < part < full
    assert 0 < sq <= 1.0
    assert bt.share_to({}, 5) == (0.0, 1.0)


def test_pit_marks_where_the_real_value_falls():
    draws = [float(x) for x in range(100)]
    assert bt.pit(draws, -1) == 0.0 and bt.pit(draws, 1000) == 1.0
    assert bt.pit(draws, 50) == pytest.approx(0.505, abs=0.01)
    assert bt.pit([], 3) == 0.5


def test_sampled_totals_center_on_the_mean_and_widen_with_sigma():
    import random

    narrow = bt.sample_totals(500, 0.05, 400, 2000, random.Random(1))
    wide = bt.sample_totals(500, 0.60, 400, 2000, random.Random(1))
    assert sum(narrow) / len(narrow) == pytest.approx(500, rel=0.05)
    assert bt.quantile(wide, 0.9) - bt.quantile(wide, 0.1) > 3 * (
        bt.quantile(narrow, 0.9) - bt.quantile(narrow, 0.1)
    )


def test_backtest_recovers_a_growth_that_repeats():
    # 2 -> 4 -> 8: el crecimiento de 2025 (+100 %) se repite en 2026; sin freno el modelo acierta
    res = bt.backtest_year(multi_history((2, 4, 8)), 2026, damping=1.0, n_sims=600)
    assert res["growth"]["observed"] == pytest.approx(1.0, abs=0.05)
    assert res["growth"]["implied"] == pytest.approx(1.0, abs=0.15)
    assert res["brand"]["ratio"] == pytest.approx(1.0, abs=0.15)
    assert res["best_damping"] == 1.0
    assert [s["damping"] for s in res["damping_sweep"]] == list(bt.DAMPING_STEPS)
    assert res["summary"]["n"] == 10 and res["summary"]["coverage_80"] >= 0.8
    # datos sin ruido: lo real cae siempre dentro del rango, así que el rango sobra (nunca "se queda corto")
    codes = {f["code"] for f in res["findings"]}
    assert "underconfident" in codes and not codes & {"overconfident", "underpredicts"}


def test_backtest_flags_overconfidence_and_underprediction():
    res = bt.backtest_year(multi_history((2, 4, 20)), 2026, damping=0.5, n_sims=600)
    codes = {f["code"] for f in res["findings"]}
    assert {"overconfident", "underpredicts", "growth_underestimated"} <= codes
    assert res["summary"]["bias"] > 1.0 and res["summary"]["coverage_80"] < 0.3
    assert res["cutoff"] == "2026-12-17" and res["cutoff_offset"] == 21


def test_backtest_keeps_new_channels_out_of_the_like_for_like_comparison():
    rows = multi_history((2, 4, 8)) + season_rows(
        2026, 5, sku="S0", channel="tiktok_shop", last=date(2026, 12, 17)
    )
    res = bt.backtest_year(rows, 2026, damping=1.0, n_sims=300)
    assert res["channels"] == ["amazon"]
    (tk,) = res["new_channels"]
    assert tk["channel"] == "tiktok_shop" and tk["units"] > 0 and tk["vs_model"] > 0
    assert 0 < tk["share_of_total"] < 0.5
    with_tk = bt.backtest_year(multi_history((2, 4, 8)), 2026, damping=1.0, n_sims=300)
    assert res["brand"]["realized"] == with_tk["brand"]["realized"]


def test_backtest_counts_units_from_products_unseen_in_training():
    rows = multi_history((2, 4, 8)) + season_rows(
        2026, 30, sku="NEW", last=date(2026, 12, 17)
    )
    res = bt.backtest_year(rows, 2026, damping=1.0, n_sims=300)
    assert res["new_products_units"] > 0
    assert "new_products" in {f["code"] for f in res["findings"]}
    assert "NEW" not in {s["scope"] for s in res["skus"]}


def test_backtest_cannot_test_growth_without_two_training_years():
    res = bt.backtest_year(multi_history((2, 4, 8)), 2025, damping=0.5, n_sims=300)
    assert res["growth"]["testable"] is False and res["damping_sweep"] == []
    assert res["best_damping"] is None and res["cutoff_offset"] == sim.WINDOW_AFTER


def test_backtest_errors_when_it_cannot_run():
    assert bt.backtest([]) == {"error": "no_history"}
    assert bt.backtest_year([], 2026) == {"error": "no_history"}
    early = multi_history((2, 4, 8), last=date(2026, 10, 1))
    assert bt.backtest_year(early, 2026) == {"error": "season_not_started"}
    assert bt.backtest(season_rows(2025, 4)) == {"error": "no_holdout"}


def test_backtest_is_deterministic_and_recommends_something():
    rows = multi_history((2, 4, 8), n_skus=9)
    a = bt.backtest(rows, n_sims=300)
    b = bt.backtest(rows, n_sims=300)
    assert a == b and a["headline_year"] == 2026
    assert [h["year"] for h in a["holdouts"]] == [2025, 2026]
    rec = a["recommended"]
    assert bt.SIGMA_RANGE[0] <= rec["sigma"] <= bt.SIGMA_RANGE[1]
    assert rec["damping"] in bt.DAMPING_STEPS


@pytest.mark.asyncio
async def test_backtest_endpoint(maker):
    async with _client(maker) as c:
        ok = await c.get("/api/inventory-simulator/backtest", params={"n_sims": 300})
        bad = await c.get("/api/inventory-simulator/backtest", params={"n_sims": 5})
    body = ok.json()
    assert ok.status_code == 200 and body["headline_year"] == 2026
    assert bad.status_code == 422
    assert {"holdouts", "recommended", "today"} <= set(body)


@pytest.mark.asyncio
async def test_backtest_endpoint_without_history_explains_in_both_languages():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    empty = async_sessionmaker(engine, expire_on_commit=False)
    async with _client(empty) as c:
        es = await c.get("/api/inventory-simulator/backtest")
        en = await c.get(
            "/api/inventory-simulator/backtest", headers={"Accept-Language": "en"}
        )
    assert es.status_code == en.status_code == 409
    assert es.json()["detail"] != en.json()["detail"]


# ----------------------------------------------------------------------------------------------- separar canales
@pytest_asyncio.fixture
async def maker_channels():
    """Amazon con tres temporadas y TikTok solo con la de 2026 (forma prestada de la marca)."""
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    rows = history() + season_rows(
        2026, 3, channel="tiktok_shop", price=50.0, last=date(2026, 12, 17)
    )
    async with m() as s:
        for r in rows:
            s.add(
                SalesHistoryDaily(
                    day=r.day,
                    channel=r.channel,
                    sku=r.sku,
                    units=r.units,
                    sales=r.sales,
                    refunds=r.refunds,
                    fees=r.fees,
                    cogs=r.cogs,
                )
            )
        await s.commit()
    return m


RUN = {"sku": "XMAS-1", "units": 400, "start": "2027-09-01", "n_sims": 300}


@pytest.mark.asyncio
async def test_channel_views_defaults(maker_channels):
    async with _client(maker_channels) as c:
        urls = "/api/inventory-simulator/defaults"
        allc = (await c.get(urls, params={"sku": "XMAS-1", "channel": "ALL"})).json()
        amz = (await c.get(urls, params={"sku": "XMAS-1", "channel": "amazon"})).json()
        tt = (
            await c.get(urls, params={"sku": "XMAS-1", "channel": "tiktok_shop"})
        ).json()
        pooled = (await c.get(urls, params={"sku": "XMAS-1"})).json()
    assert {x["channel"] for x in allc["channels"]} >= {"amazon", "tiktok_shop"}
    assert set(allc["calibration"]["by_channel"]) == {"amazon", "tiktok_shop"}
    assert "channel_defaults" in allc
    assert amz["calibration"]["base_units"] != tt["calibration"]["base_units"]
    assert "by_channel" not in pooled["calibration"]


@pytest.mark.asyncio
async def test_sum_of_channels_adds_up_and_is_deterministic(maker_channels):
    async with _client(maker_channels) as c:
        a = (
            await c.post("/api/inventory-simulator/run", json={**RUN, "channel": "ALL"})
        ).json()
        b = (
            await c.post("/api/inventory-simulator/run", json={**RUN, "channel": "ALL"})
        ).json()
    parts = {x["channel"]: x for x in a["by_channel"]}
    assert set(parts) == {"amazon", "tiktok_shop"}
    assert sum(x["expected_demand"] for x in parts.values()) == pytest.approx(
        a["expected_demand"], rel=1e-6
    )
    assert sum(x["share"] for x in parts.values()) == pytest.approx(1.0)
    assert parts["tiktok_shop"]["shape_source"] == "brand"
    assert parts["amazon"]["shape_source"] == "own"
    assert any(w["code"] == "channel_shape_borrowed" for w in a["warnings"])
    assert a["curve_by_channel"] and a["result"] == b["result"]


@pytest.mark.asyncio
async def test_single_channel_uses_only_its_rows(maker_channels):
    async with _client(maker_channels) as c:
        amz = (
            await c.post(
                "/api/inventory-simulator/run", json={**RUN, "channel": "amazon"}
            )
        ).json()
        allc = (
            await c.post("/api/inventory-simulator/run", json={**RUN, "channel": "ALL"})
        ).json()
    assert amz["channel"] == "amazon" and "by_channel" not in amz
    assert amz["expected_demand"] < allc["expected_demand"]


@pytest.mark.asyncio
async def test_channel_inputs_and_correlation_change_the_result(maker_channels):
    async with _client(maker_channels) as c:
        base = (
            await c.post("/api/inventory-simulator/run", json={**RUN, "channel": "ALL"})
        ).json()
        pricier = (
            await c.post(
                "/api/inventory-simulator/run",
                json={
                    **RUN,
                    "channel": "ALL",
                    "channels": {"tiktok_shop": {"price": 90}},
                },
            )
        ).json()
        lo = (
            await c.post(
                "/api/inventory-simulator/run",
                json={**RUN, "channel": "ALL", "channel_corr": 0.0},
            )
        ).json()
        hi = (
            await c.post(
                "/api/inventory-simulator/run",
                json={**RUN, "channel": "ALL", "channel_corr": 1.0},
            )
        ).json()
    tt = lambda r: next(x for x in r["by_channel"] if x["channel"] == "tiktok_shop")
    assert tt(pricier)["price"] == 90 and tt(base)["price"] != 90
    assert tt(pricier)["expected_demand"] < tt(base)["expected_demand"]
    spread = lambda r: (
        r["result"]["units_sold"]["p90"] - r["result"]["units_sold"]["p10"]
    )
    assert spread(hi) >= spread(lo)
    for r in (base, pricier):
        assert r["price_sweep"] and r["ads_sweep"] and r["growth_sweep"]


@pytest.mark.asyncio
async def test_channel_errors_and_legacy_path(maker_channels):
    async with _client(maker_channels) as c:
        bad = await c.post(
            "/api/inventory-simulator/run", json={**RUN, "channel": "nope"}
        )
        none = await c.post(
            "/api/inventory-simulator/run", json={**RUN, "channel": "walmart"}
        )
        legacy = await c.post("/api/inventory-simulator/run", json=RUN)
        bad_en = await c.post(
            "/api/inventory-simulator/run",
            json={**RUN, "channel": "nope"},
            headers={"Accept-Language": "en"},
        )
    assert bad.status_code == none.status_code == 404
    assert bad.json()["detail"] != bad_en.json()["detail"]
    assert legacy.status_code == 200 and "by_channel" not in legacy.json()


@pytest.mark.asyncio
async def test_export_has_a_channel_sheet_in_both_languages(maker_channels):
    payload = {**RUN, "channel": "ALL"}
    async with _client(maker_channels) as c:
        es = await c.post("/api/inventory-simulator/export", json=payload)
        en = await c.post(
            "/api/inventory-simulator/export",
            json=payload,
            headers={"Accept-Language": "en"},
        )
    wb_es = load_workbook(io.BytesIO(es.content))
    wb_en = load_workbook(io.BytesIO(en.content))
    assert "Por canal" in wb_es.sheetnames and "By channel" in wb_en.sheetnames
    assert wb_en["By channel"].max_row >= 5


# ----------------------------------------------------------------------------------------------- laboratorio
import app.inventory_simulator_lab as lab


def test_cases_cover_baseline_extremes_storms_and_are_reproducible():
    cal = calibrated()
    p = params(cal)
    a, b = lab.build_cases(p, 100, 7), lab.build_cases(p, 100, 7)
    assert len(a) == 100 and [c["values"] for c in a] == [c["values"] for c in b]
    kinds = [c["kind"] for c in a]
    assert kinds[0] == "baseline" and {"single", "collapse", "boom", "mixed"} <= set(
        kinds
    )
    assert "corr" not in a[0]["values"]  # solo existe en la suma de canales
    lows = {c["param"] for c in a if c["kind"] == "single" and c["side"] == "low"}
    assert lows == set(lab.STRESS_RANGES) - {"corr"}
    for c in a:
        for k, v in c["values"].items():
            lo, hi = lab.STRESS_RANGES[k]
            assert (
                min(lo, a[0]["values"][k]) - 1e-9
                <= v
                <= max(hi, a[0]["values"][k]) + 1e-9
            )
    assert len(lab.build_cases(p, 20, 7)) == 20


def test_response_curves_show_negative_price_elasticity_and_diminishing_ads():
    cal = calibrated()
    p = params(cal, ads_budget=5000.0)
    curves = lab.response_curves(cal, p, 5000.0)
    demands = [r["demand"] for r in curves["price"]]
    assert demands == sorted(demands, reverse=True)  # más precio, menos demanda
    assert all(
        r["elasticity"] < 0 for r in curves["price"] if r["elasticity"] is not None
    )
    ads = curves["ads"]
    assert ads[0]["budget"] == 0 and [r["demand"] for r in ads] == sorted(
        r["demand"] for r in ads
    )
    returns = [r["marginal_return"] for r in ads if r["marginal_return"] is not None]
    assert returns[0] > returns[-1]  # rendimientos decrecientes


def test_optimizer_beats_or_matches_the_current_plan_and_respects_constraints():
    cal = calibrated()
    p = params(cal, units=300, n_sims=200)
    out = lab.optimize(cal, p)
    assert out["gain_mean"] >= -1e-6 and out["best"]["feasible"]
    assert len(out["grid"]) == len(lab.OPT_PRICE_STEPS) * len(lab.OPT_ADS_STEPS)
    assert {"price_at_edge", "ads_at_edge", "lot_at_edge", "curves"} <= set(out)
    tight = lab.optimize(cal, p, min_p_deadline=1.01)  # imposible
    assert tight["any_feasible"] is False and tight["best"]["feasible"] is False
    safe = lab.optimize(cal, p, objective="p10")
    assert safe["best"]["profit_p10"] >= out["best"]["profit_p10"] - 1e-6


def test_stress_summarises_drivers_and_a_robust_lot():
    cal = calibrated()
    p = params(cal, units=300, n_sims=200)
    out = lab.stress(cal, p, 40)
    assert (
        out["n_cases"] == 40
        and out["summary"]["profit"]["worst"] <= out["summary"]["profit"]["best"]
    )
    corrs = [abs(d["corr"]) for d in out["drivers"]]
    assert corrs and corrs == sorted(corrs, reverse=True)
    assert abs(out["drivers"][0]["corr"]) <= 1
    assert out["robust"]["max_p10_units"] in {x["units"] for x in out["by_size"]}
    assert sum(1 for x in out["by_size"] if x["current"]) == 1
    assert out == lab.stress(cal, p, 40)  # determinista


@pytest.mark.asyncio
async def test_lab_endpoints_by_channel_and_in_sum(maker_channels):
    base = {**RUN, "n_sims": 200}
    async with _client(maker_channels) as c:
        opt = await c.post(
            "/api/inventory-simulator/optimize", json={**base, "channel": "ALL"}
        )
        opt1 = await c.post(
            "/api/inventory-simulator/optimize",
            json={**base, "channel": "amazon", "objective": "p10"},
        )
        st = await c.post(
            "/api/inventory-simulator/stress",
            json={**base, "channel": "ALL", "cases": 30},
        )
        bad = await c.post("/api/inventory-simulator/stress", json={**base, "cases": 5})
        bad_obj = await c.post(
            "/api/inventory-simulator/optimize", json={**base, "objective": "x"}
        )
        nope = await c.post(
            "/api/inventory-simulator/optimize", json={**base, "channel": "nope"}
        )
        var = await c.get(
            "/api/inventory-simulator/variables", params={"sku": "XMAS-1"}
        )
        var404 = await c.get(
            "/api/inventory-simulator/variables", params={"sku": "NOPE"}
        )
    assert opt.status_code == opt1.status_code == st.status_code == 200
    assert {x["channel"] for x in opt.json()["best"]["by_channel"]} == {
        "amazon",
        "tiktok_shop",
    }
    assert (
        opt1.json()["channel"] == "amazon" and opt1.json()["best"]["by_channel"] == []
    )
    assert "corr" in st.json()["ranges"] and st.json()["n_cases"] == 30
    assert (
        bad.status_code == bad_obj.status_code == 422
        and nope.status_code == var404.status_code == 404
    )
    body = var.json()
    assert body["columns"] == ["ALL", "amazon", "tiktok_shop"]
    margin = next(v for v in body["variables"] if v["key"] == "unit_margin")["values"]
    assert margin["tiktok_shop"] != margin["amazon"]
    shapes = next(v for v in body["variables"] if v["key"] == "shape_source")["values"]
    assert shapes["amazon"] == "own" and shapes["tiktok_shop"] == "brand"


# ---------- elasticidad propia, saturación de anuncios y costos puestos en bodega ----------

import app.inventory_simulator_channels as ch
import app.inventory_simulator_lab_export as lab_export
from app.inventory_simulator_elasticity import fit_elasticity


def elastic_rows(elasticity, years=(2024, 2025), vary=True, base=300.0):
    """Ventas diarias con un precio que cambia cada semana y unidades = base * precio^elasticidad."""
    out = []
    for year in years:
        t = thanksgiving(year)
        for k in range(-60, 41):
            d = t + timedelta(days=k)
            week = (k + 60) // 7
            price = 40.0 * (1 + (0.15 * ((week % 4) - 1.5) / 1.5 if vary else 0.0))
            n = round(base * (price / 40.0) ** elasticity)
            out.append(
                HistoryRow(d, "amazon", "XMAS-1", n, n * price, 0.0, 0.0, n * 8.0)
            )
    return out


UNIFORM = {str(k): 1 / 101 for k in range(-60, 41)}


def test_elasticity_is_recovered_from_price_changes():
    fit = fit_elasticity(elastic_rows(-2.5), UNIFORM, thanksgiving, -1.5)
    assert fit["source"] in {"own", "blend"} and fit["weeks"] >= 8
    assert fit["raw"] == pytest.approx(-2.5, abs=0.4)
    assert fit["value"] < -1.5  # se movió de la típica hacia el dato
    assert -4.0 <= fit["value"] <= -0.5


def test_elasticity_falls_back_to_the_typical_one_without_price_variation():
    fit = fit_elasticity(elastic_rows(-2.5, vary=False), UNIFORM, thanksgiving, -1.5)
    assert fit["source"] == "typical" and fit["value"] == -1.5 and fit["raw"] is None
    short = fit_elasticity(
        elastic_rows(-2.5, years=(2025,))[:20], UNIFORM, thanksgiving, -1.5
    )
    assert short["source"] == "typical" and short["value"] == -1.5


def test_calibration_reports_the_elasticity_source():
    cal = calibrated()
    assert cal["elasticity"]["source"] == "typical"  # el precio de la serie no cambia
    assert cal["elasticity"]["value"] == sim.DEFAULT_PRICE_ELASTICITY
    own = build_calibration(
        elastic_rows(-2.5) + season_rows(2026, 10, last=date(2026, 12, 17)),
        ads_rows(30),
        sku="XMAS-1",
        today=TODAY,
    )
    assert own["elasticity"]["source"] in {"own", "blend"}


def test_ads_response_is_increasing_concave_and_capped():
    xs = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0]
    ys = [sim.ads_response(x, 1.0, 0.5, -0.1) for x in xs]
    assert ys == sorted(ys) and sim.ads_response(1.0, 1.0, 0.5, -0.1) == 1.0
    plain = [sim.ads_response(x, 1.0, 0.5, 0.0) for x in xs]
    assert all(a <= b + 1e-12 for a, b in zip(ys[3:], plain[3:], strict=True))
    assert sim.ads_response(1e6, 1.0, 0.5, -0.1) == sim.ads_response(
        1e9, 1.0, 0.5, -0.1
    )  # tope de la intensidad


def test_default_uncertainty_is_wider_than_before():
    assert sim.DEFAULT_SIGMA == pytest.approx(0.60)


def test_landed_costs_enter_profit_and_capital_and_zero_changes_nothing():
    days = [date(2027, 9, 1) + timedelta(days=i) for i in range(3)]
    args = {
        "units": 25,
        "start": days[0],
        "price": 10.0,
        "unit_cost": 2.0,
        "fee_rate": 0.1,
        "refund_rate": 0.0,
    }
    cums = [[0.0, 10.0, 20.0, 30.0]]
    vals = [[0.0, 100.0, 200.0, 300.0]]
    share = [0.0, 1 / 3, 2 / 3, 1.0]

    def run(**kw):
        return evaluate(
            cums, vals, share, [10.0] * 3, days, SimParams(**args, **kw), 25, days[-1]
        )

    base = run()
    landed = run(freight_per_unit=1.0, duty_rate=0.5, lot_fixed_cost=40.0)
    assert (
        sim.landed_unit_cost(SimParams(**args, freight_per_unit=1.0, duty_rate=0.5))
        == 4.0
    )
    assert base["profit"]["mean"] - landed["profit"]["mean"] == pytest.approx(
        25 * (4.0 - 2.0) + 40.0
    )
    assert run(storage_per_unit_month=0.0)["profit"]["mean"] == base["profit"]["mean"]
    assert run(storage_per_unit_month=3.0)["profit"]["mean"] < base["profit"]["mean"]


@pytest.mark.asyncio
async def test_sum_view_uses_each_channels_own_elasticity(maker_channels):
    async with maker_channels() as s:
        _cal, p = await ch.prepare_run(
            s,
            sku="XMAS-1",
            channel="ALL",
            params={"units": 400, "start": "2027-09-01", "n_sims": 200},
            channel_inputs={"tiktok_shop": {"price_elasticity": -3.0}},
            channel_corr=0.5,
            growth_damping=0.5,
            today=TODAY,
        )
    assert p is not None
    by = p.by_channel
    assert by["tiktok_shop"].price_elasticity == -3.0
    assert by["amazon"].price_elasticity != -3.0


@pytest.mark.asyncio
async def test_lab_export_endpoints_return_workbooks_in_both_languages(maker):
    body = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        for lang, want in (("es", "Resumen"), ("en", "Summary")):
            for path, extra in (("optimize", {}), ("stress", {"cases": 20})):
                r = await c.post(
                    f"/api/inventory-simulator/{path}/export",
                    json={**body, **extra},
                    headers={"Accept-Language": lang},
                )
                assert r.status_code == 200, r.text
                assert "spreadsheetml" in r.headers["content-type"]
                wb = load_workbook(io.BytesIO(r.content))
                assert want in wb.sheetnames
        bad = await c.post(
            "/api/inventory-simulator/stress/export", json={**body, "cases": 5}
        )
        assert bad.status_code == 422
    assert {"PARAM_LABELS", "KIND_LABELS", "OBJECTIVE_LABELS"} <= set(dir(lab_export))


# ---------- demanda perdida por quiebres ----------

from app.inventory_simulator_lost import estimate_lost

LOST_SHAPE = {k: 1 / 101 for k in range(-60, 41)}


def _units(total=3000.0, gap=range(-20, -14)):
    return {k: (0.0 if k in gap else total / 101) for k in range(-60, 41)}


def test_stockout_run_is_inferred_and_its_units_estimated():
    out = estimate_lost(_units(), LOST_SHAPE, 40, thanksgiving(2025))
    assert out["days"] == 6 and len(out["runs"]) == 1
    assert out["units"] == pytest.approx(6 * 3000 / 101, rel=0.05)
    assert (
        out["runs"][0]["start"]
        == (thanksgiving(2025) + timedelta(days=-20)).isoformat()
    )
    assert 0 < out["share"] < 0.5


def test_short_gaps_launches_and_retirements_are_not_stockouts():
    assert (
        estimate_lost(_units(gap=range(-20, -18)), LOST_SHAPE, 40, thanksgiving(2025))[
            "units"
        ]
        == 0
    )
    launch = _units(gap=range(-60, -40))  # sin ventas antes: es un lanzamiento
    assert estimate_lost(launch, LOST_SHAPE, 40, thanksgiving(2025))["units"] == 0
    retired = _units(gap=range(10, 41))  # sin ventas después: se retiró
    assert estimate_lost(retired, LOST_SHAPE, 40, thanksgiving(2025))["units"] == 0
    assert estimate_lost({}, LOST_SHAPE, 40, thanksgiving(2025))["units"] == 0


def test_open_season_ignores_days_after_the_cutoff():
    units = _units(
        gap=range(25, 41)
    )  # el corte llega al día 20: lo posterior aún no ocurrió
    assert estimate_lost(units, LOST_SHAPE, 20, thanksgiving(2025))["units"] == 0


def test_calibration_adds_the_lost_units_to_the_base_demand():
    rows = history()
    base = build_calibration(rows, ads_rows(30), sku="XMAS-1", today=TODAY)
    assert base["lost_demand"]["units"] == 0  # la serie sintética no tiene quiebres
    t = thanksgiving(2026)
    gapped = [
        r
        for r in rows
        if not (t - timedelta(days=20) <= r.day <= t - timedelta(days=14))
    ]
    cal = build_calibration(gapped, ads_rows(30), sku="XMAS-1", today=TODAY)
    assert cal["lost_demand"]["days"] >= 3 and cal["lost_demand"]["units"] > 0
    assert cal["base_units"] > cal["base_units_observed"]
    codes = {w["code"] for w in sim.warnings_for(cal, params(cal))}
    assert ("lost_demand" in codes) == (cal["lost_demand"]["share"] >= 0.05)


# ---------- del lote al pedido (planificador) ----------

from app.inventory_simulator_order import order_plan
from app.models import Product, SupplyLine, WarehouseStock


def test_order_plan_subtracts_what_is_there_and_dates_the_order():
    kw = {"start": date(2027, 9, 1), "lead_days": 60, "unit_cost": 5.0}
    out = order_plan(
        lot=1000, supply_total=400, daily=0.0, today=date(2027, 5, 1), **kw
    )
    assert out["net_to_order"] == 600 and out["order_cost"] == 3000.0
    assert out["order_by"] == "2027-07-03" and not out["late"] and out["surplus"] == 0
    # lo que se vende antes del inicio no llega a la temporada
    sold = order_plan(
        lot=1000, supply_total=400, daily=2.0, today=date(2027, 5, 1), **kw
    )
    assert sold["stock_at_start"] == 400 - 2.0 * 123 and sold["net_to_order"] == 846
    # tarde: el plazo de entrega ya no alcanza
    late = order_plan(lot=1000, supply_total=0, daily=0.0, today=date(2027, 8, 1), **kw)
    assert late["late"] and late["days_late"] == 29
    # de sobra: no se pide y se informa el excedente
    extra = order_plan(
        lot=300, supply_total=500, daily=0.0, today=date(2027, 5, 1), **kw
    )
    assert extra["net_to_order"] == 0 and extra["surplus"] == 200 and not extra["late"]


@pytest.mark.asyncio
async def test_order_plan_endpoint_reads_the_planner_stock(maker):
    async with maker() as s:
        # el ritmo de Amazon del planificador sale del historial diario: aquí se mide solo el stock, sin demanda reciente
        await s.execute(update(SalesHistoryDaily).where(SalesHistoryDaily.day > date.today() - timedelta(days=45)).values(units=0))
        s.add(Product(sku="XMAS-1", name="Guirnalda"))
        s.add(WarehouseStock(sku="XMAS-1", on_hand=150, committed=0))
        s.add(
            SupplyLine(
                kind="transit",
                sku="XMAS-1",
                qty=50,
                reference="E1",
                eta_warehouse=date(2027, 7, 1),
            )
        )
        await s.commit()
    body = {
        "sku": "XMAS-1",
        "units": 400,
        "start": "2027-09-01",
        "n_sims": 200,
        "use_optimum": False,
        "lead_time_days": 45,
    }
    async with _client(maker) as c:
        ok = await c.post("/api/inventory-simulator/order-plan", json=body)
        assert ok.status_code == 200, ok.text
        d = ok.json()
        assert d["found"] and d["lot"] == 400 and d["source"] == "plan"
        assert d["planner"]["warehouse"] == 150 and d["planner"]["transit"] == 50
        assert (
            d["order"]["net_to_order"] == 400 - 200
            and d["order"]["order_by"] == "2027-07-18"
        )
        opt = await c.post(
            "/api/inventory-simulator/order-plan", json={**body, "use_optimum": True}
        )
        assert opt.status_code == 200 and opt.json()["source"] == "optimum"
        every = await c.post(
            "/api/inventory-simulator/order-plan", json={**body, "sku": "ALL"}
        )
        assert every.status_code == 422
        en = await c.post(
            "/api/inventory-simulator/order-plan",
            json={**body, "sku": "ALL"},
            headers={"Accept-Language": "en"},
        )
        assert (
            en.json()["detail"] == "The order is calculated per product: choose a SKU."
        )


# ---------- escenarios guardados ----------

import app.inventory_simulator_scenarios as scen

SCEN = "/api/inventory-simulator/scenarios"


@pytest.mark.asyncio
async def test_scenarios_are_saved_listed_compared_and_deleted(maker):
    base = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        a = await c.post(SCEN, json={**base, "name": "Lote 300"})
        b = await c.post(
            SCEN,
            json={
                **base,
                "units": 900,
                "name": "Lote 900",
                "price_plan": [{"from": "2027-11-26", "price": 30}],
            },
        )
        assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
        ida, idb = a.json()["id"], b.json()["id"]
        assert (
            a.json()["summary"]["units"] == 300
            and a.json()["created_by"] == "dev@local"
        )
        listed = (await c.get(SCEN, params={"sku": "XMAS-1"})).json()
        assert [s["id"] for s in listed["scenarios"]] == [
            idb,
            ida,
        ]  # el más nuevo primero
        full = (await c.get(f"{SCEN}/{idb}")).json()
        assert full["body"]["units"] == 900 and full["body"]["price_plan"] == [
            {"from": "2027-11-26", "price": 30.0}
        ]
        assert "name" not in full["body"]
        table = (
            await c.get(SCEN + "/compare", params=[("ids", ida), ("ids", idb)])
        ).json()
        metrics = {m["key"]: m for m in table["metrics"]}
        assert [s["id"] for s in table["scenarios"]] == [ida, idb]
        assert (
            metrics["units"]["values"] == [300, 900]
            and metrics["units"]["best"] is None
        )
        best = metrics["profit_mean"]["best"]
        assert best == (
            0
            if metrics["profit_mean"]["values"][0] > metrics["profit_mean"]["values"][1]
            else 1
        )
        assert (
            await c.get(SCEN + "/compare", params=[("ids", ida)])
        ).status_code == 422
        assert (
            await c.get(SCEN + "/compare", params=[("ids", ida), ("ids", 9999)])
        ).status_code == 422
        assert (await c.delete(f"{SCEN}/{ida}")).status_code == 200
        assert (await c.delete(f"{SCEN}/{ida}")).status_code == 404
        assert (await c.get(f"{SCEN}/{ida}")).status_code == 404


@pytest.mark.asyncio
async def test_scenarios_reject_bad_input_in_both_languages(maker):
    base = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        assert (await c.post(SCEN, json={**base, "name": "   "})).status_code == 422
        whole = await c.post(SCEN, json={**base, "sku": "ALL", "name": "x"})
        assert whole.status_code == 422 and "producto" in whole.json()["detail"]
        en = await c.post(
            SCEN,
            json={**base, "sku": "ALL", "name": "x"},
            headers={"Accept-Language": "en"},
        )
        assert en.json()["detail"] == "The scenario is saved per product: choose a SKU."
        gone = await c.get(f"{SCEN}/12345", headers={"Accept-Language": "en"})
        assert (
            gone.status_code == 404
            and gone.json()["detail"] == "That scenario does not exist."
        )


def test_compare_marks_the_best_only_where_the_direction_is_clear():
    def mk(i, profit, loss):
        return scen.SimulatorScenario(
            id=i,
            name=f"E{i}",
            sku="X",
            summary={
                "profit_mean": profit,
                "p_loss": loss,
                "units": 10,
                "cutoff": "2026-12-17",
            },
        )

    table = scen.compare_table(
        [mk(1, 100.0, 0.2), mk(2, 300.0, 0.1), mk(3, 300.0, 0.4)]
    )
    rows = {m["key"]: m for m in table["metrics"]}
    assert rows["profit_mean"]["best"] is None  # empate arriba: nadie se marca
    assert rows["p_loss"]["best"] == 1  # menos pérdida es mejor
    assert rows["units"]["best"] is None and table["cutoffs"] == ["2026-12-17"]


# ---------- historial automático ----------

from sqlalchemy import delete, select, update

from app import sync_jobs
from app.inventory_simulator_history_sync import refresh_sim_history
from app.models import Account, GoldDailyProfit, SyncRun

SEED_END = date(2026, 12, 17)


async def _gold(maker):
    async with maker() as s:
        s.add_all(
            [
                Product(id=1, sku="XMAS-1", name="G"),
                Account(id=1, channel_code="tiktok_shop", name="tt"),
            ]
        )
        await s.flush()
        for d, units in (
            (date(2026, 12, 17), 9),
            (date(2026, 12, 18), 5),
            (date(2026, 12, 19), 7),
            (date(2026, 12, 21), 99),
        ):
            s.add(
                GoldDailyProfit(
                    profit_date=d,
                    channel_code="tiktok_shop",
                    account_id=1,
                    product_id=1,
                    units=units,
                    gross_sales=units * 40,
                    promo=units * 2,
                    refund_amount=3,
                    platform_fees=units * 6,
                    cogs=units * 8,
                )
            )
        s.add(
            GoldDailyProfit(
                profit_date=date(2026, 12, 18),
                channel_code="tiktok_shop",
                account_id=1,
                product_id=None,
                ad_spend=50,
            )
        )
        await s.commit()


@pytest.mark.asyncio
async def test_history_refresh_adds_new_days_without_touching_the_seed(maker):
    await _gold(maker)
    async with maker() as s:
        before = len((await s.scalars(select(SalesHistoryDaily))).all())
        out = await refresh_sim_history(
            s, today=date(2026, 12, 21), days=14, seed_end=SEED_END
        )
        await s.commit()
        assert out["stats"] == {"rows": 2, "from": "2026-12-18", "to": "2026-12-20"}
        rows = {
            r.day: r
            for r in (
                await s.scalars(
                    select(SalesHistoryDaily).where(SalesHistoryDaily.day > SEED_END)
                )
            ).all()
        }
        assert set(rows) == {
            date(2026, 12, 18),
            date(2026, 12, 19),
        }  # ni el día sembrado ni hoy ni el gasto sin SKU
        r = rows[date(2026, 12, 18)]
        assert (r.sku, r.channel, r.units) == ("XMAS-1", "tiktok_shop", 5)
        assert (
            float(r.sales) == 5 * 40 - 5 * 2
            and float(r.fees) == 30
            and float(r.cogs) == 40
            and float(r.refunds) == 3
        )
        again = await refresh_sim_history(
            s, today=date(2026, 12, 21), days=14, seed_end=SEED_END
        )
        await s.commit()
        assert again["stats"]["rows"] == 2  # idempotente: no duplica
        assert len((await s.scalars(select(SalesHistoryDaily))).all()) == before + 2
        assert (
            await s.scalars(
                select(SalesHistoryDaily).where(SalesHistoryDaily.day <= SEED_END)
            )
        ).all()


@pytest.mark.asyncio
async def test_history_refresh_with_nothing_new_is_a_noop(maker):
    async with maker() as s:
        out = await refresh_sim_history(
            s, today=date(2026, 12, 18), days=14, seed_end=SEED_END
        )
        assert out["stats"]["rows"] == 0 and out["stats"]["from"] is None


@pytest.mark.asyncio
async def test_history_source_is_off_by_default_and_logs_its_run(maker, monkeypatch):
    assert "sim_history" in sync_jobs.SOURCES and not sync_jobs.is_configured(
        "sim_history"
    )
    monkeypatch.setattr(sync_jobs.settings, "sim_history_autosync", True)
    assert sync_jobs.is_configured("sim_history")
    await _gold(maker)
    monkeypatch.setattr(sync_jobs.settings, "sim_history_seed_end", SEED_END)
    async with maker() as s:
        out = await sync_jobs.run_source(s, "sim_history", 14, "manual")
        assert out["stats"]["rows"] >= 0
        run = (
            await s.scalars(select(SyncRun).where(SyncRun.job_type == "sim_history"))
        ).one()
        assert run.status == "success"


# ---------- Amazon (SP-API) al historial ----------

import gzip

from app.connectors.amazon_sp import (
    AmazonClient,
    AmazonSettings,
    parse_orders,
    windows,
)
from app.inventory_simulator_amazon_sync import refresh_amazon_history
from app.platform_text import platform_error

NOW = datetime(2026, 12, 21, 18, 0, tzinfo=UTC)
HEADER = "amazon-order-id\tpurchase-date\torder-status\titem-status\tsku\tquantity\titem-price\titem-promotion-discount"
REPORT = "\n".join(
    [
        HEADER,
        "A1\t2026-12-18T10:00:00+00:00\tShipped\tShipped\tXMAS-1\t2\t40.00\t4.00",
        "A2\t2026-12-18T20:00:00+00:00\tShipped\tShipped\tXMAS-1\t1\t20.00\t0",
        "A3\t2026-12-18T21:00:00+00:00\tCancelled\tCancelled\tXMAS-1\t5\t99.00\t0",
        "A4\t2026-12-19T03:00:00Z\tShipped\tShipped\tXMAS-1\t1\t20.00\t0",  # 19:00 del 18 en el Pacífico
        "A5\t2026-12-19T20:00:00Z\tPending\tUnshipped\tXMAS-NEW\t3\t90.00\t0",
        "A6\t2026-12-21T20:00:00Z\tShipped\tShipped\tXMAS-1\t7\t70.00\t0",  # hoy: no entra
        "A7\t2026-12-19T21:00:00Z\tShipped\tShipped\t\t1\t10.00\t0",  # sin SKU
    ]
)


class FakeAmazon:
    """Cliente falso: entrega el reporte en el primer tramo y vacío en los demás."""

    def __init__(self, text: str = REPORT) -> None:
        self.text, self.calls = text, []

    def fetch_orders(self, start, end):
        self.calls.append((start, end))
        return self.text if len(self.calls) == 1 else ""


def test_amazon_parse_sums_by_pacific_day_and_skips_cancelled():
    got = {(line.day, line.sku): (line.units, line.sales) for line in parse_orders(REPORT)}
    assert got[(date(2026, 12, 18), "XMAS-1")] == (4, 76.0)  # 40-4 + 20 + 20, sin la cancelada
    assert got[(date(2026, 12, 19), "XMAS-NEW")] == (3, 90.0)
    assert got[(date(2026, 12, 21), "XMAS-1")] == (7, 70.0)
    assert all(sku for _, sku in got)  # la fila sin SKU se ignora
    first = {(line.day, line.sku): line for line in parse_orders(REPORT)}[(date(2026, 12, 18), "XMAS-1")]
    assert (first.list_sales, first.promo) == (80.0, 4.0)  # precio de lista 40+20+20 y descuento 4


def test_amazon_windows_do_not_overlap_cap_30_days_and_stay_in_the_past():
    got = windows(date(2026, 10, 1), date(2026, 12, 20), NOW)
    assert all(b - a <= timedelta(days=30) for a, b in got)
    assert all(got[i][1] == got[i + 1][0] for i in range(len(got) - 1))  # contiguos: nada se cuenta dos veces
    assert got[-1][1] <= NOW - timedelta(minutes=5)
    assert windows(date(2026, 12, 25), date(2026, 12, 25), NOW) == []


async def _amazon_seed(maker):
    async with maker() as s:
        await s.execute(delete(SalesHistoryDaily))  # el fixture trae un historial genérico: aquí se parte de cero
        s.add_all(
            [
                SalesHistoryDaily(day=date(2026, 12, 10), channel="amazon", sku="XMAS-1", units=10, sales=400, fees=100, refunds=20, cogs=80),
                SalesHistoryDaily(day=date(2026, 12, 10), channel="amazon", sku="XMAS-OTHER", units=10, sales=100, fees=10, refunds=0, cogs=50),
                SalesHistoryDaily(day=date(2026, 12, 19), channel="amazon", sku="STALE", units=1, sales=1),  # se reescribe
                SalesHistoryDaily(day=date(2026, 12, 18), channel="walmart", sku="XMAS-1", units=2, sales=80),  # no es de Amazon
            ]
        )
        await s.commit()


@pytest.mark.asyncio
async def test_amazon_refresh_writes_real_units_and_estimates_the_rest(maker):
    await _amazon_seed(maker)
    client = FakeAmazon()
    async with maker() as s:
        out = await refresh_amazon_history(s, client, today=date(2026, 12, 21), days=14, seed_end=SEED_END, now=NOW)
        await s.commit()
        assert out["stats"] == {"rows": 2, "units": 7, "from": "2026-12-18", "to": "2026-12-20"}
        assert any("XMAS-NEW" in p for p in out["problems"])  # SKU sin historia sembrada
        rows = {
            (r.day, r.sku): r
            for r in (await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.channel == "amazon", SalesHistoryDaily.day > SEED_END))).all()
        }
        assert set(rows) == {(date(2026, 12, 18), "XMAS-1"), (date(2026, 12, 19), "XMAS-NEW")}  # hoy y la fila STALE no están
        a = rows[(date(2026, 12, 18), "XMAS-1")]  # tasas del SKU: comisión 25 %, reembolso 5 %, costo $8
        assert (a.units, float(a.sales), float(a.fees), float(a.refunds), float(a.cogs)) == (4, 76.0, 19.0, 3.8, 32.0)
        b = rows[(date(2026, 12, 19), "XMAS-NEW")]  # promedio del canal: 22 %, 4 %, $6.50
        assert (float(b.fees), float(b.refunds), float(b.cogs)) == (19.8, 3.6, 19.5)
        walmart = (await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.channel == "walmart"))).one()
        assert walmart.units == 2  # otros canales intactos
        assert (await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.day == date(2026, 12, 10), SalesHistoryDaily.sku == "XMAS-1"))).one().units == 10
        again = await refresh_amazon_history(s, FakeAmazon(), today=date(2026, 12, 21), days=14, seed_end=SEED_END, now=NOW)
        await s.commit()
        assert again["stats"]["rows"] == 2
        assert len((await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.channel == "amazon", SalesHistoryDaily.day > SEED_END))).all()) == 2


@pytest.mark.asyncio
async def test_amazon_refresh_saves_the_promo_discount_and_is_idempotent(maker):
    from app.models import AmazonPromoDaily

    await _amazon_seed(maker)
    async with maker() as s:
        for _ in range(2):  # correrlo dos veces da lo mismo
            out = await refresh_amazon_history(s, FakeAmazon(), today=date(2026, 12, 21), days=14, seed_end=SEED_END, now=NOW)
            await s.commit()
        assert not any("descuentos" in p for p in out["problems"])
        rows = {(r.day, r.sku): r for r in (await s.scalars(select(AmazonPromoDaily))).all()}
        assert set(rows) == {(date(2026, 12, 18), "XMAS-1"), (date(2026, 12, 19), "XMAS-NEW")}
        a = rows[(date(2026, 12, 18), "XMAS-1")]
        assert (a.units, float(a.list_sales), float(a.promo)) == (4, 80.0, 4.0)


@pytest.mark.asyncio
async def test_amazon_failure_deletes_nothing(maker):
    await _amazon_seed(maker)

    class Boom(FakeAmazon):
        def fetch_orders(self, start, end):
            raise RuntimeError("Amazon 503")

    async with maker() as s:
        with pytest.raises(RuntimeError):
            await refresh_amazon_history(s, Boom(), today=date(2026, 12, 21), days=14, seed_end=SEED_END, now=NOW)
        assert (await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.sku == "STALE"))).one()


@pytest.mark.asyncio
async def test_gold_history_refresh_leaves_amazon_rows_alone(maker):
    await _gold(maker)
    async with maker() as s:
        s.add(SalesHistoryDaily(day=date(2026, 12, 18), channel="amazon", sku="XMAS-1", units=4, sales=76))
        await s.commit()
        await refresh_sim_history(s, today=date(2026, 12, 21), days=14, seed_end=SEED_END)
        await s.commit()
        channels = {r.channel for r in (await s.scalars(select(SalesHistoryDaily).where(SalesHistoryDaily.day == date(2026, 12, 18)))).all()}
        assert channels == {"amazon", "tiktok_shop"}


def test_amazon_client_runs_the_report_flow_and_downloads_without_the_token():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.host, request.url.path, request.headers.get("x-amz-access-token")))
        path = request.url.path
        if path == "/auth/o2/token":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        if request.method == "POST" and path == "/reports/2021-06-30/reports":
            return httpx.Response(202, json={"reportId": "R1"})
        if path == "/reports/2021-06-30/reports/R1":
            return httpx.Response(200, json={"processingStatus": "DONE", "reportDocumentId": "D1"})
        if path == "/reports/2021-06-30/documents/D1":
            return httpx.Response(200, json={"url": "https://files.example/doc", "compressionAlgorithm": "GZIP"})
        return httpx.Response(200, content=gzip.compress(REPORT.encode()))

    client = AmazonClient(AmazonSettings(client_id="a", client_secret="b", refresh_token="c"), httpx.Client(transport=httpx.MockTransport(handler)))
    text = client.fetch_orders(NOW - timedelta(days=3), NOW)
    assert text.startswith("amazon-order-id") and len(parse_orders(text)) == 3
    download = [s for s in seen if s[1] == "files.example"]
    assert download and download[0][3] is None  # la URL firmada se baja sin el token de acceso


def test_amazon_source_needs_credentials_and_errors_translate(monkeypatch):
    assert "amazon_sales" in sync_jobs.SOURCES and "amazon_sales" in sync_jobs.RUNNERS and "amazon_sales" in sync_jobs.LABELS
    for key in ("AMZ_CLIENT_ID", "AMZ_CLIENT_SECRET", "AMZ_REFRESH_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setitem(sync_jobs.SETTINGS, "amazon_sales", lambda: AmazonSettings(_env_file=None))
    assert not sync_jobs.is_configured("amazon_sales")
    for key in ("AMZ_CLIENT_ID", "AMZ_CLIENT_SECRET", "AMZ_REFRESH_TOKEN"):
        monkeypatch.setenv(key, "x")
    assert sync_jobs.is_configured("amazon_sales")
    assert platform_error("en", "Amazon 400: no se pudo obtener el token (revisa las variables AMZ_*)") == "Amazon 400: could not get the token (check the AMZ_* variables)"
    assert platform_error("es", "Amazon 400: x") == "Amazon 400: x"


# ---------- reposiciones escalonadas y metas ----------

import app.inventory_simulator_supply as supply


def _supply_run(**kw):
    cal = calibrated()
    p = params(cal, units=300, n_sims=300, **kw)
    return cal, p, sim._run(cal, p, cal["price_ref"])


def test_staged_with_one_lot_matches_the_single_lot_engine():
    _cal, p, run = _supply_run()  # sin anuncios, almacenaje ni costo fijo: la fórmula es la misma
    deadline = date(2027, 12, 31)
    one = supply.evaluate_staged(run, p, [(0, 300)], deadline)
    ref = sim.evaluate(run["cums"], run["vals"], run["share"], run["prices"], run["days"], p, 300, deadline)
    assert one["profit"]["mean"] == pytest.approx(ref["profit"]["mean"], rel=1e-6)
    assert one["p_stockout"] == pytest.approx(ref["p_sold_out"], abs=0.02)
    assert one["leftover"]["mean"] == pytest.approx(ref["leftover"]["mean"], rel=1e-6)


def test_a_restock_cuts_stockouts_and_each_lot_pays_its_fixed_cost():
    _cal, p, run = _supply_run(lot_fixed_cost=500.0, unit_cost=8.0)
    deadline = date(2027, 12, 31)
    alone = supply.evaluate_staged(run, p, [(0, 150)], deadline)
    staged = supply.evaluate_staged(run, p, [(0, 150), (70, 300)], deadline)
    assert staged["fill_rate"] > alone["fill_rate"] and staged["p_stockout"] <= alone["p_stockout"]
    assert staged["lots"] == 2 and staged["units"] == 450
    assert staged["capital"] == pytest.approx(450 * 8.0 + 2 * 500.0)
    assert alone["capital"] == pytest.approx(150 * 8.0 + 500.0)


def test_staged_plan_reports_inventory_curve_comparison_and_warnings():
    cal = calibrated()
    p = params(cal, units=200, n_sims=300)
    start = date(2027, 9, 1)
    out = supply.staged_plan(cal, p, [(start + timedelta(days=60), 250), (date(2030, 1, 1), 99), (start - timedelta(days=3), 40)])
    assert out["params"]["total_units"] == 200 + 250 + 40 and len(out["lots"]) == 3
    assert {w["code"] for w in out["warnings"]} == {"restock_after_horizon", "restock_before_start"}
    assert out["lots"][0] == {"date": "2027-09-01", "units": 200, "planned": "2027-09-01"}
    assert out["delay"] is None
    inv = out["staged"]["inventory"]
    assert len(inv) == len(sim.horizon_days(p)) and inv[0]["p50"] <= 240  # lo del inicio (200 + 40 que llegó antes) menos la venta del día
    assert out["single"]["lots"] == 1 and out["single"]["units"] == 490
    assert set(out["delta"]) == {"profit_mean", "profit_p10", "fill_rate", "p_stockout", "leftover_mean"}


def test_goal_seek_recommends_the_smallest_lot_that_meets_every_goal():
    cal = calibrated()
    p = params(cal, units=300, n_sims=300)
    loose = supply.goal_seek(cal, p, {"service_level": 0.6})
    tight = supply.goal_seek(cal, p, {"service_level": 0.95})
    assert loose["recommended"] and tight["recommended"]
    assert tight["recommended"]["service_level"] >= 0.95
    assert tight["recommended"]["units"] >= loose["recommended"]["units"]
    smaller = [r for r in tight["curve"] if r["units"] < tight["recommended"]["units"]]
    assert all(r["service_level"] < 0.95 for r in smaller)  # ningún lote menor la cumple
    both = supply.goal_seek(cal, p, {"service_level": 0.9, "max_loss_prob": 0.3})
    assert {g["key"] for g in both["goals"]} == {"service_level", "max_loss_prob"}
    if both["recommended"]:
        assert both["recommended"]["p_loss"] <= 0.3 and both["feasible"]["min_units"] <= both["recommended"]["units"]


def test_goal_seek_without_a_feasible_lot_returns_the_closest_one():
    cal = calibrated()
    p = params(cal, units=300, n_sims=300)
    out = supply.goal_seek(cal, p, {"min_profit": 1e9})
    assert out["recommended"] is None and out["feasible"] is None and out["closest"]
    assert out["goals"][0]["min_units"] is None and not out["goals"][0]["met_at_reference"]
    assert out["best_profit"]["profit_mean"] == max(r["profit_mean"] for r in out["curve"])


@pytest.mark.asyncio
async def test_staged_and_goals_endpoints(maker):
    base = {"sku": "XMAS-1", "units": 300, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        ok = await c.post("/api/inventory-simulator/staged", json={**base, "restocks": [{"day": "2027-11-01", "units": 200}]})
        assert ok.status_code == 200, ok.text
        d = ok.json()
        assert d["params"]["total_units"] == 500 and d["staged"]["lots"] == 2 and d["single"]["lots"] == 1
        too_many = await c.post("/api/inventory-simulator/staged", json={**base, "restocks": [{"day": "2027-11-01", "units": 1}] * 7})
        assert too_many.status_code == 422
        goal = await c.post("/api/inventory-simulator/goals", json={**base, "service_level": 0.9})
        assert goal.status_code == 200, goal.text
        assert goal.json()["goals"][0]["key"] == "service_level" and goal.json()["curve"]
        none = await c.post("/api/inventory-simulator/goals", json=base)
        assert none.status_code == 422 and none.json()["detail"] == "Fija al menos una meta."
        english = await c.post("/api/inventory-simulator/goals", json=base, headers={"Accept-Language": "en"})
        assert english.json()["detail"] == "Set at least one goal."
        missing = await c.post("/api/inventory-simulator/goals", json={**base, "sku": "NOPE", "service_level": 0.9})
        assert missing.status_code == 404


def test_supplier_delay_costs_sales_and_is_measured_against_on_time():
    cal = calibrated()
    p = params(cal, units=300, n_sims=300)
    plan = [(date(2027, 11, 1), 250)]
    on_time = supply.staged_plan(cal, p, plan)
    late = supply.staged_plan(cal, p, plan, delay_days=14, initial_delay_days=45)
    assert on_time["delay"] is None and late["delay"]
    assert late["lots"][0]["date"] == "2027-10-16" and late["lots"][0]["planned"] == "2027-09-01"
    assert late["lots"][1]["date"] == "2027-11-15"
    assert late["params"]["delay_days"] == 14 and late["params"]["initial_delay_days"] == 45
    d = late["delay"]
    assert d["lost_demand_mean"] > 0 and d["profit_mean"] < 0 and d["fill_rate"] < 0  # el retraso pierde venta y utilidad
    assert late["delay"]["on_time"]["units"] == on_time["staged"]["units"]
    # un retraso que saca la reposición del horizonte la descarta con aviso
    gone = supply.staged_plan(cal, p, [(date(2027, 12, 20), 100)], delay_days=60)
    assert any(w["code"] == "delayed_past_horizon" for w in gone["warnings"]) and len(gone["lots"]) == 1


def test_suggest_restocks_improves_profit_and_respects_limits():
    cal = calibrated()
    p = params(cal, units=120, n_sims=300, unit_cost=8.0, lot_fixed_cost=50.0)  # lote chico: faltará stock
    out = supply.suggest_restocks(cal, p, max_restocks=2, earliest=date(2027, 10, 1))
    assert 1 <= len(out["suggested"]) <= 2
    assert all(x["date"] >= "2027-10-01" for x in out["suggested"])
    assert out["search"]["gain_estimate"] > 0 and out["search"]["evaluations"] > 4
    assert out["staged"]["profit"]["mean"] > supply.staged_plan(cal, p, [])["staged"]["profit"]["mean"]
    assert len(out["lots"]) == 1 + len(out["suggested"])
    # un lote que ya sobra no necesita reposiciones
    big = supply.suggest_restocks(cal, params(cal, units=5000, n_sims=300), max_restocks=2)
    assert big["suggested"] == []


@pytest.mark.asyncio
async def test_delay_and_suggest_endpoints(maker):
    base = {"sku": "XMAS-1", "units": 200, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        late = await c.post("/api/inventory-simulator/staged", json={**base, "restocks": [{"day": "2027-11-01", "units": 100}], "delay_days": 7})
        assert late.status_code == 200, late.text
        assert late.json()["delay"]["on_time"]["lots"] == 2
        assert (await c.post("/api/inventory-simulator/staged", json={**base, "delay_days": 999})).status_code == 422
        sug = await c.post("/api/inventory-simulator/restocks/suggest", json={**base, "max_restocks": 2, "earliest": "2027-10-01"})
        assert sug.status_code == 200, sug.text
        assert "suggested" in sug.json() and sug.json()["search"]["step_days"] == 14
        assert (await c.post("/api/inventory-simulator/restocks/suggest", json={**base, "max_restocks": 9})).status_code == 422


# ----------------------------------------------------------------------------------------------- plan de compra con tope
import app.inventory_simulator_budget as bud


def _pt(units, capital, mean, p10=None, loss=0.0):
    return {"units": units, "capital": float(capital), "profit_mean": float(mean), "profit_p10": float(mean if p10 is None else p10), "p_loss": loss, "p_sold_deadline": 0.9, "leftover_mean": 0.0}


def _curves():
    # A rinde 3 y luego 2 dólares de utilidad por dólar; B rinde 1.5 y luego 1
    return {
        "A": [bud.ZERO_POINT, _pt(10, 100, 300), _pt(20, 200, 500)],
        "B": [bud.ZERO_POINT, _pt(10, 100, 150), _pt(20, 200, 250)],
    }


def test_budget_buys_the_best_return_per_dollar_first():
    plan = bud.allocate(_curves(), 200)
    assert (plan["A"]["units"], plan["B"]["units"]) == (20, 0)  # A completo (500) le gana a A+B a medias (450)
    tight = bud.allocate(_curves(), 150)
    assert (tight["A"]["units"], tight["B"]["units"]) == (10, 0)  # el siguiente tramo de A ya no cabe y B tampoco
    assert sum(p["capital"] for p in tight.values()) <= 150
    rich = bud.allocate(_curves(), 10_000)
    assert (rich["A"]["units"], rich["B"]["units"]) == (20, 20)


def test_budget_uses_leftover_cash_on_a_non_concave_jump():
    curves = {"A": [bud.ZERO_POINT, _pt(10, 100, 300)], "C": [bud.ZERO_POINT, _pt(5, 40, 60), _pt(30, 250, 400)]}
    plan = bud.allocate(curves, 350)  # A (100) + el lote grande de C (250) = 700 de utilidad
    assert (plan["A"]["units"], plan["C"]["units"]) == (10, 30)
    assert sum(p["capital"] for p in plan.values()) == 350


def test_budget_respects_the_loss_probability_limit_and_the_objective():
    risky = {"A": [bud.ZERO_POINT, _pt(10, 100, 300), _pt(20, 200, 500, p10=-50, loss=0.4)]}
    assert bud.allocate(risky, 1000, max_p_loss=0.25)["A"]["units"] == 10
    assert bud.allocate(risky, 1000)["A"]["units"] == 20
    assert bud.allocate(risky, 1000, objective="p10")["A"]["units"] == 10  # en el escenario malo el lote grande pierde


def test_budget_plan_reports_what_the_cap_costs_and_the_frontier():
    tight = bud.budget_plan(_curves(), 150)
    assert tight["totals"]["binding"] is True and tight["totals"]["unspent"] == 50
    assert tight["totals"]["lost_profit"] == pytest.approx(450)  # sin tope: 500 (A) + 250 (B) = 750; con 150: 300
    assert [r["sku"] for r in tight["rows"]][0] == "A" and tight["rows"][1]["capped"] is True
    free = bud.budget_plan(_curves(), 10_000)
    assert free["totals"]["binding"] is False and free["totals"]["lost_profit"] == 0
    profits = [x["profit"] for x in tight["frontier"]]
    assert profits == sorted(profits) and any(x["cap"] == 150 for x in tight["frontier"])


@pytest.mark.asyncio
async def test_budget_endpoint_splits_cash_across_skus(maker):
    async with maker() as s:
        for r in season_rows(2024, 1, sku="XMAS-2") + season_rows(2025, 2, sku="XMAS-2") + season_rows(2026, 5, sku="XMAS-2", last=date(2026, 12, 17)):
            s.add(SalesHistoryDaily(day=r.day, channel=r.channel, sku=r.sku, units=r.units, sales=r.sales, refunds=r.refunds, fees=r.fees, cogs=r.cogs))
        await s.commit()
    body = {"skus": ["XMAS-1", "XMAS-2", "NOPE"], "cash_cap": 3000, "start": "2027-09-01", "n_sims": 200}
    async with _client(maker) as c:
        ok = await c.post("/api/inventory-simulator/budget", json=body)
        assert ok.status_code == 200, ok.text
        out = ok.json()
        assert {r["sku"] for r in out["rows"]} == {"XMAS-1", "XMAS-2"}
        assert out["totals"]["capital"] <= 3000 + 1e-6
        assert out["skipped"] == [{"sku": "NOPE", "reason": "unknown_sku"}]
        assert (await c.post("/api/inventory-simulator/budget", json={**body, "cash_cap": 0})).status_code == 422
        assert (await c.post("/api/inventory-simulator/budget", json={**body, "skus": ["NOPE"]})).status_code == 409
        assert (await c.post("/api/inventory-simulator/budget", json={**body, "channel": "nope"})).status_code == 404


def test_history_buckets_cover_quarter_and_year():
    import app.inventory_simulator_history as hist

    assert hist.bucket(date(2026, 11, 20), "quarter") == date(2026, 10, 1)
    assert hist.bucket(date(2026, 2, 3), "quarter") == date(2026, 1, 1)
    assert hist.bucket(date(2026, 11, 20), "year") == date(2026, 1, 1)
    assert hist._next(date(2026, 10, 1), "quarter") == date(2027, 1, 1)
    assert hist._next(date(2026, 1, 1), "year") == date(2027, 1, 1)
    assert {"quarter", "year"} <= set(hist.GRAINS)
