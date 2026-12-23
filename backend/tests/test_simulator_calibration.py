"""Calibración del pronóstico: corrección de avance (solo con lo ya conocido), rangos calibrados, temporadas y devoluciones."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI

from app.db import get_session
from app.inventory_simulator import HistoryRow
from app.inventory_simulator_calibration import (
    channel_calibration,
    correction_factor,
    evaluate,
    fitted_width,
    refund_profile,
    season_calibration,
    walk_forward,
)
from app.inventory_simulator_calibration_api import router
from tests.test_inventory_simulator import maker  # noqa: F401

START = date(2026, 10, 1)


def rec(i: int, real: float, pred: float = 100.0, step: int = 7) -> dict:
    return {
        "cutoff": (START + timedelta(days=step * i)).isoformat(),
        "predicted": pred,
        "p10": pred * 0.6,
        "p50": pred,
        "p90": pred * 1.5,
        "real": real,
        "naive": pred,
        "in_band": pred * 0.6 <= real <= pred * 1.5,
    }


def test_the_factor_is_the_median_ratio_and_needs_enough_cuts():
    assert correction_factor([rec(0, 200), rec(1, 200)]) is None
    assert correction_factor([rec(i, 200) for i in range(3)]) == 2.0
    assert correction_factor([rec(0, 50), rec(1, 200), rec(2, 200), rec(3, 400)]) == 2.0
    assert correction_factor([rec(i, 10_000) for i in range(3)]) == 4.0  # acotado


def test_each_cut_is_corrected_only_with_results_already_known():
    records = [rec(i, 200) for i in range(8)]
    # con horizonte 14 y cortes semanales, el resultado del corte anterior aún no se conoce: hay que esperar un corte más
    assert [p["cutoff"] for p in walk_forward(records, 14)] == [
        r["cutoff"] for r in records[4:]
    ]
    assert len(walk_forward(records, 7)) == 5


def test_a_steady_bias_is_fixed_and_the_correction_helps():
    points = walk_forward([rec(i, 200) for i in range(8)], 7)
    ev = evaluate(points)
    assert ev["verdict_bias"] == "helps" and ev["verdict_band"] == "helps"
    assert ev["corrected"]["wape"] == 0 and ev["raw"]["wape"] == pytest.approx(0.5)
    assert ev["coverage"]["raw"] == 0 and ev["coverage"]["calibrated"] == 1


def test_a_bias_that_flips_hurts_and_is_not_recommended():
    records = [rec(i, 200 if i < 4 else 50) for i in range(8)]
    ev = evaluate(walk_forward(records, 7))
    assert ev["verdict_bias"] == "hurts"
    assert ev["corrected"]["wape"] > ev["raw"]["wape"]
    channel = {
        "channel": "amazon",
        "horizons": {"7": {"records": records, "findings": []}},
    }
    row = channel_calibration(channel)[0]
    assert (
        row["now"]["apply_bias"] is False
        and row["horizon"] == 7
        and row["n_records"] == 8
    )


def test_too_few_cuts_give_no_verdict():
    ev = evaluate(walk_forward([rec(i, 200) for i in range(5)], 7))
    assert ev["verdict_bias"] == ev["verdict_band"] == "too_few"
    assert ev["raw"] is None and evaluate([])["n"] == 0


def test_the_band_widens_only_as_much_as_needed():
    prior = [rec(i, 100) for i in range(4)]
    assert fitted_width(prior, 1.0) == 1.0  # ya cubre
    far = [rec(i, 200) for i in range(4)]
    w = fitted_width(far, 1.0)
    assert w > 1.0
    assert fitted_width([], 1.0) == 1.0


def test_season_correction_is_the_previous_season_factor_by_product():
    def holdout(year: int, ratio: float) -> dict:
        return {
            "year": year,
            "summary": {
                "n": 6,
                "sigma_used": 0.6,
                "coverage_80": 0.5,
                "bias": 0.1,
                "wape": 0.4,
            },
            "sigma": {"suggested": 0.7},
            "skus": [
                {"predicted": {"mean": 100.0}, "realized": 100.0 * ratio}
                for _ in range(6)
            ],
        }

    out = season_calibration([holdout(2025, 2.0), holdout(2026, 2.0)])
    step = out["steps"][0]
    assert step["from"] == 2025 and step["to"] == 2026 and step["factor"] == 2.0
    assert step["corrected"]["wape"] == 0 and step["verdict"] == "helps"
    assert [s["year"] for s in out["seasons"]] == [2025, 2026] and out["seasons"][0][
        "sigma_suggested"
    ] == 0.7
    flipped = season_calibration([holdout(2025, 2.0), holdout(2026, 0.5)])
    assert flipped["steps"][0]["verdict"] == "hurts"
    assert season_calibration([holdout(2025, 2.0)])["steps"] == []


def row(day: date, channel: str, sales: float, refunds: float) -> HistoryRow:
    return HistoryRow(
        day=day,
        channel=channel,
        sku="XMAS-1",
        units=10,
        sales=sales,
        refunds=refunds,
        fees=0.0,
        cogs=0.0,
    )


def test_refund_rates_per_channel_with_their_source_and_findings():
    rows = [
        row(date(2026, 12, 1), "amazon", 1000, 20),  # sembrado: real
        row(date(2026, 12, 20), "amazon", 3000, 60),  # posterior a la siembra: estimado
        row(date(2026, 12, 5), "tiktok_shop", 2000, 400),
        row(date(2026, 12, 6), "walmart", 100, 1),
    ]
    out = refund_profile(rows, date(2026, 12, 23), date(2026, 12, 17))
    by = {c["channel"]: c for c in out["channels"]}
    assert (
        by["amazon"]["rate_season"] == pytest.approx(0.02)
        and by["amazon"]["source"] == "estimated"
    )
    assert (
        by["tiktok_shop"]["rate_season"] == pytest.approx(0.2)
        and by["tiktok_shop"]["source"] == "real"
    )
    assert by["walmart"]["recommended"] is None  # pocas ventas para confiar
    assert by["amazon"]["months"][-1]["month"] == "2026-12"
    codes = {(f["code"], f.get("channel")) for f in out["findings"]}
    assert ("estimated", "amazon") in codes and ("thin", "walmart") in codes
    spread = next(f for f in out["findings"] if f["code"] == "spread")
    assert (
        spread["high"] == "tiktok_shop"
        and spread["low"] == "amazon"
        and spread["ratio"] == pytest.approx(10)
    )
    # la mezcla de las últimas semanas pesa 4000 de Amazon y 2000 de TikTok
    assert out["mix"] == pytest.approx(0.02 * 4000 / 6000 + 0.2 * 2000 / 6000)


def test_refund_profile_without_history_is_empty():
    assert refund_profile([], date(2026, 12, 23), date(2026, 12, 17))["channels"] == []


@pytest.mark.asyncio
async def test_the_endpoint_answers_with_all_three_sections(maker):  # noqa: F811
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        res = await c.get("/api/inventory-simulator/calibration")
    assert res.status_code == 200, res.text
    d = res.json()
    assert set(d) >= {"today", "channels", "seasons", "refunds", "findings"}
    assert {c["channel"] for c in d["refunds"]["channels"]} == {
        "amazon"
    }  # lo que siembra el fixture
    assert set(d["seasons"]) == {"seasons", "steps"}
