"""Órdenes de TikTok anteriores a la ventana de sincronización: se siguen refrescando hasta que se liquidan."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.connectors.tiktok_shop_sync import (
    LAG_DAYS,
    lagging_order_ids,
    sync_tiktok_shop,
)
from app.db import create_dev_schema, make_engine
from app.models import Account, OrderLine, OrderSnapshot, SalesOrder

TODAY = datetime.now(UTC).date()
WINDOW_START = TODAY - timedelta(days=14)


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _snap(account_id, oid, days_ago, status="IN_TRANSIT", sample=False):
    day = TODAY - timedelta(days=days_ago)
    return OrderSnapshot(
        account_id=account_id,
        external_order_id=oid,
        order_date=day,
        ordered_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
        status=status,
        is_sample=sample,
    )


async def _seed(s):
    acc = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
    s.add(acc)
    await s.flush()
    s.add_all(
        [
            _snap(acc.id, "LAG", 30),  # vieja, sin liquidar: se refresca
            _snap(acc.id, "CANC", 30, status="CANCELLED"),  # cancelada: no
            _snap(
                acc.id, "SETTLED", 30, status="DELIVERED"
            ),  # ya tiene orden liquidada: no
            _snap(acc.id, "RECENT", 3),  # dentro de la ventana normal: no
            _snap(acc.id, "SAMPLE", 30, sample=True),  # muestra: no
            _snap(acc.id, "ANCIENT", LAG_DAYS + 5),  # más vieja que el tope: no
        ]
    )
    s.add(
        SalesOrder(
            account_id=acc.id,
            external_order_id="SETTLED",
            order_date=TODAY - timedelta(days=30),
        )
    )
    await s.commit()


@pytest.mark.asyncio
async def test_only_old_unsettled_orders_are_refreshed(maker):
    async with maker() as s:
        await _seed(s)
        assert await lagging_order_ids(s, WINDOW_START) == ["LAG"]


class FakeClient:
    """Solo lo que usa la sincronización: la orden vieja llega por id y su transacción cae en una liquidación reciente."""

    def __init__(self, order_ts):
        self.order_ts = order_ts
        self.asked: list[list[str]] = []

    def iter_orders(self, start, end):
        return iter(())

    def orders_by_ids(self, ids):
        self.asked.append(list(ids))
        return [
            {
                "id": "LAG",
                "status": "DELIVERED",
                "create_time": self.order_ts,
                "line_items": [
                    {
                        "seller_sku": "ELF-1",
                        "product_name": "Elf",
                        "original_price": "50.00",
                    }
                ],
            }
        ]

    def iter_returns(self, start, end):
        return iter(())

    def iter_cancellations(self, start, end):
        return iter(())

    def iter_sample_applications(self):
        return iter(())

    def iter_affiliate_orders(self, start, end):
        return iter(())

    def shop_traffic(self, start, end):
        return []

    def iter_live_sessions(self, start, end):
        return iter(())

    def iter_video_performance(self, start, end):
        return iter(())

    def iter_statements(self, start, end):
        return iter(
            [
                {
                    "id": "ST1",
                    "statement_time": int(datetime.now(UTC).timestamp()),
                    "payment_status": "PAID",
                }
            ]
        )

    def iter_statement_fee_breakdown(self, statement_id):
        return iter(())

    def iter_statement_transactions(self, statement_id):
        return iter(
            [
                {
                    "id": "T1",
                    "type": "ORDER",
                    "order_id": "LAG",
                    "order_create_time": self.order_ts,
                    "gross_sales_amount": "50.00",
                    "seller_discount_amount": "0",
                    "fee_amount": "-5.00",
                    "shipping_cost_amount": "-4.00",
                    "gross_sales_refund_amount": "0",
                }
            ]
        )


@pytest.mark.asyncio
async def test_sync_refreshes_status_and_brings_the_old_order_into_profit(maker):
    order_ts = int((datetime.now(UTC) - timedelta(days=30)).timestamp())
    client = FakeClient(order_ts)
    async with maker() as s:
        await _seed(s)
        report = await sync_tiktok_shop(s, client, days=14)

        assert client.asked == [["LAG"]]  # solo la que hacía falta
        assert (
            report.stats["lagging_orders"] == 1 and report.stats["orders_settled"] == 1
        )
        line = (await s.scalars(select(OrderLine))).one()
        assert (line.units, line.gross_sales, line.platform_fees) == (
            1,
            Decimal("50.00"),
            Decimal("5.00"),
        )
        snap = (
            await s.scalars(
                select(OrderSnapshot).where(OrderSnapshot.external_order_id == "LAG")
            )
        ).one()
        assert snap.status == "DELIVERED"  # estaba congelada en IN_TRANSIT
        recent = select(OrderSnapshot.status).where(
            OrderSnapshot.external_order_id == "RECENT"
        )
        assert (await s.scalars(recent)).one() == "IN_TRANSIT"

        # Ya liquidada: la siguiente corrida no la vuelve a pedir.
        assert await lagging_order_ids(s, WINDOW_START) == []
