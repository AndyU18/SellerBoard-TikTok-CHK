"""TikTok orgánico con varias cuentas y dos entornos: claves, archivos de tokens, sincronización y análisis.

Todo sintético y con SQLite en memoria; ninguna prueba toca la red, el .env ni los tokens reales.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import sync_jobs
from app import tiktok_organic_analytics as an
from app.connectors import tiktok_organic as to
from app.db import create_dev_schema, get_session, make_engine
from app.models import SyncRun, TikTokOrganicAccount, TikTokOrganicVideo
from app.tiktok_organic_api import organic_http, organic_settings, router
from app.tiktok_organic_ops import save_snapshot

NOW = 1_800_000_000.0
TODAY = date(2026, 11, 24)
NOW_DT = datetime(2026, 11, 24, tzinfo=UTC)
SCOPES = ",".join(to.REQUIRED_SCOPES)


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _cfg(tmp_path: Path, **over) -> to.TikTokOrganicSettings:
    base = {"client_key": "ck", "client_secret": "cs", "redirect_uri": "https://chk.test/cb",
            "tokens_file": tmp_path / "tokens.json"}
    return to.TikTokOrganicSettings(**{**base, **over})


def _prod(tmp_path: Path) -> to.TikTokOrganicSettings:
    return _cfg(tmp_path, env="production", prod_client_key="pk", prod_client_secret="ps")


def _record(open_id: str, access_expires=NOW + 7200, refresh_expires=NOW + 86400 * 100) -> to.TokenRecord:
    return to.TokenRecord(access_token=f"a-{open_id}", refresh_token=f"r-{open_id}", access_expires_at=access_expires,
                          refresh_expires_at=refresh_expires, open_id=open_id, scope=to.REQUIRED_SCOPES)


def _video(i: int, views: int = 1000) -> dict:
    created = datetime(2026, 11, 10, 15, 0, tzinfo=UTC)
    return {"id": f"v{i}", "title": f"Video {i}", "video_description": f"Video {i} #tag",
            "create_time": int(created.timestamp()), "cover_image_url": "https://cdn/c.jpg",
            "share_url": f"https://tiktok/v{i}", "duration": 20, "width": 1080, "height": 1920,
            "view_count": views, "like_count": 10, "comment_count": 1, "share_count": 1}


class Fake:
    def __init__(self, videos, user, open_id="oid"):
        self._videos, self._user, self.open_id = videos, user, open_id

    def has_scope(self, scope):
        return True

    def user_info(self):
        return self._user

    def iter_videos(self):
        yield from self._videos


def _snap(videos, user, day=TODAY) -> to.OrganicSnapshot:
    return to.OrganicSnapshot(
        account=to.build_account_row(user, day), videos=[to.build_video_row(v) for v in videos],
        metrics=[to.build_metric_row(v, day) for v in videos], problems=[])


# --- entornos y claves -------------------------------------------------------------------------------------


def test_production_uses_prod_keys_and_redirect_sandbox_keeps_the_old_ones(tmp_path):
    common = {"tokens_file": tmp_path / "t.json", "redirect_uri": "https://sandbox.test/cb",
              "sandbox_client_key": "sk", "sandbox_client_secret": "ss",
              "prod_client_key": "pk", "prod_client_secret": "ps", "prod_redirect_uri": "https://prod.test"}
    prod = to.TikTokOrganicSettings(env="production", **common)
    assert (prod.client_key, prod.client_secret, prod.redirect_uri) == ("pk", "ps", "https://prod.test")
    sandbox = to.TikTokOrganicSettings(env="sandbox", **common)
    assert (sandbox.client_key, sandbox.client_secret, sandbox.redirect_uri) == ("sk", "ss", "https://sandbox.test/cb")
    legacy = to.TikTokOrganicSettings(client_key="old", client_secret="oldsecret")  # CLIENT_* viejo sigue valiendo
    assert legacy.client_key == "old"


def test_environment_without_keys_is_not_configured(tmp_path):
    with pytest.raises(ValidationError):
        to.TikTokOrganicSettings(env="production", sandbox_client_key="sk", sandbox_client_secret="ss",
                                 tokens_file=tmp_path / "t.json")
    with pytest.raises(ValidationError):
        to.TikTokOrganicSettings(env="sandbox", tokens_file=tmp_path / "t.json")


def test_authorize_url_asks_for_account_choice(tmp_path):
    url = to.build_authorize_url("st", _cfg(tmp_path))
    assert "disable_auto_auth=1" in url and "client_key=ck" in url


# --- archivos de tokens por cuenta y entorno ---------------------------------------------------------------


def test_account_tokens_path_is_per_environment_and_account(tmp_path):
    assert to.account_tokens_path(_cfg(tmp_path), "abc").name == "tokens.sandbox.abc.json"
    assert to.account_tokens_path(_prod(tmp_path), "abc").name == "tokens.production.abc.json"
    with pytest.raises(to.TikTokOrganicError):
        to.account_tokens_path(_prod(tmp_path), "///")


def test_path_traversal_in_open_id_cannot_escape_the_folder(tmp_path):
    path = to.account_tokens_path(_cfg(tmp_path), "../../etc/passwd")
    assert path.parent == tmp_path and "/" not in path.name and "\\" not in path.name


def test_discover_accounts_keeps_environments_apart(tmp_path):
    sandbox, prod = _cfg(tmp_path), _prod(tmp_path)
    to.TokenStore(tmp_path / "tokens.json").save(_record("legacy-oid"))  # archivo viejo = sandbox
    to.TokenStore(to.account_tokens_path(sandbox, "sb2")).save(_record("sb2"))
    to.TokenStore(to.account_tokens_path(prod, "p1")).save(_record("p1"))
    to.TokenStore(to.account_tokens_path(prod, "p2")).save(_record("p2"))
    assert {f.open_id for f in to.discover_accounts(sandbox)} == {"legacy-oid", "sb2"}
    assert {f.open_id for f in to.discover_accounts(prod)} == {"p1", "p2"}  # sin tokens del sandbox
    found = to.discover_accounts(prod)[0]
    assert found.settings(prod).tokens_file == found.path and found.settings(prod).env == "production"


def test_corrupt_token_file_does_not_break_discovery(tmp_path):
    prod = _prod(tmp_path)
    to.account_tokens_path(prod, "bad").write_text("{no es json", encoding="utf-8")
    assert [f.open_id for f in to.discover_accounts(prod)] == [""]


def test_source_needs_at_least_one_authorized_account(tmp_path, monkeypatch):
    monkeypatch.setenv("TIKTOK_ORGANIC_ENV", "production")
    monkeypatch.setenv("TIKTOK_ORGANIC_PROD_CLIENT_KEY", "pk")
    monkeypatch.setenv("TIKTOK_ORGANIC_PROD_CLIENT_SECRET", "ps")
    monkeypatch.setenv("TIKTOK_ORGANIC_TOKENS_FILE", str(tmp_path / "t.json"))
    assert sync_jobs.is_configured("tiktok_organic") is False
    cfg = to.TikTokOrganicSettings()
    to.TokenStore(to.account_tokens_path(cfg, "p1")).save(_record("p1"))
    assert sync_jobs.is_configured("tiktok_organic") is True
    assert len(sync_jobs.organic_account_settings()) == 1


def test_exchange_code_per_account_never_overwrites_another_account(tmp_path):
    cfg = _cfg(tmp_path)

    def respond(open_id):
        return lambda r: httpx.Response(200, json={
            "access_token": f"a-{open_id}", "refresh_token": f"r-{open_id}", "expires_in": 7200,
            "refresh_expires_in": 15_552_000, "open_id": open_id, "scope": SCOPES})

    for oid in ("acc1", "acc2"):
        http = httpx.Client(transport=httpx.MockTransport(respond(oid)))
        to.exchange_code("code", cfg, http, clock=lambda: NOW, per_account=True)
    assert {p.name for p in tmp_path.glob("tokens*.json")} == {"tokens.sandbox.acc1.json", "tokens.sandbox.acc2.json"}
    assert json.loads((tmp_path / "tokens.sandbox.acc1.json").read_text())["access_token"] == "a-acc1"


# --- una cuenta por clave en la base -----------------------------------------------------------------------


def test_account_key_is_the_lowercase_handle_and_survives_open_id_changes():
    assert to.account_key_of({"username": "@VictoriaCookwareUS", "open_id": "sandbox-id"}) == "victoriacookwareus"
    assert to.account_key_of({"username": "VictoriaCookwareUS", "open_id": "prod-id"}) == "victoriacookwareus"
    assert to.account_key_of({"open_id": "only-id"}) == "only-id" and to.account_key_of({}) == "legacy"


@pytest.mark.asyncio
async def test_two_accounts_are_stored_side_by_side(maker):
    chk = {"username": "creativehomeandkitchen", "open_id": "o1", "follower_count": 100}
    vic = {"username": "victoriacookwareus", "open_id": "o2", "follower_count": 900}
    async with maker() as s:
        await save_snapshot(s, _snap([_video(1)], chk), TODAY, NOW_DT, open_id="o1")
        await save_snapshot(s, _snap([_video(2), _video(3)], vic), TODAY, NOW_DT, open_id="o2")
        again = _snap([_video(2, 2000), _video(3)], {**vic, "follower_count": 950})
        await save_snapshot(s, again, TODAY, NOW_DT, open_id="o2")
        accounts = {(a.account_key, a.snapshot_date): a.follower_count for a in await s.scalars(select(TikTokOrganicAccount))}
        owners = {v.video_id: v.account_key for v in await s.scalars(select(TikTokOrganicVideo))}
    assert accounts == {("creativehomeandkitchen", TODAY): 100, ("victoriacookwareus", TODAY): 950}
    assert owners == {"v1": "creativehomeandkitchen", "v2": "victoriacookwareus", "v3": "victoriacookwareus"}


@pytest.mark.asyncio
async def test_failed_profile_locates_the_account_by_open_id(maker):
    vic = {"username": "victoriacookwareus", "open_id": "o2", "follower_count": 900}
    tomorrow = TODAY + timedelta(days=1)
    no_profile = to.OrganicSnapshot(account=None, videos=[to.build_video_row(_video(4))],
                                    metrics=[to.build_metric_row(_video(4), tomorrow)], problems=["perfil"])
    async with maker() as s:
        await save_snapshot(s, _snap([_video(2)], vic), TODAY, NOW_DT, open_id="o2")
        await save_snapshot(s, no_profile, tomorrow, NOW_DT, open_id="o2")
        known = (await s.get(TikTokOrganicVideo, "v4")).account_key
        stranger = to.OrganicSnapshot(account=None, videos=[to.build_video_row(_video(5))],
                                      metrics=[to.build_metric_row(_video(5), tomorrow)], problems=["perfil"])
        await save_snapshot(s, stranger, tomorrow, NOW_DT, open_id="desconocido")
        unknown = (await s.get(TikTokOrganicVideo, "v5")).account_key
    assert known == "victoriacookwareus" and unknown == "legacy"


# --- sincronización de todas las cuentas -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_source_syncs_every_account_and_isolates_failures(maker, monkeypatch, tmp_path):
    cfgs = [_cfg(tmp_path).model_copy(update={"tokens_file": tmp_path / f"{n}.json"}) for n in ("a", "b", "c")]
    clients = {
        "a.json": Fake([_video(1, 500)], {"username": "CreativeHome", "open_id": "o1", "follower_count": 10}, "o1"),
        "b.json": Fake([_video(2, 900)], {"username": "VictoriaCookwareUS", "open_id": "o2", "follower_count": 50}, "o2"),
        "c.json": to.TikTokOrganicError("reauthorize", "token vencido"),
    }

    def make(cfg):
        client = clients[cfg.tokens_file.name]
        if isinstance(client, Exception):
            raise client
        return client

    monkeypatch.setattr(sync_jobs, "organic_account_settings", lambda: cfgs)
    monkeypatch.setattr(sync_jobs, "TikTokOrganicClient", make)
    async with maker() as s:
        out = await sync_jobs.run_source(s, "tiktok_organic", 14, "manual")
        rows = {r.account_key: r.follower_count for r in await s.scalars(select(TikTokOrganicAccount))}
        owners = {v.video_id: v.account_key for v in await s.scalars(select(TikTokOrganicVideo))}
        run = (await s.scalars(select(SyncRun).where(SyncRun.job_type == "tiktok_organic"))).one()
    assert rows == {"creativehome": 10, "victoriacookwareus": 50}
    assert owners == {"v1": "creativehome", "v2": "victoriacookwareus"}
    assert out["stats"] == {"accounts": 2, "account": 2, "videos": 2, "metrics": 2}
    assert run.status == "partial" and "token vencido" in (run.error or "")


@pytest.mark.asyncio
async def test_run_source_fails_when_every_account_fails_or_none_is_authorized(maker, monkeypatch, tmp_path):
    def boom(cfg):
        raise to.TikTokOrganicError("reauthorize", "vencido")

    monkeypatch.setattr(sync_jobs, "organic_account_settings", lambda: [_cfg(tmp_path)])
    monkeypatch.setattr(sync_jobs, "TikTokOrganicClient", boom)
    async with maker() as s:
        with pytest.raises(to.TikTokOrganicError, match="vencido"):
            await sync_jobs.run_tiktok_organic(s, 14)
    monkeypatch.setattr(sync_jobs, "organic_account_settings", list)
    async with maker() as s:
        with pytest.raises(to.TikTokOrganicError, match="ninguna cuenta"):
            await sync_jobs.run_tiktok_organic(s, 14)


# --- análisis por cuenta -----------------------------------------------------------------------------------


async def _seed_two(maker):
    chk = {"username": "creativehomeandkitchen", "open_id": "o1", "follower_count": 100}
    vic = {"username": "victoriacookwareus", "open_id": "o2", "follower_count": 900}
    async with maker() as s:
        for i in range(1, 4):
            day = TODAY - timedelta(days=3 - i)
            await save_snapshot(s, _snap([_video(1, 100 * i)], chk, day), TODAY, NOW_DT, open_id="o1")
            grown = {**vic, "follower_count": 900 + 10 * i}
            await save_snapshot(s, _snap([_video(2, 500 * i), _video(3, 50)], grown, day), TODAY, NOW_DT, open_id="o2")


@pytest.mark.asyncio
async def test_analytics_default_to_the_account_with_most_followers_and_can_switch(maker):
    await _seed_two(maker)
    async with maker() as s:
        accounts = await an.list_accounts(s)
        assert [a["account_key"] for a in accounts] == ["victoriacookwareus", "creativehomeandkitchen"]
        assert accounts[0]["videos_tracked"] == 2 and accounts[0]["followers"] == 930
        default = await an.overview(s, today=TODAY)
        other = await an.overview(s, today=TODAY, account_key="@CreativeHomeAndKitchen")
        vids = await an.videos_list(s, today=TODAY, account_key="creativehomeandkitchen")
        perf = await an.performance(s, today=TODAY, account_key="victoriacookwareus")
    assert default["account_key"] == "victoriacookwareus" and default["followers"] == 930
    assert default["videos_tracked"] == 2
    assert other["account"]["username"] == "creativehomeandkitchen" and other["videos_tracked"] == 1
    assert [i["video_id"] for i in vids["items"]] == ["v1"]
    assert {t["video_id"] for t in perf["top_videos"]} == {"v2", "v3"}
    assert perf["followers_series"][-1]["followers"] == 930


# --- API ---------------------------------------------------------------------------------------------------


def _app(maker, cfg, handler=None) -> FastAPI:
    async def override():
        async with maker() as s:
            yield s

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_session] = override
    app.dependency_overrides[organic_settings] = lambda: cfg
    app.dependency_overrides[organic_http] = lambda: httpx.Client(
        transport=httpx.MockTransport(handler or (lambda r: httpx.Response(500))))
    return app


def _web(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_status_lists_each_account_with_username_and_no_secrets(maker, tmp_path):
    await _seed_two(maker)
    cfg = _cfg(tmp_path)
    for oid in ("o1", "o2", "o3"):  # o3: autorizada, aún sin datos
        to.TokenStore(to.account_tokens_path(cfg, oid)).save(_record(oid))
    async with _web(_app(maker, cfg)) as c:
        body = (await c.get("/api/tiktok-organic/status")).json()
        listing = (await c.get("/api/tiktok-organic/accounts")).json()
    by_id = {a["open_id"]: a for a in body["accounts"]}
    assert body["env"] == "sandbox" and body["connected"] is True and len(by_id) == 3
    assert by_id["o2"]["username"] == "victoriacookwareus" and by_id["o2"]["followers"] == 930
    assert by_id["o3"]["username"] is None and by_id["o3"]["connected"] is True
    assert [a["username"] for a in listing] == ["victoriacookwareus", "creativehomeandkitchen"]
    dumped = json.dumps(body, default=str)
    for secret in ("a-o1", "r-o1", "a-o2", "tokens.sandbox"):
        assert secret not in dumped


@pytest.mark.asyncio
async def test_status_flags_accounts_that_need_attention(maker, tmp_path):
    cfg = _cfg(tmp_path)
    to.TokenStore(to.account_tokens_path(cfg, "old")).save(_record("old", access_expires=1.0, refresh_expires=2.0))
    to.account_tokens_path(cfg, "bad").write_text("{roto", encoding="utf-8")
    async with _web(_app(maker, cfg)) as c:
        body = (await c.get("/api/tiktok-organic/status")).json()
    steps = " ".join(body["pending_steps"])
    assert body["connected"] is False and body["needs_reauthorization"] is True
    assert "venció" in steps and "dañado" in steps


@pytest.mark.asyncio
async def test_disconnect_removes_only_the_chosen_account(maker, tmp_path):
    cfg = _cfg(tmp_path)
    keep, drop = to.account_tokens_path(cfg, "o1"), to.account_tokens_path(cfg, "o2")
    to.TokenStore(keep).save(_record("o1"))
    to.TokenStore(drop).save(_record("o2"))
    async with _web(_app(maker, cfg)) as c:
        assert (await c.post("/api/tiktok-organic/disconnect")).status_code == 422  # exige open_id
        assert (await c.post("/api/tiktok-organic/disconnect?open_id=o2")).json()["had_tokens"] is True
        # un open_id que no es de ninguna cuenta autorizada no toca nada (ni siquiera una ruta)
        assert (await c.post("/api/tiktok-organic/disconnect?open_id=../../x")).json()["had_tokens"] is False
    assert keep.exists() and not drop.exists()


@pytest.mark.asyncio
async def test_connect_a_second_account_keeps_the_first(maker, tmp_path):
    cfg = _cfg(tmp_path)
    to.TokenStore(to.account_tokens_path(cfg, "first")).save(_record("first"))
    payload = {"access_token": "a2", "refresh_token": "r2", "expires_in": 7200, "refresh_expires_in": 15_552_000,
               "open_id": "second", "scope": SCOPES}
    async with _web(_app(maker, cfg, lambda r: httpx.Response(200, json=payload))) as c:
        state = (await c.get("/api/tiktok-organic/authorize-url")).json()["state"]
        assert (await c.post("/api/tiktok-organic/connect", json={"code": "abc", "state": state})).status_code == 200
        body = (await c.get("/api/tiktok-organic/status")).json()
    assert {a["open_id"] for a in body["accounts"]} == {"first", "second"}


@pytest.mark.asyncio
async def test_read_endpoints_accept_an_account(maker, tmp_path):
    await _seed_two(maker)
    async with _web(_app(maker, _cfg(tmp_path))) as c:
        a = (await c.get("/api/tiktok-organic/overview?account=creativehomeandkitchen")).json()
        b = (await c.get("/api/tiktok-organic/overview")).json()
        for name in ("videos", "performance", "posting-times", "hashtags", "vs-shop"):
            assert (await c.get(f"/api/tiktok-organic/{name}?account=victoriacookwareus")).status_code == 200, name
        too_long = await c.get("/api/tiktok-organic/overview?account=" + "x" * 81)
    assert a["account_key"] == "creativehomeandkitchen" and b["account_key"] == "victoriacookwareus"
    assert too_long.status_code == 422
