"""Distribución de inventario: matriz por tienda y canal, reparto sugerido, fuentes (TikTok, Amazon, NetSuite) y plan guardado."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from test_planner import _seed, env  # noqa: F401  (fixture con la base y el cliente; datos de ventas y existencias)

from app.models import (
    Account,
    ListingStock,
    Product,
    TikTokShopProductSku,
    WarehouseStock,
)
from app.planner import Params
from app.stock_distribution import DistInput, plan_sku_distribution, store_key

AMZ = store_key("amazon", "amazon_1")
TT = store_key("tiktok_shop", "tiktok_1")
STORES = {
    AMZ: {"key": AMZ, "channel": "amazon", "account": "amazon_1"},
    TT: {"key": TT, "channel": "tiktok_shop", "account": "tiktok_1"},
}


def _inp(**kw) -> DistInput:
    base = {"sku": "TOR-003", "stock": {AMZ: 100}, "units7": {AMZ: 70, TT: 35}, "units30": {AMZ: 300, TT: 150}, "wh": 600}
    return DistInput(**{**base, **kw})


# ------------------------------------------------------------------------------------------ cálculo puro


def test_matrix_has_store_channel_and_general_cells():
    row = plan_sku_distribution(_inp(), STORES, Params(), None)
    assert row["stores"][AMZ]["stock"] == 100 and row["stores"][AMZ]["daily"] == 10
    assert row["stores"][TT]["daily"] == 5 and row["stores"][TT]["stock"] == 0
    assert row["channels"]["amazon"]["stock"] == 100
    assert row["total"]["stock"] == 100 and row["total"]["daily"] == 15
    assert row["network_days"] == pytest.approx((100 + 600) / 15)


def test_suggestion_equalises_days_and_uses_the_whole_warehouse():
    row = plan_sku_distribution(_inp(), STORES, Params(), None)
    sug = {k: c["suggested"] for k, c in row["stores"].items()}
    assert sum(sug.values()) == 600 == row["suggested_total"]
    assert sug[AMZ] > sug[TT] > 0  # Amazon vende el doble, pero ya tenía 100
    assert row["has_plan"] is False and row["planned_total"] is None and row["unassigned"] == 600


def test_plan_is_compared_with_the_warehouse():
    within = plan_sku_distribution(_inp(), STORES, Params(), {AMZ: 200, TT: 100})
    assert within["has_plan"] and within["planned_total"] == 300
    assert within["planned_over"] == 0 and within["unassigned"] == 300
    assert within["channels"]["tiktok_shop"]["planned"] == 100
    over = plan_sku_distribution(_inp(), STORES, Params(), {AMZ: 500, TT: 200})
    assert over["planned_over"] == 100 and over["unassigned"] == 0


def test_no_warehouse_means_nothing_to_suggest_and_no_sales_means_no_days():
    row = plan_sku_distribution(_inp(wh=0, units7={}, units30={}), STORES, Params(), None)
    assert row["suggested_total"] == 0 and row["network_days"] is None and row["stores"][AMZ]["days"] is None


# ------------------------------------------------------------------------------------------ API


async def _warehouse(maker, sku="TOR-003", on_hand=600):
    async with maker() as s:
        s.add(WarehouseStock(sku=sku, on_hand=Decimal(on_hand), committed=Decimal(0)))
        await s.commit()


@pytest.mark.asyncio
async def test_report_joins_stores_warehouse_and_declares_sources(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    await _warehouse(maker)
    body = (await client.get("/api/distribution")).json()
    keys = {s["key"] for s in body["stores"]}
    assert {AMZ, TT} <= keys
    row = next(r for r in body["rows"] if r["sku"] == "TOR-003")
    assert row["warehouse"] == 600 and row["stores"][AMZ]["stock"] == 100  # el alias TOR-003-FBA llega al SKU maestro
    assert row["suggested_total"] == 600
    assert body["summary"]["units_in_warehouse"] == 600 and body["summary"]["units_in_channels"] == 100
    sources = {s["key"]: s for s in body["sources"]}
    assert sources["amazon"]["status"] == "connected"  # Amazon entra sola cuando su conector llena listing_stock
    assert sources["netsuite"]["status"] == "connected" and sources["netsuite"]["origin"] == "inventory_tracker"
    assert sources["walmart"]["status"] == "no_data" and sources["walmart"]["origin"] is None


@pytest.mark.asyncio
async def test_tiktok_stock_comes_from_the_catalog_when_listing_stock_has_none(env):  # noqa: F811
    client, maker = env
    async with maker() as s:
        s.add(Account(channel_code="tiktok_shop", name="tiktok_1"))
        s.add(Product(sku="TOR-003", name="Prensa"))
        s.add_all([
            TikTokShopProductSku(sku_id="1", product_id="P1", seller_sku="TOR-003", quantity=40),
            TikTokShopProductSku(sku_id="2", product_id="P1", seller_sku="TOR-003", quantity=10),
            TikTokShopProductSku(sku_id="3", product_id="P2", seller_sku="NO-EXISTE", quantity=9),
        ])
        await s.commit()
    body = (await client.get("/api/distribution")).json()
    row = next(r for r in body["rows"] if r["sku"] == "TOR-003")
    assert row["stores"][TT]["stock"] == 50
    sources = {s["key"]: s for s in body["sources"]}
    assert sources["tiktok_shop"]["origin"] == "tiktok_catalog"
    assert body["summary"]["unmatched_skus"] == 1


@pytest.mark.asyncio
async def test_listing_stock_wins_over_the_tiktok_catalog(env):  # noqa: F811
    client, maker = env
    await _seed(maker)  # TikTok ya tiene fila en listing_stock (0 unidades)
    async with maker() as s:
        s.add(TikTokShopProductSku(sku_id="1", product_id="P1", seller_sku="TOR-003", quantity=999))
        await s.commit()
    body = (await client.get("/api/distribution")).json()
    row = next(r for r in body["rows"] if r["sku"] == "TOR-003")
    assert row["stores"][TT]["stock"] == 0
    assert {s["key"]: s for s in body["sources"]}["tiktok_shop"]["origin"] == "listing_stock"


@pytest.mark.asyncio
async def test_save_read_replace_and_delete_a_plan(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    await _warehouse(maker)
    put = await client.put("/api/distribution/plan", json={"sku": "TOR-003", "allocations": [
        {"channel": "amazon", "account": "amazon_1", "qty": 200},
        {"channel": "tiktok_shop", "account": "tiktok_1", "qty": 100},
    ]})
    assert put.status_code == 200 and put.json() == {"sku": "TOR-003", "stores": 2, "units": 300}
    row = next(r for r in (await client.get("/api/distribution")).json()["rows"] if r["sku"] == "TOR-003")
    assert row["has_plan"] and row["planned_total"] == 300 and row["stores"][AMZ]["planned"] == 200

    # Guardar de nuevo reemplaza el plan; las tiendas con 0 se quitan.
    again = await client.put("/api/distribution/plan", json={"sku": "TOR-003", "allocations": [
        {"channel": "amazon", "account": "amazon_1", "qty": 50},
        {"channel": "tiktok_shop", "account": "tiktok_1", "qty": 0},
    ]})
    assert again.json()["stores"] == 1
    row = next(r for r in (await client.get("/api/distribution")).json()["rows"] if r["sku"] == "TOR-003")
    assert row["planned_total"] == 50 and row["stores"][TT]["planned"] == 0

    assert (await client.delete("/api/distribution/plan/TOR-003")).json() == {"sku": "TOR-003", "removed": 1}
    row = next(r for r in (await client.get("/api/distribution")).json()["rows"] if r["sku"] == "TOR-003")
    assert row["has_plan"] is False


@pytest.mark.asyncio
async def test_plan_rejects_unknown_sku_store_and_bad_quantities(env):  # noqa: F811
    client, maker = env
    await _seed(maker)
    ok = {"channel": "amazon", "account": "amazon_1", "qty": 5}
    assert (await client.put("/api/distribution/plan", json={"sku": "NOPE", "allocations": [ok]})).status_code == 422
    ghost = {"channel": "amazon", "account": "otra_tienda", "qty": 5}
    assert (await client.put("/api/distribution/plan", json={"sku": "TOR-003", "allocations": [ghost]})).status_code == 422
    negative = {**ok, "qty": -1}
    assert (await client.put("/api/distribution/plan", json={"sku": "TOR-003", "allocations": [negative]})).status_code == 422
    huge = {**ok, "qty": 10**9}
    assert (await client.put("/api/distribution/plan", json={"sku": "TOR-003", "allocations": [huge]})).status_code == 422


@pytest.mark.asyncio
async def test_listing_stock_rows_do_not_need_a_plan_to_show(env):  # noqa: F811
    client, maker = env
    async with maker() as s:
        acc = Account(channel_code="walmart", name="walmart_1")
        prod = Product(sku="W-1", name="Taza")
        s.add_all([acc, prod])
        await s.flush()
        s.add(ListingStock(account_id=acc.id, sku="W-1", avail_to_sell=7, published_status="PUBLISHED"))
        await s.commit()
    body = (await client.get("/api/distribution")).json()
    assert {s["key"]: s for s in body["sources"]}["walmart"]["stores"] == 1
    assert body["rows"][0]["stores"][store_key("walmart", "walmart_1")]["stock"] == 7
    assert datetime.now(UTC).date().isoformat() == body["today"]


@pytest.mark.asyncio
async def test_amazon_pace_comes_from_the_daily_history_and_its_stock_is_labelled_fba(env):  # noqa: F811
    from datetime import timedelta

    from app.models import SalesHistoryDaily

    client, maker = env
    today = datetime.now(UTC).date()
    async with maker() as s:
        amz = Account(channel_code="amazon", name="amazon_1")
        s.add_all([amz, Product(sku="TOR-003", name="Prensa")])
        await s.flush()
        s.add(ListingStock(account_id=amz.id, sku="TOR-003", avail_to_sell=30, published_status="PUBLISHED"))
        # Sin líneas de orden: 3 unidades por día en los últimos 30 días (una fila vieja queda fuera de la ventana).
        for d in range(30):
            s.add(SalesHistoryDaily(day=today - timedelta(days=d), channel="amazon", sku="TOR-003", units=3))
        s.add(SalesHistoryDaily(day=today - timedelta(days=60), channel="amazon", sku="TOR-003", units=500))
        s.add(SalesHistoryDaily(day=today, channel="walmart", sku="TOR-003", units=99))  # otro canal: no cuenta
        await s.commit()
    await _warehouse(maker)
    body = (await client.get("/api/distribution")).json()
    row = next(r for r in body["rows"] if r["sku"] == "TOR-003")
    assert row["stores"][AMZ]["stock"] == 30
    assert row["stores"][AMZ]["daily"] == pytest.approx(3.0)
    assert row["stores"][AMZ]["suggested"] > 0  # ahora Amazon recibe reparto de la bodega
    assert {s["key"]: s for s in body["sources"]}["amazon"]["origin"] == "fba_inventory"
