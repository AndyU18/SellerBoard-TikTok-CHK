"""Detección de anomalías: línea base por día de la semana, materialidad, razones, costos y alertas."""

from __future__ import annotations

from datetime import date, timedelta

from app.anomalies import (
    MIN_BASELINE_POINTS,
    anomaly_alerts_from,
    baseline_for,
    build_report,
    cost_drift,
    daily_values,
    detect_series,
    judge,
)

TODAY = date(2026, 12, 20)


def row(day: date, gross: float = 1000.0, **over: float) -> dict:
    base = {
        "day": day,
        "channel": "tiktok_shop",
        "orders": 20.0,
        "units": 30.0,
        "gross": gross,
        "fees": gross * 0.08,
        "shipping": gross * 0.10,
        "refunds": gross * 0.02,
        "ads": 0.0,
        "cogs": gross * 0.30,
        "profit": gross * 0.30,
    }
    base.update(over)
    return base


def history(days: int = 60, last: date = TODAY) -> list[dict]:
    return [row(last - timedelta(days=i)) for i in range(days)]


def test_baseline_uses_same_weekday_only() -> None:
    day = date(2026, 12, 14)
    values = {day - timedelta(days=7 * k): float(k) for k in range(1, 8)}
    values[day - timedelta(days=3)] = 999.0  # otro día de la semana: no cuenta
    assert baseline_for(values, day) == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]


def test_judge_needs_enough_history() -> None:
    assert judge(10, [1.0] * (MIN_BASELINE_POINTS - 1), "amount", 1.0, 0.0) is None


def test_stable_series_has_no_anomalies() -> None:
    report = build_report(history(), [], TODAY)
    assert report["anomalies"] == []
    assert report["summary"]["anomalies"] == 0


def test_sales_drop_is_flagged_as_bad() -> None:
    rows = history()
    for r in rows:
        if r["day"] == TODAY - timedelta(days=1):
            r.update(
                gross=200.0,
                orders=4.0,
                units=6.0,
                profit=40.0,
                fees=16.0,
                shipping=20.0,
                refunds=4.0,
                cogs=60.0,
            )
    report = build_report(rows, [], TODAY)
    sales = [a for a in report["anomalies"] if a["metric"] == "sales"]
    assert len(sales) == 1
    assert sales[0]["direction"] == "down" and sales[0]["good"] is False
    assert sales[0]["severity"] == "critical"
    assert sales[0]["expected"] == 1000.0


def test_sales_spike_is_flagged_as_good() -> None:
    rows = history()
    for r in rows:
        if r["day"] == TODAY - timedelta(days=2):
            r.update(gross=3000.0)
    report = build_report(rows, [], TODAY)
    spike = [a for a in report["anomalies"] if a["metric"] == "sales"]
    assert spike and spike[0]["direction"] == "up" and spike[0]["good"] is True


def test_rate_polarity_refund_up_is_bad() -> None:
    rows = history()
    for r in rows:
        if r["day"] == TODAY - timedelta(days=1):
            r["refunds"] = 400.0  # 40 % de reembolsos contra 2 % normal
    report = build_report(rows, [], TODAY)
    refund = [a for a in report["anomalies"] if a["metric"] == "refund_rate"]
    assert refund and refund[0]["good"] is False


def test_small_change_is_not_material() -> None:
    values = {TODAY - timedelta(days=7 * k): 1000.0 for k in range(1, 7)}
    assert (
        judge(1100.0, baseline_for(values, TODAY), "amount", 1.0, 50.0)["flagged"]
        is False
    )


def test_missing_day_counts_as_zero() -> None:
    rows = [r for r in history() if r["day"] != TODAY - timedelta(days=1)]
    report = build_report(rows, [], TODAY)
    missing = (TODAY - timedelta(days=1)).isoformat()
    sales = [
        a for a in report["anomalies"] if a["metric"] == "sales" and a["day"] == missing
    ]
    assert sales and sales[0]["value"] == 0


def test_rate_is_none_when_day_has_almost_no_sales() -> None:
    first = TODAY - timedelta(days=3)
    values = daily_values([row(TODAY, gross=5.0)], first, TODAY)
    assert values["margin"][TODAY] is None
    assert values["sales"][first] == 0.0


def test_detect_series_marks_each_window_day() -> None:
    values = daily_values(history(), TODAY - timedelta(days=59), TODAY)
    window = [TODAY - timedelta(days=i) for i in range(6, -1, -1)]
    out = detect_series(values["sales"], window, "sales")
    assert [r["day"] for r in out] == [d.isoformat() for d in window]
    assert all(not r["flagged"] for r in out)


def test_stale_channel_is_reported() -> None:
    rows = history(last=TODAY - timedelta(days=5))
    report = build_report(rows, [], TODAY)
    assert report["summary"]["stale_channels"] == ["tiktok_shop"]
    assert any(
        "sin actualizar" in a["title"] for a in anomaly_alerts_from(report, "es")
    )
    assert any("not updated" in a["title"] for a in anomaly_alerts_from(report, "en"))


def test_cost_drift_flags_only_material_changes() -> None:
    sku = []
    for i in range(70):
        day = TODAY - timedelta(days=i)
        recent = i < 14
        sku.append(
            {
                "sku": "A",
                "day": day,
                "units": 5.0,
                "cogs": 5.0 * (12.0 if recent else 10.0),
            }
        )
        sku.append(
            {
                "sku": "B",
                "day": day,
                "units": 5.0,
                "cogs": 5.0 * (10.4 if recent else 10.0),
            }
        )
    drift = cost_drift(sku, TODAY)
    assert [d["sku"] for d in drift] == ["A"]
    assert drift[0]["change"] == 0.2


def test_alerts_only_for_recent_bad_deviations() -> None:
    rows = history()
    for r in rows:
        if r["day"] == TODAY - timedelta(days=15):
            r.update(gross=100.0)  # malo pero viejo
        if r["day"] == TODAY - timedelta(days=1):
            r.update(gross=150.0)  # malo y reciente
    report = build_report(rows, [], TODAY)
    ids = [a["id"] for a in anomaly_alerts_from(report, "es") if ":sales:" in a["id"]]
    assert ids == [
        f"anomaly:tiktok_shop:sales:{(TODAY - timedelta(days=1)).isoformat()}"
    ]
