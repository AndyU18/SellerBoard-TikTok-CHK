"""Actualización manual por plataforma: agrupación, qué se lanza y qué se salta, y el lanzamiento en segundo plano."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from app import sync_manual
from app.sync_jobs import SOURCES
from app.sync_manual import UnknownPlatformError, days_for, expand, plan
from app.sync_manual_api import router
from tests.test_inventory_simulator import maker  # noqa: F401


def test_every_source_belongs_to_exactly_one_platform() -> None:
    grouped = [s for sources in sync_manual.PLATFORMS.values() for s in sources]
    assert sorted(grouped) == sorted(SOURCES)
    assert len(grouped) == len(set(grouped))


def test_expand_follows_sources_order_and_rejects_unknown() -> None:
    assert expand(["walmart"]) == ["walmart", "walmart_insights"]
    assert expand(["walmart", "tiktok_shop"]) == [
        "tiktok_shop",
        "walmart",
        "walmart_insights",
        "tiktok_shop_extra",
        "tiktok_service",
        "tiktok_creator_market",
    ]
    with pytest.raises(UnknownPlatformError):
        expand(["etsy"])


def test_plan_skips_unconfigured_and_running() -> None:
    go, skipped = plan(
        ["redo", "walmart", "tiktok_shop"],
        {"walmart": True, "tiktok_shop": True},
        {"walmart"},
    )
    assert go == ["tiktok_shop"]
    assert skipped == {"redo": "not_configured", "walmart": "already_running"}


def test_split_stages_groups_by_platform_and_defers_dependents() -> None:
    groups, late = sync_manual.split_stages(sync_manual.expand(["walmart", "tiktok_shop", "redo", "simulator"]))
    assert sorted(map(tuple, groups)) == [("tiktok_shop", "tiktok_shop_extra", "tiktok_service", "tiktok_creator_market"), ("walmart", "walmart_insights")]
    assert late == ["redo", "sim_history", "sim_backtest"]


def test_days_for_caps_to_the_source_limit() -> None:
    assert days_for("amazon_sales", 500, 14) == 90
    assert days_for("tiktok_shop", 7, 30) == 7
    assert days_for("walmart", None, 21) == 21


@pytest.fixture
def fake_runs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int, str]]:
    calls: list[tuple[str, int, str]] = []

    async def fake_run(session, source, days, triggered_by="manual"):
        calls.append((source, days, triggered_by))
        return {}

    monkeypatch.setattr(sync_manual, "run_source", fake_run)
    monkeypatch.setattr(sync_manual, "is_configured", lambda s: s != "redo")
    return calls


async def _drain() -> None:
    while sync_manual._tasks:
        await asyncio.gather(*list(sync_manual._tasks))


@pytest.mark.asyncio
async def test_start_runs_configured_sources_in_background(maker, fake_runs) -> None:  # noqa: F811
    out = await sync_manual.start(maker, ["walmart", "redo"], 5)
    assert out["started"] == ["walmart", "walmart_insights"]
    assert out["skipped"] == {"redo": "not_configured"}
    assert out["platforms"] == ["walmart"]
    await _drain()
    assert [c[0] for c in fake_runs] == ["walmart", "walmart_insights"]
    assert all(c[1] == 5 and c[2] == "manual" for c in fake_runs)
    assert not sync_manual._active


@pytest.mark.asyncio
async def test_start_does_not_launch_a_source_already_running(maker, fake_runs) -> None:  # noqa: F811
    sync_manual._active.add("walmart")
    try:
        out = await sync_manual.start(maker, ["walmart"], None)
    finally:
        sync_manual._active.discard("walmart")
    assert out["started"] == ["walmart_insights"]
    assert out["skipped"] == {"walmart": "already_running"}
    await _drain()


@pytest.mark.asyncio
async def test_a_failing_source_does_not_stop_the_rest(maker, monkeypatch) -> None:  # noqa: F811
    calls: list[str] = []

    async def flaky(session, source, days, triggered_by="manual"):
        calls.append(source)
        if source == "walmart":
            raise RuntimeError("boom")
        return {}

    monkeypatch.setattr(sync_manual, "run_source", flaky)
    monkeypatch.setattr(sync_manual, "is_configured", lambda s: True)
    await sync_manual.start(maker, ["walmart"], 3)
    await _drain()
    assert calls == ["walmart", "walmart_insights"]
    assert not sync_manual._active


@pytest.mark.asyncio
async def test_endpoint_validates_body_and_answers_202(
    maker, fake_runs, monkeypatch
) -> None:  # noqa: F811
    monkeypatch.setattr("app.sync_manual_api.SessionLocal", maker)
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        assert (
            await client.post("/api/sync/run", json={"platforms": []})
        ).status_code == 422
        assert (
            await client.post("/api/sync/run", json={"platforms": ["etsy"]})
        ).status_code == 422
        assert (
            await client.post(
                "/api/sync/run", json={"platforms": ["walmart"], "days": 9999}
            )
        ).status_code == 422
        ok = await client.post(
            "/api/sync/run", json={"platforms": ["walmart", "walmart"], "days": 2}
        )
        assert ok.status_code == 202, ok.text
        assert ok.json()["started"] == ["walmart", "walmart_insights"]
    await _drain()
