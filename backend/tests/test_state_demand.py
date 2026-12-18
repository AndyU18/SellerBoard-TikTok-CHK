"""Demanda de TikTok por estado: ventas, ticket, cancelaciones, devoluciones y alertas (sintético)."""

from datetime import UTC, date, datetime

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, OrderSnapshot, ReturnCase
from app.state_demand import build_state_demand, state_demand_report
from app.state_demand_api import router


def _o(i, state, status="DELIVERED", net=50.0, sample=False):
    return {
        "id": f"o{i}",
        "state": state,
        "status": status,
        "is_sample": sample,
        "net": net,
    }


def _many(prefix, state, n, status="DELIVERED", net=50.0):
    return [_o(f"{prefix}{k}", state, status, net) for k in range(n)]


def _by(out):
    return {r["state"]: r for r in out["states"]}


def test_basic_metrics_exclude_samples_and_cancelled_sales():
    orders = [
        _o(1, "Florida", net=60),
        _o(2, "Florida", "COMPLETED", net=40),
        _o(3, "Florida", "CANCELLED", net=500),  # no suma venta
        _o(4, "Florida", "IN_TRANSIT", net=20),  # suma venta, aún no entregada
        _o(5, "Florida", sample=True, net=99),  # muestra: fuera de todo
        _o(6, "Texas", net=30),
    ]
    out = build_state_demand(orders, {"o1"})
    fl = _by(out)["Florida"]
    assert fl["orders"] == 4 and fl["samples"] == 1 and fl["cancelled"] == 1
    assert fl["sales"] == 120.0 and fl["ticket"] == 40.0  # 120 / 3 no canceladas
    assert fl["delivered"] == 2 and fl["returned"] == 1 and fl["return_rate"] == 0.5
    assert fl["cancel_rate"] == 0.25
    assert out["summary"]["orders"] == 5 and out["summary"]["samples"] == 1
    assert out["summary"]["sales"] == 150.0 and out["summary"]["states"] == 2
    assert [r["state"] for r in out["states"]] == ["Florida", "Texas"]  # por venta
    assert fl["share"] == 0.8


def test_alerts_need_volume_and_beat_national_rate():
    orders = (
        _many("a", "Alto", 30, "DELIVERED")
        + _many("b", "Alto", 10, "CANCELLED")  # 25 % de cancelación
        + _many("c", "Base", 200, "DELIVERED")
        + _many("d", "Base", 10, "CANCELLED")  # 4.8 %
        + _many("e", "Chico", 4, "DELIVERED")
        + _many("f", "Chico", 3, "CANCELLED")  # 43 % pero con 7 órdenes
    )
    out = build_state_demand(orders, set())
    by = _by(out)
    assert by["Alto"]["flags"] == ["high_cancel"]
    assert by["Base"]["flags"] == []
    assert by["Chico"]["flags"] == []
    assert out["summary"]["flagged"] == 1


def test_high_return_alert():
    orders = _many("a", "Alto", 40) + _many("b", "Base", 200)
    returned = {f"oa{k}" for k in range(12)} | {
        f"ob{k}" for k in range(6)
    }  # 30 % vs 3 %
    out = build_state_demand(orders, returned)
    assert _by(out)["Alto"]["flags"] == ["high_return"]
    assert _by(out)["Base"]["flags"] == []


def test_missing_state_is_grouped_and_not_counted_as_state():
    out = build_state_demand([_o(1, None), _o(2, "Ohio")], set())
    assert "(sin dato)" in _by(out) and out["summary"]["states"] == 1


def test_only_samples_state_has_no_ticket_or_rates():
    out = build_state_demand([_o(1, "Utah", sample=True)], set())
    r = _by(out)["Utah"]
    assert (
        r["orders"] == 0
        and r["samples"] == 1
        and r["ticket"] is None
        and r["cancel_rate"] is None
    )


def test_empty():
    out = build_state_demand([], set())
    assert (
        out["states"] == []
        and out["summary"]["ticket"] is None
        and out["summary"]["sales"] == 0
    )


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tt = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        wm = Account(channel_code="walmart", name="walmart_us")
        s.add_all([tt, wm])
        await s.flush()

        def snap(
            acc, ext, day, state, status="DELIVERED", total=55.0, tax=5.0, sample=False
        ):
            return OrderSnapshot(
                account_id=acc.id,
                external_order_id=ext,
                order_date=day,
                ordered_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
                ship_state=state,
                status=status,
                is_sample=sample,
                total_amount=total,
                tax=tax,
            )

        s.add_all(
            [
                snap(tt, "a", date(2026, 12, 1), "Florida"),
                snap(tt, "b", date(2026, 12, 2), "Florida", "CANCELLED"),
                snap(tt, "c", date(2026, 12, 3), " Texas "),
                snap(tt, "d", date(2026, 11, 1), "Texas"),
                snap(wm, "w", date(2026, 12, 1), "Ohio"),  # otro canal: fuera
            ]
        )
        s.add_all(
            [
                ReturnCase(
                    account_id=tt.id,
                    external_id="r1",
                    kind="return",
                    status="RETURN_OR_REFUND_REQUEST_COMPLETE",
                    external_order_id="a",
                    case_date=date(2026, 12, 5),
                    refund_total=0,
                ),
                ReturnCase(
                    account_id=tt.id,
                    external_id="r2",
                    kind="return",
                    status="RETURN_OR_REFUND_REQUEST_CANCEL",
                    external_order_id="c",
                    case_date=date(2026, 12, 5),
                    refund_total=0,
                ),
            ]
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await state_demand_report(s)
    by = _by(out)
    assert set(by) == {"Florida", "Texas"}  # Walmart fuera; " Texas " se normaliza
    assert by["Florida"]["sales"] == 50.0 and by["Florida"]["cancelled"] == 1
    assert by["Florida"]["returned"] == 1  # la devolución cerrada cuenta
    assert (
        by["Texas"]["orders"] == 2 and by["Texas"]["returned"] == 0
    )  # la cancelada no cuenta

    async with maker() as s:
        dec = await state_demand_report(s, start=date(2026, 12, 1))
    assert _by(dec)["Texas"]["orders"] == 1
    async with maker() as s:
        none = await state_demand_report(s, account="otra")
    assert none["states"] == []


@pytest.mark.asyncio
async def test_endpoint(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        ok = await c.get("/api/state-demand", params={"start": "2026-12-01"})
        bad = await c.get("/api/state-demand", params={"start": "nope"})
    assert ok.status_code == 200 and ok.json()["summary"]["orders"] == 3
    assert bad.status_code == 422
