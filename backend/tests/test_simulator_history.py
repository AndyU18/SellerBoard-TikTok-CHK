"""Histórico de ventas por producto, día y canal: series, comparación con el rango anterior, productos, canales y endpoint (ES/EN)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow
from app.inventory_simulator_history import (
    DAY_LIMIT,
    MAX_RANGE_DAYS,
    WEEK_LIMIT,
    analyze,
    auto_grain,
    bucket,
)
from tests.test_inventory_simulator import _client, maker  # noqa: F401

FIRST = date(2026, 1, 1)
LAST = date(2026, 3, 31)  # 90 días


def row(day, units, price, sku="A", channel="amazon", refund=0.0, cost=5.0):
    sales = units * price
    return HistoryRow(
        day, channel, sku, units, sales, refund, 0.2 * sales, cost * units
    )


def history():
    """A (Amazon): 10/día a $20; B (TikTok): 4/día a $50 desde febrero. Un reembolso de $40 de A el 10 de marzo."""
    out = []
    d = FIRST
    while d <= LAST:
        out.append(row(d, 10, 20.0, refund=40.0 if d == date(2026, 3, 10) else 0.0))
        if d >= date(2026, 2, 1):
            out.append(row(d, 4, 50.0, "B", "tiktok_shop", cost=12.0))
        d += timedelta(days=1)
    return out


def run(**kw):
    kw.setdefault("start", date(2026, 3, 1))
    kw.setdefault("end", LAST)
    return analyze(history(), **kw)


def test_totals_add_up_units_sales_profit_and_rates():
    out = run()
    t = out["totals"]
    assert t["units"] == 31 * 14 and t["sales"] == 31 * (200 + 200)
    expected = t["sales"] - 40 - 0.2 * t["sales"] - (31 * 50 + 31 * 48)
    assert t["profit"] == pytest.approx(expected)
    assert t["avg_price"] == pytest.approx(t["sales"] / t["units"])
    assert t["refund_rate"] == pytest.approx(40 / t["sales"])
    assert t["margin"] == pytest.approx(t["profit"] / t["sales"]) and t["days"] == 31


def test_the_series_fills_every_day_and_adds_up_to_the_totals():
    out = run(grain="day")
    s = out["series"]
    assert len(s) == 31
    assert s[0]["start"] == "2026-03-01" and s[-1]["start"] == "2026-03-31"
    assert sum(p["units"] for p in s) == out["totals"]["units"]
    assert sum(p["sales"] for p in s) == pytest.approx(out["totals"]["sales"])
    assert sum(p["profit"] for p in s) == pytest.approx(out["totals"]["profit"])
    assert s[0]["channels"] == {"amazon": 200.0, "tiktok_shop": 200.0}


def test_weeks_start_on_monday_and_months_on_the_first():
    assert bucket(date(2026, 3, 11), "week") == date(2026, 3, 9)
    assert bucket(date(2026, 3, 11), "month") == date(2026, 3, 1)
    assert bucket(date(2026, 3, 11), "day") == date(2026, 3, 11)
    weeks = run(grain="week")["series"]
    assert all(date.fromisoformat(p["start"]).weekday() == 0 for p in weeks)
    months = run(start=FIRST, grain="month")["series"]
    assert [p["start"] for p in months] == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert months[0]["units"] == 31 * 10  # B empieza en febrero


def test_gaps_in_the_history_show_up_as_empty_periods():
    rows = [
        r for r in history() if not (date(2026, 3, 10) <= r.day <= date(2026, 3, 12))
    ]
    out = analyze(rows, start=date(2026, 3, 1), end=LAST, grain="day")
    gap = next(p for p in out["series"] if p["start"] == "2026-03-11")
    assert gap["units"] == 0 and gap["avg_price"] is None and gap["days"] == 0


def test_auto_grain_follows_the_range_length():
    assert auto_grain(DAY_LIMIT) == "day"
    assert auto_grain(DAY_LIMIT + 1) == "week" and auto_grain(WEEK_LIMIT) == "week"
    assert auto_grain(WEEK_LIMIT + 1) == "month"
    assert run()["params"]["grain"] == "day"


def test_the_range_is_compared_with_the_previous_one_of_the_same_length():
    out = run()  # marzo (31 días) contra el 29 de enero al 28 de febrero
    prev = out["previous"]
    assert prev["start"] == "2026-01-29" and prev["end"] == "2026-02-28"
    assert prev["partial"] is False
    assert prev["units"] == 3 * 10 + 28 * 14  # B empieza el 1 de febrero


def test_the_first_range_has_no_previous_one():
    out = analyze(history(), start=FIRST, end=date(2026, 1, 31))
    assert out["previous"] is None


def test_products_have_share_change_best_day_and_channels():
    out = run()
    assert {p["sku"] for p in out["products"]} == {"A", "B"}
    sales = [p["sales"] for p in out["products"]]
    assert sales == sorted(sales, reverse=True)
    assert sum(p["share"] for p in out["products"]) == pytest.approx(1.0)
    a = next(p for p in out["products"] if p["sku"] == "A")
    assert a["units"] == 310 and a["refund_rate"] == pytest.approx(40 / 6200)
    assert a["change_units"] == pytest.approx(
        0.0
    )  # 310 en marzo, 310 en el rango anterior
    assert a["first_day"] == "2026-03-01" and a["last_day"] == "2026-03-31"
    assert a["channels"] == {"amazon": 6200.0}


def test_the_best_day_of_a_product_is_the_one_with_most_units():
    rows = [r for r in history() if r.sku == "A"] + [row(date(2026, 3, 15), 90, 20.0)]
    out = analyze(rows, start=date(2026, 3, 1), end=LAST)
    assert out["products"][0]["best_day"] == "2026-03-15"
    assert out["products"][0]["best_day_units"] == 100


def test_a_product_that_did_not_sell_before_has_no_change_to_show():
    c = analyze(history(), start=date(2026, 2, 1), end=date(2026, 2, 28))
    assert next(p for p in c["products"] if p["sku"] == "B")["change_units"] is None
    assert next(p for p in c["products"] if p["sku"] == "A")["change_units"] is not None


def test_top_cuts_the_product_list_and_sums_the_rest_in_other():
    rows = [
        row(FIRST + timedelta(days=i), 5, 10.0 + k, sku=f"S{k}")
        for k in range(8)
        for i in range(10)
    ]
    out = analyze(rows, start=FIRST, end=FIRST + timedelta(days=9), top=5)
    assert len(out["products"]) == 5 and out["products_total"] == 8
    assert out["other"]["count"] == 3
    shown = sum(p["sales"] for p in out["products"])
    assert shown + out["other"]["sales"] == pytest.approx(out["totals"]["sales"])


def test_channels_have_share_products_and_change_in_the_general_view_only():
    out = run()
    by = {c["channel"]: c for c in out["channels"]}
    assert set(by) == {"amazon", "tiktok_shop"}
    assert by["amazon"]["products"] == 1
    assert by["tiktok_shop"]["share"] == pytest.approx(0.5)
    assert sum(c["share"] for c in out["channels"]) == pytest.approx(1.0)
    one = run(channel="amazon")
    assert one["channels"] == [] and one["totals"]["units"] == 310
    assert all(p["channels"] == {} for p in one["series"])


def test_a_single_product_view_lists_only_that_product():
    out = run(sku="B")
    assert [p["sku"] for p in out["products"]] == ["B"] and out["other"] is None
    assert out["totals"]["units"] == 31 * 4


def test_weekday_profile_averages_the_selling_days():
    out = run()
    assert len(out["weekdays"]) == 7
    assert all(w["avg_units"] == pytest.approx(14) for w in out["weekdays"])
    assert sum(w["days"] for w in out["weekdays"]) == 31


def test_the_start_is_clamped_to_the_first_day_and_the_end_to_the_last():
    out = analyze(history(), start=date(2020, 1, 1), end=date(2030, 1, 1))
    assert out["params"]["start"] == FIRST.isoformat()
    assert out["params"]["end_effective"] == LAST.isoformat()


def test_default_range_is_the_last_year_of_history():
    out = analyze(history())
    assert (
        out["params"]["start"] == FIRST.isoformat()
    )  # la historia dura menos de un año
    assert out["params"]["end_effective"] == LAST.isoformat()


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"sku": "ZZ"}, "unknown_sku"),
        ({"channel": "walmart"}, "unknown_channel"),
        ({"sku": "A", "channel": "tiktok_shop"}, "no_sales_in_channel"),
        ({"start": LAST, "end": FIRST}, "bad_range"),
        (
            {"start": LAST + timedelta(days=5), "end": LAST + timedelta(days=9)},
            "no_data_in_range",
        ),
    ],
)
def test_error_codes(kw, code):
    assert analyze(history(), **kw)["error"] == code


def test_a_range_beyond_the_maximum_is_rejected():
    rows = [row(FIRST + timedelta(days=i), 1, 10.0) for i in range(MAX_RANGE_DAYS + 5)]
    out = analyze(rows, start=FIRST, end=FIRST + timedelta(days=MAX_RANGE_DAYS + 4))
    assert out == {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}


def test_without_history_there_is_nothing_to_show():
    assert analyze([]) == {"error": "no_history"}


def test_same_input_gives_the_same_result():
    assert run() == run()


# ---------------------------------------------------------------------------------------------- endpoint
URL = "/api/inventory-simulator/sales-history"


@pytest.mark.asyncio
async def test_endpoint_returns_the_mix_a_channel_and_a_product(maker):  # noqa: F811
    async with _client(maker) as c:
        mix = await c.get(URL, params={"grain": "week"})
        one = await c.get(URL, params={"channel": "amazon", "sku": "XMAS-1"})
        none = await c.get(URL, params={"channel": "walmart"})
    assert mix.status_code == 200, mix.text
    d = mix.json()
    assert d["params"]["grain"] == "week" and d["products"] and d["channels"]
    assert one.status_code == 200 and one.json()["channels"] == []
    assert none.status_code == 404


@pytest.mark.asyncio
async def test_endpoint_validates_grain_and_top(maker):  # noqa: F811
    async with _client(maker) as c:
        bad = await c.get(URL, params={"grain": "year"})
        low = await c.get(URL, params={"top": 1})
    assert bad.status_code == low.status_code == 422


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
