from datetime import date, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, make_engine
from app.gold import refresh_daily_profit
from app.models import Account, GoldDailyProfit, Product, SampleLine, Shipment, ShippingLabelCost
from app.shipping_estimate import ShipRow, carrier_key, estimate_labels, estimate_summary

D0 = date(2026, 11, 1)


def _row(i: int, day_offset: int, carrier: str | None = "UPS", kind: str = "SELLER", status: str = "DELIVERED") -> ShipRow:
    return ShipRow(f"T{i}", D0 + timedelta(days=day_offset), kind, carrier, status)


def _history(n: int, carrier: str, amount: float, start: int = 0) -> tuple[list[ShipRow], dict[str, float]]:
    rows = [_row(start + i, i % 10, carrier) for i in range(n)]
    return rows, {r.order_id: amount for r in rows}


def test_carrier_key_ignores_registered_mark_and_case():
    assert carrier_key("USPS®") == carrier_key(" usps ") == "usps"
    assert carrier_key(None) is None
    assert carrier_key("  ") is None


def test_estimates_only_unlabeled_recent_orders_with_the_carrier_average():
    rows, labels = _history(100, "UPS", 14.0)
    rows += [_row(900, 3), _row(901, 20), _row(902, 21)]
    est = estimate_labels(rows, labels)
    # última orden con etiqueta: día 9 -> corte día 2; el día 3 ya cae dentro del tramo estimado
    assert est.amounts == {"T900": 14.0, "T901": 14.0, "T902": 14.0}
    assert est.since == D0 + timedelta(days=2)
    assert est.by_carrier["ups"] == (14.0, 30)


def test_orders_before_the_cutoff_without_label_stay_at_zero():
    rows, labels = _history(100, "UPS", 14.0)
    rows += [_row(900, 0)]  # antes del corte: no se inventa un costo para una orden vieja
    assert "T900" not in estimate_labels(rows, labels).amounts


def test_real_labels_always_win_over_the_estimate():
    rows, labels = _history(100, "UPS", 14.0)
    rows += [_row(900, 20)]
    labels["T900"] = 99.0
    assert "T900" not in estimate_labels(rows, labels).amounts


def test_each_carrier_uses_its_own_average_and_unknown_ones_are_skipped():
    ups, ups_labels = _history(100, "UPS", 16.0)
    usps, usps_labels = _history(100, "USPS®", 10.0, start=1000)
    rows = ups + usps + [_row(900, 20, "ups"), _row(901, 20, "USPS"), _row(902, 20, "FedEx"), _row(903, 20, None)]
    est = estimate_labels(rows, {**ups_labels, **usps_labels})
    assert est.amounts == {"T900": 16.0, "T901": 10.0}


def test_tiktok_shipping_amazon_and_cancelled_orders_are_never_estimated():
    rows, labels = _history(100, "UPS", 14.0)
    rows += [
        _row(900, 20, "USPS", kind="TIKTOK"),
        _row(901, 20, "Amazon shipping + Amazon MCF"),
        _row(902, 20, "UPS", status="CANCELLED"),
        _row(903, 20, "UPS", status="UNPAID"),
    ]
    assert estimate_labels(rows, labels).amounts == {}


def test_not_enough_history_means_no_estimate():
    rows, labels = _history(5, "UPS", 14.0)
    rows += [_row(900, 20)]
    assert estimate_labels(rows, labels).amounts == {}
    assert estimate_labels(rows, {}).amounts == {}


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.mark.asyncio
async def test_unsettled_samples_cost_product_and_label_in_the_gold_layer(maker):
    async with maker() as s:
        acc = Account(channel_code="tiktok_shop", name="tt_1")
        prod = Product(sku="TOR-003", name="Prensa")
        s.add_all([acc, prod])
        await s.flush()
        s.add_all(
            [
                SampleLine(account_id=acc.id, external_order_id="S1", order_date=date(2026, 11, 4), sku="TOR-003", units=2),
                SampleLine(account_id=acc.id, external_order_id="S1", order_date=date(2026, 11, 4), sku="DESCONOCIDO", units=2),
                ShippingLabelCost(source="redo", external_order_id="S1", amount=12),
            ]
        )
        await s.commit()
        await refresh_daily_profit(s)
        rows = (await s.scalars(select(GoldDailyProfit).order_by(GoldDailyProfit.product_id.nulls_last()))).all()
    # 12 de etiqueta repartidos por unidades (2 y 2): 6 a cada producto; el desconocido queda sin producto
    assert [(float(r.shipping_cost), r.units, r.orders) for r in rows] == [(6.0, 0, 0), (6.0, 0, 0)]
    assert rows[0].product_id is not None and rows[1].product_id is None


@pytest.mark.asyncio
async def test_summary_counts_only_orders_that_are_in_the_profit(maker):
    today = date(2026, 12, 20)
    async with maker() as s:
        acc = Account(channel_code="tiktok_shop", name="tt_1")
        s.add(Account(channel_code="walmart", name="wm_1"))
        s.add(acc)
        await s.flush()
        labels: dict[str, float] = {}
        for i in range(100):
            oid = f"H{i}"
            s.add(Shipment(account_id=acc.id, external_order_id=oid, order_date=today - timedelta(days=30 + i % 10), shipping_type="SELLER", carrier="UPS", status="DELIVERED"))
            labels[oid] = 15.0
        # sin etiqueta y recientes: una es muestra sin liquidar (cuenta), la otra ni se liquidó ni es muestra (no cuenta)
        for oid in ("N1", "N2"):
            s.add(Shipment(account_id=acc.id, external_order_id=oid, order_date=today, shipping_type="SELLER", carrier="UPS", status="DELIVERED"))
        s.add(SampleLine(account_id=acc.id, external_order_id="N1", order_date=today, sku="X", units=1))
        await s.commit()
        out = await estimate_summary(s, labels)
    assert out["orders"] == 1 and out["amount"] == 15.0
    assert out["by_carrier"] == [{"carrier": "ups", "orders": 1, "amount": 15.0, "average": 15.0}]
    assert out["since"] is not None
