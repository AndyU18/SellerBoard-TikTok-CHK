"""Validación del pronóstico por canal: cortes, ausencia de fuga de datos, métricas y lecturas clave."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise

from app.inventory_simulator import HistoryRow, thanksgiving
from app.inventory_simulator_validation import (
    MIN_CUTOFFS,
    channels_to_test,
    cutoff_dates,
    evaluate_cutoff,
    findings_for,
    forecast_window,
    naive_forecast,
    summarize,
    validate,
    window_units,
)

TODAY = date(2026, 12, 20)


def hist(
    channel: str, start: date, end: date, per_day: int, sku: str = "A"
) -> list[HistoryRow]:
    out = []
    d = start
    while d <= end:
        out.append(
            HistoryRow(
                d,
                channel,
                sku,
                per_day,
                per_day * 20.0,
                0.0,
                per_day * 2.0,
                per_day * 6.0,
            )
        )
        d += timedelta(days=1)
    return out


def two_seasons(per_day_now: int = 10) -> list[HistoryRow]:
    """Una temporada completa el año anterior con pico en Thanksgiving y la actual hasta el 17-dic."""
    rows: list[HistoryRow] = []
    for year, last in ((2025, date(2026, 1, 31)), (2026, date(2026, 12, 17))):
        t = thanksgiving(year)
        d = date(year, 8, 1)
        while d <= last:
            k = (d - t).days
            n = 4 + (16 if -10 <= k <= 10 else 0) if year == 2025 else per_day_now
            rows.append(
                HistoryRow(d, "amazon", "A", n, n * 20.0, 0.0, n * 2.0, n * 6.0)
            )
            d += timedelta(days=1)
    return rows


def rec(
    cutoff: str, pred: float, real: int, naive: float, lo: float = 0, hi: float = 1e9
) -> dict:
    return {
        "cutoff": cutoff,
        "predicted": pred,
        "p10": lo,
        "p50": pred,
        "p90": hi,
        "real": real,
        "naive": naive,
        "in_band": lo <= real <= hi,
    }


def test_cutoffs_are_weekly_and_leave_room_for_the_horizon() -> None:
    cuts = cutoff_dates(date(2026, 9, 27), date(2026, 12, 17), 7)
    assert cuts[-1] == date(2026, 12, 10) and cuts[0] >= date(2026, 9, 27)
    assert all((b - a).days == 7 for a, b in pairwise(cuts))
    assert all(c + timedelta(days=7) <= date(2026, 12, 17) for c in cuts)


def test_window_and_naive_forecast() -> None:
    rows = hist("amazon", date(2026, 11, 1), date(2026, 11, 30), 3)
    assert window_units(rows, date(2026, 11, 10), date(2026, 11, 20)) == 30  # (10, 20]
    assert naive_forecast(rows, date(2026, 11, 20), 14) == 7 * 3 * 2


def test_forecast_uses_only_data_up_to_the_cutoff() -> None:
    rows = two_seasons()
    cutoff = date(2026, 11, 20)
    base = forecast_window(rows, [], "amazon", cutoff, 7)
    # cambiar por completo lo que pasó DESPUÉS del corte no puede mover el pronóstico
    changed = [
        r if r.day <= cutoff else HistoryRow(r.day, r.channel, r.sku, 500, 1e4, 0, 0, 0)
        for r in rows
    ]
    assert base is not None
    assert forecast_window(changed, [], "amazon", cutoff, 7) == base


def test_channel_without_recent_sales_cannot_be_forecast() -> None:
    rows = two_seasons() + hist("walmart", date(2026, 11, 1), date(2026, 11, 3), 1)
    assert forecast_window(rows, [], "walmart", date(2026, 11, 20), 7) is None


def test_evaluate_cutoff_compares_with_what_sold_afterwards() -> None:
    rows = two_seasons(per_day_now=10)
    r = evaluate_cutoff(rows, [], "amazon", date(2026, 11, 20), 7)
    assert r is not None and r["real"] == 70 and r["naive"] == 70
    assert r["p10"] <= r["p50"] <= r["p90"] and isinstance(r["in_band"], bool)


def test_channels_to_test_filters_small_channels() -> None:
    rows = two_seasons() + hist("walmart", date(2026, 11, 1), date(2026, 11, 5), 2)
    assert channels_to_test(rows, date(2026, 9, 27)) == ["amazon"]


def test_summary_metrics() -> None:
    records = [rec(f"2026-11-{d:02d}", 120, 100, 100, 80, 130) for d in (1, 8, 15, 22)]
    s = summarize(records)
    assert (
        s["n"] == 4 and s["bias"] == 0.2 and s["wape"] == 0.2 and s["wape_naive"] == 0.0
    )
    assert s["skill"] is None and s["coverage"] == 1.0 and s["level"] == "good"
    assert s["correction"] == round(400 / 480, 3)


def test_negative_skill_means_worse_than_naive_and_downgrades_level() -> None:
    records = [rec(f"2026-11-{d:02d}", 120, 100, 105) for d in (1, 8, 15, 22)]
    s = summarize(records)
    assert (
        s["skill"] < 0 and s["wape"] < 0.3 and s["level"] == "fair"
    )  # sin la rebaja sería "good"
    assert {f["code"] for f in findings_for(s)} >= {"worse_than_naive"}


def test_season_shift_is_detected_from_early_and_late_bias() -> None:
    early = [rec(f"2026-10-{d:02d}", 10, 100, 80) for d in (1, 8)]
    late = [rec(f"2026-12-{d:02d}", 300, 100, 80) for d in (1, 8)]
    s = summarize(early + late)
    assert s["bias_early"] < -0.25 < 0.25 < s["bias_late"]
    assert "season_shifted" in {f["code"] for f in findings_for(s)}


def test_too_few_cutoffs_gives_no_verdict() -> None:
    s = summarize([rec("2026-11-01", 10, 10, 10)])
    assert s["level"] == "unknown" and s["bias_early"] is None
    assert findings_for(s) == [{"code": "too_few", "n": 1, "min": MIN_CUTOFFS}]


def test_validate_full_report_shape() -> None:
    report = validate(two_seasons(), [], horizons=(7,), n_sims=200, today=TODAY)
    assert report["horizons"] == [7] and [c["channel"] for c in report["channels"]] == [
        "amazon"
    ]
    block = report["channels"][0]["horizons"]["7"]
    assert block["summary"]["n"] == len(block["records"]) >= MIN_CUTOFFS
    assert all(r["cutoff"] >= report["season_from"] for r in block["records"])


def test_validate_empty_history() -> None:
    assert validate([], [], today=TODAY)["channels"] == []
