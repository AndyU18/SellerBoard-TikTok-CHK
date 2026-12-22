"""¿Qué hubiera pasado con stock ilimitado?: quiebre inferido en temporada, recorte al rango, canal contra general y errores."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow, thanksgiving
from app.inventory_simulator_whatif import MAX_RANGE_DAYS, analyze, season_years
from tests.test_inventory_simulator import _client, maker  # noqa: F401

T25 = thanksgiving(2025)
T26 = thanksgiving(2026)
GAP = (
    T26 + timedelta(days=-3),
    T26 + timedelta(days=4),
)  # quiebre de Amazon para A: 8 días en temporada
LAST = T26 + timedelta(days=30)


def _season(rows, year, channel, sku, per_day, price, gap=None, refund_rate=0.1):
    t = thanksgiving(year)
    for k in range(-60, 41):
        day = t + timedelta(days=k)
        if year == 2026 and day > LAST:
            break
        out = gap is not None and gap[0] <= day <= gap[1]
        n = 0 if out else per_day
        if n:
            rows.append(
                HistoryRow(
                    day,
                    channel,
                    sku,
                    n,
                    n * price,
                    n * price * refund_rate,
                    n * price * 0.15,
                    n * 3.0,
                )
            )


def history():
    rows: list[HistoryRow] = []
    for year in (2025, 2026):
        gap = GAP if year == 2026 else None
        _season(rows, year, "amazon", "A", 20, 10.0, gap)
        _season(rows, year, "amazon", "B", 12, 25.0)
        _season(rows, year, "tiktok", "A", 8, 10.0)  # TikTok sí tuvo A en esos días
    return rows


RANGE = (T26 - timedelta(days=10), T26 + timedelta(days=10))


def test_a_stockout_inside_the_range_becomes_lost_units_valued_at_the_range_price():
    out = analyze(history(), start=RANGE[0], end=RANGE[1], sku="A", channel="amazon")
    s = out["summary"]
    assert s["lost_units"] > 40
    assert s["lost_revenue"] == pytest.approx(s["lost_units"] * 10.0)
    assert s["unlimited_units"] == pytest.approx(s["units"] + s["lost_units"])
    assert s["skus_with_stockout"] == 1
    run = out["runs"][0]
    assert run["sku"] == "A" and RANGE[0].isoformat() <= run["start"] <= run["end"]


def test_extra_returns_and_profit_use_the_product_own_rates():
    s = analyze(history(), start=RANGE[0], end=RANGE[1], sku="A", channel="amazon")[
        "summary"
    ]
    assert s["extra_returns"] == pytest.approx(s["lost_revenue"] * 0.1)
    assert s["extra_fees"] == pytest.approx(s["lost_revenue"] * 0.15)
    expected = s["lost_revenue"] * (1 - 0.1 - 0.15) - s["lost_units"] * 3.0
    assert s["extra_profit"] == pytest.approx(expected)
    assert s["unlimited_refunds"] == pytest.approx(s["refunds"] + s["extra_returns"])


def test_the_range_clips_the_lost_units():
    wide = analyze(history(), start=RANGE[0], end=RANGE[1], sku="A", channel="amazon")
    narrow = analyze(
        history(),
        start=T26 - timedelta(days=3),
        end=T26,
        sku="A",
        channel="amazon",
    )
    assert 0 < narrow["summary"]["lost_units"] < wide["summary"]["lost_units"]
    days_out = [d for d in narrow["series"] if d["lost_units"] > 0]
    assert len(days_out) <= 4


def test_a_range_with_no_stockout_loses_nothing():
    out = analyze(
        history(),
        start=T25 - timedelta(days=10),
        end=T25 + timedelta(days=10),
        sku="A",
        channel="amazon",
    )
    assert out["summary"]["lost_units"] == 0
    assert out["summary"]["unlimited_units"] == out["summary"]["units"]


def test_the_series_has_one_point_per_day_and_marks_the_season():
    out = analyze(history(), start=RANGE[0], end=RANGE[1], channel="amazon")
    assert len(out["series"]) == out["params"]["range_days"] == 21
    assert all(p["in_season"] for p in out["series"])
    off = analyze(
        history(),
        start=date(2026, 3, 1),
        end=date(2026, 3, 5),
        channel="amazon",
    )
    assert off.get("error") == "no_data_in_range" or not any(
        p["in_season"] for p in off["series"]
    )


def test_a_stockout_in_one_channel_is_not_inferred_for_the_other():
    tik = analyze(history(), start=RANGE[0], end=RANGE[1], sku="A", channel="tiktok")
    assert tik["summary"]["lost_units"] == pytest.approx(0, abs=1.0)
    amz = analyze(history(), start=RANGE[0], end=RANGE[1], sku="A", channel="amazon")
    assert amz["summary"]["lost_units"] > tik["summary"]["lost_units"] + 30


def test_general_view_adds_the_channels():
    gen = analyze(history(), start=RANGE[0], end=RANGE[1])
    amz = analyze(history(), start=RANGE[0], end=RANGE[1], channel="amazon")
    tik = analyze(history(), start=RANGE[0], end=RANGE[1], channel="tiktok")
    assert gen["summary"]["units"] == pytest.approx(
        amz["summary"]["units"] + tik["summary"]["units"]
    )
    assert gen["params"]["channel"] is None
    assert gen["params"]["channels"] == ["amazon", "tiktok"]


def test_the_end_is_cut_at_the_last_day_of_history():
    out = analyze(history(), start=RANGE[0], end=LAST + timedelta(days=100))
    p = out["params"]
    assert p["end_effective"] == LAST.isoformat()
    assert p["range_days"] == (LAST - RANGE[0]).days + 1


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"sku": "ZZZ"}, "unknown_sku"),
        ({"channel": "walmart"}, "unknown_channel"),
    ],
)
def test_unknown_scope_is_reported(kwargs, code):
    out = analyze(history(), start=RANGE[0], end=RANGE[1], **kwargs)
    assert out == {"error": code}


def test_a_sku_that_does_not_sell_in_the_channel_is_reported():
    rows = history() + [
        HistoryRow(T26, "walmart", "W", 3, 30.0, 0.0, 0.0, 0.0),
    ]
    out = analyze(rows, start=RANGE[0], end=RANGE[1], sku="W", channel="amazon")
    assert out == {"error": "no_sales_in_channel"}


def test_a_range_after_the_history_says_where_it_ends():
    out = analyze(
        history(), start=LAST + timedelta(days=5), end=LAST + timedelta(days=9)
    )
    assert out["error"] == "no_data_in_range"
    assert out["last_day"] == LAST.isoformat()


def test_empty_history_is_an_error_not_a_crash():
    assert analyze([], start=RANGE[0], end=RANGE[1]) == {"error": "no_history"}


def test_season_years_pick_the_seasons_that_touch_the_range():
    assert season_years(date(2026, 1, 2), date(2026, 1, 5)) == [2025]
    assert season_years(date(2026, 3, 1), date(2026, 3, 20)) == []
    assert 2026 in season_years(date(2026, 11, 1), date(2026, 12, 1))


# ---------------------------------------------------------------------------------------------- endpoint
@pytest.mark.asyncio
async def test_whatif_endpoint_validates_the_range_and_speaks_both_languages(maker):  # noqa: F811
    async with _client(maker) as c:
        base = "/api/inventory-simulator/whatif"
        r = await c.get(base, params={"start": "2026-12-10", "end": "2026-12-01"})
        assert r.status_code == 422
        assert "fecha de inicio" in r.json()["detail"]
        r = await c.get(
            base,
            params={"start": "2026-12-10", "end": "2026-12-01"},
            headers={"Accept-Language": "en"},
        )
        assert r.status_code == 422
        assert "start date" in r.json()["detail"]
        r = await c.get(base, params={"start": "2020-01-01", "end": "2026-12-01"})
        assert r.status_code == 422
        assert str(MAX_RANGE_DAYS) in r.json()["detail"]
        r = await c.get(base, params={"start": "2026-11-01", "end": "2026-12-01"})
        assert r.status_code in (200, 404), r.text
