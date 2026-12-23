"""Eventos del simulador desde promociones reales: medición ajustada por temporada, veredictos y sugerencias."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI

from app.db import get_session
from app.inventory_simulator import thanksgiving
from app.inventory_simulator_promo_events import (
    Promo,
    assess,
    build_report,
    pools,
    season_ratio,
    suggest,
)
from app.inventory_simulator_promo_events_api import router
from tests.test_inventory_simulator import maker  # noqa: F401

TODAY = date(2026, 12, 20)
T = thanksgiving(2026)
FLAT = {k: 1.0 for k in range(-80, 60)}


def series(
    base_from: date,
    base_rate: float,
    start: date,
    end: date,
    rate: float,
    upto: date = TODAY,
):
    """Ventas diarias: `base_rate` antes de la promoción y `rate` durante."""
    out = {}
    d = base_from
    while d <= upto:
        out[d] = ((rate if start <= d <= end else base_rate), 0.0)
        d += timedelta(days=1)
    return out


def promo(
    i: str,
    begin: date,
    end: date | None,
    kind: str = "FLASH",
    status: str = "EXPIRED",
    masters=frozenset({1}),
):
    return Promo(i, f"Promo {i}", kind, status, begin, end, masters)


def daily_of(data):
    return lambda masters, s, e: {d: v for d, v in data.items() if s <= d <= e}


def test_season_ratio_is_one_on_a_flat_curve_and_none_outside_it():
    base = [date(2026, 11, 1) + timedelta(days=i) for i in range(14)]
    during = [date(2026, 11, 15) + timedelta(days=i) for i in range(5)]
    assert season_ratio(FLAT, base, during) == pytest.approx(1.0)
    assert season_ratio({}, base, during) is None
    assert season_ratio(FLAT, [], during) is None


def test_a_clean_promotion_is_measured_and_the_season_is_not_counted_twice():
    start, end = date(2026, 11, 20), date(2026, 11, 26)
    p = promo("a", start, end)
    data = series(start - timedelta(days=14), 5.0, start, end, 10.0)
    r = assess(p, [p], daily_of(data), FLAT, TODAY)
    assert (
        r["verdict"] == "measured"
        and r["raw_uplift"] == 1.0
        and r["lift"] == 2.0
        and r["season_adjusted"]
    )
    # si la temporada ya sube 25 % esos días, el efecto propio de la promoción es 2.0 / 1.25
    rising = {k: (1.25 if (T + timedelta(days=k)) >= start else 1.0) for k in FLAT}
    r2 = assess(p, [p], daily_of(data), rising, TODAY)
    assert r2["lift"] == pytest.approx(1.6, abs=0.01) and r2["raw_uplift"] == 1.0


def test_unmeasurable_promotions_get_a_reason_not_a_number():
    start = date(2026, 11, 20)
    data = series(
        start - timedelta(days=14), 5.0, start, start + timedelta(days=6), 10.0
    )
    cases = {
        "not_started": promo("n", TODAY + timedelta(days=3), TODAY + timedelta(days=9)),
        "open_ended": promo("o", start, None),
        "too_short": promo("s", start, start + timedelta(days=1)),
        "too_long": promo("l", start, start + timedelta(days=90)),
        "no_history": promo("h", date(2026, 7, 1), date(2026, 7, 10)),
    }
    for verdict, p in cases.items():
        r = assess(p, [p], daily_of(data), FLAT, TODAY)
        assert r["verdict"] == verdict, verdict
        assert r["lift"] is None
    thin = series(
        start - timedelta(days=14), 0.5, start, start + timedelta(days=6), 1.0
    )
    p = promo("t", start, start + timedelta(days=6))
    assert assess(p, [p], daily_of(thin), FLAT, TODAY)["verdict"] == "thin_base"


def test_another_promotion_starting_inside_the_window_confounds_but_a_duplicate_does_not():
    start, end = date(2026, 11, 20), date(2026, 11, 26)
    data = series(start - timedelta(days=14), 5.0, start, end, 10.0)
    a = promo("a", start, end)
    rival = promo("b", date(2026, 11, 22), date(2026, 12, 5))
    other_product = promo(
        "c", date(2026, 11, 22), date(2026, 12, 5), masters=frozenset({2})
    )
    duplicate = promo("d", start, end)
    assert assess(a, [a, rival], daily_of(data), FLAT, TODAY)["verdict"] == "overlap"
    assert (
        assess(a, [a, other_product], daily_of(data), FLAT, TODAY)["verdict"]
        == "measured"
    )
    assert (
        assess(a, [a, duplicate], daily_of(data), FLAT, TODAY)["verdict"] == "measured"
    )
    # una de toda la tienda toca cualquier producto
    shop = promo("e", date(2026, 11, 22), date(2026, 12, 5), masters=None)
    assert assess(a, [a, shop], daily_of(data), FLAT, TODAY)["verdict"] == "overlap"


def measured(i: str, lift: float, kind: str = "FLASH") -> dict:
    return {
        "verdict": "measured",
        "type": kind,
        "lift": lift,
        "title": f"P{i}",
        "status": "EXPIRED",
        "begin": "2026-11-01",
        "end": "2026-11-07",
        "days": 7,
    }


def test_a_type_needs_three_credible_measurements_before_it_has_a_typical_value():
    two = pools([measured("1", 1.2), measured("2", 1.4)])
    assert two["FLASH"]["n"] == 2 and not two["FLASH"]["typical"]
    three = pools(
        [
            measured("1", 1.2),
            measured("2", 1.4),
            measured("3", 2.0),
            measured("4", 3.0, "OTHER"),
        ]
    )
    assert (
        three["FLASH"]["typical"]
        and three["FLASH"]["median"] == 1.4
        and not three["OTHER"]["typical"]
    )


def test_suggestions_use_the_measured_or_typical_factor_and_never_invent_one():
    pool = pools([measured("1", 1.2), measured("2", 1.4), measured("3", 2.0)])
    own = suggest(measured("1", 1.2), pool, TODAY)
    assert (
        own and own["source"] == "measured" and own["lift"] == 1.2 and own["template"]
    )
    unmeasured = {
        "verdict": "too_long",
        "type": "FLASH",
        "title": "X",
        "status": "EXPIRED",
        "begin": "2026-10-01",
        "end": "2026-12-30",
        "days": 90,
    }
    typical = suggest(unmeasured, pool, TODAY)
    assert (
        typical
        and typical["source"] == "typical"
        and typical["lift"] == 1.4
        and typical["days"] <= 42
    )
    assert suggest({**unmeasured, "type": "UNKNOWN"}, pool, TODAY) is None
    live = suggest(
        {**unmeasured, "status": "ONGOING", "end": "2027-03-01"}, pool, TODAY
    )
    assert (
        live
        and not live["template"]
        and live["start"] == TODAY.isoformat()
        and live["days"] == 14
    )


def test_the_report_with_nothing_measurable_says_so():
    start = date(2026, 11, 20)
    p = promo("l", start, start + timedelta(days=90))
    rep = build_report([p], daily_of({}), FLAT, None, TODAY)
    assert (
        rep["summary"]["measured"] == 0
        and rep["suggestions"] == []
        and rep["history"]["days"] == 0
    )
    codes = {f["code"] for f in rep["findings"]}
    assert {"thin_history", "few_measured"} <= codes
    assert build_report([], daily_of({}), FLAT, None, TODAY)["available"] is False


def test_the_report_lists_measured_suggestions_first():
    start = date(2026, 11, 1)
    promos, data = [], {}
    for i in range(3):
        s = start + timedelta(days=i * 20)
        promos.append(
            promo(str(i), s, s + timedelta(days=5), masters=frozenset({10 + i}))
        )
        data.update(series(s - timedelta(days=14), 4.0, s, s + timedelta(days=5), 8.0))
    promos.append(
        promo("x", date(2026, 10, 1), date(2026, 12, 30), masters=frozenset({99}))
    )
    rep = build_report(promos, daily_of(data), FLAT, date(2026, 10, 1), TODAY)
    assert rep["summary"]["measured"] == 3
    assert rep["pools"][0]["typical"] is True
    assert [s["source"] for s in rep["suggestions"]][:3] == ["measured"] * 3
    assert rep["suggestions"][-1]["source"] == "typical"


@pytest.mark.asyncio
async def test_the_endpoint_is_empty_without_promotions(maker):  # noqa: F811
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        res = await c.get("/api/inventory-simulator/promo-events")
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["available"] is False and d["activities"] == []
    assert d["limits"]["min_pool"] == 3
