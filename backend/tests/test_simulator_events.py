"""Eventos configurables del simulador: validación, efecto en la demanda y el precio, impacto por evento y reporte."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from pydantic import ValidationError

from app.inventory_simulator import (
    default_params,
    event_impact,
    expected_daily,
    horizon_days,
    params_to_sim,
    run_simulation,
)
from app.inventory_simulator_api import EventIn
from app.inventory_simulator_events import (
    MAX_EVENTS,
    EventError,
    SimEvent,
    event_lift,
    event_price_factor,
    events_to_json,
    parse_events,
)
from tests.test_inventory_simulator import calibrated

START = date(2026, 12, 22)


def ev(start="2026-12-26", end="2026-12-31", **kw):
    return {"name": "Promo", "start": start, "end": end, **kw}


def params(cal, **raw):
    return params_to_sim(
        cal, {"units": 500, "start": START.isoformat(), "n_sims": 200, **raw}
    )


# --------------------------------------------------------------------------------------------- lectura
def test_parse_events_reads_iso_dates_and_defaults():
    [e] = parse_events([ev(lift=1.5)])
    assert e == SimEvent("Promo", date(2026, 12, 26), date(2026, 12, 31), 1.5, 0.0)
    assert (
        e.days == 6
        and e.covers(date(2026, 12, 31))
        and not e.covers(date(2026, 12, 22))
    )


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        (ev(start="2026-12-31", end="2026-12-26"), "event_dates"),
        (ev(start="no-es-fecha"), "event_dates"),
        (ev(lift=9), "event_lift"),
        (ev(lift=0.01), "event_lift"),
        (ev(discount=0.95), "event_discount"),
    ],
)
def test_parse_events_rejects_bad_values(bad, code):
    with pytest.raises(EventError, match=code):
        parse_events([bad])


def test_parse_events_caps_the_list_and_trims_the_name():
    many = [ev(name="x" * 200) for _ in range(MAX_EVENTS + 3)]
    out = parse_events(many)
    assert len(out) == MAX_EVENTS and len(out[0].name) <= 60


def test_event_in_model_rejects_inverted_dates():
    with pytest.raises(ValidationError):
        EventIn(start=date(2026, 12, 31), end=date(2026, 12, 26))
    assert EventIn(start=date(2026, 12, 26), end=date(2026, 12, 26)).lift == 1.0


def test_lift_and_price_factor_compound_when_events_overlap():
    a = SimEvent("a", date(2026, 12, 22), date(2026, 12, 31), 1.5, 0.1)
    b = SimEvent("b", date(2026, 12, 26), date(2026, 12, 28), 2.0, 0.2)
    assert event_lift([a, b], date(2026, 12, 28)) == pytest.approx(3.0)
    assert event_price_factor([a, b], date(2026, 12, 28)) == pytest.approx(0.9 * 0.8)
    assert event_lift([a, b], date(2026, 12, 30)) == pytest.approx(1.5)
    assert (
        event_lift([a, b], date(2027, 3, 1)) == 1.0
        and event_price_factor([], date(2026, 12, 22)) == 1.0
    )


# --------------------------------------------------------------------------------------------- efecto
def test_lift_multiplies_demand_only_inside_the_event():
    cal = calibrated()
    base = params(cal)
    days = horizon_days(base)
    mu0, _ = expected_daily(cal, base, days, cal["price_ref"])
    mu1, _ = expected_daily(
        cal, params(cal, events=[ev(lift=2.0)]), days, cal["price_ref"]
    )
    inside = [
        i for i, d in enumerate(days) if date(2026, 12, 26) <= d <= date(2026, 12, 31)
    ]
    assert any(mu0[i] > 0 for i in inside)
    for i, (a, b) in enumerate(zip(mu0, mu1, strict=True)):
        if a == 0:
            assert b == 0
            continue
        # los anuncios se reparten sobre la demanda total, así que fuera del evento la demanda cambia poco; adentro, ~x2
        if i in inside:
            assert b / a == pytest.approx(2.0, rel=0.25)
        else:
            assert b == pytest.approx(a, rel=0.25)
    assert sum(mu1) > sum(mu0)


def test_discount_lowers_price_and_lifts_demand_by_elasticity():
    cal = calibrated()
    days = horizon_days(params(cal))
    p0 = params(cal, price_elasticity=-2.0)
    p1 = params(cal, price_elasticity=-2.0, events=[ev(discount=0.2)])
    mu0, pr0 = expected_daily(cal, p0, days, cal["price_ref"])
    mu1, pr1 = expected_daily(cal, p1, days, cal["price_ref"])
    i = next(i for i, d in enumerate(days) if d == date(2026, 12, 28))
    assert pr1[i] == pytest.approx(pr0[i] * 0.8)
    assert mu1[i] > mu0[i]  # (0.8)^-2 = 1.56x antes del ajuste de anuncios
    j = next(i for i, d in enumerate(days) if d == date(2026, 12, 23))
    assert pr1[j] == pr0[j]


def test_no_events_leaves_the_forecast_untouched():
    cal = calibrated()
    p = params(cal)
    days = horizon_days(p)
    assert expected_daily(cal, p, days, cal["price_ref"]) == expected_daily(
        cal, replace(p, events=[]), days, cal["price_ref"]
    )


def test_impact_reports_units_and_revenue_per_event():
    cal = calibrated()
    p = params(
        cal,
        events=[
            ev(lift=1.5),
            ev(name="Caída", start="2026-12-23", end="2026-12-24", lift=0.5),
        ],
    )
    days = horizon_days(p)
    out = event_impact(cal, p, days, cal["price_ref"])
    assert [o["name"] for o in out] == ["Promo", "Caída"]
    assert out[0]["extra_units"] > 0 and out[0]["extra_revenue"] > 0
    assert out[1]["extra_units"] < 0 and out[1]["extra_revenue"] < 0
    assert out[0]["in_horizon_days"] == 6
    assert event_impact(cal, params(cal), days, cal["price_ref"]) == []


def test_event_outside_the_horizon_has_no_effect():
    cal = calibrated()
    p = params(cal, events=[ev(start="2030-01-01", end="2030-01-05", lift=3.0)])
    [o] = event_impact(cal, p, horizon_days(p), cal["price_ref"])
    assert o["in_horizon_days"] == 0 and o["extra_units"] == 0


# --------------------------------------------------------------------------------------------- reporte
def test_report_carries_events_markers_and_impact():
    cal = calibrated()
    p = params(cal, events=[ev(lift=1.5, discount=0.1)])
    r = run_simulation(cal, p)
    assert r["params"]["events"] == events_to_json(p.events)
    custom = [e for e in r["events"] if e["key"] == "custom"]
    assert custom == [
        {"date": "2026-12-26", "key": "custom", "name": "Promo", "end": "2026-12-31"}
    ]
    assert r["event_impact"][0]["extra_units"] > 0
    plain = run_simulation(cal, params(cal))
    assert (
        plain["event_impact"] == [] and r["expected_demand"] > plain["expected_demand"]
    )


def test_default_params_do_not_include_events_and_sweeps_keep_them():
    cal = calibrated()
    assert "events" not in default_params(cal)
    p = params(cal, events=[ev(lift=2.0)])
    r = run_simulation(cal, p)
    assert all("profit_mean" in row for row in r["price_sweep"])
    assert r["price_sweep"][0]["profit_mean"] != r["price_sweep"][-1]["profit_mean"]
