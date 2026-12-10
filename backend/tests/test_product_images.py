"""Imagen de referencia por SKU en Inventario: SKU propio, SKU maestro entre canales, alias y SKU sin imagen."""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, make_engine
from app.models import (
    Account,
    ChannelListing,
    ListingStock,
    Product,
    SkuAlias,
    TikTokShopProduct,
    TikTokShopProductSku,
)
from app.product_images import image_index, pick_image
from app.reports import inventory_report

IMG_A = "https://img.example/a.jpg"
IMG_B = "https://img.example/b.jpg"


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _seed(session) -> None:
    walmart = Account(channel_code="walmart", name="walmart_1")
    tiktok = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
    master = Product(sku="MASTER-1", name="Cazuela")
    other = Product(sku="MASTER-2", name="Sin foto")
    aliased = Product(sku="MASTER-3", name="Con alias")
    session.add_all([walmart, tiktok, master, other, aliased])
    await session.flush()
    session.add_all(
        [
            # El SKU de Walmart difiere del de TikTok: solo los une el producto maestro.
            ChannelListing(product_id=master.id, account_id=walmart.id, channel_sku="W-100"),
            ChannelListing(product_id=master.id, account_id=tiktok.id, channel_sku="T-100"),
            ChannelListing(product_id=other.id, account_id=walmart.id, channel_sku="W-200"),
            SkuAlias(alias="ALIAS-3", product_id=aliased.id),
            ChannelListing(product_id=aliased.id, account_id=tiktok.id, channel_sku="T-300"),
            TikTokShopProduct(product_id="P1", title="Cazuela", main_image_url=IMG_A),
            TikTokShopProductSku(sku_id="S1", product_id="P1", seller_sku="T-100"),
            TikTokShopProduct(product_id="P3", title="Alias", main_image_url=IMG_B),
            TikTokShopProductSku(sku_id="S3", product_id="P3", seller_sku="T-300"),
            # Un SKU de TikTok con producto sin imagen no cuenta.
            TikTokShopProduct(product_id="P9", title="Sin imagen", main_image_url=None),
            TikTokShopProductSku(sku_id="S9", product_id="P9", seller_sku="W-200"),
            ListingStock(account_id=walmart.id, sku="W-100", product_name="Cazuela", avail_to_sell=5, published_status="PUBLISHED"),
            ListingStock(account_id=walmart.id, sku="W-200", product_name="Sin foto", avail_to_sell=5, published_status="PUBLISHED"),
        ]
    )
    await session.commit()


def test_pick_image_prefers_own_sku_then_sorted_aliases():
    found = {"A": "own", "B": "b", "C": "c"}
    assert pick_image("A", {"B", "C"}, found) == "own"
    assert pick_image("X", {"C", "B"}, found) == "b"  # alfabético: estable entre ejecuciones
    assert pick_image("X", {"Z"}, found) is None


@pytest.mark.asyncio
async def test_image_index_links_channels_through_the_master_product(maker):
    async with maker() as session:
        await _seed(session)
        index = await image_index(session, ["T-100", "W-100", "W-200", "ALIAS-3", "NOPE", ""])
    assert index["T-100"] == {"url": IMG_A, "source": "tiktok"}  # propio
    assert index["W-100"] == {"url": IMG_A, "source": "tiktok"}  # vía el SKU maestro
    assert index["ALIAS-3"] == {"url": IMG_B, "source": "tiktok"}  # vía alias -> maestro -> TikTok
    assert "W-200" not in index and "NOPE" not in index  # sin imagen: no se inventa


@pytest.mark.asyncio
async def test_image_index_empty_input_makes_no_queries(maker):
    async with maker() as session:
        assert await image_index(session, []) == {}


@pytest.mark.asyncio
async def test_inventory_rows_carry_the_image(maker):
    async with maker() as session:
        await _seed(session)
        report = await inventory_report(session)
    rows = {r["sku"]: r for r in report["rows"]}
    assert rows["W-100"]["image_url"] == IMG_A and rows["W-100"]["image_source"] == "tiktok"
    assert rows["W-200"]["image_url"] is None and rows["W-200"]["image_source"] is None
