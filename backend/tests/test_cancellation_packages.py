"""Cancelaciones cruzadas con paquetes: sin paquete, paquete cancelado, enviada igual (en curso / entregada)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import tiktok_actions
from app.cancellation_packages import build_cancellation_packages, cancellation_packages
from app.db import create_dev_schema, make_engine
from app.models import Account, OrderSnapshot, ReturnCase, TikTokShopPackage

DAY = date(2026, 12, 1)


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _case(order, reason="Out of stock", by="system"):
    return {"order": order, "reason": reason, "by": by, "date": DAY}


def _pkg(pid, status, orders, tracking=None):
    return {"package_id": pid, "status": status, "tracking_number": tracking, "order_ids": orders}


def test_stages_split_by_package_status_and_amounts_count_once_per_order():
    cases = [
        _case("O1", "Changed my mind", "buyer"),
        _case("O2"),
        _case("O3", "Unable to fulfill"),
        _case("O4", "Unable to fulfill"),
    ]
    packages = [
        _pkg("P2", "CANCELLED", ["O2"]),
        _pkg("P3", "PROCESSING", ["O3"], "TRK3"),
        _pkg("P4a", "COMPLETED", ["O4"]),
        _pkg("P4b", "COMPLETED", ["O4"]),  # dos paquetes de la misma orden: su importe cuenta una vez
        _pkg("P9", "CANCELLED", ["O9"]),  # orden no cancelada: paquete rehecho
    ]
    orders = {"O3": {"amount": 40.0}, "O4": {"amount": 100.0}}
    out = build_cancellation_packages(cases, packages, orders)

    s = out["summary"]
    assert (s["cancelled_orders"], s["no_package"], s["package_cancelled"], s["shipped_anyway"]) == (4, 1, 1, 2)
    assert (s["in_progress"], s["delivered"]) == (1, 2)
    assert (s["shipped_amount"], s["stoppable_amount"]) == (140.0, 40.0)
    assert (s["cancelled_packages"], s["rebuilt_packages"]) == (2, 1)
    assert s["before_shipping_share"] == 0.25
    # En curso primero (se puede detener), luego los entregados.
    assert [(r["package_id"], r["action"]) for r in out["shipped_anyway"]] == [
        ("P3", "stop"),
        ("P4a", "recover"),
        ("P4b", "recover"),
    ]
    causes = {c["cause"]: c for c in out["by_cause"]}
    assert causes["stock"]["package_cancelled"] == 1
    assert causes["fulfillment"]["shipped_anyway"] == 2
    assert causes["buyer"]["no_package"] == 1


def test_empty_input_has_no_rate():
    out = build_cancellation_packages([], [], {})
    assert out["summary"]["before_shipping_share"] is None and out["shipped_anyway"] == []


async def _seed(s):
    acc = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
    s.add(acc)
    await s.flush()
    for oid, total, day in (("O1", "40", DAY), ("O2", "25", date(2026, 11, 1))):
        s.add(
            OrderSnapshot(
                account_id=acc.id,
                external_order_id=oid,
                order_date=day,
                ordered_at=datetime(2026, 12, 1, tzinfo=UTC),
                total_amount=Decimal(total),
            )
        )
        s.add(
            ReturnCase(
                account_id=acc.id,
                external_id=f"C{oid}",
                kind="cancellation",
                status="CANCELLATION_REQUEST_COMPLETE",
                reason="Unable to fulfill",
                initiated_by="system",
                external_order_id=oid,
                case_date=DAY,
            )
        )
    s.add(TikTokShopPackage(package_id="P1", status="PROCESSING", order_ids=["O1"], tracking_number="T1"))
    s.add(TikTokShopPackage(package_id="P2", status="CANCELLED", order_ids=["O2"]))
    await s.commit()


@pytest.mark.asyncio
async def test_loader_filters_by_order_date_and_feeds_the_action_provider(maker):
    async with maker() as s:
        await _seed(s)
        everything = await cancellation_packages(s)
        december = await cancellation_packages(s, start=date(2026, 12, 1), end=date(2026, 12, 31))
        actions = await tiktok_actions.cancelled_in_flight_actions(s)

    assert everything["summary"]["cancelled_orders"] == 2
    assert december["summary"]["cancelled_orders"] == 1  # O2 es de noviembre
    assert [r["package_id"] for r in december["shipped_anyway"]] == ["P1"]
    assert [(a.entity, a.impact_usd, a.target) for a in actions] == [("P1", 40.0, "cancellations")]


@pytest.mark.asyncio
async def test_action_provider_is_empty_without_data(maker):
    async with maker() as s:
        assert await tiktok_actions.cancelled_in_flight_actions(s) == []
