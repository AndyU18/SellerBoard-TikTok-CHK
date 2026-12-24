"""Confianza en las cifras: atraso, huecos, día parcial, SKU sin costo, comisión en cero y reembolsos abiertos."""

from __future__ import annotations

from datetime import date, timedelta

from app.data_trust import assess, channel_freshness, detect_issues, kpi_levels

TODAY = date(2026, 12, 20)


def row(
    day: date,
    *,
    sku: str = "A",
    channel: str = "walmart",
    units: int = 2,
    sales: float = 100.0,
    cogs: float = 30.0,
    fees: float = 10.0,
) -> dict:
    return {
        "date": day,
        "channel": channel,
        "sku": sku,
        "units": units,
        "gross_sales": sales,
        "platform_fees": fees,
        "cogs": cogs,
        "refund_amount": 0.0,
    }


def month(**kw) -> list[dict]:
    return [row(TODAY - timedelta(days=i), **kw) for i in range(1, 31)]


START, END = TODAY - timedelta(days=30), TODAY - timedelta(days=1)
LAST = {"walmart": TODAY - timedelta(days=1)}


def codes(issues: list[dict]) -> set[str]:
    return {i["code"] for i in issues}


def test_clean_old_range_has_no_issues() -> None:
    start, end = TODAY - timedelta(days=60), TODAY - timedelta(days=31)
    rows = [row(start + timedelta(days=i)) for i in range(30)]
    assert detect_issues(rows, LAST, start, end, TODAY) == []
    assert assess(rows, LAST, start, end, TODAY)["summary"]["level"] == "ok"


def test_stale_channel_levels() -> None:
    last = {"walmart": TODAY - timedelta(days=9)}
    issue = next(
        i
        for i in detect_issues(month(), last, START, END, TODAY)
        if i["code"] == "stale"
    )
    assert issue["level"] == "danger" and issue["channels"][0]["days"] == 8
    warn = next(
        i
        for i in detect_issues(
            month(), {"walmart": TODAY - timedelta(days=3)}, START, END, TODAY
        )
        if i["code"] == "stale"
    )
    assert warn["level"] == "warning"


def test_gaps_inside_range_are_reported_but_not_edges() -> None:
    rows = [
        r
        for r in month()
        if r["date"] not in (TODAY - timedelta(days=10), TODAY - timedelta(days=11))
    ]
    fresh = channel_freshness(rows, LAST, START, END, TODAY)[0]
    assert fresh["gap_days"] == 2 and fresh["stale_days"] == 0
    assert "gaps" in codes(detect_issues(rows, LAST, START, END, TODAY))


def test_a_recently_read_channel_is_not_stale_and_sparse_channels_have_no_gaps() -> None:
    last = {"walmart": TODAY - timedelta(days=10)}
    assert "stale" in codes(detect_issues(month(), last, START, END, TODAY))
    # leído hoy: sin ventas en 10 días no es atraso
    assert "stale" not in codes(detect_issues(month(), last, START, END, TODAY, {"walmart": TODAY}))
    # un canal con ventas en pocos días (cada 5) no tiene "huecos"
    rows = [row(START + timedelta(days=i)) for i in range(0, 25, 5)]
    assert "gaps" not in codes(detect_issues(rows, LAST, START, END, TODAY))


def test_ads_missing_when_an_advertising_channel_sells_with_zero_spend() -> None:
    sells = month(channel="tiktok_shop")
    issue = next(i for i in detect_issues(sells, {"tiktok_shop": TODAY}, START, END, TODAY) if i["code"] == "ads_missing")
    assert issue["level"] == "warning" and issue["channels"] == ["tiktok_shop"]
    assert {"ads", "net_profit", "contribution"} <= {k for k, v in kpi_levels([issue]).items() if v["issues"]}
    paid = [{**r, "ad_spend": 5.0} for r in sells]
    assert "ads_missing" not in codes(detect_issues(paid, {"tiktok_shop": TODAY}, START, END, TODAY))
    assert "ads_missing" not in codes(detect_issues(month(), LAST, START, END, TODAY))  # Walmart no tiene publicidad conocida


def test_today_in_range_is_partial() -> None:
    issues = detect_issues(month(), {"walmart": TODAY}, START, TODAY, TODAY)
    assert "today_partial" in codes(issues)
    assert "today_partial" not in codes(detect_issues(month(), LAST, START, END, TODAY))


def test_missing_cost_share_and_top_skus() -> None:
    rows = month() + [
        row(TODAY - timedelta(days=i), sku="SIN", cogs=0.0, units=5, sales=500.0)
        for i in range(1, 11)
    ]
    issue = next(
        i
        for i in detect_issues(rows, LAST, START, END, TODAY)
        if i["code"] == "missing_cost"
    )
    assert issue["skus"][0]["sku"] == "SIN" and issue["sku_count"] == 1
    assert issue["units"] == 50 and round(issue["share"], 2) == round(50 / (60 + 50), 2)
    assert issue["level"] == "danger"


def test_tiny_missing_cost_share_is_ignored() -> None:
    rows = month(units=100) + [
        row(TODAY - timedelta(days=1), sku="X", cogs=0.0, units=1)
    ]
    assert "missing_cost" not in codes(detect_issues(rows, LAST, START, END, TODAY))


def test_unassigned_sku_never_counts_as_missing_cost() -> None:
    rows = month() + [
        row(TODAY - timedelta(days=1), sku="(sin asignar)", cogs=0.0, units=9)
    ]
    assert "missing_cost" not in codes(detect_issues(rows, LAST, START, END, TODAY))


def test_zero_fees_share() -> None:
    rows = [
        row(TODAY - timedelta(days=i), fees=0.0 if i % 2 else 10.0)
        for i in range(1, 31)
    ]
    issue = next(
        i
        for i in detect_issues(rows, LAST, START, END, TODAY)
        if i["code"] == "zero_fees"
    )
    assert issue["level"] == "danger" and issue["channels"][0]["channel"] == "walmart"


def test_refunds_open_only_when_range_touches_recent_days() -> None:
    assert "refunds_open" in codes(detect_issues(month(), LAST, START, END, TODAY))
    start, end = TODAY - timedelta(days=90), TODAY - timedelta(days=40)
    assert "refunds_open" not in codes(
        detect_issues([row(start)], LAST, start, end, TODAY)
    )


def test_kpi_levels_map_each_issue_to_the_right_kpis() -> None:
    rows = month(cogs=0.0)
    report = assess(rows, LAST, START, END, TODAY)
    kpis = report["kpis"]
    assert (
        kpis["cogs"]["level"] == "danger" and "missing_cost" in kpis["cogs"]["issues"]
    )
    assert "missing_cost" in kpis["net_profit"]["issues"]
    assert (
        "missing_cost" not in kpis["units"]["issues"] and kpis["units"]["level"] == "ok"
    )
    assert (
        report["summary"]["kpis_total"] == 9 and report["summary"]["level"] == "danger"
    )


def test_kpi_levels_empty_is_all_ok() -> None:
    assert {k["level"] for k in kpi_levels([]).values()} == {"ok"}
