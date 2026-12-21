"""Elasticidad de precio: el modelo recupera una pendiente conocida y no inventa señal donde no la hay (sintético)."""

import math
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, OrderSnapshot
from app.price_elasticity import (
    SaleUnit,
    build_price_elasticity,
    build_weekly,
    complete_weeks,
    fit_pooled,
    fit_sku,
    ols,
    price_elasticity_report,
    week_start,
)
from app.price_elasticity_api import router

MON = date(2026, 9, 7)  # lunes
SLOPE = 0.02  # +2 % de unidades por punto de descuento
PTS = [
    0,
    10,
    20,
    0,
    10,
    20,
    5,
    15,
    25,
    0,
]  # puntos de descuento del vendedor por semana


def _units(sku, base, pts_by_week, *, list_price=100.0, platform=0.0, slope=SLOPE):
    out = []
    for i, pts in enumerate(pts_by_week):
        day = MON + timedelta(days=7 * i)
        n = round(base * math.exp(slope * pts))
        out += [
            SaleUnit(
                day, sku, list_price - pts - platform, list_price, float(pts), platform
            )
            for _ in range(n)
        ]
    return out


def _flat(sku, n, weeks):
    """Catálogo estable: el resto del mercado que sirve de control."""
    return [
        SaleUnit(MON + timedelta(days=7 * i), sku, 100.0, 100.0, 0.0, 0.0)
        for i in range(weeks)
        for _ in range(n)
    ]


FIRST, LAST = MON, MON + timedelta(days=7 * len(PTS) - 1)


def _weekly(units):
    return build_weekly(units, FIRST, LAST)


def test_ols_recovers_line_and_rejects_singular():
    xs = [[float(i)] for i in range(10)]
    ys = [2 + 3 * i + (0.01 if i % 2 else -0.01) for i in range(10)]
    fit = ols(xs, ys)
    assert (
        fit is not None
        and abs(fit["beta"][0] - 3) < 0.01
        and fit["r2"] > 0.999
        and abs(fit["t"][0]) > 100
    )
    assert (
        ols([[1.0], [1.0], [1.0]], [1.0, 2.0, 3.0]) is None
    )  # sin variación: singular con la constante
    assert ols([[1.0]], [1.0]) is None  # sin grados de libertad


def test_complete_weeks_drop_partial_edges():
    # miércoles 9/9 a martes 9/29: solo caben enteras las semanas del 14 y del 21
    weeks = complete_weeks(date(2026, 9, 9), date(2026, 9, 29))
    assert weeks == [date(2026, 9, 14), date(2026, 9, 21)] and all(
        w.weekday() == 0 for w in weeks
    )
    assert week_start(date(2026, 9, 13)) == MON  # domingo
    assert complete_weeks(MON, MON + timedelta(days=5)) == []


def test_weekly_excludes_partial_weeks_gifts_and_uses_rest_of_catalog():
    units = _units("A", 10, [10], slope=0) + _flat("B", 40, 1)
    units.append(
        SaleUnit(FIRST - timedelta(days=3), "A", 90, 100, 10, 0)
    )  # semana incompleta: fuera
    units.append(
        SaleUnit(FIRST, "A", 2.0, 100.0, 98.0, 0.0)
    )  # regalo (precio propio 2 %): fuera
    units.append(
        SaleUnit(FIRST, "A", 0.01, 100.0, 0.0, 99.99)
    )  # subsidio total de la plataforma: sí cuenta
    w = build_weekly(units, FIRST, FIRST + timedelta(days=6))["A"][0]
    assert w["units"] == 11
    assert round(w["seller_pts"], 4) == round(100 * 100 / 1100, 4)
    assert round(w["platform_pts"], 4) == round(100 * 99.99 / 1100, 4)
    assert round(w["y"], 4) == round(
        math.log(12 / 41), 4
    )  # el resto del catálogo son las 40 de B


def test_sku_recovers_known_slope_and_decides_with_cost():
    units = _units("A", 20, PTS) + _flat("B", 100, len(PTS))
    weeks = _weekly(units)["A"]
    fit = fit_sku(weeks, cost=30.0, fee_rate=0.0)
    assert fit["status"] == "ok" and fit["effect"] == "responds"
    assert 0.017 < fit["uplift_per_point"] < 0.023 and fit["t"] > 5
    assert fit["elasticity"] < -1  # elástico: vender más compensa el precio
    assert 0.015 < fit["breakeven"] < 0.02 and fit["decision"] == "pays"
    # mismo efecto pero margen delgado: cada punto cuesta demasiado
    assert fit_sku(weeks, cost=80.0, fee_rate=0.0)["decision"] == "loses"
    assert fit_sku(weeks, cost=None, fee_rate=0.0)["decision"] == "no_cost"


def test_inverse_and_no_response():
    inverse = _weekly(_units("A", 40, PTS, slope=-SLOPE) + _flat("B", 100, len(PTS)))[
        "A"
    ]
    assert fit_sku(inverse, 30.0, 0.0)["effect"] == "inverse"
    noise = [
        20,
        21,
        20,
        20,
        21,
        20,
        21,
        20,
        21,
        20,
    ]  # unidades sin relación con el descuento
    units = []
    for i, (pts, n) in enumerate(zip(PTS, noise, strict=True)):
        day = MON + timedelta(days=7 * i)
        units += [
            SaleUnit(day, "A", 100.0 - pts, 100.0, float(pts), 0.0) for _ in range(n)
        ]
    flat = fit_sku(_weekly(units + _flat("B", 100, len(PTS)))["A"], 30.0, 0.0)
    assert flat["effect"] == "no_response" and flat["decision"] is None


def test_insufficient_reasons():
    few_weeks = _weekly(_units("A", 20, PTS[:3]) + _flat("B", 100, 3))
    assert fit_sku(few_weeks["A"], 30, 0)["reason"] == "few_weeks"
    tiny = _weekly(_units("A", 1, [0, 10, 20, 0, 10, 20], slope=0) + _flat("B", 100, 6))
    assert fit_sku(tiny["A"], 30, 0)["reason"] == "few_units"
    steady = _weekly(_units("A", 20, [10] * 8) + _flat("B", 100, 8))
    out = fit_sku(steady["A"], 30, 0)
    assert out["reason"] == "no_variation"
    assert (
        out["status"] == "insufficient"
        and out["uplift_per_point"] is None
        and out["effect"] is None
    )


def test_platform_discount_is_controlled_not_attributed():
    # las unidades suben con el subsidio de la plataforma, no con tu descuento: tu pendiente no debe salir fuerte
    units = []
    own = [0, 10, 20, 0, 10, 20, 0, 10, 20, 0]
    plat = [0, 0, 0, 30, 30, 30, 15, 15, 15, 0]
    for i, (o, p) in enumerate(zip(own, plat, strict=True)):
        day = MON + timedelta(days=7 * i)
        n = round(20 * math.exp(0.03 * p))
        units += [
            SaleUnit(day, "A", 100.0 - o - p, 100.0, float(o), float(p))
            for _ in range(n)
        ]
    fit = fit_sku(_weekly(units + _flat("B", 100, len(PTS)))["A"], 30.0, 0.0)
    assert abs(fit["uplift_per_point"]) < 0.01


def test_pooled_uses_every_sku_and_builds_a_rising_curve():
    units = (
        _units("A", 20, PTS) + _units("C", 40, PTS[::-1]) + _flat("B", 100, len(PTS))
    )
    pooled = fit_pooled(_weekly(units))
    assert pooled["skus"] >= 2 and pooled["observations"] >= 20
    assert pooled["reliable"] and 0.017 < pooled["uplift_per_point"] < 0.023
    idx = [c["index"] for c in pooled["curve"] if c["index"] is not None]
    assert (
        idx[0] < 1 < idx[-1] and len(idx) >= 3
    )  # más descuento, más unidades relativas
    assert pooled["curve"][0]["lo"] == 0 and pooled["curve"][-1]["hi"] is None


def test_build_orders_rows_and_summary():
    units = (
        _units("A", 20, PTS)
        + _units("D", 20, PTS, slope=0.0)
        + _flat("B", 100, len(PTS))
    )
    out = build_price_elasticity(
        units, {"A": "Producto A"}, {"A": 30.0, "B": 10.0, "D": None}, FIRST, LAST, 0.0
    )
    by = {r["sku"]: r for r in out["skus"]}
    assert by["A"]["name"] == "Producto A" and by["A"]["effect"] == "responds"
    assert out["skus"][0]["sku"] == "A"  # lo que responde va primero
    s = out["summary"]
    assert (
        s["weeks"] == len(PTS)
        and s["responds"] >= 1
        and s["pays"] == 1
        and s["fee_rate"] == 0.0
    )
    assert s["measured"] >= 2


def test_empty():
    out = build_price_elasticity([], {}, {}, FIRST, LAST)
    assert (
        out["skus"] == []
        and out["pooled"]["uplift_per_point"] is None
        and out["summary"]["measured"] == 0
    )
    assert out["pooled"]["curve"][0]["index"] is None


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tt = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        wm = Account(channel_code="walmart", name="walmart_us")
        s.add_all([tt, wm])
        await s.flush()

        def order(acc, ext, day, items, status="DELIVERED", sample=False):
            return OrderSnapshot(
                account_id=acc.id,
                external_order_id=ext,
                order_date=day,
                ordered_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
                status=status,
                is_sample=sample,
                items=items,
                total_amount=0,
                tax=0,
            )

        def line(sku, pts, platform=0):
            return {
                "seller_sku": sku,
                "sale_price": 100.0 - pts - platform,
                "original_price": 100.0,
                "seller_discount": pts,
                "platform_discount": platform,
            }

        rows = []
        for i, pts in enumerate(PTS):
            day = MON + timedelta(days=7 * i)
            rows.append(
                order(
                    tt,
                    f"a{i}",
                    day,
                    [line("A", pts) for _ in range(round(20 * math.exp(SLOPE * pts)))],
                )
            )
            rows.append(order(tt, f"b{i}", day, [line("B", 0) for _ in range(100)]))
        rows.append(
            order(tt, "x1", MON, [line("A", 0)] * 50, status="CANCELLED")
        )  # no es venta
        rows.append(order(tt, "x2", MON, [line("A", 0)] * 50, sample=True))  # muestra
        rows.append(order(wm, "w1", MON, [line("A", 0)] * 50))  # otro canal
        s.add_all(rows)
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await price_elasticity_report(s, start=FIRST, end=LAST)
    by = {r["sku"]: r for r in out["skus"]}
    assert (
        by["A"]["effect"] == "responds" and 0.017 < by["A"]["uplift_per_point"] < 0.023
    )
    assert (
        by["A"]["cost"] is None and by["A"]["decision"] == "no_cost"
    )  # sin costo cargado no se decide
    assert by["A"]["units"] == sum(
        round(20 * math.exp(SLOPE * p)) for p in PTS
    )  # cancelada, muestra y Walmart fuera
    async with maker() as s:
        none = await price_elasticity_report(s, start=FIRST, end=LAST, account="otra")
    assert none["skus"] == []


@pytest.mark.asyncio
async def test_endpoint(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        ok = await c.get(
            "/api/price-elasticity",
            params={
                "start": FIRST.isoformat(),
                "end": LAST.isoformat(),
                "fee_rate": 0.1,
            },
        )
        bad = await c.get("/api/price-elasticity", params={"fee_rate": 1.5})
    assert (
        ok.status_code == 200
        and ok.json()["summary"]["fee_rate"] == 0.1
        and ok.json()["pooled"]["skus"] >= 1
    )
    assert bad.status_code == 422
