"""Backtest semanal (fuente programada, comparación, alerta) y confiabilidad por producto del simulador."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import app.inventory_simulator_monitor as monitor
from app import sync_jobs
from app.config import settings
from app.inventory_simulator import build_calibration, params_to_sim, warnings_for
from app.models import SyncRun
from tests.test_inventory_simulator import TODAY, ads_rows, history


def snap(cov=0.8, n=20, wape=0.3, bias=0.0, year=2025, by_sku=None):
    return {
        "year": year,
        "n": n,
        "coverage_80": cov,
        "bias": bias,
        "wape": wape,
        "by_sku": by_sku or {},
    }


def test_snapshot_keeps_only_the_latest_holdout_and_compact_skus():
    report = {
        "holdouts": [
            {"year": 2024, "summary": {"n": 3, "coverage_80": 0.5}, "skus": []},
            {
                "year": 2025,
                "summary": {"n": 9, "coverage_80": 0.78, "bias": 0.05, "wape": 0.31},
                "skus": [
                    {"scope": "A", "in_band": True, "ratio": 1.0123456},
                    {"scope": "B", "in_band": False, "ratio": None},
                ],
            },
        ]
    }
    out = monitor.snapshot(report)
    assert out["year"] == 2025 and out["n"] == 9 and out["coverage_80"] == 0.78
    assert out["by_sku"] == {
        "A": {"in_band": True, "ratio": 1.012},
        "B": {"in_band": False, "ratio": None},
    }
    assert monitor.snapshot({"holdouts": []}) is None
    assert monitor.snapshot({"holdouts": [{"year": 2025, "summary": {"n": 2}}]}) is None


def test_compare_flags_only_real_deterioration():
    assert monitor.compare(snap(), snap()) == []
    codes = {
        f["code"] for f in monitor.compare(snap(cov=0.85), snap(cov=0.70, wape=0.5))
    }
    assert codes == {"coverage_dropped", "error_rose"}
    assert [f["code"] for f in monitor.compare(None, snap(cov=0.5))] == [
        "overconfident"
    ]
    assert [f["code"] for f in monitor.compare(None, snap(cov=0.99))] == [
        "underconfident"
    ]
    assert [f["code"] for f in monitor.compare(None, snap(bias=0.4))] == ["biased"]


def test_compare_is_quiet_with_few_products_or_other_year():
    assert monitor.compare(None, snap(cov=0.1, n=3)) == []
    assert monitor.compare(snap(cov=0.9, year=2024), snap(cov=0.8, year=2025)) == []


def test_reliability_penalizes_warnings_and_missed_band():
    clean = monitor.reliability_for([], {"in_band": True, "ratio": 1.0})
    assert clean["score"] == 100 and clean["level"] == "high" and clean["reasons"] == []
    weak = monitor.reliability_for(
        [
            {"code": "thin_history", "units": 10},
            {"code": "no_cost"},
            {"code": "few_years", "years": 2},
        ],
        {"in_band": False, "ratio": 2.1},
    )
    assert weak["score"] == 20 and weak["level"] == "low"
    assert [r["code"] for r in weak["reasons"]] == [
        "thin_history",
        "no_cost",
        "few_years",
        "missed_band",
    ]
    assert (
        monitor.reliability_for([{"code": "partial_season", "cutoff": "x"}], None)[
            "score"
        ]
        == 100
    )


def test_reliability_rows_use_the_real_calibration():
    rows = history()
    out = monitor._reliability_rows(
        rows, ads_rows(30), TODAY, {"XMAS-1": {"in_band": False, "ratio": 1.8}}
    )
    assert [r["sku"] for r in out] == ["XMAS-1"]
    cal = build_calibration(rows, ads_rows(30), sku="XMAS-1", today=TODAY)
    expected = {w["code"] for w in warnings_for(cal, params_to_sim(cal, {}))}
    codes = {r["code"] for r in out[0]["reasons"]}
    assert "missed_band" in codes
    assert codes - {"missed_band"} <= expected


def test_alert_texts_in_both_languages():
    findings = [
        {"code": "coverage_dropped", "before": 0.85, "now": 0.7},
        {"code": "biased", "bias": -0.3},
    ]
    es = monitor.model_alerts_from(findings, snap(), "es")[0]
    en = monitor.model_alerts_from(findings, snap(), "en")[0]
    assert es["id"] == en["id"] == "model:backtest" and es["category"] == "inventory"
    assert (
        es["severity"] == "warning"
        and "bajó" in es["detail"]
        and "fell" in en["detail"]
    )
    assert "perdió" in es["title"] and "less reliable" in en["title"]
    assert monitor.model_alerts_from([], snap(), "es") == []


def test_weekly_backtest_is_a_local_source_off_by_default():
    for registry in (sync_jobs.SOURCES, sync_jobs.RUNNERS, sync_jobs.LABELS):
        assert "sim_backtest" in registry
    assert settings.sim_backtest_weekly is False and not sync_jobs.is_configured(
        "sim_backtest"
    )
    assert sync_jobs.interval("sim_backtest") == timedelta(days=7)
    assert sync_jobs.interval("tiktok_shop") == sync_jobs.interval()


@pytest.mark.asyncio
async def test_weekly_backtest_waits_a_week_even_on_startup(monkeypatch):
    now = datetime(2026, 12, 22, tzinfo=UTC)

    async def fake_runs(_session):
        return {
            "sim_backtest": SyncRun(
                job_type="sim_backtest",
                status="success",
                started_at=now - timedelta(days=3),
            )
        }

    monkeypatch.setattr(sync_jobs, "last_runs", fake_runs)
    assert await sync_jobs.is_due(None, "sim_backtest", now, force=True) is False
    assert await sync_jobs.is_due(None, "sim_backtest", now + timedelta(days=5)) is True
