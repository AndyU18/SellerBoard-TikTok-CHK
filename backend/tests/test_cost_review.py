"""Revisión de costos: clasificación pura, alertas en ambos idiomas y aplicación de recepciones."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.cost_review import review_costs
from app.costs import set_product_cost
from app.db import create_dev_schema, get_session, make_engine
from app.gold import UNASSIGNED_SKU
from app.main import app
from app.models import InboundReceipt, Product


def _sales(units: int, amount: float):
    return SimpleNamespace(units=units, sales=amount)


# ------------------------------------------------------------------------------ clasificación pura


def test_review_costs_groups_each_product_once():
    products = [(1, "SKL-051E"), (2, "XMAS8027"), (3, "XMAS-8027"), (4, "XMAS-1322"), (5, "GAD-025"), (6, "OK-1"), (7, "XMAS-9")]
    current = {3: 3.0, 5: 5.08, 6: 2.0}
    receipt_latest = {"SKL-051": 9.07, "GAD-025": 4.5, "OK-1": 2.01}
    sales = {1: _sales(0, 0.0), 4: _sales(5, 120.0), 7: _sales(0, 0.0)}
    out = review_costs(products, current, receipt_latest, sales)
    assert [r["sku"] for r in out["fillable"]] == ["SKL-051E"] and out["fillable"][0]["suggested"] == 9.07
    assert out["variant"] == [{"sku": "XMAS8027", "units": 0, "sales": 0.0, "suggested": 3.0, "from_sku": "XMAS-8027"}]
    assert [r["sku"] for r in out["no_source"]] == ["XMAS-1322"]  # sin ventas no se avisa: XMAS-9
    assert [(r["sku"], r["current"], r["suggested"]) for r in out["drift"]] == [("GAD-025", 5.08, 4.5)]
    assert not any(r["sku"] == "OK-1" for rows in out.values() for r in rows)  # 1% de diferencia: dentro de la tolerancia


def test_review_costs_sorts_by_sales_and_ignores_unassigned():
    out = review_costs(
        [(1, "A-1"), (2, "B-2"), (3, UNASSIGNED_SKU)], {}, {}, {1: _sales(1, 10.0), 2: _sales(9, 99.0), 3: _sales(5, 500.0)}
    )
    assert [r["sku"] for r in out["no_source"]] == ["B-2", "A-1"]


# ------------------------------------------------------------------------------ alertas y endpoints


@pytest_asyncio.fixture
async def env():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client, maker
    app.dependency_overrides.clear()
    await engine.dispose()


async def _seed(maker):
    async with maker() as s:
        ids = {}
        for sku in ("SKL-051E", "XMAS8027", "XMAS-8027", "GAD-025"):
            p = Product(sku=sku, name=sku)
            s.add(p)
            await s.flush()
            ids[sku] = p.id
        await set_product_cost(s, ids["XMAS-8027"], Decimal("3.00"))
        await set_product_cost(s, ids["GAD-025"], Decimal("5.08"))
        for sku, fob, duty, freight in (("SKL-051E", "8.00", "0.07", "1.00"), ("GAD-025", "4.00", "0.10", "0.40")):
            s.add(
                InboundReceipt(
                    container="C1",
                    po="P1",
                    sku=sku,
                    received_date=date(2026, 10, 1),
                    qty=10,
                    fob_unit=Decimal(fob),
                    duty_unit=Decimal(duty),
                    freight_unit=Decimal(freight),
                )
            )
        await s.commit()


@pytest.mark.asyncio
async def test_cost_alerts_follow_the_language_and_apply_receipts_clears_them(env):
    client, maker = env
    await _seed(maker)

    es = {a["id"]: a for a in (await client.get("/api/alerts")).json()["alerts"] if a["category"] == "costs"}
    assert {"cost:fillable", "cost:variant", "cost:drift"} <= es.keys()
    assert es["cost:fillable"]["title"] == "1 productos sin costo se pueden llenar con recepciones"
    assert "SKL-051E" in es["cost:fillable"]["detail"] and "XMAS8027 ← XMAS-8027" in es["cost:variant"]["detail"]

    en = {
        a["id"]: a
        for a in (await client.get("/api/alerts", headers={"Accept-Language": "en"})).json()["alerts"]
        if a["category"] == "costs"
    }
    assert en["cost:fillable"]["title"] == "1 products without a cost can be filled from receipts"
    assert en["cost:drift"]["detail"].startswith("Check whether the stored cost is out of date: GAD-025 (cost $5.08 vs $4.50")
    assert en["cost:variant"]["severity"] == "warning" and en["cost:drift"]["severity"] == "info"

    review = (await client.get("/api/costs/review")).json()
    assert review["counts"] == {"fillable": 1, "variant": 1, "no_source": 0, "drift": 1}

    applied = (await client.post("/api/costs/apply-receipts")).json()
    assert applied["products_costed"] >= 1 and applied["cost_changes"] >= 1
    after = (await client.get("/api/costs/review")).json()
    assert after["counts"]["fillable"] == 0
