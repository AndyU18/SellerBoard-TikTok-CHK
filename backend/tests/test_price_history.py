"""Historial de precios de TikTok Shop: cálculos puros y API sobre órdenes de ejemplo."""

from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import price_history as ph
from app import time_intel as ti
from app.db import create_dev_schema, get_session, make_engine
from app.main import app
from app.models import Account, OrderSnapshot, Product

D = date(2026, 11, 1)


def unit(day: int, price: float, list_price: float = 0.0, platform: float = 0.0) -> ph.Unit:
    return ph.Unit(date(2026, 11, day), price, list_price, 0.0, platform)


# ---------------------------------------------------------------------------------------- cálculo puro
def test_nice_step_keeps_levels_readable():
    assert ph.nice_step([25.0, 30.0]) == 1.0  # 5 dólares de rango: 5 niveles de $1
    assert ph.nice_step([10.0, 100.0]) == 10.0
    assert ph.nice_step([]) == 1.0


def test_pearson_needs_variation_and_signs_correctly():
    assert ph.pearson([1, 2, 3, 4], [2, 4, 6, 8]) == 1.0
    assert ph.pearson([1, 2, 3, 4], [8, 6, 4, 2]) == -1.0
    assert ph.pearson([5, 5, 5], [1, 2, 3]) is None  # precio constante: no hay correlación que medir
    assert ph.pearson([1, 2], [1, 2]) is None  # muy pocos días


def test_a_single_odd_day_is_not_a_price_change():
    units = [unit(d, 30.0) for d in (1, 2, 3)] + [unit(4, 20.0)] + [unit(d, 30.0) for d in (5, 6, 7)]
    assert ph.detect_changes(units, D, date(2026, 11, 7)) == []  # un día suelto a $20 no cambia el nivel


def test_two_consecutive_days_confirm_a_change_and_measure_units():
    units = [unit(d, 30.0) for d in (1, 2, 3) for _ in range(2)] + [unit(d, 27.0) for d in (4, 5, 6) for _ in range(4)]
    (change,) = ph.detect_changes(units, D, date(2026, 11, 6), threshold=0.05)
    assert change["date"] == "2026-11-04" and change["direction"] == "down"
    assert change["from_price"] == 30.0 and change["to_price"] == 27.0 and change["change_pct"] == -0.1
    assert change["units_per_day_before"] == 2.0 and change["units_per_day_after"] == 4.0
    assert change["units_change_pct"] == 1.0  # el doble de unidades por día


def test_small_moves_under_the_threshold_are_ignored():
    units = [unit(d, 30.0 if d < 4 else 29.5) for d in range(1, 8)]  # -1.7 %
    assert ph.detect_changes(units, D, date(2026, 11, 7), threshold=0.03) == []


def test_series_fills_empty_buckets_and_computes_discount():
    units = [unit(1, 30.0, 40.0), unit(1, 30.0, 40.0), unit(3, 20.0, 40.0)]
    rows = ph.series(units, D, date(2026, 11, 3), "day")
    assert [r["units"] for r in rows] == [2, 0, 1]
    assert rows[1]["avg_price"] is None and rows[1]["discount_pct"] is None  # sin ventas: no se inventa un precio
    assert rows[0]["discount_pct"] == 0.25 and rows[2]["discount_pct"] == 0.5


def test_levels_group_prices_and_flag_the_best_one():
    units = [unit(1, 30.2), unit(2, 30.7), unit(3, 25.1), unit(3, 25.4), unit(3, 25.2)]
    out = ph.levels(units, {date(2026, 11, d): 10.0 for d in (1, 2, 3)}, 1.0)
    by = {r["low"]: r for r in out["rows"]}
    assert by[30.0]["units"] == 2 and by[25.0]["units"] == 3
    assert by[25.0]["units_per_day"] == 3.0 and by[30.0]["units_per_day"] == 1.0
    assert out["best"]["units"] == 25.0
    assert by[30.0]["margin_on_cost"] == round((30.45 - 10) / 30.45, 4)
    assert ph.levels(units, None, 1.0)["rows"][0]["margin_on_cost"] is None  # sin costo cargado no hay margen


def test_stats_find_the_price_extremes_and_best_day():
    units = [unit(1, 30.0), unit(2, 20.0), unit(2, 20.0), unit(2, 20.0)]
    s = ph.stats(units, free_units=2)
    assert s["units"] == 4 and s["free_units"] == 2 and s["days_with_sales"] == 2
    assert s["highest_day"]["day"] == "2026-11-01" and s["lowest_day"]["day"] == "2026-11-02"
    assert s["best_day"]["day"] == "2026-11-02" and s["best_day"]["units"] == 3
    assert ph.stats([], 5) == {"units": 0, "free_units": 5}


def test_heat_map_counts_units_per_level_and_period():
    units = [unit(1, 30.0), unit(1, 30.4), unit(2, 25.0)]
    heat = ph.level_by_bucket(units, D, date(2026, 11, 2), "day", 1.0)
    assert heat["levels"] == [25.0, 30.0] and heat["periods"] == ["2026-11-01", "2026-11-02"]
    assert {(c["period"], c["low"]): c["units"] for c in heat["cells"]} == {("2026-11-01", 30.0): 2, ("2026-11-02", 25.0): 1}
    assert ti.bucket_start(date(2026, 11, 4), "week") == date(2026, 11, 2)  # semanas de lunes a domingo


# ---------------------------------------------------------------------------------------- API
def line(sku: str, price: float, list_price: float = 35.0, platform: float = 1.0) -> dict:
    return {
        "seller_sku": sku, "product_name": "Prensa 8", "sale_price": f"{price}", "original_price": f"{list_price}",
        "seller_discount": "0", "platform_discount": f"{platform}",
    }


@pytest_asyncio.fixture
async def client():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        acc, other = Account(channel_code="tiktok_shop", name="tt_main"), Account(channel_code="tiktok_shop", name="tt_two")
        s.add_all([acc, other, Product(sku="TOR-003", name="Prensa 8")])
        await s.flush()
        n = 0

        def order(day: int, items: list[dict], status: str = "COMPLETED", sample: bool = False, account: Account = acc):
            nonlocal n
            n += 1
            return OrderSnapshot(
                account_id=account.id, external_order_id=f"O{n}", order_date=date(2026, 11, day),
                ordered_at=datetime(2026, 11, day, 12, tzinfo=UTC), status=status, is_sample=sample,
                sub_total=Decimal(0), items=items,
            )

        rows = []
        for day in range(1, 7):  # días 1-6: $30, 2 unidades por día
            rows.append(order(day, [line("TOR-003", 30.0), line("TOR-003", 30.0)]))
        for day in range(7, 13):  # días 7-12: $25, 4 unidades por día
            rows.append(order(day, [line("TOR-003", 25.0)] * 4))
        rows += [
            order(3, [line("TOR-003", 0.0)]),  # regalo: se cuenta aparte
            order(4, [line("TOR-003", 5.0)], status="CANCELLED"),  # no fue venta
            order(5, [line("TOR-003", 5.0)], sample=True),  # muestra
            order(6, [line("OTRO-1", 99.0)]),  # otro producto
            order(8, [line("TOR-003", 40.0)], account=other),  # otra tienda
        ]
        # Una orden con una unidad sin promoción y otra con descuento de la plataforma, con impuesto aparte (5 %).
        promo_order = order(11, [line("PROMO-1", 20.0, 20.0, 0.0), line("PROMO-1", 15.0, 20.0, 5.0)])
        promo_order.tax, promo_order.sub_total = Decimal("1.75"), Decimal(35)
        rows.append(promo_order)
        s.add_all(rows)
        await s.commit()

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        pid = next(p["id"] for p in (await c.get("/api/products")).json() if p["sku"] == "TOR-003")
        assert (await c.put(f"/api/products/{pid}/cogs", json={"cogs_unit": 10})).status_code == 200
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


Q = "start=2026-11-01&end=2026-11-12"


@pytest.mark.asyncio
async def test_history_reports_prices_changes_and_levels(client):
    r = await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&account=tt_main&threshold=0.05")
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == "Prensa 8" and d["has_cost"] is True and d["granularity"] == "day"
    st = d["stats"]
    assert st["units"] == 6 * 2 + 6 * 4 and st["free_units"] == 1  # cancelada, muestra y otro SKU quedan fuera
    assert st["max_price"] == 30.0 and st["min_price"] == 25.0 and st["avg_price"] == round((12 * 30 + 24 * 25) / 36, 2)
    assert st["avg_discount_pct"] == round(1 - (12 * 30 + 24 * 25) / (36 * 35), 4)
    assert st["price_units_correlation"] == -1.0  # a mayor precio, menos unidades (dos niveles, aparente)

    (change,) = d["changes"]
    assert change["date"] == "2026-11-07" and change["direction"] == "down"
    assert change["from_price"] == 30.0 and change["to_price"] == 25.0
    assert change["units_per_day_before"] == 2.0 and change["units_per_day_after"] == 4.0

    by = {lv["low"]: lv for lv in d["levels"]["rows"]}
    assert by[25.0]["units"] == 24 and by[30.0]["units"] == 12 and d["levels"]["best"]["units"] == 25.0
    assert by[30.0]["margin_on_cost"] == round(20 / 30, 4) and by[25.0]["margin_on_cost"] == 0.6
    assert len(d["series"]) == 12 and len(d["daily"]) == 12
    assert d["series"][0]["list_price"] == 35.0 and d["series"][0]["discount_pct"] == round(1 - 30 / 35, 4)


@pytest.mark.asyncio
async def test_history_without_account_includes_every_store(client):
    d = (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}")).json()
    assert d["stats"]["units"] == 37  # suma la unidad de $40 de la otra tienda
    assert d["stats"]["max_price"] == 40.0


@pytest.mark.asyncio
async def test_history_of_an_unsold_product_is_empty_not_an_error(client):
    d = (await client.get(f"/api/insights/price-history?sku=NO-EXISTE&{Q}")).json()
    assert d["stats"] == {"units": 0, "free_units": 0} and d["changes"] == [] and d["levels"]["rows"] == []
    assert d["has_cost"] is False and all(p["avg_price"] is None for p in d["series"])


@pytest.mark.asyncio
async def test_sku_selector_lists_only_real_sales_sorted_by_units(client):
    rows = (await client.get(f"/api/insights/price-history/skus?{Q}")).json()
    assert [r["sku"] for r in rows] == ["TOR-003", "PROMO-1", "OTRO-1"]
    assert rows[0]["units"] == 37 and rows[0]["min_price"] == 25.0 and rows[0]["max_price"] == 40.0
    assert rows[2]["units"] == 1 and rows[2]["avg_price"] == 99.0


@pytest.mark.asyncio
async def test_price_basis_removes_the_platform_coupon_and_never_includes_tax(client):
    paid = (await client.get(f"/api/insights/price-history?sku=PROMO-1&{Q}")).json()
    assert paid["basis"] == "paid" and paid["stats"]["min_price"] == 15.0 and paid["stats"]["max_price"] == 20.0
    own = (await client.get(f"/api/insights/price-history?sku=PROMO-1&{Q}&basis=own")).json()
    # Tu precio = lo registrado + el descuento de TikTok: las dos unidades quedan a $20, el precio que tú pusiste.
    assert own["basis"] == "own" and own["stats"]["min_price"] == 20.0 and own["stats"]["max_price"] == 20.0
    assert own["stats"]["avg_price"] == 20.0 and own["promo"]["platform_promo_units"] == 1
    # El impuesto va aparte: solo se informa (1.75 sobre 35 = 5 %), nunca entra al precio.
    assert paid["promo"]["tax_rate"] == 0.05 and paid["stats"]["revenue"] == 35.0


@pytest.mark.asyncio
async def test_promo_filter_leaves_out_discounted_units_and_says_how_many(client):
    clean = (await client.get(f"/api/insights/price-history?sku=PROMO-1&{Q}&promo=no_platform")).json()
    assert clean["stats"]["units"] == 1 and clean["stats"]["avg_price"] == 20.0
    assert clean["promo"]["excluded_units"] == 1 and clean["promo"]["units_before_filter"] == 2
    none = (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&promo=none")).json()
    assert none["stats"]["units"] == 0 and none["promo"]["excluded_units"] == 37  # todas llevaron descuento de plataforma
    assert none["changes"] == [] and none["levels"]["rows"] == []  # sin unidades no se inventa nada
    assert (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&promo=raro")).status_code == 422
    assert (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&basis=raro")).status_code == 422


@pytest.mark.asyncio
async def test_history_validates_its_parameters(client):
    assert (await client.get("/api/insights/price-history?sku=TOR-003&start=2026-11-12&end=2026-11-01")).status_code == 422
    assert (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&threshold=0.9")).status_code == 422
    assert (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&step=0")).status_code == 422
    assert (await client.get("/api/insights/price-history?sku=TOR-003&start=2020-01-01&end=2026-11-12")).status_code == 422
    assert (await client.get(f"/api/insights/price-history?{Q}")).status_code == 422  # falta el SKU
    weekly = (await client.get(f"/api/insights/price-history?sku=TOR-003&{Q}&granularity=week")).json()
    assert weekly["granularity"] == "week" and len(weekly["series"]) == 3
