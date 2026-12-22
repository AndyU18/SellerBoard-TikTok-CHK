"""Canibalización entre SKU: días en promoción, efecto sobre los demás, veredictos y resumen por producto."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from app.inventory_simulator import HistoryRow
from app.inventory_simulator_cannibalization import (
    MIN_PROMO_DAYS,
    _daily,
    _promo_days,
    _verdict,
    analyze,
)
from tests.test_inventory_simulator import _client, maker  # noqa: F401

START = date(2027, 1, 1)
DAYS = 240
PROMO_EVERY = 25
PROMO_DAYS = [30 + PROMO_EVERY * k for k in range(8)]  # 30, 55, ... 205


def jitter(i: int, k: int) -> float:
    """Ruido determinista y pequeño (±4 %), distinto por SKU."""
    return 1 + 0.04 * math.sin(i * 1.7 + k)


def history(effect_b=0.5, effect_c=1.0, a_lift=2.5, promo_days=PROMO_DAYS):
    """A (10/día a $10) se promociona (precio $8, `a_lift`× unidades); B reacciona `effect_b`×; C `effect_c`×; D a G son mercado (con pocos SKU la mediana del mercado no aguanta que unos reaccionen)."""
    rows: list[HistoryRow] = []
    promos = {START + timedelta(days=d) for d in promo_days}
    for i in range(DAYS):
        day = START + timedelta(days=i)
        promo = day in promos
        specs = {
            "A": (10 * (a_lift if promo else 1), 8.0 if promo else 10.0, 0),
            "B": (20 * (effect_b if promo else 1), 5.0, 1),
            "C": (15 * (effect_c if promo else 1), 7.0, 2),
            "D": (25, 6.0, 3),
            "E": (18, 4.0, 4),
            "F": (12, 9.0, 5),
            "G": (30, 3.0, 6),
        }
        for sku, (units, price, k) in specs.items():
            n = max(1, round(units * jitter(i, k)))
            rows.append(HistoryRow(day, "tiktok", sku, n, n * price, 0.0, 0.0, 0.0))
    return rows


TODAY = START + timedelta(days=DAYS)


def pair(out, a, b):
    return next(p for p in out["pairs"] if p["from"] == a and p["to"] == b)


# ----------------------------------------------------------------------------------------------- promoción
def test_promo_days_are_found_by_price_relative_to_the_channel_usual_price():
    units, rel = _daily(history(), START)
    promo = _promo_days(rel["A"], units["A"], 0.10)
    assert promo == {START + timedelta(days=d) for d in PROMO_DAYS}
    assert (
        _promo_days(rel["B"], units["B"], 0.10) == set()
    )  # precio fijo: nunca en promoción


def test_a_pricier_channel_does_not_look_like_a_discount_or_hide_one():
    rows = []
    for i in range(60):
        day = START + timedelta(days=i)
        rows.append(HistoryRow(day, "tiktok", "A", 10, 100.0, 0, 0, 0))  # $10
        # Walmart vende el mismo SKU a $20 siempre; en los días pares vende 3× más
        rows.append(
            HistoryRow(
                day,
                "walmart",
                "A",
                30 if i % 2 == 0 else 10,
                600.0 if i % 2 == 0 else 200.0,
                0,
                0,
                0,
            )
        )
    units, rel = _daily(rows, START)
    assert _promo_days(rel["A"], units["A"], 0.10) == set()
    assert all(abs(x - 1) < 1e-9 for x in rel["A"].values())


# ------------------------------------------------------------------------------------------------ veredicto
@pytest.mark.parametrize(
    ("effect", "t", "n", "expected"),
    [
        (-0.5, -5.0, 8, "cannibal"),
        (0.5, 5.0, 8, "halo"),
        (-0.5, -1.0, 8, "none"),  # grande pero ruidoso
        (-0.02, -9.0, 8, "none"),  # distinguible pero diminuto
        (-0.5, -9.0, MIN_PROMO_DAYS - 1, "insufficient"),
    ],
)
def test_verdict(effect, t, n, expected):
    assert _verdict(effect, t, n) == expected


# ------------------------------------------------------------------------------------------------- análisis
def test_a_promoted_sku_that_takes_sales_from_another_is_flagged_and_unrelated_ones_are_not():
    out = analyze(history(effect_b=0.5, effect_c=1.0), today=TODAY)
    b = pair(out, "A", "B")
    assert b["verdict"] == "cannibal" and b["effect_pct"] == pytest.approx(
        -0.5, abs=0.06
    )
    assert (
        b["units_per_day"] == pytest.approx(-10, abs=1.5)
        and b["t"] < -3
        and b["days"] >= MIN_PROMO_DAYS
    )
    assert not any(
        p["from"] == "A" and p["to"] in ("C", "D", "E", "F", "G") for p in out["pairs"]
    )  # C y D no cambian
    [a] = [s for s in out["skus"] if s["sku"] == "A"]
    assert a["promo_days"] == len(PROMO_DAYS) and a["discount_mean"] == pytest.approx(
        0.2, abs=0.01
    )
    assert a["own_significant"] and a["own_uplift_pct"] == pytest.approx(1.5, abs=0.15)
    assert a["own_extra_per_day"] == pytest.approx(15, abs=1.5)
    assert (
        a["cannibalized_per_day"] == pytest.approx(10, abs=1.5)
        and a["cannibal_skus"] == 1
    )
    assert a["net_per_day"] == pytest.approx(
        a["own_extra_per_day"] - a["cannibalized_per_day"] + a["halo_per_day"]
    )
    assert a["rate"] == pytest.approx(
        a["cannibalized_per_day"] / a["own_extra_per_day"]
    )
    assert out["skus_total"] == 7 and out["pairs_tested"] >= 3


def test_a_sku_that_rises_with_the_promotion_is_a_halo():
    out = analyze(history(effect_b=1.6), today=TODAY)
    b = pair(out, "A", "B")
    assert b["verdict"] == "halo" and b["units_per_day"] > 5
    [a] = [s for s in out["skus"] if s["sku"] == "A"]
    assert (
        a["halo_per_day"] > 5
        and a["cannibalized_per_day"] == 0
        and a["net_per_day"] > a["own_extra_per_day"]
    )


def test_no_effect_when_nothing_moves():
    out = analyze(history(effect_b=1.0, effect_c=1.0), today=TODAY)
    assert [p for p in out["pairs"] if p["from"] == "A"] == []
    [a] = [s for s in out["skus"] if s["sku"] == "A"]
    assert a["cannibalized_per_day"] == 0 and a["rate"] == 0


def test_a_sku_with_too_few_promo_days_is_not_analyzed():
    out = analyze(history(promo_days=PROMO_DAYS[: MIN_PROMO_DAYS - 1]), today=TODAY)
    assert out["skus"] == [] and out["pairs"] == []


def test_a_promotion_without_own_uplift_gives_no_rate():
    out = analyze(history(a_lift=1.0), today=TODAY)  # baja el precio y no vende más
    [a] = [s for s in out["skus"] if s["sku"] == "A"]
    assert not a["own_significant"] and a["rate"] is None


def test_empty_history_is_empty_not_an_error():
    out = analyze([], today=TODAY)
    assert out["skus"] == [] and out["pairs"] == [] and out["skus_total"] == 0


def test_history_older_than_the_window_is_ignored():
    out = analyze(history(), today=TODAY + timedelta(days=2000))
    assert out["skus_total"] == 0


# ---------------------------------------------------------------------------------------------- endpoint
@pytest.mark.asyncio
async def test_cannibalization_endpoint_responds_with_the_report_shape(maker):  # noqa: F811
    async with _client(maker) as c:
        r = await c.get("/api/inventory-simulator/cannibalization")
        assert r.status_code == 200, r.text
        d = r.json()
        assert {
            "as_of",
            "params",
            "skus",
            "pairs",
            "pairs_tested",
            "skus_total",
        } <= set(d)
        assert d["params"]["t_min"] >= 2
