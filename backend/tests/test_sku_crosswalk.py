"""Cruce de SKU entre canales: asociación por SKU, alias y clave normalizada; huecos y SKU sin asociar."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, make_engine
from app.models import Account, ChannelListing, Product, SalesHistoryDaily, SkuAlias
from app.sku_crosswalk import crosswalk

TODAY = datetime.now(UTC).date()


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _sale(sku: str, channel: str, units: int, days_ago: int = 5) -> SalesHistoryDaily:
    return SalesHistoryDaily(day=TODAY - timedelta(days=days_ago), channel=channel, sku=sku, units=units, sales=Decimal(units) * 10)


@pytest.mark.asyncio
async def test_crosswalk_matches_by_exact_alias_and_key_and_reports_gaps(maker):
    async with maker() as s:
        b = Product(sku="GDL-187E", name="Gnome")
        s.add_all([Product(sku="XMAS-8027", name="Elf"), b, Product(sku="TREE-1")])
        await s.flush()
        s.add(SkuAlias(alias="OLD-GNOME", product_id=b.id))
        s.add_all(
            [
                _sale("XMAS-8027", "amazon", 10), _sale("XMAS8027", "tiktok_shop", 5), _sale("XMAS-8027", "walmart", 1),  # clave normalizada
                _sale("OLD-GNOME", "amazon", 4),  # alias
                _sale("TREE-1", "tiktok_shop", 2),
                _sale("MYSTERY-9", "amazon", 7),  # sin asociar
                _sale("XMAS-8027", "amazon", 99, days_ago=200),  # fuera de la ventana
            ]
        )
        await s.commit()
        result = await crosswalk(s, days=90, today=TODAY)

    rows = {r["sku"]: r for r in result["rows"]}
    elf = rows["XMAS-8027"]
    assert elf["units"] == 16 and elf["selling"] == ["amazon", "tiktok_shop", "walmart"] and elf["missing"] == []
    assert elf["aliases"] == ["XMAS8027"]
    gnome = rows["GDL-187E"]
    assert gnome["selling"] == ["amazon"] and gnome["missing"] == ["tiktok_shop", "walmart"] and gnome["aliases"] == ["OLD-GNOME"]
    assert rows["TREE-1"]["selling"] == ["tiktok_shop"]
    assert [u["sku"] for u in result["unmapped"]] == ["MYSTERY-9"] and result["summary"]["unmapped_units"] == 7
    summary = result["summary"]
    assert summary["products"] == 3 and summary["all_channels"] == 1 and summary["single_channel"] == 2
    assert summary["no_cost_products"] == 3  # ninguno tiene costo en esta prueba


@pytest.mark.asyncio
async def test_listed_flag_and_ambiguous_key_goes_to_unmapped_with_candidates(maker):
    async with maker() as s:
        acct = Account(channel_code="walmart", name="w1")
        s.add(acct)
        p1, p2 = Product(sku="AB-1"), Product(sku="AB1E")  # misma clave: ambiguo
        s.add_all([p1, p2])
        await s.flush()
        s.add(ChannelListing(product_id=p1.id, account_id=acct.id, channel_sku="AB-1"))
        s.add_all([_sale("AB-1", "walmart", 3), _sale("ab 1", "amazon", 2)])
        await s.commit()
        result = await crosswalk(s, days=30, today=TODAY)
    row = next(r for r in result["rows"] if r["sku"] == "AB-1")
    assert row["channels"]["walmart"]["listed"] is True
    ambiguous = result["unmapped"][0]
    assert ambiguous["sku"] == "ab 1" and ambiguous["candidates"] == ["AB-1", "AB1E"]
