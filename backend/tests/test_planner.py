"""Planificador de inventario: cálculo puro, lectura del Excel del tracker y el flujo completo por la API."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from openpyxl import Workbook
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.main import app
from app.models import (
    Account,
    ListingStock,
    OrderLine,
    Product,
    SalesOrder,
    SkuAlias,
)
from app.planner import (
    Params,
    SkuInput,
    allocate_warehouse,
    blend_daily,
    next_arrival,
    plan_sku,
)
from app.planner_import import PlannerFileError, parse_planner_workbook

TODAY = date(2026, 12, 9)


# ------------------------------------------------------------------------------------------ cálculo puro


def test_blend_daily_mixes_week_and_month():
    assert blend_daily(14, 30, recent_weight=0.5) == pytest.approx(0.5 * 2 + 0.5 * 1)
    assert blend_daily(14, 30, recent_weight=0) == pytest.approx(1.0)  # solo el mes
    assert blend_daily(14, 30, recent_weight=1) == pytest.approx(2.0)  # solo la semana
    assert blend_daily(14, 30, 0.5, multiplier=2) == pytest.approx(3.0)
    assert blend_daily(7, 7, recent_weight=5) == pytest.approx(1.0)  # el peso se acota a 0..1


def test_allocate_warehouse_equalises_days_of_cover():
    # AMZ vende 10/día con 100 en canal (10 días), TT vende 5/día con 0, WM no vende. Bodega: 150.
    out = allocate_warehouse(150, {"amazon": 10, "tiktok_shop": 5, "walmart": 0}, {"amazon": 100}, max_cover_days=60)
    assert "walmart" not in out
    assert sum(out.values()) == 150  # reparte todo y exacto
    cover = {"amazon": (100 + out["amazon"]) / 10, "tiktok_shop": out["tiktok_shop"] / 5}
    assert cover["amazon"] == pytest.approx(cover["tiktok_shop"], abs=0.3)  # mismos días de cobertura


def test_allocate_warehouse_respects_cap_and_edge_cases():
    # Con mucha bodega no se pasa de la cobertura máxima: 5/día x 10 días = 50 y el resto se queda en bodega.
    assert allocate_warehouse(1000, {"amazon": 5}, {}, max_cover_days=10) == {"amazon": 50}
    assert allocate_warehouse(0, {"amazon": 5}, {}, 60) == {}
    assert allocate_warehouse(100, {"amazon": 0}, {}, 60) == {}
    # Un canal ya cubierto no recibe nada.
    assert allocate_warehouse(30, {"amazon": 10, "walmart": 1}, {"amazon": 600}, max_cover_days=30) == {"walmart": 30}


def test_next_arrival_ignores_unknown_dates_and_clamps_past():
    assert next_arrival([(10, None)], TODAY) is None
    assert next_arrival([(10, date(2026, 12, 1)), (5, date(2027, 1, 2))], TODAY) == TODAY
    assert next_arrival([(0, date(2026, 12, 20)), (5, date(2027, 1, 2))], TODAY) == date(2027, 1, 2)


def _inp(**kw) -> SkuInput:
    base = {"sku": "X-1", "units7": {"amazon": 70}, "units30": {"amazon": 300}, "unit_cost": 5.0}
    return SkuInput(**{**base, **kw})


def test_plan_sku_detects_gap_when_arrival_is_after_stockout():
    # 10/día (mezcla 50/50 de 10 y 10); 100 en canal + 50 en bodega = 15 días; llega en 40 días → hueco de 25.
    row = plan_sku(
        _inp(stock={"amazon": 100}, wh=50, transit=500, pipeline=[(500, date(2027, 1, 18))]),
        Params(lead=30, safety=7, cover=30),
        TODAY,
    )
    assert row["daily_units"] == pytest.approx(10.0)
    assert row["network_days"] == pytest.approx(15.0)
    assert row["stockout_date"] == "2026-12-24"
    assert row["next_arrival"] == "2027-01-18" and row["gap_days"] == 25
    assert row["uncovered"] is False  # hay algo en camino
    assert row["moves"] == {"amazon": 50}  # toda la bodega va al único canal con ventas


def test_plan_sku_orders_net_of_warehouse_transit_and_production():
    p = Params(lead=30, safety=10, cover=20)  # objetivo = 10 x 60 = 600
    assert plan_sku(_inp(stock={"amazon": 100}), p, TODAY)["order_qty"] == 500
    row = plan_sku(_inp(stock={"amazon": 100}, wh=100, transit=200, production=100), p, TODAY)
    assert row["order_qty"] == 100 and row["supply_total"] == 500
    assert row["order_cost"] == pytest.approx(500.0)


def test_plan_sku_flags_uncovered_late_and_dead():
    p = Params(lead=30, safety=7, cover=30)
    late = plan_sku(_inp(stock={"amazon": 100}), p, TODAY)  # 10 días de stock < 30 de entrega, nada en camino
    assert late["status"] == "late" and late["uncovered"] is True and late["days_late"] == 20
    dead = plan_sku(SkuInput(sku="D-1", stock={"amazon": 40}, unit_cost=2.0), p, TODAY)
    assert dead["status"] == "dead" and dead["order_qty"] == 0 and dead["excess_value"] == pytest.approx(80.0)
    assert dead["stockout_date"] is None and dead["gap_days"] == 0


# ------------------------------------------------------------------------------------------ Excel


def _workbook(*, wh=True, production=True, transit=True) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    if wh:
        ws = wb.create_sheet("WH")
        ws.append(["Creative Home and Kitchen", None, None])
        ws.append(["Item", "Description", "Pref. Vendor", "CHK GENERAL", None, None, None, None, None, None, "Total"])
        ws.append([None, None, None, "Pack Size", "On Hand", "On PO", "Committed", "Back Ordered", "To Order", "In Transit", "Pack Size", "On Hand"])
        ws.append(["Inventory Item"])
        ws.append(["tor-003", "Prensa", "Vendor A", 1, 120, 0, 20, 0, 0, 5, 1, 999])
        ws.append(["GRN-101", "Molino", "Vendor B", 6, 40.5, 10, 0, 0, 0, 0, 6, 999])
        ws.append(["TOR-003", "repetido", "Vendor A", 1, 1, 0, 0, 0, 0, 0, 1, 1])
        ws.append(["Total", None, None, 1, 999])
    if production:
        ws = wb.create_sheet("POs in production")
        ws.append(["Orden de compra", "REFERENCIA", "Desc. item", "Cant. pedida", "Cant. pendiente", "Estado movto.", "FECHA ENTRADA MAX ALMACEN", "ETA FBA"])
        ws.append(["PO1", "TOR-003", "PRENSA", 500, 300, "Aprobado", date(2026, 12, 20), None])
        ws.append(["PO1", None, "PALLETS EXPORT", 30, 30, "Aprobado", date(2026, 12, 20), None])
        ws.append(["PO1", "GRN-101", "MOLINO", 100, 0, "Aprobado", date(2026, 12, 20), None])
    if transit:
        ws = wb.create_sheet("POs in transit")
        ws.append(["Shipment Number", "Container Number", "Status", "Expected Delivery Date", "Items - Item", "Items - Quantity Expected", "Vendor PO#", "FBA arrival"])
        ws.append(["INB1", "C1", "In Transit", date(2026, 12, 25), "GRN-101", 600, "V1", date(2027, 1, 5)])
        ws.append(["INB1", "C1", "In Transit", date(2026, 12, 25), "GRN-101", 600, "V1", date(2027, 1, 5)])  # repetida
        ws.append([None] * 8)  # fila vacía con fórmulas arrastradas
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_reads_the_three_sheets():
    p = parse_planner_workbook(_workbook())
    assert [w.sku for w in p.warehouse] == ["TOR-003", "GRN-101"]  # sin «Inventory Item», sin Total, sin el repetido
    tor = p.warehouse[0]
    assert (tor.on_hand, tor.committed, tor.in_transit, tor.vendor) == (Decimal(120), Decimal(20), Decimal(5), "Vendor A")
    assert p.warehouse[1].on_hand == Decimal("40.5") and p.warehouse[1].pack_size == 6
    assert [(s.sku, s.qty, s.reference) for s in p.production] == [("TOR-003", 300, "PO1")]  # sin tarimas ni pendiente 0
    assert p.production[0].eta_warehouse == date(2026, 12, 20) and p.production[0].eta_fba is None
    assert len(p.transit) == 2 and p.transit[0].container == "C1" and p.transit[0].eta_fba == date(2027, 1, 5)
    assert p.skipped == {"wh": 1, "production": 2, "transit": 0}


def test_parse_accepts_a_workbook_with_only_one_sheet():
    p = parse_planner_workbook(_workbook(wh=False, production=False))
    assert p.warehouse is None and p.production is None and p.transit is not None


def test_parse_rejects_files_that_are_not_the_tracker():
    with pytest.raises(PlannerFileError, match="No se pudo leer"):
        parse_planner_workbook(b"esto no es un excel")
    wb = Workbook()
    wb.active.title = "Otra hoja"
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(PlannerFileError, match="hojas WH"):
        parse_planner_workbook(buf.getvalue())


# ------------------------------------------------------------------------------------------ API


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
    today = datetime.now(UTC).date()
    async with maker() as s:
        amz = Account(channel_code="amazon", name="amazon_1")
        tt = Account(channel_code="tiktok_shop", name="tiktok_1")
        s.add_all([amz, tt])
        tor = Product(sku="TOR-003", name="Prensa 8in")
        grn = Product(sku="GRN-101", name="Molino")
        s.add_all([tor, grn])
        await s.flush()
        s.add(SkuAlias(alias="TOR-003-FBA", product_id=tor.id))
        s.add_all(
            [
                ListingStock(account_id=amz.id, sku="TOR-003-FBA", avail_to_sell=100, published_status="PUBLISHED"),
                ListingStock(account_id=tt.id, sku="TOR-003", avail_to_sell=0, published_status="PUBLISHED"),
            ]
        )
        # TOR-003 vende 10/día en Amazon y 5/día en TikTok durante 30 días.
        for acc, units in ((amz, 10), (tt, 5)):
            for d in range(30):
                day = date.fromordinal(today.toordinal() - d)
                order = SalesOrder(account_id=acc.id, external_order_id=f"{acc.id}-{d}", order_date=day)
                s.add(order)
                await s.flush()
                s.add(
                    OrderLine(
                        order_id=order.id, account_id=acc.id, order_date=day, product_id=tor.id,
                        channel_sku="TOR-003", units=units, gross_sales=Decimal(units) * 20,
                    )
                )
        # GRN-101 vende en Amazon y no hay stock en ningún lado (solo viene en el Excel).
        order = SalesOrder(account_id=amz.id, external_order_id="g1", order_date=today)
        s.add(order)
        await s.flush()
        s.add(OrderLine(order_id=order.id, account_id=amz.id, order_date=today, product_id=grn.id, channel_sku="GRN-101", units=3, gross_sales=Decimal(60)))
        await s.commit()


@pytest.mark.asyncio
async def test_full_flow_import_plan_and_control(env):
    client, maker = env
    await _seed(maker)

    # Sin Excel: el plan funciona con lo de los canales y el control avisa que faltan las fotos.
    plan = (await client.get("/api/planner")).json()
    tor = next(r for r in plan["rows"] if r["sku"] == "TOR-003")
    assert tor["stock"] == {"amazon": 100, "tiktok_shop": 0, "walmart": 0}  # el alias TOR-003-FBA se resolvió
    assert tor["daily_units"] == pytest.approx(15.0) and tor["warehouse"] == 0
    control = (await client.get("/api/planner/control")).json()
    assert {i["data"]["kind"] for i in control["issues"] if i["code"] == "missing_snapshot"} == {"warehouse", "production", "transit"}
    assert any(i["code"] == "sales_without_stock" and i["sku"] == "GRN-101" for i in control["issues"])

    # Carga del Excel.
    up = await client.post("/api/import/planner", files={"file": ("tracker.xlsx", _workbook(), "application/octet-stream")})
    assert up.status_code == 200 and up.json()["warehouse"] == 2 and up.json()["transit"] == 2 and up.json()["production"] == 1

    plan = (await client.get("/api/planner")).json()
    tor = next(r for r in plan["rows"] if r["sku"] == "TOR-003")
    assert tor["warehouse"] == 100  # 120 en mano - 20 comprometidos
    assert tor["production"] == 300 and tor["supply_total"] == 500
    assert sum(tor["moves"].values()) == 100 and tor["moves"]["tiktok_shop"] > 0  # la bodega va primero a quien no tiene
    grn = next(r for r in plan["rows"] if r["sku"] == "GRN-101")
    assert grn["transit"] == 1200 and grn["warehouse"] == 40 and grn["next_arrival"] == "2027-01-05"
    assert set(plan["snapshots"]) == {"warehouse", "production", "transit"} and plan["unmatched"] == 0

    control = (await client.get("/api/planner/control")).json()
    codes = {i["code"] for i in control["issues"]}
    assert "duplicate_supply" in codes and "missing_snapshot" not in codes
    assert "sales_without_stock" not in codes  # GRN-101 ya tiene bodega y tránsito

    # Reimportar reemplaza la foto, no la duplica.
    again = await client.post("/api/import/planner", files={"file": ("tracker.xlsx", _workbook(wh=False), "application/octet-stream")})
    assert again.status_code == 200 and "warehouse" not in again.json()
    plan = (await client.get("/api/planner")).json()
    assert next(r for r in plan["rows"] if r["sku"] == "TOR-003")["warehouse"] == 100  # la bodega quedó como estaba
    assert next(r for r in plan["rows"] if r["sku"] == "GRN-101")["transit"] == 1200  # y el tránsito no se duplicó


@pytest.mark.asyncio
async def test_upload_rejects_a_bad_file_and_unknown_skus_are_reported(env):
    client, maker = env
    bad = await client.post("/api/import/planner", files={"file": ("x.xlsx", b"no es excel", "application/octet-stream")})
    assert bad.status_code == 422 and bad.json()["detail"]["problems"]

    await _seed(maker)
    wb = Workbook()
    ws = wb.active
    ws.title = "POs in transit"
    ws.append(["Items - Item", "Items - Quantity Expected", "Shipment Number"])
    ws.append(["NO-EXISTE-9", 50, "INB9"])
    buf = io.BytesIO()
    wb.save(buf)
    assert (await client.post("/api/import/planner", files={"file": ("t.xlsx", buf.getvalue(), "application/octet-stream")})).status_code == 200
    control = (await client.get("/api/planner/control")).json()
    assert any(i["code"] == "unmatched_sku" and i["sku"] == "NO-EXISTE-9" and i["data"]["where"] == "transit" for i in control["issues"])
