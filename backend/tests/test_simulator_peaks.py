"""Picos de ventas diarias y su precio: días pico, índice de precio, temporadas, productos, rangos de precio y endpoint (ES/EN)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow, thanksgiving
from app.inventory_simulator_peaks import (
    BUCKETS,
    MAX_RANGE_DAYS,
    MIN_SEASON_DAYS,
    analyze,
    in_season,
    season_offset,
    season_year,
)
from tests.test_inventory_simulator import _client, maker  # noqa: F401

T = thanksgiving(2026)
CYBER = T + timedelta(days=4)
FIRST = T - timedelta(days=80)
LAST = T + timedelta(days=45)


def row(day, units, price, channel="amazon", sku="A", refund=0.0):
    return HistoryRow(day, channel, sku, units, units * price, refund, 0.0, 0.0)


def history():
    """A: 10/día a $20; el Cyber Monday 100 unidades a $15 (-25 %). B (TikTok): 5/día a $40; una semana después 30 a $40."""
    rows = []
    d = FIRST
    while d <= LAST:
        rows.append(row(d, 10, 20.0))
        rows.append(row(d, 5, 40.0, "tiktok_shop", "B"))
        d += timedelta(days=1)
    rows = [r for r in rows if not (r.day == CYBER and r.sku == "A")]
    rows.append(row(CYBER, 100, 15.0, refund=150.0))
    rows = [r for r in rows if not (r.day == T + timedelta(days=7) and r.sku == "B")]
    rows.append(row(T + timedelta(days=7), 30, 40.0, "tiktok_shop", "B"))
    return rows


def test_the_peak_day_is_the_one_with_most_units_and_carries_its_price():
    out = analyze(history(), start=FIRST, end=LAST)
    s = out["summary"]
    assert s["peak_date"] == CYBER.isoformat()
    assert s["peak_units"] == 105  # 100 de A + 5 de B
    e = out["peaks"]["units"][0]
    assert e["event"] == "cyber_monday" and e["season_offset"] == 4
    assert e["price"] == pytest.approx((100 * 15 + 5 * 40) / 105)
    assert e["units_vs_median"] == pytest.approx(105 / 15)
    assert out["peaks"]["sales"][0]["date"] == CYBER.isoformat()


def test_the_price_index_is_against_each_product_typical_price_not_the_mix():
    e = analyze(history(), start=FIRST, end=LAST)["peaks"]["units"][0]
    # A a $15 contra su típico $20 (-25 %) y B a su precio de siempre: el índice mezclado sale de lo esperado, no del precio medio
    expected = (100 * 15 + 5 * 40) / (100 * 20 + 5 * 40) - 1
    assert e["price_index"] == pytest.approx(expected)
    assert e["neighbor_price_index"] == pytest.approx(0, abs=1e-9)
    assert e["neighbor_units"] == pytest.approx((5 * 15 + 40) / 6)  # 5 días normales y el de B con 30


def test_the_peak_day_is_broken_down_by_product_and_channel():
    e = analyze(history(), start=FIRST, end=LAST)["peaks"]["units"][0]
    assert [x["sku"] for x in e["top_skus"]] == ["A", "B"]
    assert e["top_skus"][0]["price_index"] == pytest.approx(-0.25)
    assert {c["channel"] for c in e["channels"]} == {"amazon", "tiktok_shop"}
    assert sum(c["share"] for c in e["channels"]) == pytest.approx(1.0)
    assert e["refund_rate"] == pytest.approx(150 / (100 * 15 + 5 * 40))


def test_a_single_channel_view_only_sees_its_own_sales():
    out = analyze(history(), start=FIRST, end=LAST, channel="tiktok_shop")
    assert out["summary"]["peak_date"] == (T + timedelta(days=7)).isoformat()
    assert out["summary"]["peak_units"] == 30
    assert out["params"]["channel"] == "tiktok_shop"
    assert out["peaks"]["units"][0]["channels"][0]["channel"] == "tiktok_shop"


def test_a_single_product_view_has_no_product_breakdown():
    out = analyze(history(), start=FIRST, end=LAST, sku="A")
    assert out["summary"]["peak_units"] == 100
    assert out["peaks"]["units"][0]["top_skus"] == []
    assert [x["sku"] for x in out["skus"]] == ["A"]


def test_top_lists_are_sorted_and_limited():
    out = analyze(history(), start=FIRST, end=LAST, top=3)
    units = [e["units"] for e in out["peaks"]["units"]]
    assert len(units) == 3 and units == sorted(units, reverse=True)
    assert sum(1 for p in out["series"] if p["peak"]) == 3


def test_the_series_covers_every_day_and_marks_peaks():
    out = analyze(history(), start=FIRST, end=LAST)
    assert len(out["series"]) == out["params"]["range_days"] == (LAST - FIRST).days + 1
    peak = next(p for p in out["series"] if p["date"] == CYBER.isoformat())
    assert peak["peak"] and peak["units"] == 105


def test_each_season_reports_its_peak_and_share():
    out = analyze(history())
    (season,) = out["seasons"]
    assert season["year"] == 2026 and season["entry"]["date"] == CYBER.isoformat()
    assert 0 < season["peak_share"] < 1 and 0 < season["coverage"] <= 1
    assert season["entry"]["units_vs_median"] > 1


def test_seasons_barely_touched_by_the_history_are_left_out():
    rows = [
        row(date(2026, 1, 2) + timedelta(days=i), 5, 20.0)
        for i in range(MIN_SEASON_DAYS - 1)
    ]
    assert analyze(rows)["seasons"] == []


def test_product_peaks_include_their_day_and_multiple():
    out = analyze(history(), start=FIRST, end=LAST)
    by = {x["sku"]: x for x in out["skus"]}
    assert by["A"]["peak_date"] == CYBER.isoformat() and by["A"]["peak_units"] == 100
    assert by["A"]["peak_vs_median"] == pytest.approx(10)
    assert by["A"]["peak_price_index"] == pytest.approx(-0.25)
    assert by["B"]["peak_date"] == (T + timedelta(days=7)).isoformat()


def test_price_buckets_group_rows_by_price_index():
    out = analyze(history(), start=FIRST, end=LAST)
    assert len(out["buckets"]) == len(BUCKETS)
    by_lo = {b["lo"]: b for b in out["buckets"]}
    deep = by_lo[-0.25]  # el -25 % exacto cae en el rango -25 a -15
    assert deep["rows"] == 1 and not deep["enough"]
    normal = by_lo[-0.05]
    assert normal["enough"]
    assert normal["avg_volume_ratio"] == pytest.approx(1.0, abs=0.05)
    assert deep["avg_volume_ratio"] == pytest.approx(10)


def test_weekdays_cover_the_week():
    out = analyze(history(), start=FIRST, end=LAST)
    assert [w["weekday"] for w in out["weekdays"]] == list(range(7))
    assert sum(w["days"] for w in out["weekdays"]) == out["params"]["days_with_sales"]


def test_default_range_is_the_last_year_of_history():
    rows = [
        row(date(2024, 1, 1) + timedelta(days=i), 5 + i % 3, 20.0) for i in range(700)
    ]
    out = analyze(rows)
    p = out["params"]
    assert p["end_effective"] == rows[-1].day.isoformat()
    assert p["range_days"] == 365


def test_range_end_is_cut_at_the_last_day_with_sales():
    out = analyze(history(), start=FIRST, end=LAST + timedelta(days=200))
    assert out["params"]["end_effective"] == LAST.isoformat()


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"sku": "ZZZ"}, "unknown_sku"),
        ({"channel": "walmart"}, "unknown_channel"),
        (
            {"start": LAST + timedelta(days=5), "end": LAST + timedelta(days=9)},
            "no_data_in_range",
        ),
        ({"start": LAST, "end": FIRST}, "bad_range"),
        ({"start": date(2020, 1, 1), "end": date(2023, 1, 1)}, "no_data_in_range"),
    ],
)
def test_errors_are_reported_with_a_code(kwargs, code):
    assert analyze(history(), **kwargs)["error"] == code


def test_a_range_longer_than_the_maximum_is_refused():
    rows = [
        row(date(2022, 1, 1) + timedelta(days=i), 5, 20.0)
        for i in range(MAX_RANGE_DAYS + 200)
    ]
    out = analyze(rows, start=rows[0].day, end=rows[-1].day)
    assert out == {"error": "range_too_long", "max_days": MAX_RANGE_DAYS}


def test_empty_history_and_a_sku_without_sales_in_the_channel():
    assert analyze([]) == {"error": "no_history"}
    assert (
        analyze(history(), sku="B", channel="amazon")["error"] == "no_sales_in_channel"
    )


def test_season_helpers_follow_thanksgiving_and_january_belongs_to_the_previous_season():
    assert (
        season_year(date(2027, 1, 3)) == 2026 and season_year(date(2026, 12, 1)) == 2026
    )
    assert season_offset(T) == 0 and season_offset(CYBER) == 4
    assert in_season(T) and not in_season(date(2026, 6, 1))


# ---------------------------------------------------------------------------------------------- endpoint
@pytest.mark.asyncio
async def test_peaks_endpoint_answers_and_validates_in_both_languages(maker):  # noqa: F811
    async with _client(maker) as c:
        base = "/api/inventory-simulator/peaks"
        ok = await c.get(base, params={"sku": "XMAS-1"})
        none = await c.get(base, params={"sku": "NOPE"})
        bad = await c.get(base, params={"start": "2026-12-10", "end": "2026-12-01"})
        bad_en = await c.get(
            base,
            params={"start": "2026-12-10", "end": "2026-12-01"},
            headers={"Accept-Language": "en"},
        )
        long = await c.get(base, params={"start": "2020-01-01", "end": "2026-12-01"})
        long_en = await c.get(
            base,
            params={"start": "2020-01-01", "end": "2026-12-01"},
            headers={"Accept-Language": "en"},
        )
        top = await c.get(base, params={"top": 1})
    assert ok.status_code == 200, ok.text
    assert {
        "params",
        "summary",
        "peaks",
        "seasons",
        "skus",
        "buckets",
        "weekdays",
        "series",
    } <= set(ok.json())
    assert none.status_code == 404
    assert bad.status_code == bad_en.status_code == 422
    assert (
        "fecha de inicio" in bad.json()["detail"]
        and "start date" in bad_en.json()["detail"]
    )
    assert long.status_code == long_en.status_code == 422
    assert str(MAX_RANGE_DAYS) in long.json()["detail"]
    assert "days" in long_en.json()["detail"]
    assert top.status_code == 422
