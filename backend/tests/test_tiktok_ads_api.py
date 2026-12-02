"""TikTok Ads: rutas /api/tiktok-ads con un TikTok simulado que guarda estado, SQLite en memoria y permisos.

Se prueba lo importante de verdad: que lo que sale hacia TikTok es lo que se confirmó, que lo bloqueado nunca
sale, que todo queda en la bitácora y que las reglas solo ejecutan lo que sigue cumpliéndose.
"""

import io
import json
import uuid
import zipfile
from datetime import date, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.auth import CurrentUser, current_user
from app.connectors.tiktok_ads import TikTokAdsSettings
from app.connectors.tiktok_ads_hub import AdsApi
from app.db import create_dev_schema, get_session, make_engine
from app.models import AdsActionLog
from app.tiktok_ads_api import ads_api, router

ADV = "111"
TODAY = date.today()


class FakeTikTok:
    """Responde como la Marketing API y recuerda los cambios (estado de campañas, presupuestos...)."""

    def __init__(self):
        self.posts: list[tuple[str, dict]] = []
        self.fail: dict[str, tuple[int, str]] = {}
        self.campaigns = [
            {"campaign_id": "c1", "campaign_name": "Prospecting", "operation_status": "ENABLE",
             "objective_type": "TRAFFIC", "budget_mode": "BUDGET_MODE_DAY", "budget": 50.0},
            {"campaign_id": "c2", "campaign_name": "Retargeting", "operation_status": "DISABLE",
             "objective_type": "WEB_CONVERSIONS", "budget_mode": "BUDGET_MODE_DAY", "budget": 20.0}]
        self.adgroups = [{"adgroup_id": "g1", "adgroup_name": "Grupo 1", "campaign_id": "c1",
                          "operation_status": "ENABLE", "budget": 30.0, "budget_mode": "BUDGET_MODE_DAY"}]
        self.ads = [
            {"ad_id": "a1", "ad_name": "Video fatigado", "adgroup_id": "g1", "campaign_id": "c1",
             "operation_status": "ENABLE", "video_id": "v1"},
            {"ad_id": "a2", "ad_name": "Video estable", "adgroup_id": "g1", "campaign_id": "c1",
             "operation_status": "ENABLE", "video_id": "v2"}]
        self.audiences = [{"custom_audience_id": "aud1", "name": "Compradores", "audience_type": "CUSTOMER_FILE",
                           "cover_num": 5000, "is_valid": True, "create_time": "2026-11-01 10:00:00"}]

    @staticmethod
    def page(rows, key="list"):
        return {key: rows, "page_info": {"total_number": len(rows), "total_page": 1}}

    @staticmethod
    def report_rows(params):
        level, dims = params["data_level"], json.loads(params["dimensions"])
        days = [(TODAY - timedelta(days=9 - i)).isoformat() for i in range(10)]
        if level == "AUCTION_AD" and "stat_time_day" in dims:
            rows = []
            for i, day in enumerate(days):
                rows.append({"dimensions": {"ad_id": "a1", "stat_time_day": day + " 00:00:00"},
                             "metrics": {"spend": "5", "impressions": "1000", "clicks": "40" if i < 5 else "20",
                                         "conversion": "0"}})
                rows.append({"dimensions": {"ad_id": "a2", "stat_time_day": day + " 00:00:00"},
                             "metrics": {"spend": "5", "impressions": "1000", "clicks": "30", "conversion": "1"}})
            return rows
        if level == "AUCTION_ADVERTISER":
            return [{"dimensions": {"advertiser_id": ADV, "stat_time_day": d + " 00:00:00"},
                     "metrics": {"spend": "10", "impressions": "2000", "clicks": "60", "conversion": "1",
                                 "reach": "1500"}} for d in days[:3]]
        if level == "AUCTION_CAMPAIGN":
            return [{"dimensions": {"campaign_id": "c1"},
                     "metrics": {"spend": "40", "impressions": "10000", "clicks": "200", "conversion": "0"}},
                    {"dimensions": {"campaign_id": "c2"},
                     "metrics": {"spend": "5", "impressions": "1000", "clicks": "10", "conversion": "1"}}]
        return []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.replace("/open_api/v1.3", "")
        if request.method == "POST":
            if request.headers.get("content-type", "").startswith("multipart"):
                body = {"_multipart": True, "_bytes": len(request.content)}
            else:
                body = json.loads(request.content)
            self.posts.append((path, body))
            if path in self.fail:
                code, message = self.fail[path]
                return httpx.Response(200, json={"code": code, "message": message})
            return httpx.Response(200, json={"code": 0, "message": "OK", "data": self.write(path, body)})
        if path == "/page/lead/task/download/":
            return httpx.Response(200, text="name,email\nAna,ana@x.com\n=cmd,x@y.com\n", headers={"content-type": "text/csv"})
        if path in self.fail:
            code, message = self.fail[path]
            return httpx.Response(200, json={"code": code, "message": message})
        params = dict(request.url.params)
        table = {
            "/advertiser/info/": {"list": [{"advertiser_id": ADV, "name": "Victoria Cookware", "status": "STATUS_ENABLE",
                                            "currency": "USD", "timezone": "Etc/GMT+9", "country": "US"}]},
            "/campaign/get/": self.page(self.campaigns), "/adgroup/get/": self.page(self.adgroups),
            "/ad/get/": self.page(self.ads), "/dmp/custom_audience/list/": self.page(self.audiences),
            "/dmp/saved_audience/list/": self.page([{"saved_audience_id": "s1", "name": "Mamás 25-40",
                                                    "targeting": {"age": ["AGE_25_34"], "gender": None}}], "saved_audiences"),
            "/pixel/list/": self.page([{"pixel_id": "px1", "pixel_code": "PC123", "pixel_name": "Pixel tienda",
                                        "events": [{"event_type": "PURCHASE"}]}], "pixels"),
            "/custom_conversion/list/": self.page([{"custom_conversion_id": "cc1", "name": "Compra grande"}]),
            "/file/video/ad/search/": self.page([{"video_id": "v1", "file_name": "a.mp4", "duration": 15,
                                                  "preview_url": "https://cdn/p.jpg"}]),
            "/file/image/ad/search/": self.page([]),
            "/creative/portfolio/list/": self.page([{"creative_portfolio_id": "p1", "creative_portfolio_name": "Portfolio"}],
                                                   "creative_portfolios"),
            "/page/get/": self.page([{"page_id": "form1", "title": "Formulario cocina", "status": "PUBLISHED"}]),
            "/report/integrated/get/": self.page(self.report_rows(params)) if "data_level" in params else {},
        }
        return httpx.Response(200, json={"code": 0, "message": "OK", "data": table.get(path, {})})

    def write(self, path: str, body: dict) -> dict:
        if path == "/campaign/status/update/":
            for c in self.campaigns:
                if c["campaign_id"] in body["campaign_ids"]:
                    c["operation_status"] = body["operation_status"]
        elif path == "/campaign/update/":
            for c in self.campaigns:
                if c["campaign_id"] == body["campaign_id"]:
                    c["budget"] = body["budget"]
        elif path == "/campaign/create/":
            return {"campaign_id": "c9"}
        elif path == "/dmp/custom_audience/file/upload/":
            return {"file_path": "/up/1"}
        elif path == "/dmp/custom_audience/create/":
            return {"custom_audience_id": "aud9"}
        elif path == "/page/lead/task/create/":
            return {"task_id": "t1"}
        return {}

    def posted(self, path: str) -> list[dict]:
        return [b for p, b in self.posts if p == path]


def make_user(*perms: str, email: str = "ana@example.com") -> CurrentUser:
    return CurrentUser(uuid.uuid5(uuid.NAMESPACE_DNS, email), email, frozenset(perms or {"profit.view"}))


VIEWER = make_user("profit.view", email="viewer@example.com")
MANAGER = make_user("profit.view", "ads.manage", email="manager@example.com")
ADMIN = make_user("profit.view", "ads.manage", "settings.edit", email="admin@example.com")


@pytest_asyncio.fixture
async def env():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    fake = FakeTikTok()
    holder = {"user": MANAGER, "settings": {}, "configured": True}

    def build_api():
        if not holder["configured"]:
            return None
        cfg = TikTokAdsSettings(access_token="tok", advertiser_ids=ADV, **holder["settings"])
        http = httpx.Client(base_url="https://business-api.tiktok.com/open_api/v1.3", transport=httpx.MockTransport(fake))
        return AdsApi(cfg, http)

    async def session_override():
        async with maker() as s:
            yield s

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[current_user] = lambda: holder["user"]
    app.dependency_overrides[ads_api] = build_api
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client, fake, holder, maker
    await engine.dispose()


async def log_rows(maker) -> list[AdsActionLog]:
    async with maker() as s:
        return list(await s.scalars(select(AdsActionLog).order_by(AdsActionLog.id)))


# --- configuración y lectura --------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_reports_configuration_permissions_and_catalogs(env):
    c, _, holder, _ = env
    body = (await c.get("/api/tiktok-ads/status")).json()
    assert body["configured"] and body["can_manage"] and body["budget_cap"] == 100.0 and body["read_only"] is False
    assert body["advertisers"][0]["name"] == "Victoria Cookware" and "spend" in {m["id"] for m in body["metrics"]}
    assert "TRAFFIC" in body["objectives"] and "CompletePayment" in body["events"]
    holder["user"] = VIEWER
    assert (await c.get("/api/tiktok-ads/status")).json()["can_manage"] is False
    holder["configured"] = False
    out = (await c.get("/api/tiktok-ads/status")).json()
    assert out["configured"] is False and out["advertisers"] == []
    assert (await c.get("/api/tiktok-ads/overview")).status_code == 409


@pytest.mark.asyncio
async def test_health_probes_every_module_and_reports_failures(env):
    c, fake, _, _ = env
    fake.fail["/pixel/list/"] = (40001, "No permission for Pixel")
    rows = (await c.get("/api/tiktok-ads/health")).json()
    by = {r["module"]: r for r in rows}
    assert len(rows) == 10 and by["Campañas"]["ok"] and by["Campañas"]["count"] == 2
    assert by["Píxeles"]["ok"] is False and "No permission" in by["Píxeles"]["error"]


@pytest.mark.asyncio
async def test_overview_counts_series_and_isolates_failing_modules(env):
    c, fake, _, _ = env
    fake.fail["/pixel/list/"] = (40001, "sin permiso")
    body = (await c.get("/api/tiktok-ads/overview?days=7")).json()
    assert body["advertiser"]["name"] == "Victoria Cookware"
    assert body["counts"]["campaigns"] == {"total": 2, "enabled": 1, "paused": 1}
    assert body["counts"]["ads"]["total"] == 2 and body["assets"] == {"pixels": 0, "audiences": 1, "videos": 1}
    assert body["totals"]["spend"] == 30 and body["totals"]["ctr"] == 3.0 and len(body["series"]) == 3
    assert any("píxeles" in p for p in body["problems"])  # un módulo roto no tira el panorama


@pytest.mark.asyncio
async def test_structure_merges_metrics_and_filters_by_status(env):
    c, *_ = env
    body = (await c.get("/api/tiktok-ads/structure?level=campaign")).json()
    first = body["items"][0]
    assert first["id"] == "c1" and first["metrics"]["spend"] == 40 and first["metrics"]["ctr"] == 2.0
    assert first["budget"] == 50.0 and first["status"] == "ENABLE"
    assert [i["id"] for i in (await c.get("/api/tiktok-ads/structure?status=DISABLE")).json()["items"]] == ["c2"]
    assert (await c.get("/api/tiktok-ads/structure?level=adgroup")).json()["items"][0]["id"] == "g1"
    assert (await c.get("/api/tiktok-ads/structure?level=bogus")).status_code == 422
    assert (await c.get("/api/tiktok-ads/structure?advertiser_id=999")).status_code == 422  # anunciante ajeno


@pytest.mark.asyncio
async def test_lists_for_audiences_pixels_creatives_and_leads(env):
    c, *_ = env
    aud = (await c.get("/api/tiktok-ads/audiences")).json()
    assert aud["custom"][0]["size"] == 5000 and aud["saved"][0]["targeting"] == ["age"]
    px = (await c.get("/api/tiktok-ads/pixels")).json()
    assert px["pixels"][0]["code"] == "PC123" and px["pixels"][0]["events"] == ["PURCHASE"] and px["custom_conversions"]
    lib = (await c.get("/api/tiktok-ads/creatives/library")).json()
    assert lib["videos"][0]["preview_url"] == "https://cdn/p.jpg" and lib["portfolios"][0]["name"] == "Portfolio"
    assert (await c.get("/api/tiktok-ads/leads/forms")).json()["forms"][0]["id"] == "form1"


@pytest.mark.asyncio
async def test_creative_fatigue_ranks_the_declining_ad_first(env):
    c, *_ = env
    body = (await c.get("/api/tiktok-ads/creatives/performance?days=14")).json()
    first = body["items"][0]
    assert first["ad_id"] == "a1" and first["status"] == "fatigado" and first["ctr_drop"] == 0.5
    assert first["name"] == "Video fatigado" and first["video_id"] == "v1" and first["spend"] == 50
    assert body["summary"] == {"fatigado": 1, "en_riesgo": 0, "estable": 1, "sin_datos": 0}
    assert (await c.get("/api/tiktok-ads/creatives/performance?days=3")).status_code == 422


# --- reportes -----------------------------------------------------------------------------------------------


def _report(**over):
    return {"level": "campaign", "metrics": ["spend", "clicks", "ctr"], "daily": False,
            "start": (TODAY - timedelta(days=6)).isoformat(), "end": TODAY.isoformat(), **over}


@pytest.mark.asyncio
async def test_report_run_has_names_columns_and_recomputed_totals(env):
    c, *_ = env
    body = (await c.post("/api/tiktok-ads/reports/run", json=_report())).json()
    assert [col["key"] for col in body["columns"]] == ["name", "id", "spend", "clicks", "ctr"]
    assert body["rows"][0]["name"] == "Prospecting" and body["rows"][0]["spend"] == 40
    assert body["totals"] == {"spend": 45, "clicks": 210, "ctr": pytest.approx(1.9091, abs=1e-3)}
    daily = (await c.post("/api/tiktok-ads/reports/run", json=_report(level="ad", daily=True))).json()
    assert daily["columns"][2]["key"] == "day" and len(daily["rows"]) == 20
    assert daily["rows"][0]["day"] <= daily["rows"][-1]["day"]
    bad = await c.post("/api/tiktok-ads/reports/run", json=_report(metrics=["spend", "hack"]))
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_report_export_csv_and_xlsx(env):
    c, *_ = env
    csv_resp = await c.post("/api/tiktok-ads/reports/export?format=csv", json=_report())
    text = csv_resp.content.decode("utf-8")
    assert csv_resp.status_code == 200 and text.startswith("﻿Nombre,ID,Gasto,Clics,CTR (%)")
    assert "Prospecting" in text and ".csv" in csv_resp.headers["content-disposition"]
    x = await c.post("/api/tiktok-ads/reports/export?format=xlsx", json=_report())
    ws = load_workbook(io.BytesIO(x.content)).active
    values = [cell.value for row in ws.iter_rows() for cell in row if cell.value is not None]
    assert "Prospecting" in values and 40 in values and ".xlsx" in x.headers["content-disposition"]
    assert zipfile.is_zipfile(io.BytesIO(x.content))


@pytest.mark.asyncio
async def test_saved_reports_crud_and_ownership(env):
    c, _, holder, _ = env
    url = "/api/tiktok-ads/saved-reports"
    definition = {"level": "campaign", "metrics": ["spend", "ctr"], "daily": True, "days": 14}
    created = await c.post(url, json={"name": "Semanal", "is_shared": False, "definition": definition})
    assert created.status_code == 201 and created.json()["can_edit"]
    rid = created.json()["id"]
    assert (await c.post(url, json={"name": "SEMANAL", "definition": definition})).status_code == 409
    holder["user"] = VIEWER  # privado: otro usuario no lo ve
    assert (await c.get(url)).json() == []
    assert (await c.put(f"{url}/{rid}", json={"name": "x", "definition": definition})).status_code == 404
    holder["user"] = MANAGER
    shared = await c.put(f"{url}/{rid}", json={"name": "Semanal", "is_shared": True, "definition": definition})
    assert shared.status_code == 200
    holder["user"] = VIEWER  # compartido: lo ve pero no lo borra
    assert len((await c.get(url)).json()) == 1 and (await c.delete(f"{url}/{rid}")).status_code == 403
    holder["user"] = ADMIN
    assert (await c.delete(f"{url}/{rid}")).status_code == 204 and (await c.delete(f"{url}/{rid}")).status_code == 404
    bad = await c.post(url, json={"name": "m", "definition": {**definition, "metrics": ["nope"]}})
    assert bad.status_code == 422


# --- escritura: confirmación, permiso, bitácora -------------------------------------------------------------


@pytest.mark.asyncio
async def test_pause_campaign_sends_exactly_what_was_confirmed_and_logs_before_state(env):
    c, fake, _, maker = env
    resp = await c.post("/api/tiktok-ads/status/update", json={"advertiser_id": ADV, "level": "campaign", "ids": ["c1"],
                                                                "operation": "DISABLE", "confirm": True})
    assert resp.status_code == 200 and resp.json()["before"][0]["status"] == "ENABLE"
    sent = {"advertiser_id": ADV, "campaign_ids": ["c1"], "operation_status": "DISABLE"}
    assert fake.posted("/campaign/status/update/") == [sent]
    [row] = await log_rows(maker)
    assert (row.action, row.status, row.source, row.user_email) == ("set_status", "ok", "manual", "manager@example.com")
    assert row.target_ids == ["c1"] and row.before_state[0]["status"] == "ENABLE" and row.request == {"operation": "DISABLE"}


@pytest.mark.asyncio
async def test_write_without_confirmation_or_permission_never_reaches_tiktok(env):
    c, fake, holder, maker = env
    body = {"advertiser_id": ADV, "level": "campaign", "ids": ["c1"], "operation": "DISABLE"}
    assert (await c.post("/api/tiktok-ads/status/update", json=body)).status_code == 422
    assert (await c.post("/api/tiktok-ads/status/update", json={**body, "confirm": False})).status_code == 422
    holder["user"] = VIEWER
    assert (await c.post("/api/tiktok-ads/status/update", json={**body, "confirm": True})).status_code == 403
    paths = ("/budget", "/campaigns", "/audiences", "/audiences/delete", "/creatives/upload-url", "/events/test", "/rules/apply")
    for path in paths:
        assert (await c.post(f"/api/tiktok-ads{path}", json={"confirm": True})).status_code in (403, 422)
    assert (await c.post("/api/tiktok-ads/leads/download?advertiser_id=111&page_id=form1")).status_code == 403
    assert (await c.post("/api/tiktok-ads/rules", json={})).status_code == 403
    assert fake.posts == [] and await log_rows(maker) == []


@pytest.mark.asyncio
async def test_unknown_entity_is_404_and_nothing_is_sent(env):
    c, fake, _, _ = env
    resp = await c.post("/api/tiktok-ads/status/update", json={"advertiser_id": ADV, "level": "campaign",
                                                                "ids": ["c1", "nope"], "operation": "DISABLE", "confirm": True})
    assert resp.status_code == 404 and "nope" in resp.json()["detail"] and fake.posts == []


@pytest.mark.asyncio
async def test_budget_change_and_cap_are_enforced_and_logged_as_blocked(env):
    c, fake, _, maker = env
    ok = await c.post("/api/tiktok-ads/budget", json={"advertiser_id": ADV, "level": "campaign", "entity_id": "c1",
                                                       "budget": 80, "confirm": True})
    assert ok.status_code == 200 and ok.json()["before"] == 50.0 and fake.campaigns[0]["budget"] == 80
    blocked = await c.post("/api/tiktok-ads/budget", json={"advertiser_id": ADV, "level": "campaign", "entity_id": "c1",
                                                            "budget": 500, "confirm": True})
    assert blocked.status_code == 422 and "tope" in blocked.json()["detail"]
    assert len(fake.posted("/campaign/update/")) == 1  # el de 500 nunca salió
    assert [r.status for r in await log_rows(maker)] == ["ok", "blocked"]


@pytest.mark.asyncio
async def test_read_only_switch_freezes_every_write(env):
    c, fake, holder, maker = env
    holder["settings"] = {"read_only": True}
    resp = await c.post("/api/tiktok-ads/status/update", json={"advertiser_id": ADV, "level": "campaign", "ids": ["c1"],
                                                                "operation": "DISABLE", "confirm": True})
    assert resp.status_code == 422 and "congeladas" in resp.json()["detail"]
    assert fake.posts == [] and [r.status for r in await log_rows(maker)] == ["blocked"]
    assert (await c.get("/api/tiktok-ads/structure")).status_code == 200  # leer sigue
    assert (await c.get("/api/tiktok-ads/status")).json()["read_only"] is True


@pytest.mark.asyncio
async def test_tiktok_rejection_is_502_and_logged_as_error(env):
    c, fake, _, maker = env
    fake.fail["/campaign/status/update/"] = (40002, "campaign cannot be enabled")
    resp = await c.post("/api/tiktok-ads/status/update", json={"advertiser_id": ADV, "level": "campaign", "ids": ["c2"],
                                                                "operation": "ENABLE", "confirm": True})
    assert resp.status_code == 502 and "cannot be enabled" in resp.json()["detail"]
    [row] = await log_rows(maker)
    assert row.status == "error" and "40002" in row.error


@pytest.mark.asyncio
async def test_create_campaign_is_paused_and_foreign_advertiser_is_rejected(env):
    c, fake, _, maker = env
    resp = await c.post("/api/tiktok-ads/campaigns", json={"advertiser_id": ADV, "name": "Navidad", "objective": "TRAFFIC",
                                                            "budget_mode": "BUDGET_MODE_DAY", "budget": 25, "confirm": True})
    assert resp.status_code == 201 and resp.json()["created"] == {"campaign_id": "c9"} and resp.json()["status"] == "DISABLE"
    assert fake.posted("/campaign/create/")[0]["operation_status"] == "DISABLE"
    other = await c.post("/api/tiktok-ads/campaigns", json={"advertiser_id": "999", "name": "x", "objective": "TRAFFIC",
                                                            "budget": 5, "confirm": True})
    assert other.status_code == 422 and len(fake.posted("/campaign/create/")) == 1
    assert [r.action for r in await log_rows(maker)] == ["create_campaign"]


@pytest.mark.asyncio
async def test_audience_from_customer_list_is_hashed_and_never_logged_in_clear(env):
    c, fake, _, maker = env
    resp = await c.post("/api/tiktok-ads/audiences", json={
        "advertiser_id": ADV, "name": "Clientes BF", "kind": "EMAIL_SHA256", "confirm": True,
        "identifiers": ["Ana@Correo.com", "ana@correo.com", "no-es-correo", "luis@correo.com"]})
    assert resp.status_code == 201 and resp.json()["submitted"] == 2 and resp.json()["rejected"] == 1
    assert [p for p, _ in fake.posts] == ["/dmp/custom_audience/file/upload/", "/dmp/custom_audience/create/"]
    [row] = await log_rows(maker)
    dumped = json.dumps(row.request) + json.dumps(row.before_state)
    assert "correo.com" not in dumped and row.request["submitted"] == 2
    none_valid = await c.post("/api/tiktok-ads/audiences", json={"advertiser_id": ADV, "name": "x", "kind": "EMAIL_SHA256",
                                                                  "identifiers": ["nada", "tampoco"], "confirm": True})
    assert none_valid.status_code == 422 and len(fake.posts) == 2
    assert [r.status for r in await log_rows(maker)] == ["ok", "blocked"]


@pytest.mark.asyncio
async def test_delete_audience_checks_it_exists_first(env):
    c, fake, _, maker = env
    miss = await c.post("/api/tiktok-ads/audiences/delete", json={"advertiser_id": ADV, "ids": ["zzz"], "confirm": True})
    assert miss.status_code == 404 and fake.posts == []
    ok = await c.post("/api/tiktok-ads/audiences/delete", json={"advertiser_id": ADV, "ids": ["aud1"], "confirm": True})
    assert ok.status_code == 200 and fake.posted("/dmp/custom_audience/delete/")[0]["custom_audience_ids"] == ["aud1"]
    [row] = await log_rows(maker)
    assert row.before_state[0]["name"] == "Compradores"


@pytest.mark.asyncio
async def test_creative_uploads_by_url_and_by_file(env):
    c, fake, _, maker = env
    good = {"advertiser_id": ADV, "kind": "video", "confirm": True, "file_name": "a"}
    url = await c.post("/api/tiktok-ads/creatives/upload-url", json={**good, "url": "https://cdn.test/a.mp4"})
    assert url.status_code == 200 and fake.posted("/file/video/ad/upload/")[0]["upload_type"] == "UPLOAD_BY_URL"
    insecure = await c.post("/api/tiktok-ads/creatives/upload-url", json={**good, "url": "http://cdn.test/a.mp4"})
    assert insecure.status_code == 422
    files = {"file": ("pic.png", b"\x89PNG-bytes", "image/png")}
    no_confirm = await c.post("/api/tiktok-ads/creatives/upload-file", files=files, data={"advertiser_id": ADV, "kind": "image"})
    assert no_confirm.status_code == 422
    form = {"advertiser_id": ADV, "kind": "image", "confirm": "true"}
    up = await c.post("/api/tiktok-ads/creatives/upload-file", files=files, data=form)
    assert up.status_code == 200 and fake.posted("/file/image/ad/upload/")[0]["_multipart"] is True
    empty = await c.post("/api/tiktok-ads/creatives/upload-file", files={"file": ("e.png", b"", "image/png")}, data=form)
    assert empty.status_code == 422
    assert [r.action for r in await log_rows(maker)] == ["upload_creative", "upload_creative"]


@pytest.mark.asyncio
async def test_test_event_goes_with_hashed_pii_and_log_keeps_no_pii(env):
    c, fake, _, maker = env
    resp = await c.post("/api/tiktok-ads/events/test", json={
        "advertiser_id": ADV, "pixel_code": "PC123", "test_event_code": "TEST77", "event": "CompletePayment", "value": 25,
        "currency": "usd", "email": "Ana@Correo.com", "phone": "+1 555 010 9999", "confirm": True})
    assert resp.status_code == 200
    [sent] = fake.posted("/event/track/")
    assert sent["test_event_code"] == "TEST77" and sent["data"][0]["properties"] == {"value": 25.0, "currency": "USD"}
    assert "correo" not in json.dumps(sent) and "555" not in json.dumps(sent)
    [row] = await log_rows(maker)
    assert "correo" not in json.dumps(row.request) and row.request["has_email"] is True and row.request["test"] is True
    no_code = await c.post("/api/tiktok-ads/events/test", json={"advertiser_id": ADV, "pixel_code": "PC123", "test_event_code": "",
                                                                 "event": "Search", "confirm": True})
    assert no_code.status_code == 422


@pytest.mark.asyncio
async def test_leads_download_is_csv_neutralized_logged_without_content(env):
    c, _fake, holder, maker = env
    resp = await c.post("/api/tiktok-ads/leads/download?advertiser_id=111&page_id=form1")
    assert resp.status_code == 200 and resp.headers["x-lead-count"] == "2" and resp.headers["cache-control"] == "no-store"
    text = resp.content.decode("utf-8")
    assert "ana@x.com" in text and "'=cmd" in text  # fórmulas neutralizadas
    [row] = await log_rows(maker)
    assert row.action == "download_leads" and row.target_ids == ["form1"] and "ana@x.com" not in json.dumps(row.request)
    holder["settings"] = {"read_only": True}
    assert (await c.post("/api/tiktok-ads/leads/download?advertiser_id=111&page_id=form1")).status_code == 422


@pytest.mark.asyncio
async def test_actions_log_endpoint_lists_newest_first(env):
    c, _, _, _ = env
    for budget in (60, 70):
        await c.post("/api/tiktok-ads/budget", json={"advertiser_id": ADV, "level": "campaign", "entity_id": "c1",
                                                      "budget": budget, "confirm": True})
    rows = (await c.get("/api/tiktok-ads/actions?limit=5")).json()
    assert [r["request"]["budget"] for r in rows] == [70, 60] and rows[0]["user"] == "manager@example.com"
    assert (await c.get("/api/tiktok-ads/actions?limit=500")).status_code == 422


# --- automatización -----------------------------------------------------------------------------------------

PAUSE_RULE = {"name": "Pausar sin conversiones", "level": "campaign", "lookback_days": 3, "min_spend": 20,
              "conditions": [{"metric": "spend", "op": ">=", "value": 20}, {"metric": "conversion", "op": "<=", "value": 0}],
              "action": "pause"}


@pytest.mark.asyncio
async def test_rules_crud_and_unique_names(env):
    c, _, holder, _ = env
    created = await c.post("/api/tiktok-ads/rules", json=PAUSE_RULE)
    assert created.status_code == 201 and created.json()["owner_email"] == "manager@example.com"
    rid = created.json()["id"]
    assert (await c.post("/api/tiktok-ads/rules", json={**PAUSE_RULE, "name": "PAUSAR SIN CONVERSIONES"})).status_code == 409
    assert (await c.put(f"/api/tiktok-ads/rules/{rid}", json={**PAUSE_RULE, "enabled": False})).json()["enabled"] is False
    holder["user"] = VIEWER
    assert len((await c.get("/api/tiktok-ads/rules")).json()) == 1  # verlas es lectura
    assert (await c.delete(f"/api/tiktok-ads/rules/{rid}")).status_code == 403
    holder["user"] = MANAGER
    assert (await c.delete(f"/api/tiktok-ads/rules/{rid}")).status_code == 204
    assert (await c.put(f"/api/tiktok-ads/rules/{rid}", json=PAUSE_RULE)).status_code == 404


@pytest.mark.asyncio
async def test_evaluate_proposes_without_writing(env):
    c, fake, _, maker = env
    await c.post("/api/tiktok-ads/rules", json=PAUSE_RULE)
    await c.post("/api/tiktok-ads/rules", json={**PAUSE_RULE, "name": "Apagada", "enabled": False})
    body = (await c.post("/api/tiktok-ads/rules/evaluate")).json()
    assert body["rules_evaluated"] == 1  # las apagadas no se evalúan
    [p] = body["proposals"]
    assert (p["entity_id"], p["action"], p["from"], p["to"]) == ("c1", "pause", "ENABLE", "DISABLE")  # c2 ya está apagada
    assert fake.posts == [] and await log_rows(maker) == []


@pytest.mark.asyncio
async def test_apply_recomputes_executes_only_what_still_matches_and_logs_as_rule(env):
    c, fake, _, maker = env
    rid = (await c.post("/api/tiktok-ads/rules", json=PAUSE_RULE)).json()["id"]
    items = [{"rule_id": rid, "entity_id": e} for e in ("c1", "c2", "inventada")]
    body = {"advertiser_id": ADV, "confirm": True, "items": items}
    out = (await c.post("/api/tiktok-ads/rules/apply", json=body)).json()
    by = {r["entity_id"]: r for r in out["results"]}
    assert out["applied"] == 1 and by["c1"]["status"] == "applied" and by["c1"]["to"] == "DISABLE"
    assert by["c2"]["status"] == "skipped" and by["inventada"]["status"] == "skipped"  # no cumplen la regla: no se tocan
    sent = {"advertiser_id": ADV, "campaign_ids": ["c1"], "operation_status": "DISABLE"}
    assert fake.posted("/campaign/status/update/") == [sent]
    [row] = await log_rows(maker)
    assert row.source == "rule" and row.action == "set_status"
    again = (await c.post("/api/tiktok-ads/rules/apply", json={**body, "items": items[:1]})).json()
    assert again["applied"] == 0 and again["results"][0]["status"] == "skipped"  # ya está pausada: no repite
    assert len(fake.posted("/campaign/status/update/")) == 1


@pytest.mark.asyncio
async def test_budget_rule_applies_capped_change(env):
    c, fake, _, _ = env
    rule = {"name": "Subir 20%", "level": "campaign", "lookback_days": 3, "min_spend": 1,
            "conditions": [{"metric": "spend", "op": ">=", "value": 30}], "action": "budget_pct", "action_value": 20,
            "max_budget": 55}
    rid = (await c.post("/api/tiktok-ads/rules", json=rule)).json()["id"]
    [p] = (await c.post("/api/tiktok-ads/rules/evaluate")).json()["proposals"]
    assert (p["entity_id"], p["from"], p["to"]) == ("c1", 50.0, 55.0)  # 20 % serían 60: topa en 55
    apply = {"advertiser_id": ADV, "confirm": True, "items": [{"rule_id": rid, "entity_id": "c1"}]}
    out = (await c.post("/api/tiktok-ads/rules/apply", json=apply)).json()
    assert out["applied"] == 1 and fake.posted("/campaign/update/")[0]["budget"] == 55.0


@pytest.mark.asyncio
async def test_apply_reports_failures_per_item_without_stopping(env):
    c, fake, _, maker = env
    rule = {**PAUSE_RULE, "conditions": [{"metric": "spend", "op": ">", "value": 0}], "min_spend": 0}
    rid = (await c.post("/api/tiktok-ads/rules", json=rule)).json()["id"]
    fake.fail["/campaign/status/update/"] = (40002, "boom")
    apply = {"advertiser_id": ADV, "confirm": True, "items": [{"rule_id": rid, "entity_id": "c1"}]}
    out = (await c.post("/api/tiktok-ads/rules/apply", json=apply)).json()
    assert out["applied"] == 0 and out["results"][0]["status"] == "failed" and "boom" in out["results"][0]["message"]
    assert [r.status for r in await log_rows(maker)] == ["error"]
