"""Reporte mensual de TikTok, fase 2: filtros por SKU (con alias) y canal, contratos y plantillas guardadas."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth import CurrentUser, current_user
from app.connectors.tiktok_shop_ops import build_order_snapshots
from app.db import create_dev_schema, get_session, make_engine
from app.models import AffiliateOrder, Product, SkuAlias
from app.ops_data import ensure_account, upsert_order_snapshots
from app.report_templates import BUILTINS, load_config
from app.tiktok_monthly_report import (
    ReportParams,
    build_report,
    channel_key,
    channel_of,
    expand_skus,
    item_filter,
    metric_filter_status,
    scope_note,
)
from app.tiktok_report_api import router
from app.tiktok_report_schemas import ReportRequest, TemplateConfig, period_window

app = FastAPI()
app.include_router(router)

NOV_15 = int(datetime(2026, 11, 15, 18, 0, tzinfo=UTC).timestamp())
NOV = {"start": date(2026, 11, 1), "end": date(2026, 11, 30), "prev_start": date(2026, 10, 1),
       "prev_end": date(2026, 10, 31)}


# --------------------------------------------------------------------------------------- funciones puras
def test_channel_keys_follow_commission_rate():
    assert channel_key(0.20) == "target" and channel_key(Decimal("0.15")) == "open"
    assert channel_key(None) == "shop_ads" and channel_key(0.087) == "other"
    assert channel_of(0.087) == "Otra tasa (8.7%)" and channel_of(0.2).startswith("Target")


def test_expand_skus_adds_aliases_both_ways():
    aliases = [("XMAS8027", "XMAS-8027"), ("TOR-003-1PK", "TOR-003")]
    assert expand_skus(frozenset({"XMAS-8027"}), aliases) == {"XMAS-8027", "XMAS8027"}
    assert expand_skus(frozenset({"TOR-003-1PK"}), aliases) == {"TOR-003-1PK", "TOR-003"}
    assert expand_skus(None, aliases) is None


def test_item_filter_combines_family_and_sku():
    keep = item_filter("Navidad (XMAS)", frozenset({"XMAS-8220"}))
    assert keep({"seller_sku": "XMAS-8220"}) and not keep({"seller_sku": "XMAS-7907"})
    assert not keep({"seller_sku": "TOR-003"})
    assert item_filter(None, None) is None


def test_metric_and_section_filter_status():
    p = ReportParams(**NOV, skus=frozenset({"TOR-003"}), channels=frozenset({"target"}))
    assert metric_filter_status("pc", p) == "aplica"
    assert metric_filter_status("p", p) == "parcial"
    assert metric_filter_status("", p) == "nivel tienda"
    assert scope_note("producto", "full", ["SKU TOR-003"]) is None
    assert "no aplica" in scope_note("canal", "store", ["canal Target"])
    assert p.filter_labels() == ["SKU TOR-003", "canal Target Collaboration (20%)"]


def test_all_channels_selected_is_not_a_filter():
    p = ReportParams(**NOV, channels=frozenset({"target", "open", "shop_ads", "other", "none"}))
    assert not p.channel_filtered and p.filter_labels() == []


# --------------------------------------------------------------------------------------- contratos
def test_report_request_normalizes_and_validates():
    r = ReportRequest(start=date(2026, 11, 1), end=date(2026, 11, 30), skus=[" TOR-003", "TOR-003"],
                      channels=["open", "target"])
    p = r.to_params()
    assert p.skus == {"TOR-003"} and p.channels == {"open", "target"}
    assert (p.prev_start, p.prev_end) == (date(2026, 10, 1), date(2026, 10, 31))
    assert ReportRequest(start=date(2026, 11, 1), end=date(2026, 11, 30), skus=[]).skus is None
    for bad in ({"channels": ["tiktok"]}, {"channels": []}, {"sections": ["S99"]}, {"bogus": 1}):
        with pytest.raises(ValidationError):
            ReportRequest(start=date(2026, 11, 1), end=date(2026, 11, 30), **bad)


def test_template_periods_resolve_relative_to_today():
    today = date(2026, 12, 1)
    assert period_window("previous_month", today) == (date(2026, 11, 1), date(2026, 11, 30))
    assert period_window("previous_month", date(2026, 1, 15)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert period_window("current_month", today) == (date(2026, 12, 1), today)
    cfg = TemplateConfig(period="previous_month", start=date(2020, 1, 1), end=date(2020, 1, 31), family="victoria")
    assert cfg.start is None  # un periodo relativo no guarda fechas
    req = cfg.to_request(today)
    assert (req.start, req.end, req.family) == (date(2026, 11, 1), date(2026, 11, 30), "victoria")
    with pytest.raises(ValidationError):
        TemplateConfig(period="custom")
    with pytest.raises(ValidationError):
        TemplateConfig(prev_start=date(2026, 10, 1))


def test_stored_config_drops_ids_the_catalog_no_longer_has():
    cfg = load_config({"period": "previous_month", "sections": ["S02", "S99"], "tables": ["X.y"],
                       "channels": ["target", "gone"]})
    assert cfg.sections == ["S02"] and cfg.tables is None and cfg.channels == ["target"]


def test_builtin_templates_are_valid_and_unique():
    assert len({b.key for b in BUILTINS}) == len(BUILTINS)
    assert all(b.config.window(date(2026, 12, 1)) for b in BUILTINS)


# --------------------------------------------------------------------------------------- armado sobre SQLite
def _item(sku, price):
    return {"seller_sku": sku, "product_name": f"P {sku}", "original_price": str(price), "sale_price": str(price),
            "seller_discount": "0", "platform_discount": "0"}


def _order(oid, items):
    sub = sum(float(i["original_price"]) for i in items)
    return {"id": oid, "status": "DELIVERED", "create_time": NOV_15, "line_items": items,
            "payment": {"sub_total": str(sub), "original_total_product_price": str(sub)}}


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _seed(maker):
    orders = [_order("o1", [_item("TOR-003", 30), _item("XMAS8027", 20)]),  # alias de XMAS-8027
              _order("o2", [_item("TOR-003", 30)]),
              _order("o3", [_item("XMAS-8220", 25)])]
    async with maker() as s:
        await upsert_order_snapshots(s, "tiktok_shop", "tiktok_shop_us", build_order_snapshots(orders))
        acc = await ensure_account(s, "tiktok_shop", "tiktok_shop_us")
        prod = Product(sku="XMAS-8027", name="Pastorela")
        s.add(prod)
        await s.flush()
        s.add(SkuAlias(alias="XMAS8027", product_id=prod.id))
        s.add_all([
            AffiliateOrder(account_id=acc.id, external_order_id="o1", sku_id="1", sku="TOR-003",
                           order_date=date(2026, 11, 15), creator_username="ana", commission_rate=Decimal("0.20")),
            AffiliateOrder(account_id=acc.id, external_order_id="o2", sku_id="2", sku="TOR-003",
                           order_date=date(2026, 11, 15), creator_username="beto", commission_rate=Decimal("0.15")),
        ])
        await s.commit()


async def _mix(maker, **kw):
    async with maker() as s:
        report = await build_report(s, ReportParams(**NOV, sections=frozenset({"MIX"}), **kw))
    by_sku = {r["sku"]: r for r in report["sections"][0]["tables"][1]["rows"]}
    return report, by_sku


@pytest.mark.asyncio
async def test_sku_filter_resolves_platform_aliases(maker):
    await _seed(maker)
    report, by_sku = await _mix(maker, skus=frozenset({"XMAS-8027"}))
    assert set(by_sku) == {"XMAS8027"} and by_sku["XMAS8027"]["gmv"] == 20.0
    assert report["meta"]["orders_loaded"] == 1 and report["meta"]["skus"] == ["XMAS-8027"]


@pytest.mark.asyncio
async def test_channel_filter_keeps_orders_by_affiliate_channel(maker):
    await _seed(maker)
    _, target = await _mix(maker, channels=frozenset({"target"}))
    assert target["TOR-003"]["orders"] == 1 and "XMAS-8220" not in target  # solo o1
    _, direct = await _mix(maker, channels=frozenset({"none"}))
    assert set(direct) == {"XMAS-8220"}  # o3 no tiene afiliado
    report, both = await _mix(maker, channels=frozenset({"target", "open"}))
    assert both["TOR-003"]["orders"] == 2
    assert any("canal" in f for f in report["meta"]["filters"])


# --------------------------------------------------------------------------------------- API de plantillas
def _user(name, *perms):
    return CurrentUser(uuid.uuid5(uuid.NAMESPACE_DNS, name), f"{name}@example.com", frozenset(perms or {"profit.view"}))


ANA, BETO, ADMIN = _user("ana"), _user("beto"), _user("admin", "profit.view", "settings.edit")
TEMPLATE = {"name": "Victoria sin canceladas", "description": "Para marca", "is_shared": False,
            "config": {"period": "previous_month", "family": "victoria", "include_cancelled": False,
                       "channels": ["target", "open"], "sections": ["S02", "MIX"]}}
URL = "/api/reports/tiktok-monthly/templates"


@pytest_asyncio.fixture
async def api(maker):
    who = {"user": ANA}

    async def session_override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[current_user] = lambda: who["user"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c, who
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_template_lifecycle_and_ownership(api):
    c, who = api
    listed = (await c.get(URL)).json()
    assert [t["id"] for t in listed][: len(BUILTINS)] == [f"builtin:{b.key}" for b in BUILTINS]
    assert all(not t["can_edit"] for t in listed)

    created = await c.post(URL, json=TEMPLATE)
    assert created.status_code == 201
    tid = created.json()["id"]
    assert created.json()["can_edit"] and created.json()["owner_email"] == "ana@example.com"
    assert created.json()["config"]["family"] == "victoria"
    assert (await c.post(URL, json={**TEMPLATE, "name": "victoria SIN canceladas"})).status_code == 409

    who["user"] = BETO  # privada: otro usuario no la ve ni la toca
    assert tid not in [t["id"] for t in (await c.get(URL)).json()]
    assert (await c.put(f"{URL}/{tid}", json=TEMPLATE)).status_code == 404
    assert (await c.post(URL, json=TEMPLATE)).status_code == 201  # el mismo nombre vale para otro usuario

    who["user"] = ANA
    shared = await c.put(f"{URL}/{tid}", json={**TEMPLATE, "is_shared": True, "name": "Victoria marca"})
    assert shared.status_code == 200 and shared.json()["is_shared"]

    who["user"] = BETO  # compartida: la ve pero no la cambia
    seen = {t["id"]: t for t in (await c.get(URL)).json()}
    assert tid in seen and not seen[tid]["can_edit"]
    assert (await c.delete(f"{URL}/{tid}")).status_code == 403

    who["user"] = ADMIN  # el administrador ve y borra todo
    assert len((await c.get(URL)).json()) == len(BUILTINS) + 2
    assert (await c.delete(f"{URL}/{tid}")).status_code == 204
    assert (await c.delete(f"{URL}/{tid}")).status_code == 404


@pytest.mark.asyncio
async def test_builtin_templates_are_read_only_and_bad_configs_rejected(api):
    c, _ = api
    assert (await c.put(f"{URL}/builtin:full", json=TEMPLATE)).status_code == 403
    assert (await c.delete(f"{URL}/abc")).status_code == 404
    bad = {**TEMPLATE, "config": {**TEMPLATE["config"], "tables": ["S02.nope"]}}
    assert (await c.post(URL, json=bad)).status_code == 422
    assert (await c.post(URL, json={**TEMPLATE, "config": {"period": "custom"}})).status_code == 422


@pytest.mark.asyncio
async def test_sku_options_endpoint(api, maker):
    c, _ = api
    await _seed(maker)
    r = await c.get("/api/reports/tiktok-monthly/skus", params={"start": "2026-11-01", "end": "2026-11-30"})
    rows = {x["sku"]: x for x in r.json()}
    assert rows["TOR-003"]["orders"] == 2 and rows["TOR-003"]["family"] == "Victoria Cast Iron"
    bad = await c.get("/api/reports/tiktok-monthly/skus", params={"start": "2026-11-30", "end": "2026-11-01"})
    assert bad.status_code == 422
