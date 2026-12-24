"""Cancelaciones de TikTok: causas, tasa por mes, parte evitable y stock actual (datos sintéticos)."""

from datetime import UTC, date, datetime

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.cancellations import build_cancellations, cancellations_report, classify
from app.cancellations_api import router
from app.db import create_dev_schema, get_session, make_engine
from app.models import (
    Account,
    OrderSnapshot,
    ReturnCase,
    ReturnCaseLine,
    TikTokShopProductSku,
)

NOV = date(2026, 11, 5)
DEC = date(2026, 12, 2)


@pytest.mark.parametrize(
    ("reason", "by", "cause"),
    [
        ("Out of stock", "seller", "stock"),
        (
            "This order was canceled automatically due to inventory shortage.",
            "system",
            "stock",
        ),
        ("Unable to fulfill order", "seller", "fulfillment"),
        (
            "Item wasn't shipped on time",
            "buyer",
            "fulfillment",
        ),  # lo inicia el comprador, la culpa es nuestra
        ("Automatically canceled due to collection time out", "system", "fulfillment"),
        ("Need to change payment method", "buyer", "payment"),
        ("Customer overdue to pay", "system", "payment"),
        ("Bought by mistake", "buyer", "buyer"),
        ("Algo raro", "system", "other"),
        (None, None, "other"),
    ],
)
def test_classify(reason, by, cause):
    assert classify(reason, by) == cause


def _case(order, day, sku, reason, by, amount=10, units=1):
    return {
        "order": order,
        "date": day,
        "sku": sku,
        "units": units,
        "amount": amount,
        "reason": reason,
        "by": by,
    }


def test_build_rates_and_avoidable():
    orders = [
        ("o1", NOV, ["A"]),
        ("o2", NOV, ["A", "B"]),
        ("o3", NOV, ["B"]),
        ("o4", NOV, ["B"]),
        ("o5", DEC, ["A"]),
    ]
    cases = [
        _case("o1", NOV, "A", "Out of stock", "seller", 40),
        _case("o2", NOV, "A", "Bought by mistake", "buyer", 20),
        _case("o3", NOV, "B", "Unable to fulfill order", "seller", 10),
    ]
    out = build_cancellations(orders, cases, stock={"A": 0, "B": 5})

    s = out["summary"]
    assert (s["orders"], s["cancelled"]) == (5, 3)
    assert s["rate"] == pytest.approx(0.6)
    assert s["amount"] == 70
    assert s["avoidable_amount"] == 50 and s["avoidable_share"] == pytest.approx(
        50 / 70
    )
    assert s["avoidable_orders"] == 2

    nov = next(m for m in out["by_month"] if m["month"] == "2026-11")
    assert (
        nov["orders"] == 4
        and nov["cancelled"] == 3
        and nov["rate"] == pytest.approx(0.75)
    )
    assert nov["stock"] == 1 and nov["avoidable"] == 2
    dec = next(m for m in out["by_month"] if m["month"] == "2026-12")
    assert dec["cancelled"] == 0 and dec["rate"] == 0

    # Por día: mismas cuentas que el mes, sin tasa (la pantalla la calcula al agrupar).
    days = {d["day"]: d for d in out["by_day"]}
    assert sum(d["orders"] for d in days.values()) == 5
    assert days["2026-11-05"]["cancelled"] == 3 and days["2026-11-05"]["stock"] == 1
    assert days["2026-12-02"]["orders"] == 1 and days["2026-12-02"]["cancelled"] == 0
    assert sum(d["avoidable_amount"] for d in days.values()) == 50

    a = next(r for r in out["by_sku"] if r["sku"] == "A")
    assert a["units"] == 2 and a["ordered_units"] == 3  # A está en o1, o2 y o5
    assert a["stock_units"] == 1 and a["avoidable_units"] == 1
    assert a["restock"] is True  # se canceló por falta de stock y hoy hay 0
    b = next(r for r in out["by_sku"] if r["sku"] == "B")
    assert b["restock"] is False and b["stock_now"] == 5


def test_build_empty():
    out = build_cancellations([], [], {})
    assert out["summary"]["rate"] is None and out["summary"]["cancelled"] == 0
    assert out["by_day"] == [] and out["by_month"] == [] and out["by_sku"] == [] and out["by_cause"] == []


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        acc = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        s.add(acc)
        await s.flush()

        def snap(ext, day, skus, sample=False):
            return OrderSnapshot(
                account_id=acc.id,
                external_order_id=ext,
                order_date=day,
                ordered_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
                status="CANCELLED",
                is_sample=sample,
                items=[{"seller_sku": k} for k in skus],
            )

        s.add_all(
            [
                snap("o1", NOV, ["A"]),
                snap("o2", NOV, ["B"]),
                snap("o3", DEC, ["A"]),
                snap("o4", NOV, ["A"], sample=True),  # las muestras no cuentan
            ]
        )

        async def case(
            ext,
            order,
            day,
            sku,
            reason,
            by,
            status="CANCELLATION_REQUEST_COMPLETE",
            amount=25,
        ):
            c = ReturnCase(
                account_id=acc.id,
                external_id=ext,
                kind="cancellation",
                status=status,
                reason=reason,
                initiated_by=by,
                external_order_id=order,
                case_date=day,
            )
            s.add(c)
            await s.flush()
            s.add(ReturnCaseLine(case_id=c.id, sku=sku, units=1, refund_total=amount))

        await case("c1", "o1", NOV, "A", "Out of stock", "seller")
        await case("c2", "o2", NOV, "B", "Bought by mistake", "buyer")
        await case("c3", "o3", DEC, "A", "Unable to fulfill order", "seller")
        await case(
            "c4",
            "o1",
            NOV,
            "A",
            "Out of stock",
            "seller",
            status="CANCELLATION_REQUEST_CANCEL",
        )  # no completada
        s.add_all(
            [
                TikTokShopProductSku(
                    sku_id="s-a", product_id="p1", seller_sku="A", quantity=0
                ),
                TikTokShopProductSku(
                    sku_id="s-b", product_id="p2", seller_sku="B", quantity=9
                ),
            ]
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await cancellations_report(s)
    assert out["summary"]["orders"] == 3  # sin la muestra
    assert out["summary"]["cancelled"] == 3  # la cancelación no completada no cuenta
    assert out["summary"]["avoidable_orders"] == 2
    a = next(r for r in out["by_sku"] if r["sku"] == "A")
    assert a["restock"] is True and a["stock_units"] == 1

    async with maker() as s:
        nov = await cancellations_report(s, start=NOV, end=NOV)
    assert nov["summary"]["orders"] == 2 and nov["summary"]["cancelled"] == 2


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
        r = await c.get(
            "/api/cancellations", params={"start": "2026-11-01", "end": "2026-11-30"}
        )
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["cancelled"] == 2
    assert {m["month"] for m in body["by_month"]} == {"2026-11"}
