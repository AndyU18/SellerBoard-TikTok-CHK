"""Retorno por creador: comisión y muestras contra ventas, embudo de videos y alertas con volumen (sintético)."""

from datetime import UTC, date, datetime

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.creator_return as mod
from app.creator_return import build_creator_return, creator_return_report
from app.creator_return_api import router
from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, VideoPerformance


def _m(name, sales=1000.0, commission=100.0, samples=0.0, profit=300.0, orders=6):
    return {
        "key": name,
        "creator": name,
        "orders": orders,
        "units": orders,
        "sales": sales,
        "commission": commission,
        "sample_cost": samples,
        "profit": profit,
    }


def _v(name, views, ctr, orders, gmv=0.0):
    return {"username": name, "views": views, "ctr": ctr, "orders": orders, "gmv": gmv}


def _by(out):
    return {r["creator"]: r for r in out["creators"]}


def test_money_metrics():
    out = build_creator_return(
        [_m("ana", sales=2000, commission=150, samples=50, profit=400)], []
    )
    a = _by(out)["ana"]
    assert a["commission_rate"] == 0.075 and a["sales_per_dollar"] == 13.33
    assert a["roi"] == 2.0  # 400 de utilidad / (150 comisión + 50 muestras)
    s = out["summary"]
    assert (
        s["sales"] == 2000
        and s["commission"] == 150
        and s["roi"] == 2.0
        and s["profitable"] == 1
    )


def test_funnel_metrics_cap_ctr_and_merge_case_insensitive():
    videos = [
        _v("Ana", 1000, 0.05, 2, 80.0),
        _v("ana", 3000, 0.10, 4, 120.0),
        _v("ruido", 500, 7.0, 0),
    ]  # CTR imposible
    out = build_creator_return([_m("ANA")], videos)
    by = _by(out)
    a = by["ANA"]
    assert a["videos"] == 2 and a["views"] == 4000 and a["clicks"] == 350  # 50 + 300
    assert (
        a["ctr"] == 0.0875
        and a["video_orders"] == 6
        and a["click_to_order"] == round(6 / 350, 4)
    )
    assert a["gmv_per_1k_views"] == 50.0 and a["video_gmv"] == 200.0
    assert by["ruido"]["clicks"] == 500  # acotado a 1
    assert out["summary"]["videos"] == 3 and out["summary"]["views"] == 4500


def test_creator_without_money_or_videos_is_not_invented():
    out = build_creator_return(
        [],
        [_v("solo_video", 2000, 0.03, 1), _v("", 100, 0.1, 1), _v(None, 100, 0.1, 1)],
    )
    assert [r["creator"] for r in out["creators"]] == ["solo_video"]
    assert out["summary"]["paid_creators"] == 0 and out["summary"]["roi"] is None


def _world():
    ok = [_m(n, profit=300) for n in ("m1", "m2", "m3")]
    videos = [_v(n, 10000, 0.04, 10) for n in ("m1", "m2", "m3")]
    videos += [
        _v("low_ctr", 10000, 0.01, 3),
        _v("dead", 8000, 0.04, 0),
        _v("shy", 4000, 0.05, 0),
        _v("s", 6000, 0.04, 3),
    ]
    money = [
        *ok,
        _m("low_ctr"),
        _m("dead"),
        _m("shy"),
        _m("pricey", commission=300),  # 30 % contra ~11 % del conjunto
        _m("bleeds", orders=4, profit=-50),
        _m("s", commission=50, profit=200),
        _m(
            "tiny", orders=2, commission=500, profit=-90
        ),  # poco volumen: sin alertas de gasto ni pérdida
    ]
    return money, videos


def test_flags_use_medians_and_need_volume():
    money, videos = _world()
    by = _by(build_creator_return(money, videos))
    assert by["m1"]["flags"] == []
    assert by["low_ctr"]["flags"] == ["low_ctr"]
    assert by["dead"]["flags"] == ["no_conversion"]  # alcance sin una sola orden
    assert by["shy"]["flags"] == [
        "low_conversion"
    ]  # 4.000 vistas: no entra al CTR, sí tiene clics sin compra
    assert by["pricey"]["flags"] == ["expensive"]
    assert by["bleeds"]["flags"] == ["loses_money"]
    assert by["s"]["flags"] == ["scale"]  # rinde lo pagado con poco alcance
    assert by["tiny"]["flags"] == []  # 2 órdenes: no se señala


def test_no_median_flags_without_enough_creators_with_volume():
    out = build_creator_return(
        [_m("a")], [_v("a", 100, 0.001, 0)]
    )  # 100 vistas: nada que comparar
    assert _by(out)["a"]["flags"] == []
    assert (
        out["summary"]["median_ctr"] is None
        and out["summary"]["median_click_to_order"] is None
    )


def test_sample_only_creator_loses_what_the_sample_cost():
    out = build_creator_return(
        [_m("muestra", sales=0, commission=0, samples=40, profit=-40, orders=0)], []
    )
    r = _by(out)["muestra"]
    assert (
        r["roi"] == -1.0
        and r["commission_rate"] is None
        and r["sales_per_dollar"] is None
    )
    assert out["summary"]["paid_creators"] == 0  # sin comisión no se le pagó a nadie


def test_summary_concentration_and_flagged():
    money, videos = _world()
    out = build_creator_return(money, videos)
    s = out["summary"]
    commissions = sorted((m["commission"] for m in money), reverse=True)
    assert s["top5_commission_share"] == round(
        sum(commissions[:5]) / sum(commissions), 4
    )
    assert (
        s["flagged"] == sum(1 for r in out["creators"] if r["flags"])
        and s["flagged"] >= 6
    )
    assert s["losing"] == 1 and s["median_ctr"] == 0.04


def test_empty():
    out = build_creator_return([], [])
    assert (
        out["creators"] == []
        and out["summary"]["sales"] == 0
        and out["summary"]["ctr"] is None
    )


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tt = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        s.add(tt)
        await s.flush()

        def video(vid, user, day, views, ctr, orders):
            return VideoPerformance(
                account_id=tt.id,
                video_id=vid,
                username=user,
                posted_at=day,
                views=views,
                click_through_rate=ctr,
                orders=orders,
                gmv=orders * 25,
                units=orders,
            )

        s.add_all(
            [
                video("v1", "ana", datetime(2026, 12, 1, tzinfo=UTC), 1000, 0.05, 2),
                video(
                    "v2", "ana", datetime(2026, 10, 1, tzinfo=UTC), 2000, 0.05, 1
                ),  # fuera del rango
                video("v3", "beto", None, 500, 0.02, 0),  # sin fecha: siempre cuenta
            ]
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_joins_profit_and_videos_and_filters_by_date(maker, monkeypatch):
    async def fake_profit(session, **kw):
        assert kw["level"] == "creator" and kw["limit"] >= 1000
        return {
            "rows": [_m("ana", sales=500, commission=40, profit=120)],
            "summary": {"affiliate_sales": 500.0, "affiliate_share_of_sales": 0.5},
        }

    monkeypatch.setattr(mod, "creator_profit_report", fake_profit)
    async with maker() as s:
        full = await creator_return_report(s)
        dec = await creator_return_report(s, start=date(2026, 11, 1))
        small = await creator_return_report(s, limit=1)
    assert _by(full)["ana"]["videos"] == 2 and _by(full)["ana"]["views"] == 3000
    assert _by(dec)["ana"]["videos"] == 1 and _by(dec)["beto"]["views"] == 500
    assert len(small["creators"]) == 1
    assert (
        full["summary"]["affiliate_sales"] == 500.0
        and full["summary"]["affiliate_share_of_sales"] == 0.5
    )


@pytest.mark.asyncio
async def test_endpoint(maker, monkeypatch):
    async def fake_profit(session, **kw):
        return {
            "rows": [],
            "summary": {"affiliate_sales": 0.0, "affiliate_share_of_sales": None},
        }

    monkeypatch.setattr(mod, "creator_profit_report", fake_profit)
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        ok = await c.get("/api/creator-return", params={"start": "2026-11-01"})
        bad = await c.get("/api/creator-return", params={"limit": 0})
    assert ok.status_code == 200 and ok.json()["summary"]["videos"] == 2
    assert bad.status_code == 422
