"""Elasticidad de anuncios: resumen de campañas, elasticidad entre campañas, curva de gasto y endpoint (ES/EN)."""

from __future__ import annotations

import itertools
import math
from datetime import date, timedelta

import pytest

from app.inventory_simulator import (
    ADS_BETA_PRIOR,
    ADS_MIN_CAMPAIGNS,
    AdsRow,
    HistoryRow,
)
from app.inventory_simulator_ads import (
    FACTORS,
    MAX_RANGE_DAYS,
    analyze,
)
from tests.test_inventory_simulator import _client, maker  # noqa: F401

FIRST = date(2026, 1, 1)
LAST = date(2026, 3, 31)


def hist(sku="A", channel="amazon", price=20.0, cost=5.0, units=10):
    out = []
    d = FIRST
    while d <= LAST:
        sales = units * price
        out.append(
            HistoryRow(d, channel, sku, units, sales, 0.0, 0.2 * sales, cost * units)
        )
        d += timedelta(days=1)
    return out


def camp(i, spend, beta=0.6, sku="A", days=7, channel="amazon"):
    """Campaña i con unidades que siguen units/día = 2 * (gasto/día)^beta, para que el ajuste recupere `beta`."""
    start = FIRST + timedelta(days=i % 60)
    per_day = spend / days
    units = round(2.0 * per_day**beta * days)
    sales = units * 25.0
    return AdsRow(
        start,
        start + timedelta(days=days - 1),
        channel,
        sku,
        units * 80,
        units * 3,
        spend,
        units,
        sales,
    )


def campaigns(n=40, **kw):
    return [camp(i, 20.0 + 9.0 * i, **kw) for i in range(n)]


def run(ads=None, rows=None, **kw):
    return analyze(
        rows if rows is not None else hist(),
        ads if ads is not None else campaigns(),
        **kw,
    )


# ----------------------------------------------------------------------------------------------- resumen
def test_totals_add_up_and_rates_are_ratios():
    ads = [
        AdsRow(
            date(2026, 2, 1),
            date(2026, 2, 10),
            "amazon",
            "A",
            10000,
            200,
            100.0,
            20,
            500.0,
        ),
        AdsRow(
            date(2026, 2, 1),
            date(2026, 2, 10),
            "amazon",
            "B",
            5000,
            100,
            50.0,
            10,
            250.0,
        ),
    ]
    t = run(ads, hist("A") + hist("B"))["totals"]
    assert t["spend"] == pytest.approx(150) and t["sales"] == pytest.approx(750)
    assert t["units"] == 30 and t["campaigns"] == 2
    assert t["ctr"] == pytest.approx(300 / 15000) and t["cpc"] == pytest.approx(0.5)
    assert t["conversion"] == pytest.approx(0.1) and t["acos"] == pytest.approx(0.2)
    assert t["roas"] == pytest.approx(5) and t["cost_per_unit"] == pytest.approx(5)


def test_a_range_takes_only_its_share_of_each_campaign():
    ads = [
        AdsRow(
            date(2026, 2, 1),
            date(2026, 2, 10),
            "amazon",
            "A",
            1000,
            100,
            100.0,
            10,
            200.0,
        )
    ]
    out = run(ads, start=date(2026, 2, 6), end=date(2026, 2, 28))
    assert out["totals"]["spend"] == pytest.approx(50) and out["totals"][
        "units"
    ] == pytest.approx(5)


def test_the_series_adds_up_to_the_totals_and_buckets_by_week():
    out = run(start=FIRST, end=LAST, grain="week")
    assert sum(p["spend"] for p in out["series"]) == pytest.approx(
        out["totals"]["spend"]
    )
    assert sum(p["units"] for p in out["series"]) == pytest.approx(
        out["totals"]["units"]
    )
    assert all(date.fromisoformat(p["start"]).weekday() == 0 for p in out["series"])
    assert out["range"]["grain"] == "week"


def test_channels_and_products_split_the_spend():
    ads = campaigns(20) + campaigns(20, sku="B")
    out = run(ads, hist("A") + hist("B"))
    assert {p["sku"] for p in out["products"]} == {"A", "B"}
    assert sum(p["spend"] for p in out["products"]) == pytest.approx(
        out["totals"]["spend"]
    )
    assert [c["channel"] for c in out["channels"]] == ["amazon"]
    assert out["products"] == sorted(out["products"], key=lambda p: -p["spend"])


def test_top_limits_the_products_but_reports_the_total():
    ads = [camp(i, 50.0, sku=f"S{i}") for i in range(8)]
    out = run(ads, hist("S0"), top=5)
    assert len(out["products"]) == 5 and out["products_total"] == 8


# ----------------------------------------------------------------------------------------------- elasticidad
def test_the_fit_recovers_the_elasticity_of_the_campaigns():
    out = run(campaigns(60, beta=0.6))
    e = out["elasticity"]
    assert out["fit_scope"] == "selection" and e["source"] == "campaigns"
    assert e["beta"] == pytest.approx(0.6, abs=0.05) and e["t"] > 10
    assert e["ci"][0] < e["beta_raw"] < e["ci"][1] and e["n"] == 60


def test_few_campaigns_fall_back_to_the_typical_elasticity():
    out = run(campaigns(ADS_MIN_CAMPAIGNS - 1))
    assert out["fit_scope"] == "prior" and out["elasticity"]["beta"] == ADS_BETA_PRIOR
    assert "prior_elasticity" in out["notes"] and out["elasticity"]["enough"] is False


def test_a_product_with_few_campaigns_borrows_the_brand_fit():
    ads = campaigns(40, sku="A") + [camp(i, 60.0 + i, sku="B") for i in range(3)]
    out = run(ads, hist("A") + hist("B"), sku="B")
    assert out["fit_scope"] == "brand" and out["elasticity"]["n"] == 43
    assert out["elasticity"]["own_n"] == 3 and "brand_elasticity" in out["notes"]


def test_an_implausible_slope_is_not_used():
    flat = [camp(i, 20.0 + 9.0 * i, beta=0.0) for i in range(40)]
    out = run(flat)
    assert out["elasticity"]["source"] == "prior"
    assert out["elasticity"]["beta"] == ADS_BETA_PRIOR


# ----------------------------------------------------------------------------------------------- curva
def test_the_curve_has_every_factor_and_the_base_point_matches_the_attributed_data():
    out = run(campaigns(40))
    assert [p["factor"] for p in out["curve"]] == list(FACTORS)
    base = next(p for p in out["curve"] if p["factor"] == 1.0)
    assert base["spend"] == pytest.approx(out["totals"]["spend"])
    assert base["units"] == pytest.approx(out["totals"]["units"])
    assert base["sales"] == pytest.approx(out["totals"]["sales"])


def test_units_rise_with_spend_with_diminishing_returns():
    curve = run(campaigns(40))["curve"]
    units = [p["units"] for p in curve]
    assert units == sorted(units)
    gains = [
        (b["units"] - a["units"]) / (b["spend"] - a["spend"])
        for a, b in itertools.pairwise(curve)
    ]
    assert gains == sorted(gains, reverse=True)


def test_profit_is_units_times_margin_minus_spend():
    out = run(campaigns(40))
    m = out["economics"]["unit_margin"]
    for p in out["curve"]:
        assert p["profit"] == pytest.approx(p["units"] * m - p["spend"])
    assert out["economics"]["unit_margin"] == pytest.approx(20 * (1 - 0.2) - 5)
    assert out["economics"]["breakeven_acos"] == pytest.approx(11 / 20)


def test_marginal_return_is_the_extra_profit_per_extra_dollar():
    curve = run(campaigns(40))["curve"]
    assert curve[0]["marginal"] is None
    for a, b in itertools.pairwise(curve):
        assert b["marginal"] == pytest.approx(
            (b["profit"] - a["profit"]) / (b["spend"] - a["spend"])
        )


def test_the_best_level_is_the_profit_peak_and_flags_when_it_sits_on_an_edge():
    out = run(campaigns(40))
    best = out["best"]
    assert best["profit"] == max(p["profit"] for p in out["curve"])
    assert best["at_edge"] == (best["factor"] in (FACTORS[0], FACTORS[-1]))
    cheap = [
        AdsRow(
            a.start,
            a.end,
            a.channel,
            a.sku,
            a.impressions,
            a.clicks,
            a.spend / 100,
            a.units,
            a.sales,
        )
        for a in campaigns(40)
    ]
    # gasto minúsculo frente a la venta: lo mejor es gastar más
    assert run(cheap)["best"]["factor"] > 1.0


def test_a_loss_making_product_gets_a_no_margin_note():
    out = run(campaigns(40), hist(cost=40.0))
    assert out["economics"]["unit_margin"] < 0 and "no_margin" in out["notes"]
    assert out["economics"]["breakeven_acos"] == 0.0


def test_missing_costs_are_flagged():
    out = run(campaigns(40), hist(cost=0.0))
    assert (
        "cost_missing" in out["notes"] and out["economics"]["cogs_missing_share"] == 1.0
    )


# ----------------------------------------------------------------------------------------------- canales y errores
def tiktok_row():
    return AdsRow(
        date(2026, 2, 1), date(2026, 2, 28), "tiktok_shop", "ALL", 0, 0, 500.0, 0, 0.0
    )


def test_tiktok_has_spend_but_no_elasticity():
    out = run(campaigns(20) + [tiktok_row()], channel="tiktok_shop")
    assert out["totals"]["spend"] == pytest.approx(500) and out["elasticity"] is None
    assert out["curve"] == [] and "no_attribution" in out["notes"]
    assert out["totals"]["acos"] is None and out["totals"]["roas"] == 0


def test_the_general_view_flags_the_channel_without_units():
    out = run(campaigns(20) + [tiktok_row()])
    assert "unattributed_channel" in out["notes"] and len(out["channels"]) == 2
    assert out["elasticity"] is not None


def test_a_product_view_flags_campaigns_not_tied_to_a_product():
    assert (
        "campaigns_without_product"
        in run(campaigns(20) + [tiktok_row()], sku="A")["notes"]
    )


def test_errors_are_codes():
    assert analyze(hist(), []) == {"error": "no_ads"}
    assert run(channel="walmart") == {"error": "no_ads_in_channel"}
    assert run(sku="NOPE") == {"error": "no_ads_for_sku"}
    assert run(start=date(2026, 3, 1), end=date(2026, 1, 1)) == {"error": "bad_range"}
    long = run(start=date(2020, 1, 1), end=date(2026, 1, 1))
    assert long == {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}
    gone = run(start=date(2027, 1, 1), end=date(2027, 1, 31))
    assert gone["error"] == "no_ads_in_range" and gone["last_day"]


def test_campaigns_without_units_have_no_curve():
    dead = [
        AdsRow(date(2026, 2, 1), date(2026, 2, 10), "amazon", "A", 100, 5, 50.0, 0, 0.0)
    ]
    out = run(dead)
    assert out["curve"] == [] and "no_units_attributed" in out["notes"]
    assert math.isclose(out["totals"]["spend"], 50.0)


# ---------------------------------------------------------------------------------------------- endpoint
URL = "/api/inventory-simulator/ads-elasticity"


@pytest.mark.asyncio
async def test_endpoint_returns_the_summary_and_errors_in_both_languages(maker):  # noqa: F811
    async with _client(maker) as c:
        ok = await c.get(URL)
        es = await c.get(URL, params={"channel": "walmart"})
        en = await c.get(
            URL, params={"channel": "walmart"}, headers={"Accept-Language": "en"}
        )
        gone = await c.get(URL, params={"sku": "NOPE"})
    assert ok.status_code == 200, ok.text
    d = ok.json()
    assert d["totals"]["spend"] > 0 and d["range"]["grain"] and "notes" in d
    assert es.status_code == en.status_code == gone.status_code == 404
    assert "campañas" in es.json()["detail"] and "campaigns" in en.json()["detail"]


@pytest.mark.asyncio
async def test_endpoint_validates_grain_and_top(maker):  # noqa: F811
    async with _client(maker) as c:
        bad = await c.get(URL, params={"grain": "year"})
        low = await c.get(URL, params={"top": 1})
    assert bad.status_code == low.status_code == 422
