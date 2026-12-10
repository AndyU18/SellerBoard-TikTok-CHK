"""Compras en el flujo de caja: fechas y montos de los pagos con números a mano, y el endpoint de punta a punta."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from test_planner import _seed, _workbook, env  # noqa: F401  (fixture `env` y datos de ejemplo compartidos)

from app.models import InboundReceipt
from app.planner import SkuInput
from app.purchases_cashflow import build_events, combine, latest_unit_costs

TODAY = date(2026, 12, 9)
COSTS = {"TOR-003": {"fob": 5.0, "landed": 1.5}}


def _line(kind, sku, qty, eta=None, eta_fba=None, container="C1"):
    return SimpleNamespace(kind=kind, sku=sku, qty=qty, eta_warehouse=eta, eta_fba=eta_fba, container=container, reference="PO1", vendor_po="V1")


def _data(lines, unit_cost=0.0):
    skus = {s.sku for s in lines}
    return SimpleNamespace(inputs={s: SkuInput(sku=s, unit_cost=unit_cost) for s in skus}, supply_rows=lines)


def _events(lines, report=None, costs=COSTS, unit_cost=0.0, **kw):
    opts = {"fob_days_before": 30, "transit_fob_paid": True, "include_suggested": False, "lead_days": 30, **kw}
    return build_events(_data(lines, unit_cost), report or {"rows": []}, costs, TODAY, **opts)


def _by(events, source, kind):
    return [e for e in events if e["source"] == source and e["kind"] == kind]


def test_production_pays_fob_before_arrival_and_landed_on_arrival():
    events, _ = _events([_line("production", "TOR-003", 100, date(2027, 1, 20))])
    (fob,) = _by(events, "production", "fob")
    (landed,) = _by(events, "production", "landed")
    assert (fob["date"], fob["amount"]) == ("2026-12-21", 500.0)  # 30 días antes de la llegada
    assert (landed["date"], landed["amount"]) == ("2027-01-20", 150.0)


def test_transit_only_pays_landed_unless_fob_is_unpaid():
    line = _line("transit", "TOR-003", 40, date(2026, 12, 15))
    events, _ = _events([line])
    assert [(e["kind"], e["amount"]) for e in events] == [("landed", 60.0)]
    events, _ = _events([line], transit_fob_paid=False)
    assert {(e["kind"], e["amount"]) for e in events} == {("landed", 60.0), ("fob", 200.0)}


def test_overdue_dates_are_paid_tomorrow_and_undated_lines_are_reported():
    events, left = _events([_line("transit", "TOR-003", 10, date(2026, 12, 1)), _line("production", "TOR-003", 7)])
    assert events[0]["date"] == "2026-12-10" and events[0]["overdue"] is True
    assert left["undated"] == {"lines": 1, "qty": 7}


def test_cost_fallback_and_missing_cost():
    # Sin recepción pero con costo vigente: todo FOB en producción, todo costo de llegada en tránsito.
    events, _ = _events([_line("production", "GRN-101", 10, date(2027, 2, 1)), _line("transit", "GRN-101", 10, date(2027, 2, 1))], costs={}, unit_cost=4.0)
    assert [(e["source"], e["kind"], e["amount"], e["basis"]) for e in sorted(events, key=lambda e: e["source"])] == [
        ("production", "fob", 40.0, "cost"),
        ("transit", "landed", 40.0, "cost"),
    ]
    events, left = _events([_line("production", "GRN-101", 10, date(2027, 2, 1))], costs={}, unit_cost=0.0)
    assert events == [] and left["without_cost"] == ["GRN-101"]


def test_suggested_orders_only_when_asked():
    report = {"rows": [{"sku": "TOR-003", "order_qty": 10, "order_by": "2026-12-12", "unit_cost": 0.0}]}
    assert _events([], report)[0] == []
    events, _ = _events([], report, include_suggested=True)
    assert {(e["date"], e["kind"], e["amount"]) for e in events} == {("2026-12-12", "fob", 50.0), ("2027-01-11", "landed", 15.0)}


def test_combine_builds_a_net_cumulative_series():
    events, _ = _events([_line("production", "TOR-003", 100, date(2027, 1, 20))])
    inflow = {"2026-12-11": 300.0}
    out = combine(events, inflow, TODAY, 10)  # el FOB (12-21) cae fuera de 10 días; la llegada, mucho después
    assert out["summary"]["outflow_total"] == 0 and out["summary"]["outflow_beyond_horizon"] == 650.0
    assert out["summary"]["inflow_expected"] == 300.0 and out["summary"]["first_negative_date"] is None
    out = combine(events, inflow, TODAY, 30)
    s = out["summary"]
    assert s["outflow_fob"] == 500.0 and s["net"] == pytest.approx(-200.0) and s["first_negative_date"] == "2026-12-21"
    assert s["lowest_point"] == {"date": "2026-12-21", "cumulative": -200.0}
    assert len(out["series"]) == 30 and out["series"][1]["inflow"] == 300.0  # 12-11 es el día 2


def test_latest_unit_costs_uses_the_most_recent_receipt_weighted_by_quantity():
    def rec(day, qty, fob):
        return InboundReceipt(container="C", received_date=day, po="", sku="tor-003", qty=qty, fob_unit=Decimal(fob), duty_unit=Decimal(1), freight_unit=Decimal(2))

    got = latest_unit_costs([rec(date(2026, 1, 1), 10, "9"), rec(date(2026, 6, 1), 100, "4"), rec(date(2026, 6, 1), 100, "6")])
    assert got == {"TOR-003": {"fob": 5.0, "landed": 3.0}}


@pytest.mark.asyncio
async def test_endpoint_projects_purchase_payments_from_the_tracker(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    async with maker() as s:
        s.add(InboundReceipt(container="C0", received_date=date(2026, 1, 5), po="P", sku="TOR-003", qty=100, fob_unit=Decimal(5), duty_unit=Decimal(1), freight_unit=Decimal("0.5")))
        await s.commit()
    empty = (await client.get("/api/cashflow/purchases")).json()
    assert empty["has_supply_data"] is False and empty["events"] == []

    up = await client.post("/api/import/planner", files={"file": ("tracker.xlsx", _workbook(), "application/octet-stream")})
    assert up.status_code == 200
    body = (await client.get("/api/cashflow/purchases?horizon_days=180&include_suggested=true")).json()
    assert body["has_supply_data"] is True and len(body["series"]) == 180
    prod = {e["kind"]: e["amount"] for e in body["events"] if e["source"] == "production"}
    assert prod == {"fob": 1500.0, "landed": 450.0}  # 300 unidades × (FOB 5 · arancel+flete 1.5)
    assert "GRN-101" in body["without_cost"]
    assert body["summary"]["outflow_total"] >= 1950.0
    assert (await client.get("/api/cashflow/purchases?horizon_days=3")).status_code == 422
    assert datetime.now(UTC).date().isoformat() < body["series"][0]["date"]
