"""Efecto de promociones y cupones de TikTok: utilidad antes/durante, control del catálogo y cupones (sintético)."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import (
    Account,
    OrderLine,
    Product,
    SalesOrder,
    TikTokShopCoupon,
    TikTokShopPromotion,
)
from app.promo_effect import build_promo_effect, promo_effect_report
from app.promo_effect_api import router

TODAY = date(2026, 12, 18)
START = date(2026, 10, 1)  # primer día con ventas
BEGIN = date(2026, 11, 20)
END = date(2026, 12, 10)  # 21 días: ventana antes = 30 oct → 19 nov


def _days(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def _lines(pid, spans):
    """spans: [(desde, hasta, unidades/día, utilidad por unidad antes de descuento, descuento por unidad)]."""
    out = []
    for a, b, units, unit_profit, promo_per_unit in spans:
        for d in _days(a, b):
            out.append(
                {
                    "day": d,
                    "pid": pid,
                    "units": units,
                    "gross": units * (unit_profit + promo_per_unit + 20),
                    "promo": units * promo_per_unit,
                    "cost": units * 20,  # costos fuera del descuento
                }
            )
    return out


def _promo(pid_set, pid="a1", begin=BEGIN, end=END, kind="FIXED_PRICE"):
    return {
        "id": pid,
        "title": f"promo {pid}",
        "type": kind,
        "status": "EXPIRED",
        "begin": begin,
        "end": end,
        "pids": pid_set,
        "product_count": len(pid_set) if pid_set else 0,
    }


def _flat(pid, units=2, unit_profit=10, promo=0):
    return _lines(pid, [(START, TODAY, units, unit_profit, promo)])


def _one(promos, lines, coupons=None):
    out = build_promo_effect(promos, lines, coupons or [], today=TODAY)
    return out, {r["id"]: r for r in out["promotions"]}


def test_paid_off_when_sales_and_profit_rise_above_control():
    lines = (
        _lines(
            1, [(START, BEGIN - timedelta(days=1), 1, 10, 0), (BEGIN, TODAY, 3, 6, 4)]
        )
        + _flat(2)  # control plano
    )
    out, rows = _one([_promo({1})], lines)
    r = rows["a1"]
    assert r["verdict"] == "paid_off" and r["days"] == 21
    assert r["lift"] == 2.0 and r["baseline_lift"] == 0.0 and r["net_lift"] == 2.0
    assert r["profit_before"] == 210.0 and r["profit_during"] == 378.0
    assert r["incremental_profit"] == 168.0
    assert r["discount_given"] == 21 * 12.0 and r["discount_rate"] > 0
    assert (
        out["summary"]["paid_off"] == 1
        and out["summary"]["incremental_profit"] == 168.0
    )


def test_gave_away_when_units_rise_but_profit_falls():
    lines = _lines(
        1, [(START, BEGIN - timedelta(days=1), 2, 10, 0), (BEGIN, TODAY, 3, 3, 7)]
    ) + _flat(2)
    out, rows = _one([_promo({1})], lines)
    r = rows["a1"]
    assert r["verdict"] == "gave_away" and r["lift"] == 0.5
    assert r["incremental_profit"] < 0
    assert out["summary"]["gave_away"] == 1
    assert out["summary"]["given_away_total"] == -r["incremental_profit"]


def test_seasonal_growth_is_not_credited_to_the_promotion():
    """Toda la tienda duplica ventas en esos días: la promo no se lleva ese crédito."""
    grow = (START, BEGIN - timedelta(days=1), 2, 10, 0), (BEGIN, TODAY, 4, 10, 0)
    lines = _lines(1, list(grow)) + _lines(2, list(grow))
    _, rows = _one([_promo({1})], lines)
    r = rows["a1"]
    assert r["lift"] == 1.0 and r["baseline_lift"] == 1.0 and r["net_lift"] == 0.0
    assert r["incremental_profit"] == 0.0 and r["verdict"] == "neutral"


def test_shop_wide_promotion_has_no_control():
    lines = _lines(
        1, [(START, BEGIN - timedelta(days=1), 2, 10, 0), (BEGIN, TODAY, 2, 10, 0)]
    )
    _, rows = _one([_promo(None)], lines)
    r = rows["a1"]
    assert (
        r["scope"] == "shop"
        and r["baseline_lift"] is None
        and r["verdict"] == "neutral"
    )


def test_insufficient_reasons():
    lines = _flat(1)
    promos = [
        _promo({1}, "future", date(2027, 1, 5), date(2027, 1, 20)),
        _promo({1}, "short", TODAY - timedelta(days=1), None),
        _promo(
            {1}, "nohist", START + timedelta(days=5), END
        ),  # el "antes" cae antes de la primera venta
        _promo({9}, "nosales"),  # producto sin ventas
        {**_promo({1}, "nodates"), "begin": None, "end": None},
    ]
    out, rows = _one(promos, lines)
    assert {k: v["reason"] for k, v in rows.items()} == {
        "future": "not_started",
        "short": "too_short",
        "nohist": "no_history",
        "nosales": "low_volume",
        "nodates": "no_dates",
    }
    assert all(r["verdict"] == "insufficient" for r in rows.values())
    assert out["summary"]["judged"] == 0 and out["summary"]["incremental_profit"] == 0


def test_long_running_promo_uses_first_30_days_and_ongoing_end():
    lines = _flat(1)
    _, rows = _one([_promo({1}, "long", date(2026, 11, 1), None)], lines)
    assert rows["long"]["days"] == 30 and rows["long"]["verdict"] != "insufficient"


def test_overlaps_count_only_shared_products():
    lines = _flat(1) + _flat(2)
    promos = [
        _promo({1}, "p1"),
        _promo({1, 2}, "p2"),
        _promo({2}, "p3", date(2026, 12, 11), TODAY),
    ]
    _, rows = _one(promos, lines)
    assert (
        rows["p1"]["overlaps"] == 1
    )  # p2 comparte el producto 1; p3 ni coincide en fechas
    assert rows["p2"]["overlaps"] == 1
    assert rows["p3"]["overlaps"] == 0


def test_overlapping_or_clipped_promos_are_not_reliable_and_not_summed():
    lines = _lines(
        1, [(START, BEGIN - timedelta(days=1), 1, 10, 0), (BEGIN, TODAY, 3, 6, 4)]
    ) + _flat(2)
    out, rows = _one(
        [_promo({1}, "a"), _promo({1}, "b")], lines
    )  # misma ventana y producto
    assert rows["a"]["overlaps"] == 1 and rows["a"]["reliable"] is False
    assert out["summary"]["judged"] == 2 and out["summary"]["reliable"] == 0
    assert (
        out["summary"]["incremental_profit"] == 0
        and out["by_type"][0]["incremental_profit"] == 0
    )

    # Control que se multiplica por 10: queda acotado y la promo deja de ser fiable.
    wild = _lines(
        2, [(START, BEGIN - timedelta(days=1), 1, 10, 0), (BEGIN, TODAY, 10, 10, 0)]
    )
    _, rows = _one([_promo({1})], _lines(1, [(START, TODAY, 2, 10, 0)]) + wild)
    assert rows["a1"]["control_clipped"] is True and rows["a1"]["reliable"] is False


def test_by_type_and_month_discount():
    lines = _lines(
        1, [(START, BEGIN - timedelta(days=1), 1, 10, 0), (BEGIN, TODAY, 3, 6, 4)]
    )
    out, _ = _one(
        [
            _promo({1}, "a1", kind="FLASHSALE"),
            _promo({1}, "a2", date(2027, 1, 1), None),
        ],
        lines,
    )
    kinds = {g["type"]: g for g in out["by_type"]}
    assert kinds["FLASHSALE"]["judged"] == 1 and kinds["FLASHSALE"]["paid_off"] == 1
    assert (
        kinds["FIXED_PRICE"]["judged"] == 0
        and kinds["FIXED_PRICE"]["insufficient"] == 1
    )
    months = {m["month"]: m for m in out["by_month"]}
    assert months["2026-10"]["discount"] == 0 and months["2026-12"]["discount"] > 0
    assert 0 < months["2026-12"]["rate"] < 1


def _coupon(cid, claimed, redeemed, kind="AMOUNT_OFF", amount=5.0, percent=None):
    return {
        "id": cid,
        "title": cid,
        "status": "ONGOING",
        "discount_type": kind,
        "percent": percent,
        "amount": amount,
        "min_spend": None,
        "scope": "FULL_SHOP",
        "segment": "ALL",
        "claimed": claimed,
        "redeemed": redeemed,
    }


def test_coupons_flags_and_cost():
    out, _ = _one(
        [],
        [],
        [
            _coupon("ok", 100, 90),
            _coupon("low", 100, 10),
            _coupon("few", 5, 0),  # pocos reclamos: no se juzga
            _coupon("none", 0, 0),
            _coupon("pct", 50, 10, kind="PERCENT_OFF", amount=None, percent=20),
        ],
    )
    by = {c["id"]: c for c in out["coupons"]}
    assert by["ok"]["flag"] is None and by["ok"]["est_cost"] == 450.0
    assert by["low"]["flag"] == "low_redeem" and by["low"]["redemption_rate"] == 0.1
    assert by["few"]["flag"] is None
    assert by["none"]["flag"] == "unused" and by["none"]["redemption_rate"] is None
    assert by["pct"]["est_cost"] is None  # el % depende del valor de cada orden
    assert by["pct"]["flag"] == "low_redeem"  # 10 de 50 canjeados
    assert out["summary"]["coupon_flagged"] == 3
    assert out["summary"]["coupon_redeemed"] == 110
    assert out["summary"]["coupon_est_cost"] == 450.0 + 50.0
    assert out["coupons"][0]["id"] == "ok"  # el más caro primero


def test_empty():
    out = build_promo_effect([], [], [], today=TODAY)
    assert (
        out["summary"]["promotions"] == 0
        and out["promotions"] == []
        and out["by_month"] == []
    )


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        acc = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        other = Account(channel_code="amazon", name="amazon_us")
        prod = Product(sku="SKU1", name="Uno")
        s.add_all([acc, other, prod])
        await s.flush()
        for n, day in enumerate(_days(date(2026, 11, 1), TODAY)):
            for account, units in ((acc, 2), (other, 50)):  # Amazon no cuenta
                o = SalesOrder(
                    account_id=account.id,
                    external_order_id=f"{account.id}-{n}",
                    order_date=day,
                )
                s.add(o)
                await s.flush()
                s.add(
                    OrderLine(
                        order_id=o.id,
                        account_id=account.id,
                        order_date=day,
                        product_id=prod.id,
                        channel_sku="SKU1",
                        units=units,
                        gross_sales=units * 30,
                        promo=0,
                        platform_fees=units * 2,
                    )
                )
        s.add(
            TikTokShopPromotion(
                activity_id="act1",
                title="Envío",
                activity_type="SHIPPING_DISCOUNT",
                status="ONGOING",
                begin_at=datetime(2026, 12, 1, tzinfo=UTC),
                end_at=None,
            )
        )
        s.add(
            TikTokShopCoupon(
                coupon_id="c1",
                title="Cupón",
                status="ONGOING",
                discount_type="AMOUNT_OFF",
                discount_amount=5,
                claimed_count=40,
                redeemed_count=10,
            )
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db_only_counts_tiktok(maker):
    async with maker() as s:
        out = await promo_effect_report(s, today=TODAY)
    promo = out["promotions"][0]
    assert promo["scope"] == "shop" and promo["days"] == 18
    assert (
        promo["units_during"] == 36 and promo["units_before"] == 36
    )  # solo TikTok: 2/día
    assert (
        out["coupons"][0]["flag"] == "low_redeem"
        and out["coupons"][0]["est_cost"] == 50.0
    )
    assert out["by_month"][0]["units"] == 60  # noviembre: 30 días x 2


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
        res = await c.get("/api/promo-effect")
    assert res.status_code == 200
    body = res.json()
    assert body["summary"]["promotions"] == 1 and body["summary"]["coupons"] == 1
