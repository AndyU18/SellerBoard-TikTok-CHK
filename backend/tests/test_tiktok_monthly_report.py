"""Reporte mensual de TikTok: foto de órdenes, filtros, cálculos puros, exportación y endpoints."""

import csv
import io
import zipfile
from datetime import UTC, date, datetime

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.connectors.tiktok_shop_ops import build_order_snapshots
from app.db import create_dev_schema, get_session, make_engine
from app.models import OrderSnapshot
from app.ops_data import upsert_order_snapshots
from app.tiktok_monthly_report import (
    NAVIDAD,
    VICTORIA,
    ReportParams,
    build_report,
    catalog,
    channel_of,
    fam_of,
    item_filter,
    order_kpis,
    previous_window,
    product_mix,
    region_of,
    view_order,
    weekly,
)
from app.tiktok_report_api import router
from app.tiktok_report_export import table_csv, to_csv_zip, to_xlsx

app = FastAPI()
app.include_router(router)

# 2026-11-01 05:00 UTC = 2026-10-31 22:00 en hora del Pacífico
LATE_OCT_PT = int(datetime(2026, 11, 1, 5, 0, tzinfo=UTC).timestamp())
MID_NOV = int(datetime(2026, 11, 15, 18, 0, tzinfo=UTC).timestamp())


def _item(sku, price, sd=0.0, pd=0.0):
    return {"seller_sku": sku, "product_name": f"P {sku}", "original_price": str(price), "sale_price": str(price - sd),
            "seller_discount": str(sd), "platform_discount": str(pd), "shipping_provider_name": "USPS"}


def _api_order(oid, ts, items, status="DELIVERED", sample=False):
    sub = sum(float(i["original_price"]) - float(i["seller_discount"]) - float(i["platform_discount"]) for i in items)
    return {
        "id": oid, "status": status, "is_sample_order": sample, "create_time": ts,
        "payment": {"sub_total": str(sub),
                    "original_total_product_price": str(sum(float(i["original_price"]) for i in items)),
                    "seller_discount": "0", "platform_discount": "0", "shipping_fee": "5", "tax": "1",
                    "total_amount": str(sub + 6)},
        "recipient_address": {"name": "Buyer Name", "address_line1": "1 Main St", "phone_number": "555",
                              "district_info": [{"address_level": "L0", "address_name": "United States"},
                                                {"address_level": "L1", "address_name": "Texas"}]},
        "buyer_email": "x@example.com", "user_id": "u1",
        "line_items": items,
    }


# --------------------------------------------------------------------------------------- foto de órdenes
def test_snapshot_dates_in_pacific_time_and_keeps_no_buyer_data():
    [row] = build_order_snapshots([_api_order("o1", LATE_OCT_PT, [_item("TOR-003", 30, sd=2)])])
    assert row["order_date"] == date(2026, 10, 31)  # Seller Center lo cuenta en octubre
    assert row["ship_state"] == "Texas"
    assert row["carrier"] == "USPS"
    assert row["sub_total"] == 28.0 and row["total_amount"] == 34.0
    assert row["items"][0]["seller_sku"] == "TOR-003" and row["items"][0]["seller_discount"] == 2.0
    flat = repr(row)
    for pii in ("Buyer Name", "Main St", "555", "x@example.com", "u1"):
        assert pii not in flat


def test_snapshot_skips_orders_without_time_or_id():
    assert build_order_snapshots([{"id": "x"}, {"create_time": MID_NOV}]) == []


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.mark.asyncio
async def test_upsert_snapshots_is_idempotent_and_updates_status(maker):
    orders = [_api_order("o1", MID_NOV, [_item("TOR-003", 30)], status="AWAITING_SHIPMENT")]
    async with maker() as s:
        assert await upsert_order_snapshots(s, "tiktok_shop", "tiktok_shop_us", build_order_snapshots(orders)) == 1
        orders[0]["status"] = "CANCELLED"
        await upsert_order_snapshots(s, "tiktok_shop", "tiktok_shop_us", build_order_snapshots(orders))
        await s.commit()
        assert await s.scalar(select(func.count()).select_from(OrderSnapshot)) == 1
        assert (await s.scalar(select(OrderSnapshot))).status == "CANCELLED"


# --------------------------------------------------------------------------------------- funciones puras
def _it(sku, price, sd=0.0):
    return {"seller_sku": sku, "product_name": f"P {sku}", "original_price": price, "sale_price": price - sd,
            "seller_discount": sd, "platform_discount": 0.0}


def _snap(oid, day, items, status="DELIVERED", sample=False):
    sub = 0.0 if sample else sum(i["original_price"] - i["seller_discount"] for i in items)
    return {"external_order_id": oid, "order_date": day, "status": status, "is_sample": sample, "ship_state": "Texas",
            "carrier": "UPS", "sub_total": sub, "list_value": sum(i["original_price"] for i in items),
            "seller_discount": sum(i["seller_discount"] for i in items), "platform_discount": 0,
            "shipping_fee": 5, "tax": 1, "total_amount": sub + 6, "items": items}


def test_family_classification_and_helpers():
    assert fam_of("XMAS-8220") == NAVIDAD
    assert fam_of("TOR-003") == VICTORIA and fam_of("GAD-529E") == VICTORIA
    assert fam_of("ABC", "Victoria tortilla press") == VICTORIA
    assert fam_of(None) == "Sin SKU"
    assert region_of("Florida") == "Florida" and region_of(None) == "Sin estado"
    assert channel_of(0.20).startswith("Target") and channel_of(0.15).startswith("Open")
    assert channel_of(None).startswith("Sin tasa") and channel_of(0.087).startswith("Otra")


def test_previous_window_is_previous_calendar_month_or_same_length():
    assert previous_window(date(2026, 11, 1), date(2026, 11, 30)) == (date(2026, 10, 1), date(2026, 10, 31))
    assert previous_window(date(2026, 3, 1), date(2026, 3, 31)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert previous_window(date(2026, 11, 10), date(2026, 11, 19)) == (date(2026, 10, 31), date(2026, 11, 9))


def test_family_filter_keeps_only_that_familys_units():
    mixed = _snap("o1", date(2026, 11, 2), [_it("TOR-003", 30), _it("XMAS-8220", 25, sd=5)])
    nav = view_order(mixed, item_filter(NAVIDAD, None))
    assert nav is not None and nav.gmv == 20.0 and len(nav.items) == 1
    assert nav.shipping_fee is None  # el envío no se puede partir por familia
    assert view_order(_snap("o2", date(2026, 11, 2), [_it("TOR-003", 30)]), item_filter(NAVIDAD, None)) is None
    full = view_order(mixed, None)
    assert full.gmv == 50.0 and full.shipping_fee == 5.0


def test_order_kpis_count_cancelled_and_exclude_samples():
    orders = [view_order(s, None) for s in (
        _snap("a", date(2026, 11, 1), [_it("TOR-003", 30)]),
        _snap("b", date(2026, 11, 1), [_it("TOR-003", 30)], status="CANCELLED"),
        _snap("c", date(2026, 11, 1), [_it("TOR-003", 30)], sample=True),
    )]
    k = order_kpis(orders)
    assert k["orders"] == 2 and k["gmv"] == 60.0 and k["cancelled_orders"] == 1
    assert k["net_gmv"] == 30.0 and k["sample_orders"] == 1 and k["avg_order_value"] == 30.0


def test_product_mix_shares_and_cancelled_units():
    orders = [view_order(s, None) for s in (
        _snap("a", date(2026, 11, 1), [_it("TOR-003", 30), _it("XMAS-8220", 10)]),
        _snap("b", date(2026, 11, 2), [_it("XMAS-8220", 10)], status="CANCELLED"),
    )]
    fam, sku = product_mix(orders)
    by = {r["family"]: r for r in fam}
    assert by[VICTORIA]["share_gmv"] == 0.6 and by[NAVIDAD]["cancelled_units"] == 1
    assert by[NAVIDAD]["net_gmv"] == 10.0 and {r["sku"] for r in sku} == {"TOR-003", "XMAS-8220"}


def test_weekly_groups_monday_to_sunday():
    rows = weekly([{"day": "2026-11-01", "orders": 1, "gmv": 10.0},  # domingo
                   {"day": "2026-11-02", "orders": 2, "gmv": 20.0},  # lunes
                   {"day": "2026-11-03", "orders": 3, "gmv": 30.0}])
    assert [(r["week_start"], r["orders"]) for r in rows] == [("2026-10-26", 1), ("2026-11-02", 5)]


def test_catalog_lists_every_section_table_and_metric():
    cat = catalog()
    ids = [s["id"] for s in cat["sections"]]
    assert ids[0] == "S02" and "S15" in ids and len(ids) == len(set(ids))
    assert all(t["id"].startswith(s["id"] + ".") for s in cat["sections"] for t in s["tables"])
    assert any(m["id"] == "store_gmv" for m in cat["metrics"]) and cat["manual"]


# --------------------------------------------------------------------------------------- armado sobre SQLite
@pytest.mark.asyncio
async def test_report_builds_from_snapshots_and_isolates_failing_sections(maker):
    orders = [_api_order("o1", MID_NOV, [_item("TOR-003", 30), _item("XMAS-8220", 20)]),
              _api_order("o2", MID_NOV, [_item("XMAS-8220", 20)], status="CANCELLED")]
    async with maker() as s:
        await upsert_order_snapshots(s, "tiktok_shop", "tiktok_shop_us", build_order_snapshots(orders))
        await s.commit()
        p = ReportParams(start=date(2026, 11, 1), end=date(2026, 11, 30), prev_start=date(2026, 10, 1),
                         prev_end=date(2026, 10, 31), family="navidad", include_cancelled=False,
                         sections=frozenset({"MIX", "S05"}), tables=frozenset({"MIX.by_family", "S05.campaigns"}))
        report = await build_report(s, p)
    secs = {x["id"]: x for x in report["sections"]}
    assert list(secs) == ["MIX", "S05"]
    [mix] = secs["MIX"]["tables"]
    assert mix["id"] == "MIX.by_family" and mix["rows"][0]["family"] == NAVIDAD
    assert mix["rows"][0]["gmv"] == 20.0  # canceladas excluidas, solo unidades de Navidad
    # S05 usa SQL de PostgreSQL: en SQLite falla, pero solo esa sección (con nota), no el reporte.
    assert any("ERROR" in n for n in secs["S05"]["notes"])
    assert any("Filtro de producto" in n for n in secs["S05"]["notes"])
    assert report["meta"]["orders_loaded"] == 1 and report["meta"]["family"] == NAVIDAD


# --------------------------------------------------------------------------------------- exportación
REPORT = {
    "meta": {"window": ["2026-11-01", "2026-11-30"], "previous_window": ["2026-10-01", "2026-10-31"],
             "family": None, "include_cancelled": True, "generated_at": "2026-12-01T00:00:00+00:00",
             "freshness": [{"job_type": "tiktok_shop", "last_success": "2026-11-30T12:00:00"}]},
    "sections": [{"id": "S02", "sheet": "S02 Resumen", "title": "Report at a glance", "label": "ACTUAL DATA",
                  "notes": ["PENDIENTE: ads"], "tables": [
                      {"id": "S02.glance", "name": "Comparativa", "rows": [
                          {"Metric": '=HYPERLINK("x")', "value": 1.5, "share_gmv": 0.25},
                          {"Metric": "Store GMV ($)", "value": 79017.0, "extra": None}]},
                      {"id": "S02.family_cur", "name": "Por familia", "rows": []}]}],
}


def test_xlsx_has_readme_one_sheet_per_section_and_no_formulas():
    wb = load_workbook(io.BytesIO(to_xlsx(REPORT)))
    assert wb.sheetnames == ["README", "S02 Resumen"]
    ws = wb["S02 Resumen"]
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "'=HYPERLINK(\"x\")" in values
    assert all(c.data_type != "f" for row in ws.iter_rows() for c in row)
    assert 79017.0 in values and "(sin filas en el periodo)" in values


def test_csv_zip_has_one_file_per_table_with_bom_and_safe_text():
    z = zipfile.ZipFile(io.BytesIO(to_csv_zip(REPORT)))
    assert set(z.namelist()) == {"README.txt", "S02__glance.csv", "S02__family_cur.csv"}
    text = z.read("S02__glance.csv").decode("utf-8")
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    assert rows[0] == ["Metric", "value", "share_gmv", "extra"]
    assert rows[1][0] == "'=HYPERLINK(\"x\")" and rows[2][1] == "79017" and rows[2][3] == ""
    assert "PENDIENTE" in z.read("README.txt").decode("utf-8")


def test_table_csv_union_of_columns():
    out = table_csv([{"a": 1}, {"b": 2.5}]).decode("utf-8").lstrip("﻿").splitlines()
    assert out == ["a,b", "1,", ",2.5"]


# --------------------------------------------------------------------------------------- endpoints
@pytest_asyncio.fixture
async def client(maker):
    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_catalog_endpoint(client):
    r = await client.get("/api/reports/tiktok-monthly/catalog")
    assert r.status_code == 200 and r.json()["sections"][0]["id"] == "S02"


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"start": "2026-11-30", "end": "2026-11-01"},
    {"start": "2025-01-01", "end": "2026-11-30"},
    {"start": "2026-11-01", "end": "2026-11-30", "prev_start": "2026-10-01"},
    {"start": "2026-11-01", "end": "2026-11-30", "sections": ["S99"]},
    {"start": "2026-11-01", "end": "2026-11-30", "tables": ["S02.nope"]},
    {"start": "2026-11-01", "end": "2026-11-30", "family": "otra"},
])
async def test_invalid_requests_are_rejected(client, body):
    r = await client.post("/api/reports/tiktok-monthly/preview", json=body)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_preview_and_export_without_tiktok_account(client):
    body = {"start": "2026-11-01", "end": "2026-11-30", "sections": ["MIX"]}
    r = await client.post("/api/reports/tiktok-monthly/preview", json=body)
    assert r.status_code == 200
    assert r.json()["meta"]["previous_window"] == ["2026-10-01", "2026-10-31"]
    assert any("No hay cuenta" in n for n in r.json()["sections"][0]["notes"])
    x = await client.post("/api/reports/tiktok-monthly/export?format=xlsx", json=body)
    assert x.status_code == 200
    assert 'filename="tiktok_mensual_2026-11-01_2026-11-30.xlsx"' in x.headers["content-disposition"]
    z = await client.post("/api/reports/tiktok-monthly/export?format=csv", json=body)
    assert z.headers["content-type"] == "application/zip"
