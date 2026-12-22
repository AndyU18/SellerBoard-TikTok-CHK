"""Resultados de acciones: hecha vs reincidente, descartada con dinero en juego, pospuesta y proveedores caídos."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.action_center import ActionItem
from app.action_outcomes import classify, findings_for, summarize
from app.models import ActionStatus

TODAY = date(2026, 12, 20)
KINDS = {"walmart", "redo"}


def item(key: str, impact: float = 100.0) -> ActionItem:
    kind = key.split(":", 1)[0]
    return ActionItem(
        key, kind, f"Título {key}", "detalle", impact, "base", "low", "pantalla"
    )


def stored(
    key: str, status: str, days_ago: int = 10, until: date | None = None
) -> ActionStatus:
    when = datetime(2026, 12, 20, 12, tzinfo=UTC) - timedelta(days=days_ago)
    return ActionStatus(
        item_key=key,
        status=status,
        snoozed_until=until,
        updated_at=when,
        updated_by_email="a@b.c",
    )


def run(
    row: ActionStatus, current: list[ActionItem], failed: set[str] | None = None
) -> dict:
    return classify(
        row,
        {i.key: i for i in current},
        today=TODAY,
        known_kinds=KINDS,
        failed_kinds=failed or set(),
    )


def test_done_and_gone_is_resolved() -> None:
    assert run(stored("walmart:A", "done"), [])["outcome"] == "resolved"


def test_done_but_still_computed_is_recurring_with_current_impact() -> None:
    r = run(stored("walmart:A", "done"), [item("walmart:A", 250)])
    assert (
        r["outcome"] == "recurring"
        and r["impact_usd"] == 250
        and r["title"] == "Título walmart:A"
    )


def test_recent_done_still_computed_is_pending_not_recurring() -> None:
    assert (
        run(stored("walmart:A", "done", days_ago=0), [item("walmart:A")])["outcome"]
        == "pending"
    )


def test_dismissed_with_money_at_stake_is_ignored() -> None:
    assert (
        run(stored("redo:B", "dismissed"), [item("redo:B", 80)])["outcome"] == "ignored"
    )
    assert run(stored("redo:B", "dismissed"), [])["outcome"] == "gone"


def test_snoozed_until_future_vs_expired() -> None:
    assert (
        run(
            stored("redo:B", "snoozed", until=TODAY + timedelta(days=3)),
            [item("redo:B")],
        )["outcome"]
        == "snoozed"
    )
    assert (
        run(
            stored("redo:B", "snoozed", until=TODAY - timedelta(days=1)),
            [item("redo:B")],
        )["outcome"]
        == "back"
    )


def test_failed_or_removed_provider_is_unknown() -> None:
    assert (
        run(stored("walmart:A", "done"), [], failed={"walmart"})["outcome"] == "unknown"
    )
    assert run(stored("viejo:Z", "done"), [])["outcome"] == "unknown"


def test_summary_rates_and_ignored_money() -> None:
    rows = [run(stored(f"walmart:{i}", "done"), []) for i in range(3)]
    rows.append(run(stored("walmart:R", "done"), [item("walmart:R", 40)]))
    rows.append(run(stored("redo:B", "dismissed"), [item("redo:B", 80)]))
    s = summarize(rows, {"walmart": "Walmart", "redo": "Redo"})
    assert (s["done"], s["resolved"], s["recurring"], s["ignored"]) == (4, 3, 1, 1)
    assert s["resolution_rate"] == 0.75
    assert s["recurring_usd"] == 40 and s["ignored_usd"] == 80
    walmart = next(k for k in s["kinds"] if k["kind"] == "walmart")
    assert walmart["resolution_rate"] == 0.75 and walmart["label"] == "Walmart"
    redo = next(k for k in s["kinds"] if k["kind"] == "redo")
    assert redo["resolution_rate"] is None and redo["ignored_usd"] == 80


def test_findings_flag_low_resolution_and_ignored() -> None:
    rows = [
        run(stored(f"walmart:{i}", "done"), [item(f"walmart:{i}")]) for i in range(4)
    ]
    rows.append(run(stored("walmart:ok", "done"), []))
    rows.append(run(stored("redo:B", "dismissed"), [item("redo:B", 80)]))
    codes = {f["code"] for f in findings_for(summarize(rows, {}))}
    assert {"recurring", "ignored", "low_resolution"} <= codes
    assert "healthy" not in codes


def test_empty_summary_has_no_rate_or_findings() -> None:
    s = summarize([], {})
    assert s["resolution_rate"] is None and findings_for(s) == []
