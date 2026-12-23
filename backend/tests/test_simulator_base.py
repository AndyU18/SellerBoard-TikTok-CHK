"""Simulador base: fórmulas de precio, costo y volumen, punto de equilibrio, tabla, errores y endpoint (ES/EN)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow
from app.inventory_simulator_base import (
    PRICE_GRID,
    VOLUME_GRID,
    _Acc,
    analyze,
    breakeven_volume,
    scenario,
)
from tests.test_inventory_simulator import _client, maker  # noqa: F401

FIRST = date(2026, 1, 1)
LAST = date(2026, 1, 31)  # 31 días


def row(
    day, units, price, sku="A", channel="amazon", refund=0.0, cost=5.0, fee_rate=0.2
):
    sales = units * price
    return HistoryRow(
        day, channel, sku, units, sales, refund, fee_rate * sales, cost * units
    )


def history(no_cost_b=False):
    """A (Amazon): 10/día a $20, costo $5, comisiones 20 %. B (TikTok): 4/día a $50, costo $12 (o sin costo)."""
    out = []
    d = FIRST
    while d <= LAST:
        out.append(row(d, 10, 20.0))
        out.append(row(d, 4, 50.0, "B", "tiktok_shop", cost=0.0 if no_cost_b else 12.0))
        d += timedelta(days=1)
    return out


def run(**kw):
    kw.setdefault("start", FIRST)
    kw.setdefault("end", LAST)
    return analyze(history(), **kw)


def acc(units, sales, refunds, fees, cogs):
    a = _Acc()
    a.units, a.sales, a.refunds, a.fees, a.cogs = units, sales, refunds, fees, cogs
    return a


def acc_of(out):
    b = out["base"]
    return acc(b["units"], b["sales"], b["refunds"], b["fees"], b["cogs"])


def test_no_change_gives_the_same_result_as_the_base():
    out = run()
    assert out["scenario"] == out["base"]
    assert out["delta"]["profit"] == 0 and out["delta"]["sales"] == 0
    assert out["inputs"]["volume_effective"] == pytest.approx(0)


def test_base_is_the_income_statement_of_the_range():
    b = run()["base"]
    sales = 31 * (200 + 200)
    assert b["units"] == 31 * 14 and b["sales"] == pytest.approx(sales)
    assert b["fees"] == pytest.approx(0.2 * sales)
    assert b["cogs"] == pytest.approx(31 * (50 + 48))
    assert b["profit"] == pytest.approx(sales - 0.2 * sales - 31 * 98)
    assert b["price"] == pytest.approx(sales / b["units"])
    assert b["unit_cost"] == pytest.approx(31 * 98 / b["units"])
    assert b["margin"] == pytest.approx(b["profit"] / sales)


def test_a_price_rise_scales_sales_and_fees_but_not_units_or_cost():
    out = run(price=0.10)
    b, s = out["base"], out["scenario"]
    assert s["units"] == pytest.approx(b["units"]) and s["cogs"] == pytest.approx(
        b["cogs"]
    )
    assert s["sales"] == pytest.approx(b["sales"] * 1.10)
    assert s["fees"] == pytest.approx(b["fees"] * 1.10)
    assert s["price"] == pytest.approx(b["price"] * 1.10)
    assert s["profit"] > b["profit"]


def test_volume_scales_everything_and_a_cost_rise_only_the_cost():
    b = run()["base"]
    vol = run(volume=0.5)["scenario"]
    assert vol["units"] == pytest.approx(b["units"] * 1.5)
    assert vol["profit"] == pytest.approx(b["profit"] * 1.5) and vol[
        "margin"
    ] == pytest.approx(b["margin"])
    cost = run(cost=0.2)["scenario"]
    assert cost["cogs"] == pytest.approx(b["cogs"] * 1.2) and cost[
        "sales"
    ] == pytest.approx(b["sales"])
    assert cost["unit_cost"] == pytest.approx(b["unit_cost"] * 1.2)
    assert cost["profit"] == pytest.approx(b["profit"] - 0.2 * b["cogs"])


def test_elasticity_makes_the_volume_answer_the_price():
    out = run(price=-0.10, elasticity=-2.0)
    factor = 0.9**-2.0
    assert out["inputs"]["volume_effective"] == pytest.approx(factor - 1)
    assert out["scenario"]["units"] == pytest.approx(out["base"]["units"] * factor)
    # con elasticidad 0 el volumen solo cambia por lo que se pone a mano
    flat = run(price=-0.10, elasticity=0.0)
    assert flat["scenario"]["units"] == pytest.approx(flat["base"]["units"])
    more = run(price=-0.10, volume=0.25)
    assert more["scenario"]["units"] == pytest.approx(more["base"]["units"] * 1.25)


def test_breakeven_volume_returns_the_same_profit():
    out = run(price=-0.10)
    be = out["breakeven_volume"]
    assert be is not None and be > 0
    held = run(price=-0.10, volume=be)["scenario"]["profit"]
    assert held == pytest.approx(out["base"]["profit"])


def test_breakeven_is_none_when_each_unit_no_longer_earns():
    # el precio baja tanto que cada unidad pierde dinero: ningún volumen lo compensa
    assert run(price=-0.80)["breakeven_volume"] is None
    # sin utilidad de base tampoco hay a qué igualar
    assert breakeven_volume(acc(0, 0, 0, 0, 0), price=0.0, cost=0.0) is None


def test_scenario_formulas_on_a_known_group():
    a = acc(100, 2000, 100, 400, 500)  # precio 20, costo 5
    s = scenario(a, price=0.1, volume=0.2, cost=0.1, elasticity=0.0)
    assert s["units"] == pytest.approx(120)
    assert s["sales"] == pytest.approx(22 * 120)
    assert s["refunds"] == pytest.approx(0.05 * 22 * 120)
    assert s["fees"] == pytest.approx(0.2 * 22 * 120)
    assert s["cogs"] == pytest.approx(5.5 * 120)
    assert s["profit"] == pytest.approx(22 * 120 * 0.75 - 5.5 * 120)


def test_products_channels_and_the_total_agree():
    out = run(price=0.1, volume=0.2, cost=0.05)
    assert {p["sku"] for p in out["products"]} == {"A", "B"}
    assert {c["channel"] for c in out["channels"]} == {"amazon", "tiktok_shop"}
    for part in (out["products"], out["channels"]):
        assert sum(x["base"]["profit"] for x in part) == pytest.approx(
            out["base"]["profit"]
        )
        assert sum(x["scenario"]["profit"] for x in part) == pytest.approx(
            out["scenario"]["profit"]
        )
        assert sum(x["delta_profit"] for x in part) == pytest.approx(
            out["delta"]["profit"]
        )


def test_a_single_channel_or_product_has_no_channel_breakdown():
    one = run(channel="amazon")
    assert one["channels"] == [] and {p["sku"] for p in one["products"]} == {"A"}
    assert run(sku="B")["base"]["units"] == 31 * 4


def test_the_grid_covers_every_price_and_volume_and_centers_on_zero():
    out = run(cost=0.1)
    assert len(out["grid"]) == len(PRICE_GRID) * len(VOLUME_GRID)
    center = next(c for c in out["grid"] if c["price"] == 0 and c["volume"] == 0)
    assert center["delta"] == pytest.approx(-0.1 * out["base"]["cogs"])
    up = next(c for c in out["grid"] if c["price"] == 0.1 and c["volume"] == 0.2)
    expected = scenario(acc_of(out), price=0.1, volume=0.2, cost=0.1, elasticity=0)[
        "profit"
    ]
    assert up["profit"] == pytest.approx(expected)


def test_missing_costs_are_reported():
    out = analyze(history(no_cost_b=True), start=FIRST, end=LAST)
    assert out["no_cost_share"] == pytest.approx(4 / 14)
    assert run()["no_cost_share"] == 0


def test_default_range_is_the_last_year_of_history_and_dates_are_clamped():
    out = analyze(history())
    assert out["start"] == "2026-01-01" and out["end"] == "2026-01-31"
    wide = analyze(history(), start=date(2020, 1, 1), end=date(2030, 1, 1))
    assert (
        wide["start"] == "2026-01-01"
        and wide["end"] == "2026-01-31"
        and wide["days"] == 31
    )


def test_errors_are_codes():
    assert analyze([])["error"] == "no_history"
    assert run(sku="NOPE")["error"] == "unknown_sku"
    assert run(channel="walmart")["error"] == "unknown_channel"
    assert analyze(history(), start=LAST, end=FIRST)["error"] == "bad_range"
    gone = analyze(history(), start=date(2027, 1, 1), end=date(2027, 2, 1))
    assert gone["error"] == "no_data_in_range"


# ---------------------------------------------------------------------------------------------- endpoint
URL = "/api/inventory-simulator/base-simulator"


@pytest.mark.asyncio
async def test_endpoint_returns_the_mix_a_channel_and_a_product(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.get(URL, params={"price": 0.1, "volume": 0.2, "cost": 0.05})
        one = await c.get(URL, params={"channel": "amazon", "sku": "XMAS-1"})
        none = await c.get(URL, params={"channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert (
        d["inputs"]["price"] == 0.1
        and d["base"]["sales"] > 0
        and d["products"]
        and d["channels"]
    )
    assert d["scenario"]["sales"] == pytest.approx(d["base"]["sales"] * 1.1 * 1.2)
    assert one.status_code == 200 and one.json()["channels"] == []
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_validates_the_changes(maker):  # noqa: F811
    async with _client(maker) as c:
        codes = {
            (await c.get(URL, params=q)).status_code
            for q in (
                {"price": -1},
                {"volume": -1},
                {"cost": -1},
                {"elasticity": 3},
                {"top": 1},
            )
        }
    assert codes == {422}


@pytest.mark.asyncio
async def test_endpoint_errors_come_in_the_request_language(maker):  # noqa: F811
    q = {"start": "2026-12-31", "end": "2026-01-01"}
    async with _client(maker) as c:
        es = await c.get(URL, params=q)
        en = await c.get(URL, params=q, headers={"Accept-Language": "en"})
        gone = await c.get(URL, params={"sku": "NOPE"})
    assert es.status_code == en.status_code == 422
    assert "no puede ser posterior" in es.json()["detail"]
    assert "cannot be after" in en.json()["detail"]
    assert gone.status_code == 404
