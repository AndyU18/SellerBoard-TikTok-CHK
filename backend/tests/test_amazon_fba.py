"""Existencias FBA de Amazon: lectura paginada, foto en listing_stock y ritmo de venta de Amazon en el planificador."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import amazon_fba_sync as fba
from app.connectors.amazon_sp import AmazonError
from app.db import create_dev_schema, make_engine
from app.models import ListingStock, Product, SalesHistoryDaily
from app.planner import load_planner_data

TODAY = datetime.now(UTC).date()


def _item(sku, fulfillable, *, shipped=0, working=0, receiving=0, reserved=0, name="Elf"):
    return {
        "sellerSku": sku,
        "productName": name,
        "inventoryDetails": {
            "fulfillableQuantity": fulfillable,
            "inboundShippedQuantity": shipped,
            "inboundWorkingQuantity": working,
            "inboundReceivingQuantity": receiving,
            "reservedQuantity": {"totalReservedQuantity": reserved},
        },
    }


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


class FakeAmazon:
    """Imita `AmazonClient._request` con dos páginas de resultados (la segunda se pide con nextToken)."""

    def __init__(self, pages, error=None):
        self.pages, self.error, self.calls = pages, error, []

    def _request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs["params"]))
        if self.error:
            raise self.error
        index = 1 if kwargs["params"].get("nextToken") else 0
        page = self.pages[index]
        body = {"payload": {"inventorySummaries": page}}
        if index == 0 and len(self.pages) > 1:
            body["pagination"] = {"nextToken": "T2"}
        return FakeResponse(body)


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def test_build_rows_maps_quantities_and_sums_repeated_skus():
    rows = fba.build_rows([
        _item("A-1", 100, shipped=10, working=5, receiving=3, reserved=7),
        _item("A-1", 20),
        {"productName": "sin sku"},
    ])
    assert rows == [{"sku": "A-1", "product_name": "Elf", "availability": "FBA", "avail_to_sell": 120, "reserved": 7, "input_qty": 18}]


@pytest.mark.asyncio
async def test_refresh_reads_every_page_is_idempotent_zeroes_vanished_skus_and_only_reads(maker):
    client = FakeAmazon([[_item("A-1", 100, shipped=10)], [_item("B-2", 40)]])
    async with maker() as s:
        out = await fba.refresh_fba_stock(s, client)
        assert out["problems"] == [] and out["stats"]["skus"] == 2 and out["stats"]["fulfillable_units"] == 140
        assert [c[0] for c in client.calls] == ["GET", "GET"] and client.calls[1][2]["nextToken"] == "T2"
        await fba.refresh_fba_stock(s, client)
        stored = {r.sku: r.avail_to_sell for r in await s.scalars(select(ListingStock))}
        assert stored == {"A-1": 100, "B-2": 40}

        later = await fba.refresh_fba_stock(s, FakeAmazon([[_item("A-1", 60)]]))
        assert later["stats"]["zeroed"] == 1
        stored = {r.sku: r.avail_to_sell for r in await s.scalars(select(ListingStock))}
        assert stored == {"A-1": 60, "B-2": 0}


@pytest.mark.asyncio
async def test_a_failure_or_an_empty_answer_changes_nothing_and_reports_a_problem(maker):
    async with maker() as s:
        await fba.refresh_fba_stock(s, FakeAmazon([[_item("A-1", 100)]]))
        failed = await fba.refresh_fba_stock(s, FakeAmazon([], error=AmazonError(403, "Unauthorized")))
        empty = await fba.refresh_fba_stock(s, FakeAmazon([[]]))
        assert any("FBA" in p for p in failed["problems"]) and any("no devolvió" in p for p in empty["problems"])
        assert [r.avail_to_sell for r in await s.scalars(select(ListingStock))] == [100]


@pytest.mark.asyncio
async def test_planner_sees_fba_stock_and_amazon_pace_from_the_daily_history(maker):
    async with maker() as s:
        s.add(Product(sku="A-1", name="Elf"))
        await s.flush()
        await fba.refresh_fba_stock(s, FakeAmazon([[_item("A-1", 100)]]))
        for d in range(1, 31):
            s.add(SalesHistoryDaily(day=TODAY - timedelta(days=d), channel="amazon", sku="A-1", units=2, sales=Decimal(20)))
        s.add(SalesHistoryDaily(day=TODAY - timedelta(days=1), channel="walmart", sku="A-1", units=50, sales=Decimal(500)))  # otro canal: no cuenta
        await s.commit()
        data = await load_planner_data(s, TODAY)
    inp = data.inputs["A-1"]
    assert inp.stock == {"amazon": 100}
    assert inp.units30["amazon"] == 58 and inp.units7["amazon"] == 12  # misma ventana que las órdenes (día > hoy-N) and "walmart" not in inp.units30
