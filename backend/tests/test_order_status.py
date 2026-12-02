"""Estado de las órdenes de TikTok Shop desde la foto de órdenes (incluye canceladas, sin pagar y muestras)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.main import app
from app.models import Account, OrderSnapshot
from app.order_status import category


@pytest_asyncio.fixture
async def client():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async with maker() as s:
        main, other = Account(channel_code="tiktok_shop", name="tt_main"), Account(channel_code="tiktok_shop", name="tt_two")
        s.add_all([main, other])
        await s.flush()

        def order(n: int, account: Account, status: str, gmv: str, day: int, sample: bool = False) -> OrderSnapshot:
            return OrderSnapshot(
                account_id=account.id, external_order_id=f"O{n}", order_date=date(2026, 11, day),
                ordered_at=datetime(2026, 11, day, 12, tzinfo=UTC), status=status, is_sample=sample, sub_total=Decimal(gmv),
            )

        s.add_all([
            order(1, main, "COMPLETED", "100", 2), order(2, main, "DELIVERED", "50", 3), order(3, main, "IN_TRANSIT", "40", 4),
            order(4, main, "AWAITING_SHIPMENT", "30", 5), order(5, main, "UNPAID", "20", 6), order(6, main, "CANCELLED", "60", 7),
            order(7, main, "CANCELLED", "10", 8), order(8, main, "COMPLETED", "0", 9, sample=True),
            order(9, other, "COMPLETED", "70", 10), order(10, main, "COMPLETED", "999", 20),  # fuera del rango pedido
        ])
        await s.commit()

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


def test_status_categories_keep_samples_apart():
    assert category("COMPLETED", False) == "delivered" and category("DELIVERED", False) == "delivered"
    assert category("ON_HOLD", False) == "to_ship" and category("AWAITING_COLLECTION", False) == "to_ship"
    assert category("CANCELLED", False) == "cancelled" and category("UNPAID", False) == "unpaid"
    assert category("COMPLETED", True) == "sample"  # una muestra entregada sigue siendo muestra, no venta
    assert category(None, False) == "other" and category("ALGO_NUEVO", False) == "other"


@pytest.mark.asyncio
async def test_breakdown_counts_gmv_and_cancel_rate(client):
    r = await client.get("/api/insights/order-status?start=2026-11-01&end=2026-11-15")
    assert r.status_code == 200
    data = r.json()
    by = {x["key"]: x for x in data["rows"]}
    assert by["delivered"]["orders"] == 3 and by["delivered"]["gmv"] == 220.0  # 100 + 50 + 70
    assert by["cancelled"]["orders"] == 2 and by["cancelled"]["gmv"] == 70.0
    assert by["sample"]["orders"] == 1 and by["unpaid"]["orders"] == 1 and by["to_ship"]["orders"] == 1
    assert data["total_orders"] == 9  # la orden del día 20 queda fuera
    assert data["live_gmv"] == 220.0 + 40.0 + 30.0 + 20.0  # entregadas + tránsito + por enviar + sin pagar
    assert data["cancel_rate"] == round(2 / 8, 4)  # 8 órdenes reales (la muestra no cuenta)
    assert by["delivered"]["statuses"] == {"COMPLETED": 2, "DELIVERED": 1}


@pytest.mark.asyncio
async def test_breakdown_by_store_and_validation(client):
    one = (await client.get("/api/insights/order-status?start=2026-11-01&end=2026-11-15&account=tt_two")).json()
    assert one["total_orders"] == 1 and one["rows"][0]["key"] == "delivered"
    empty = (await client.get("/api/insights/order-status?start=2027-01-01&end=2027-01-31")).json()
    assert empty["rows"] == [] and empty["cancel_rate"] is None
    assert (await client.get("/api/insights/order-status?start=2026-11-15&end=2026-11-01")).status_code == 422
    assert (await client.get("/api/insights/order-status?start=2020-01-01&end=2026-11-01")).status_code == 422
