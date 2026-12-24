"""Desvío del pronóstico por canal: clasificación semanal, racha, canales atrasados y alertas en español e inglés."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi import FastAPI

import app.inventory_simulator_deviation as dev
from app.db import get_session
from app.inventory_simulator_deviation_api import router
from tests.test_inventory_simulator import maker  # noqa: F401


def rec(
    real: float, predicted: float = 100.0, p10: float = 70.0, p90: float = 130.0
) -> dict:
    return {
        "cutoff": "2026-12-01",
        "predicted": predicted,
        "p10": p10,
        "p50": predicted,
        "p90": p90,
        "real": real,
        "naive": predicted,
        "in_band": p10 <= real <= p90,
    }


def pts(*reals: float) -> list[dict]:
    return [dev.classify(rec(r)) for r in reals]


def test_a_week_is_judged_against_its_own_range_and_must_be_material():
    assert dev.classify(rec(100))["status"] == "within"
    assert dev.classify(rec(40))["status"] == "below"
    assert dev.classify(rec(180))["status"] == "above"
    # fuera del rango pero sin llegar a 20 % de diferencia con el pronóstico
    assert dev.classify(rec(84, predicted=100, p10=90))["status"] == "within"
    # canal casi sin ventas: ruido
    assert dev.classify(rec(2, predicted=6, p10=3, p90=9))["status"] == "quiet"
    c = dev.classify(rec(40))
    assert c["gap"] == -60 and c["gap_pct"] == -0.6


def test_the_streak_counts_consecutive_weeks_in_the_same_direction_from_the_latest():
    assert dev.streak(pts(100, 100, 100)) == (None, 0)
    assert dev.streak(pts(40, 100, 40)) == ("below", 1)
    assert dev.streak(pts(100, 40, 40)) == ("below", 2)
    assert dev.streak(pts(180, 40, 40)) == ("below", 2)
    assert dev.streak(pts(40, 180)) == ("above", 1)


def test_one_week_outside_is_info_two_in_a_row_is_a_warning():
    one = dev.channel_status(pts(100, 100, 100, 40), 1)
    assert one["status"] == "below" and one["severity"] == "info" and one["streak"] == 1
    two = dev.channel_status(pts(100, 100, 40, 40), 1)
    assert two["severity"] == "warning" and two["streak"] == 2
    assert two["drift"] == pytest.approx(-0.3, abs=0.01)
    assert dev.channel_status(pts(100, 100, 90, 100), 1)["status"] == "within"
    quiet = [dev.classify(rec(2, 6, 3, 9)) for _ in range(4)]
    assert dev.channel_status(quiet, 1)["status"] == "quiet"
    assert dev.channel_status([], 1)["status"] == "no_base"


def test_a_channel_with_stale_data_is_not_judged_and_raises_no_alert():
    c = dev.channel_status(pts(100, 40, 40), 9)
    assert c["status"] == "stale" and c["severity"] is None and c["streak"] == 2


def test_cutoffs_are_the_last_weekly_ones_with_a_full_week_ahead():
    cuts = dev.cutoffs(date(2026, 12, 22))
    assert [c.isoformat() for c in cuts] == [
        "2026-11-24",
        "2026-12-01",
        "2026-12-08",
        "2026-12-15",
    ]


def channel(points: list[dict], stale: int = 1, name: str = "walmart") -> dict:
    out = {
        "channel": name,
        "last_day": "2026-12-22",
        "stale_days": stale,
        "points": points,
        "latest": points[-1],
        **dev.channel_status(points, stale),
    }
    out["findings"] = dev.findings_for(out)
    return out


def report(*channels: dict) -> dict:
    return {"today": "2026-12-23", "channels": list(channels)}


def test_findings_are_codes_with_figures():
    assert [f["code"] for f in channel(pts(100, 100, 40, 40))["findings"]] == [
        "below",
        "persistent",
    ]
    assert channel(pts(100, 40), 9)["findings"][0]["code"] == "stale"
    assert {"code": "few_weeks", "n": 2, "of": 4} in channel(pts(100, 100))["findings"]


def test_alerts_come_in_both_languages_and_only_for_channels_off_track():
    below = channel(pts(100, 100, 40, 40))
    above = channel(pts(100, 100, 100, 190), name="amazon")
    fine = channel(pts(100, 100, 100, 100), name="tiktok_shop")
    stale = channel(pts(100, 40, 40, 40), stale=9, name="x")
    rep = report(below, above, fine, stale)
    es, en = dev.alerts_from(rep, "es"), dev.alerts_from(rep, "en")
    assert [a["id"] for a in es] == ["deviation:walmart", "deviation:amazon"]
    assert [a["id"] for a in en] == [a["id"] for a in es]
    assert es[0]["severity"] == "warning" and es[1]["severity"] == "info"
    assert es[0]["title"] == "Walmart vende menos de lo pronosticado"
    assert en[0]["title"] == "Walmart is selling less than forecast"
    assert en[1]["title"] == "Amazon is selling more than forecast"
    assert "pronosticadas" in es[0]["detail"] and "forecast" in en[0]["detail"]
    assert "pronostic" not in en[0]["detail"]
    assert "inventory" in en[1]["detail"] and "inventario" in es[1]["detail"]
    assert all(a["category"] == "inventory" for a in es)
    assert dev.alerts_from(report(fine, stale), "es") == []


@pytest.mark.asyncio
async def test_the_endpoint_answers_and_reuses_the_cached_report(maker):  # noqa: F811
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    dev._cache.clear()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        first = await c.get("/api/inventory-simulator/deviation")
        second = await c.get("/api/inventory-simulator/deviation")
    assert first.status_code == 200, first.text
    d = first.json()
    assert set(d) >= {"today", "horizon", "weeks", "limits", "summary", "channels"}
    assert {c["channel"] for c in d["channels"]} == {
        "amazon"
    }  # lo que siembra el fixture
    assert second.json() == d
