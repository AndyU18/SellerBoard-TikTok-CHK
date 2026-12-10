"""Cierre de temporada: estados y capital inmovilizado con números a mano, y el endpoint de punta a punta."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from test_planner import _seed, env  # noqa: F401  (fixture `env` y datos de ejemplo compartidos)

from app.planner import SkuInput
from app.season_close import build_close, classify_sku, default_window


def _c(**kw):
    base = {"stock": 0, "inbound_in_time": 0, "inbound_late": 0, "daily": 10.0, "days_left": 20, "sold": 0}
    return classify_sku(**{**base, **kw})


def test_status_depends_on_how_much_of_the_stock_the_pace_can_sell():
    # 20 días a 10 por día = 200 unidades vendibles.
    liquidate = _c(stock=300, sold=200)
    assert liquidate["status"] == "liquidate_now" and liquidate["leftover_units"] == pytest.approx(100)
    assert liquidate["sell_through"] == pytest.approx(0.4) and liquidate["markdown_from_days"] == 0
    assert _c(stock=250)["status"] == "markdown_soon" and _c(stock=250)["leftover_units"] == pytest.approx(50)
    assert _c(stock=150)["status"] == "on_track" and _c(stock=150)["leftover_units"] == 0
    assert _c(stock=100)["status"] == "sells_out"  # se agota 10 días antes del cierre


def test_closed_season_and_no_sales():
    assert _c(stock=40, days_left=0)["status"] == "leftover" and _c(stock=40, days_left=0)["leftover_units"] == 40
    assert _c(stock=0, days_left=0)["status"] == "sold_out"
    assert _c(stock=5, daily=0.0)["status"] == "no_sales"


def test_inbound_after_the_close_is_leftover_and_inbound_in_time_is_sellable():
    late = _c(stock=100, inbound_late=500)
    assert late["leftover_units"] == pytest.approx(500) and late["status"] == "sells_out"
    in_time = _c(stock=100, inbound_in_time=100)
    assert in_time["coverage"] == pytest.approx(1.0) and in_time["status"] == "on_track"


TODAY = date(2026, 12, 9)


def _data(skus):
    return SimpleNamespace(inputs={s: SkuInput(sku=s, pipeline=p) for s, p in skus.items()})


def _plan(sku, name, sellable, wh, daily, cost):
    return {"sku": sku, "product_name": name, "sellable": sellable, "warehouse": wh, "daily_units": daily, "unit_cost": cost}


def test_build_close_totals_capital_and_the_name_filter():
    start, end = date(2026, 10, 1), date(2026, 12, 25)  # quedan 16 días
    data = _data({"NUT-1": [(300, date(2027, 1, 30))], "SAN-1": [], "PEN-1": []})
    report = {"rows": [_plan("NUT-1", "Nutcracker", 100, 100, 10.0, 5.0), _plan("SAN-1", "Santa", 0, 40, 5.0, 3.0), _plan("PEN-1", "Pen", 10, 0, 1.0, 1.0)]}
    sales = {"NUT-1": (800, 16000.0), "SAN-1": (200, 3000.0), "PEN-1": (5, 50.0)}
    out = build_close(data, report, sales, start=start, end=end, today=TODAY, markdown_days=14, match=["nutcracker", "santa"])
    by = {r["sku"]: r for r in out["rows"]}
    assert set(by) == {"NUT-1", "SAN-1"} and out["window"]["days_left"] == 16 and out["window"]["closed"] is False
    # NUT-1: 200 vendibles, 160 al ritmo → sobran 40 + 300 que llegan tarde = 340 × 5.
    assert by["NUT-1"]["leftover_units"] == pytest.approx(340) and by["NUT-1"]["capital_stuck"] == pytest.approx(1700)
    assert by["NUT-1"]["sell_through"] == pytest.approx(800 / 1000)
    # SAN-1: 40 vendibles, 80 al ritmo → se agota; nada sobra.
    assert by["SAN-1"]["status"] == "sells_out" and by["SAN-1"]["capital_stuck"] == 0
    assert out["summary"]["capital_stuck"] == pytest.approx(1700) and out["summary"]["units_sold"] == 1000
    assert out["summary"]["sell_through"] == pytest.approx(1000 / (1000 + 240))
    assert out["rows"][0]["sku"] == "NUT-1"  # lo más urgente primero


def test_default_window_and_closed_season():
    assert default_window(date(2026, 12, 9)) == (date(2026, 10, 1), date(2026, 12, 25))
    data = _data({"A": []})
    out = build_close(data, {"rows": [_plan("A", "A", 30, 0, 2.0, 4.0)]}, {"A": (10, 100.0)}, start=date(2026, 10, 1), end=date(2026, 12, 25), today=date(2026, 12, 28), markdown_days=14, match=[])
    assert out["window"]["closed"] is True and out["rows"][0]["status"] == "leftover" and out["rows"][0]["capital_stuck"] == 120


@pytest.mark.asyncio
async def test_endpoint_reports_the_season_from_real_sales(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    today = datetime.now(UTC).date()
    q = f"start={today - timedelta(days=40)}&end={today + timedelta(days=20)}"
    body = (await client.get(f"/api/planner/season?{q}")).json()
    tor = next(r for r in body["rows"] if r["sku"] == "TOR-003")
    assert tor["units_sold"] == 450 and tor["stock"] == 100  # 15 por día durante 30 días; 100 en Amazon
    assert tor["status"] == "sells_out" and body["window"]["days_left"] == 20
    only = (await client.get(f"/api/planner/season?{q}&match=molino")).json()
    assert [r["sku"] for r in only["rows"]] == ["GRN-101"]
    assert (await client.get(f"/api/planner/season?start={today}&end={today}")).status_code == 422
