"""Inteligencia de períodos: comparaciones justas, granularidad, medias móviles y eventos (funciones puras)."""

from datetime import date

import pytest

from app import time_intel as ti

TODAY = date(2026, 12, 15)  # martes


def test_auto_granularity_follows_the_range_length():
    assert ti.auto_granularity(date(2026, 12, 1), date(2026, 12, 2)) == "day"
    assert ti.auto_granularity(date(2026, 11, 1), date(2026, 12, 15)) == "day"  # 45 días
    assert ti.auto_granularity(date(2026, 10, 1), date(2026, 12, 15)) == "week"  # 76 días
    assert ti.auto_granularity(date(2026, 6, 20), date(2026, 12, 15)) == "week"  # 179 días
    assert ti.auto_granularity(date(2026, 1, 1), date(2026, 12, 15)) == "month"


def test_buckets_cover_gaps_and_use_monday_weeks_and_calendar_quarters():
    assert ti.bucket_start(date(2026, 12, 2), "week") == date(2026, 11, 30)  # miércoles -> lunes
    assert ti.bucket_start(date(2026, 11, 17), "quarter") == date(2026, 10, 1)
    assert ti.next_bucket(date(2026, 10, 1), "quarter") == date(2027, 1, 1)
    assert ti.next_bucket(date(2026, 12, 1), "month") == date(2027, 1, 1)
    days = ti.buckets(date(2026, 12, 1), date(2026, 12, 4), "day")
    assert days == [date(2026, 12, d) for d in (1, 2, 3, 4)]
    assert ti.buckets(date(2026, 11, 20), date(2027, 1, 5), "month") == [
        date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]


def test_yoy_weekday_aligns_the_day_of_the_week():
    r = ti.resolve(date(2026, 12, 2), date(2026, 12, 2), "yoy_weekday", TODAY)
    assert r.cmp_start == r.cmp_end == date(2025, 12, 3)
    assert date(2026, 12, 2).weekday() == date(2025, 12, 3).weekday() == 2  # miércoles contra miércoles
    calendar_yoy = ti.resolve(date(2026, 12, 2), date(2026, 12, 2), "yoy_calendar", TODAY)
    assert calendar_yoy.cmp_start == date(2025, 12, 2)  # la misma fecha cae en martes: no es el modo por defecto


def test_like_for_like_cuts_the_previous_month_at_the_same_day():
    # MTD: 1-15 de diciembre (el rango pedido llega al fin de mes pero hoy es 15).
    r = ti.resolve(date(2026, 12, 1), date(2026, 12, 31), "like_for_like", TODAY)
    assert r.open_period and r.end == TODAY and r.full_end == date(2026, 12, 31)
    assert (r.cmp_start, r.cmp_end) == (date(2026, 11, 1), date(2026, 11, 15))
    assert not r.normalized and r.full_days == 31


def test_like_for_like_does_not_overflow_a_shorter_previous_month():
    r = ti.resolve(date(2026, 3, 1), date(2026, 3, 31), "like_for_like", date(2026, 3, 31))
    assert (r.cmp_start, r.cmp_end) == (date(2026, 2, 1), date(2026, 2, 28))  # febrero tiene 28 días
    assert r.normalized  # 31 vs 28 días: se normaliza


def test_previous_period_and_closed_ranges_are_not_trimmed():
    r = ti.resolve(date(2026, 11, 1), date(2026, 11, 30), "previous", TODAY)
    assert not r.open_period and r.end == date(2026, 11, 30)
    assert (r.cmp_start, r.cmp_end) == (date(2026, 10, 2), date(2026, 10, 31))  # 30 días justos antes


def test_custom_ranges_of_different_length_are_normalized():
    r = ti.resolve(date(2026, 11, 27), date(2026, 11, 29), "custom", TODAY,
                   cmp_start=date(2026, 10, 1), cmp_end=date(2026, 10, 30))
    assert r.days == 3 and r.cmp_days == 30 and r.normalized


def test_custom_requires_both_dates_and_valid_order():
    with pytest.raises(ti.PeriodError):
        ti.resolve(date(2026, 11, 1), date(2026, 11, 3), "custom", TODAY)
    with pytest.raises(ti.PeriodError):
        ti.resolve(date(2026, 11, 3), date(2026, 11, 1), "previous", TODAY)
    with pytest.raises(ti.PeriodError):
        ti.resolve(date(2026, 11, 1), date(2026, 11, 3), "nope", TODAY)  # type: ignore[arg-type]


def test_movable_events_and_day_zero_alignment():
    assert ti.thanksgiving(2026) == date(2026, 11, 26)
    assert ti.event_date("black_friday", 2026) == date(2026, 11, 27)
    assert ti.event_date("black_friday", 2025) == date(2025, 11, 28)
    assert ti.event_date("cyber_monday", 2026) == date(2026, 11, 30)
    assert ti.event_date("buen_fin", 2025) == date(2025, 11, 14)
    assert ti.event_date("christmas", 2026) == date(2026, 12, 25)
    assert ti.easter(2026) == date(2026, 4, 5) and ti.easter(2025) == date(2025, 4, 20)
    assert ti.event_date("semana_santa", 2026) == date(2026, 3, 29)
    assert ti.event_date("mothers_day", 2026) == date(2026, 5, 10)

    # Black Friday 2026 con 3 días antes y 3 después, contra el mismo tramo alrededor del de 2025.
    r = ti.resolve(date(2026, 11, 24), date(2026, 11, 30), "event", TODAY, event="black_friday", event_year=2026)
    assert (r.cmp_start, r.cmp_end) == (date(2025, 11, 25), date(2025, 12, 1))
    assert (date(2026, 11, 27) - r.start) == (date(2025, 11, 28) - r.cmp_start)  # el día 0 queda en la misma posición
    with pytest.raises(ti.PeriodError):
        ti.resolve(date(2026, 11, 24), date(2026, 11, 30), "event", TODAY)
    with pytest.raises(ti.PeriodError):
        ti.event_date("no_existe", 2026)


def test_shift_year_handles_leap_day():
    assert ti.shift_year(date(2028, 2, 29), -1) == date(2027, 2, 28)


def test_rolling_average_waits_for_a_full_window():
    out = ti.rolling_average([1, 2, 3, 4, 5, 6, 7, 8], 7)
    assert out[:6] == [None] * 6
    assert out[6] == 4.0 and out[7] == 5.0
    with pytest.raises(ti.PeriodError):
        ti.rolling_average([1, 2, 3], 5)


def test_run_rate_and_pct_change_never_divide_by_zero():
    assert ti.run_rate(1500, 15, 31) == 3100.0
    assert ti.run_rate(0, 0, 31) is None
    assert ti.pct_change(120, 100) == 0.2
    assert ti.pct_change(80, 100) == -0.2
    assert ti.pct_change(50, 0) is None and ti.pct_change(50, None) is None
