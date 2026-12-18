"""Tiempos de entrega por transportista y estado: medianas, puntualidad, alertas y paquetes demorados (sintético)."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.carrier_delivery import (
    build_carrier_delivery,
    carrier_delivery_report,
    normalize_carrier,
    quantile,
)
from app.carrier_delivery_api import router
from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, OrderSnapshot, ReturnCase, TikTokShopPackage

NOW = datetime(2026, 12, 18, tzinfo=UTC)


def _pkg(i, order, days=None, status="COMPLETED", age=None):
    """Paquete entregado en `days` días, o abierto con `age` días de antigüedad."""
    created = NOW - timedelta(days=(age if days is None else 40))
    delivered = None if days is None else created + timedelta(days=days)
    return {
        "id": f"p{i}",
        "status": status,
        "order_id": order,
        "created_at": created,
        "delivered_at": delivered,
    }


def _orders(prefix, n, carrier, state="Texas"):
    return {f"{prefix}{k}": {"carrier": carrier, "state": state} for k in range(n)}


def _batch(prefix, n, carrier, days, state="Texas"):
    orders = _orders(prefix, n, carrier, state)
    pkgs = [_pkg(f"{prefix}{k}", f"{prefix}{k}", days) for k in range(n)]
    return pkgs, orders


def _by(out):
    return {r["carrier"]: r for r in out["carriers"]}


def test_normalize_and_quantile():
    assert normalize_carrier("USPS®") == normalize_carrier(" USPS ") == "USPS"
    assert normalize_carrier(None) == normalize_carrier("  ") == "(sin transportista)"
    assert quantile([], 0.5) is None
    assert quantile([1, 2, 3, 4], 0.5) == 2.5
    assert quantile([5], 0.9) == 5


def test_stats_per_carrier_and_registered_mark_merge():
    pa, oa = _batch("a", 4, "USPS", 3)
    pb, ob = _batch("b", 2, "USPS®", 9)  # se une a USPS
    out = build_carrier_delivery(pa + pb, {**oa, **ob}, set(), NOW)
    usps = _by(out)["USPS"]
    assert usps["packages"] == 6 and usps["delivered"] == 6
    assert usps["avg_days"] == 5.0 and usps["median_days"] == 3.0
    assert usps["on_time_rate"] == round(4 / 6, 4)  # los de 9 días no llegan a tiempo
    assert usps["late_rate"] == 0.0
    assert out["summary"]["delivered"] == 6 and out["summary"]["linked"] == 6


def test_slow_carrier_flagged_only_with_enough_data():
    pf, of = _batch("f", 60, "Rápido", 3)
    ps, os_ = _batch("s", 40, "Lento", 8)
    pc, oc = _batch("c", 5, "Chico", 20)  # muy lento, pero con 5 entregas
    out = build_carrier_delivery(pf + ps + pc, {**of, **os_, **oc}, set(), NOW)
    by = _by(out)
    assert by["Lento"]["flags"] == ["slow"] and by["Rápido"]["flags"] == []
    assert by["Chico"]["flags"] == [] and by["Chico"]["enough_data"] is False
    assert (
        out["summary"]["fastest"] == "Rápido" and out["summary"]["slowest"] == "Lento"
    )
    assert out["summary"]["flagged"] == 1


def test_open_packages_and_stalled_alert():
    orders = _orders("o", 12, "UPS")
    pkgs = [_pkg(k, f"o{k}", age=20) for k in range(8)]  # demorados
    pkgs += [_pkg(k + 8, f"o{k + 8}", age=2) for k in range(4)]  # recientes
    out = build_carrier_delivery(pkgs, orders, set(), NOW)
    ups = _by(out)["UPS"]
    assert ups["open"] == 12 and ups["open_late"] == 8 and ups["delivered"] == 0
    assert ups["flags"] == ["stalled"] and ups["median_days"] is None
    assert out["summary"]["open_late"] == 8


def test_cancelled_packages_excluded_from_rates():
    pkgs = [
        _pkg(1, "o1", 3),
        _pkg(2, "o2", status="CANCELLED", age=5),
        _pkg(3, "o3", age=1),
    ]
    out = build_carrier_delivery(pkgs, _orders("o", 4, "UPS"), set(), NOW)
    ups = _by(out)["UPS"]
    assert ups["cancelled"] == 1 and ups["open"] == 1
    assert ups["delivery_rate"] == 0.5  # 1 entregado de 2 no cancelados


def test_negative_days_dropped_and_unlinked_go_to_no_carrier():
    bad = _pkg(1, "o0", -2)
    orphan = _pkg(2, "zzz", 4)  # su orden no existe
    out = build_carrier_delivery([bad, orphan], _orders("o", 1, "UPS"), set(), NOW)
    assert "UPS" in _by(out) and _by(out)["UPS"]["delivered"] == 0
    assert _by(out)["(sin transportista)"]["delivered"] == 1
    assert out["summary"]["linked"] == 1


def test_state_table_needs_volume_and_orders_slowest_first():
    pa, oa = _batch("a", 12, "UPS", 9, "Alaska")
    pb, ob = _batch("b", 12, "UPS", 3, "Ohio")
    pc, oc = _batch("c", 3, "UPS", 30, "Utah")  # pocos: no sale
    out = build_carrier_delivery(pa + pb + pc, {**oa, **ob, **oc}, set(), NOW)
    assert [s["state"] for s in out["states"]] == ["Alaska", "Ohio"]
    assert out["states"][0]["median_days"] == 9.0


def test_return_rate_by_carrier():
    pkgs, orders = _batch("r", 10, "UPS", 4)
    out = build_carrier_delivery(pkgs, orders, {"r0", "r1"}, NOW)
    assert _by(out)["UPS"]["return_rate"] == 0.2


def test_empty():
    out = build_carrier_delivery([], {}, set(), NOW)
    assert out["carriers"] == [] and out["states"] == []
    assert out["summary"]["delivered"] == 0 and out["summary"]["on_time_rate"] is None
    assert out["summary"]["fastest"] is None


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

        def snap(acc, ext, carrier, state):
            return OrderSnapshot(
                account_id=acc.id,
                external_order_id=ext,
                order_date=date(2026, 12, 1),
                ordered_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
                ship_state=state,
                status="DELIVERED",
                carrier=carrier,
                total_amount=50.0,
                tax=0,
            )

        s.add_all(
            [
                snap(tt, "a", "USPS®", "Florida"),
                snap(tt, "b", "UPS", "Texas"),
                snap(tt, "d", "USPS", "Florida"),
                snap(wm, "w", "UPS", "Ohio"),  # otro canal: no se une
            ]
        )

        def package(pid, order, created, delivered):
            return TikTokShopPackage(
                package_id=pid,
                status="COMPLETED" if delivered else "IN_TRANSIT",
                order_ids=[order],
                created_at=created,
                delivered_at=delivered,
            )

        d1 = datetime(2026, 12, 1, tzinfo=UTC)
        d2 = datetime(2026, 11, 1, tzinfo=UTC)
        s.add_all(
            [
                package("p1", "a", d1, d1 + timedelta(days=4)),
                package("p2", "b", d1, None),
                package("p3", "w", d1, d1 + timedelta(days=2)),
                package("p4", "d", d2, d2 + timedelta(days=6)),  # de noviembre
            ]
        )
        s.add(
            ReturnCase(
                account_id=tt.id,
                external_id="r1",
                kind="return",
                status="RETURN_OR_REFUND_REQUEST_COMPLETE",
                external_order_id="a",
                case_date=date(2026, 12, 8),
                refund_total=0,
            )
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await carrier_delivery_report(s, now=NOW)
    by = _by(out)
    assert by["USPS"]["delivered"] == 2 and by["USPS"]["median_days"] == 5.0
    assert by["USPS"]["return_rate"] == 0.5  # 1 de 2 entregas tiene devolución cerrada
    assert by["UPS"]["open"] == 1
    assert by["(sin transportista)"]["delivered"] == 1  # p3: su orden es de Walmart

    async with maker() as s:
        dec = await carrier_delivery_report(s, start=date(2026, 12, 1), now=NOW)
    assert dec["summary"]["packages"] == 3
    async with maker() as s:
        none = await carrier_delivery_report(s, account="otra", now=NOW)
    assert none["carriers"] == []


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
        ok = await c.get("/api/carrier-delivery", params={"start": "2026-12-01"})
        bad = await c.get("/api/carrier-delivery", params={"end": "nope"})
    assert ok.status_code == 200 and ok.json()["summary"]["packages"] == 3
    assert bad.status_code == 422
