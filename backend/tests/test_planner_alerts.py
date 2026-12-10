"""Alertas del planificador: reglas puras con números a mano y el flujo completo hasta Alertas (ES y EN)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from test_planner import _seed, _workbook, env  # noqa: F401  (fixture `env` y datos de ejemplo compartidos)

from app.alerts import build_alerts
from app.planner_alerts import planner_alerts_from, price_alerts_from


def _row(sku: str, **kw) -> dict:
    base = {
        "sku": sku,
        "status": "ok",
        "daily_units": 10.0,
        "network_days": 40.0,
        "gap_days": 0,
        "uncovered": False,
        "order_qty": 0,
        "order_cost": 0.0,
        "excess_value": 0.0,
    }
    return {**base, **kw}


def _report(rows: list[dict], snapshots: dict | None = None) -> dict:
    return {
        "snapshots": {"warehouse": {"rows": 1}} if snapshots is None else snapshots,
        "rows": rows,
    }


NO_ISSUES = {"issues": []}


def test_no_alerts_without_any_snapshot():
    rows = [_row("A", gap_days=5, uncovered=True, status="late", order_qty=10)]
    assert planner_alerts_from(_report(rows, snapshots={}), NO_ISSUES) == []


def test_gap_uncovered_order_and_overstock_alerts():
    rows = [
        _row("GAP-1", gap_days=12, daily_units=15.0),
        _row("GAP-2", gap_days=3, daily_units=5.0),
        _row(
            "UNC-1",
            uncovered=True,
            network_days=6.4,
            status="late",
            order_qty=100,
            order_cost=250.5,
        ),
        _row("OVR-1", status="overstock", excess_value=1800.0),
        _row("FINE"),
    ]
    by_id = {a["id"]: a for a in planner_alerts_from(_report(rows), NO_ISSUES)}
    assert set(by_id) == {"plan:gap", "plan:uncovered", "plan:order", "plan:overstock"}
    assert (
        by_id["plan:gap"]["severity"] == "critical"
        and by_id["plan:gap"]["category"] == "inventory"
    )
    assert by_id["plan:gap"]["title"].startswith("2 productos")
    assert by_id["plan:gap"]["detail"].index("GAP-1") < by_id["plan:gap"][
        "detail"
    ].index("GAP-2")  # el que más vende, primero
    assert "UNC-1 (~6 d de stock)" in by_id["plan:uncovered"]["detail"]
    assert (
        "100 unidades de 1 productos" in by_id["plan:order"]["title"]
        and "$250.50" in by_id["plan:order"]["detail"]
    )
    assert "$1,800.00" in by_id["plan:overstock"]["detail"]


def test_alerts_are_translated_to_english():
    rows = [_row("GAP-1", gap_days=12)]
    issues = {
        "issues": [
            {
                "code": "stale_snapshot",
                "severity": "medium",
                "sku": None,
                "data": {"kind": "transit", "days": 9},
            }
        ]
    }
    alerts = planner_alerts_from(_report(rows), issues, "en")
    text = " ".join(a["title"] + " " + a["detail"] for a in alerts)
    assert (
        "1 products will run out of stock" in text
        and "GAP-1 (12 d out of stock)" in text
    )
    assert "The data for the shipments in transit is 9 days old" in text
    assert "productos" not in text and "bodega" not in text


def test_control_issues_become_alerts_and_long_lists_are_cut():
    issues = {
        "issues": [
            {
                "code": "duplicate_supply",
                "severity": "high",
                "sku": f"S{i}",
                "data": {"kind": "transit", "reference": f"R{i}", "qty": 1, "times": 2},
            }
            for i in range(8)
        ]
        + [
            {
                "code": "overdue_supply",
                "severity": "medium",
                "sku": "O1",
                "data": {
                    "kind": "production",
                    "reference": "PO9",
                    "qty": 5,
                    "eta": "2026-01-01",
                    "days": 20,
                },
            }
        ]
    }
    by_id = {a["id"]: a for a in planner_alerts_from(_report([]), issues)}
    assert by_id["plan:duplicates"]["title"].startswith("8 líneas") and by_id[
        "plan:duplicates"
    ]["detail"].endswith("y 2 más.")
    assert "O1 (PO9, hace 20 d)" in by_id["plan:overdue"]["detail"]


@pytest.mark.asyncio
async def test_alerts_flow_into_build_alerts_after_importing_the_tracker(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    async with maker() as s:
        assert not [
            a
            for a in (await build_alerts(s, datetime.now(UTC).date()))["alerts"]
            if a["id"].startswith("plan:")
        ]

    up = await client.post(
        "/api/import/planner",
        files={"file": ("tracker.xlsx", _workbook(), "application/octet-stream")},
    )
    assert up.status_code == 200
    async with maker() as s:
        es = [
            a
            for a in (await build_alerts(s, datetime.now(UTC).date()))["alerts"]
            if a["id"].startswith("plan:")
        ]
        en = [
            a
            for a in (await build_alerts(s, datetime.now(UTC).date(), "en"))["alerts"]
            if a["id"].startswith("plan:")
        ]
    assert "plan:duplicates" in {
        a["id"] for a in es
    }  # la línea de tránsito repetida del Excel
    assert [a["id"] for a in es] == [a["id"] for a in en]
    dup_en = next(a for a in en if a["id"] == "plan:duplicates")
    assert "look duplicated" in dup_en["title"]


def test_price_below_floor_alert_in_both_languages():
    row = {"action": "raise_to_floor", "price_status": "loss", "sku": "TOR-003", "channel": "amazon", "units": 30, "realized_price": 9.0, "target_price": 14.29}
    other = {"action": "raise", "price_status": "ok", "sku": "X", "channel": "walmart", "units": 5, "realized_price": 20.0, "target_price": 12.0}
    advice = {"rows": [row, other]}
    (es,) = price_alerts_from(advice)
    assert es["id"] == "price:below_floor" and es["severity"] == "critical"
    assert es["title"].startswith("1 productos") and "TOR-003 en amazon: cobra $9.00, piso $14.29" in es["detail"]
    (en,) = price_alerts_from(advice, "en")
    assert "priced below their minimum price" in en["title"] and "charging $9.00, floor $14.29" in en["detail"]
    assert price_alerts_from({"rows": [other]}) == []
    assert price_alerts_from({"rows": [{**row, "price_status": "below_target"}]})[0]["severity"] == "warning"
