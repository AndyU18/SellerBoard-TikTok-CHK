"""Pronóstico de temporada: crecimiento, escenarios, compra, fechas y efectivo (números a mano y datos sintéticos)."""

from datetime import date
from decimal import Decimal
from io import BytesIO

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import Account, OrderLine, Product, SalesHistory, SalesOrder
from app.season_alerts import season_alerts_from
from app.season_forecast import (
    build_season_forecast,
    default_target_year,
    growth_factors,
    month_shape,
    norm_sku,
    season_forecast_report,
)
from app.season_forecast_api import router
from app.season_forecast_export import forecast_xlsx
from app.season_tracking import (
    accuracy_history,
    build_tracking,
    default_tracking_year,
    reorder_advice,
    season_tracking_report,
)
from app.season_weekly import build_weekly, day_shares, season_weeks

TODAY = date(2026, 12, 18)


def test_norm_sku():
    assert norm_sku("FBA-XMAS-7702") == "XMAS-7702"
    assert norm_sku("xmas-7702-fbm") == "XMAS-7702"
    assert norm_sku("XMAS8027") == "XMAS-8027"
    assert norm_sku("XMAS-1184-NPK") == "XMAS-1184"


def test_growth_factors():
    g = growth_factors({2024: 100, 2025: 200})
    assert g["observed"] == pytest.approx(1.0) and g["years"] == [2024, 2025]
    assert (g["low"], g["base"], g["high"]) == (
        0.0,
        pytest.approx(0.5),
        pytest.approx(1.0),
    )
    huge = growth_factors({2024: 10, 2025: 100})  # +900 %: los escenarios tienen tope
    assert huge["base"] == 0.5 and huge["high"] == 1.0
    assert (
        growth_factors({2025: 50})["observed"] == 0.0
    )  # un solo año: sin crecimiento observado
    assert (
        growth_factors({2024: 100, 2025: 50})["high"] == 0.0
    )  # una caída no resta demanda


def test_month_shape_and_default_year():
    s = month_shape({11: 30, 12: 70})
    assert (
        s[11] == pytest.approx(0.3)
        and s[1] == 0
        and sum(s.values()) == pytest.approx(1)
    )
    assert month_shape({}) == {m: 0.0 for m in range(1, 13)}
    assert default_target_year(date(2026, 12, 18)) == 2027
    assert default_target_year(date(2026, 6, 1)) == 2026


def forecast(**kw):
    history = [
        (2024, 11, "A", 100, 1000.0),
        (2025, 11, "A", 200, 2000.0),
        (2025, 11, "B", 10, 100.0),
    ]
    stock = {
        "A": {
            "name": "Uno",
            "available": 100,
            "fob": 10.0,
            "landed": 5.0,
            "basis": "receipt",
        }
    }
    return build_season_forecast(
        history, {"A": 50}, stock, target_year=2027, today=kw.pop("today", TODAY), **kw
    )


def test_demand_buy_and_cash():
    out = forecast()
    a = next(r for r in out["rows"] if r["sku"] == "A")
    # Crecimiento 2024 -> 2025 de todo el historial: 210 / 100 - 1 = +110 %; topes: base 50 %, alto 100 %.
    assert out["assumptions"]["growth"]["observed"] == pytest.approx(1.1)
    # Base 200 u.; toda la venta cae en noviembre, así que la temporada (oct-dic) es el 100 %.
    assert a["demand"] == {
        "low": 240,
        "base": 350,
        "high": 465,
    }  # 200 x (1 + g) + 50 de TikTok x 0.8 / 1.0 / 1.3
    # Colchón = 14 / 92; se descuentan las 100 u. disponibles.
    assert a["buy"] == {"low": 177, "base": 304, "high": 436}
    assert a["cash"]["base"] == pytest.approx(304 * 15)
    s = out["summary"]["base"]
    assert s["cash_fob"] == pytest.approx(304 * 10) and s[
        "cash_landed"
    ] == pytest.approx(304 * 5)
    # FOB 30 días antes de la llegada (ago); arancel y flete al llegar (sep): llegada = 1-oct - 14 días.
    assert [(m["month"], m["amount"]) for m in s["cash_by_month"]] == [
        ("2027-08", pytest.approx(3040)),
        ("2027-09", pytest.approx(1520)),
    ]


def test_dates_and_late():
    d = forecast()["dates"]
    assert (d["season_start"], d["arrive_by"], d["order_by"], d["pay_fob"]) == (
        "2027-10-01",
        "2027-09-17",
        "2027-07-19",
        "2027-08-18",
    )
    assert d["late"] is False and d["days_to_order"] == 213
    assert forecast(today=date(2027, 8, 1))["dates"]["late"] is True
    assert forecast(lead_days=120)["dates"]["order_by"] == "2027-05-20"


def test_sku_without_cost_and_stock():
    out = forecast()
    b = next(r for r in out["rows"] if r["sku"] == "B")
    assert b["no_cost"] is True and b["cash"]["base"] == 0 and b["buy"]["base"] > 0
    assert out["totals"]["no_cost_skus"] == 1
    assert out["rows"][0]["sku"] == "A"  # lo que más se compra, primero


def test_enough_stock_buys_nothing():
    history = [(2025, 11, "A", 100, 1.0)]
    stock = {"A": {"available": 5000, "fob": 1.0, "landed": 1.0, "basis": "cost"}}
    out = build_season_forecast(history, {}, stock, target_year=2027, today=TODAY)
    assert out["rows"][0]["buy"] == {"low": 0, "base": 0, "high": 0}
    assert (
        out["summary"]["base"]["cash"] == 0
        and out["summary"]["base"]["skus_to_buy"] == 0
    )


def test_curve_and_empty():
    out = forecast()
    nov = out["curve"][10]
    assert nov["month"] == 11 and nov["history"] == {"2024": 100, "2025": 210}
    assert out["curve"][0]["base"] == 0  # enero no vendió
    empty = build_season_forecast([], {}, {}, target_year=2027, today=TODAY)
    assert empty["rows"] == [] and empty["summary"]["base"]["buy"] == 0


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        tiktok = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        p = Product(sku="XMAS-7702", name="Santa")
        s.add_all([tiktok, p])
        await s.flush()
        s.add_all(
            [
                SalesHistory(
                    year=2024,
                    month=11,
                    channel="amazon",
                    sku="XMAS-7702",
                    units=100,
                    sales=Decimal(1000),
                ),
                SalesHistory(
                    year=2025,
                    month=11,
                    channel="amazon",
                    sku="FBA-XMAS-7702",
                    units=200,
                    sales=Decimal(2000),
                ),
                SalesHistory(
                    year=2025,
                    month=3,
                    channel="amazon",
                    sku="OTRA-MARCA",
                    units=999,
                    sales=Decimal(9),
                ),  # fuera de la familia
            ]
        )
        o = SalesOrder(
            account_id=tiktok.id, external_order_id="T1", order_date=date(2026, 11, 20)
        )
        s.add(o)
        await s.flush()
        s.add(
            OrderLine(
                order_id=o.id,
                account_id=tiktok.id,
                order_date=date(2026, 11, 20),
                product_id=p.id,
                channel_sku="XMAS-7702",
                units=40,
                gross_sales=Decimal(800),
                promo=Decimal(0),
                platform_fees=Decimal(0),
                shipping_cost=Decimal(0),
                refund_amount=Decimal(0),
            )
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await season_forecast_report(s, today=TODAY)
    assert out["target_year"] == 2027
    assert out["totals"]["history_units"] == {
        2024: 100,
        2025: 200,
    }  # sin el SKU de otra marca
    row = out["rows"][0]
    assert (
        row["sku"] == "XMAS-7702"
        and row["new_channel_units"] == 40
        and row["available"] == 0
    )
    assert row["demand"]["base"] == round(
        200 * 1.5 + 40
    )  # 2025 x (1 + 50 %) + TikTok del año anterior
    assert row["no_cost"] is True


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
        r = await c.get(
            "/api/season-forecast", params={"target_year": 2027, "lead_days": 90}
        )
        bad = await c.get("/api/season-forecast", params={"lead_days": -1})
    assert r.status_code == 200
    assert r.json()["assumptions"]["lead_days"] == 90
    assert bad.status_code == 422


# ------------------------------------------------------------------------------ seguimiento contra lo real


HISTORY = [
    (2024, 10, "XMAS-1", 50, 500.0),
    (2024, 11, "XMAS-1", 100, 1000.0),
    (2024, 12, "XMAS-1", 50, 500.0),
    (2025, 10, "XMAS-1", 100, 1000.0),
    (2025, 11, "XMAS-1", 200, 2000.0),
    (2025, 12, "XMAS-1", 100, 1000.0),
    (2025, 11, "XMAS-2", 400, 4000.0),
]
MID = date(2026, 11, 16)  # al día 15 de noviembre: octubre completo y la mitad de noviembre


def _expected_to_date(today: date) -> dict[str, float]:
    """Esperado base a la fecha por SKU, calculado con el mismo pronóstico que usa el seguimiento."""
    out = build_tracking(HISTORY, {}, [], {}, target_year=2026, today=today)
    return {r["sku"]: r["expected"]["base"] for r in out["rows"]}


def test_default_tracking_year():
    assert default_tracking_year(date(2026, 12, 22)) == 2026
    assert default_tracking_year(date(2026, 10, 1)) == 2026
    assert default_tracking_year(date(2027, 3, 1)) == 2026  # antes de octubre: la última que terminó


def test_tracking_not_started_and_no_history():
    early = build_tracking(
        HISTORY, {}, [], {}, target_year=2026, today=date(2026, 10, 1)
    )
    assert early["status"] == "not_started"
    none = build_tracking([], {}, [], {}, target_year=2026, today=MID)
    assert none["status"] == "no_history"
    only_future = build_tracking(
        [(2026, 11, "XMAS-1", 5, 50.0)], {}, [], {}, target_year=2026, today=MID
    )
    assert only_future["status"] == "no_history"  # el año en curso no cuenta como historia previa


def test_tracking_on_target_has_no_alerts():
    exp = _expected_to_date(MID)
    assert exp["XMAS-1"] > 0 and exp["XMAS-2"] > 0
    daily = [
        (date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"])),
        (date(2026, 10, 6), "XMAS-2", round(exp["XMAS-2"])),
    ]
    out = build_tracking(HISTORY, {}, daily, {"XMAS-1": "Santa"}, target_year=2026, today=MID)
    assert out["status"] == "ok" and out["as_of"] == "2026-11-15" and out["complete"] is False
    assert out["summary"]["pace"] == pytest.approx(1.0, abs=0.02)
    assert out["summary"]["verdict"] == "accurate"
    assert out["alerts"] == []
    assert out["accuracy"]["within_band"] == 2 and out["accuracy"]["wape"] < 0.05
    assert out["rows"][0]["name"] in {"Santa", None}
    # lo que ya pasó de la temporada: octubre entero y la mitad de noviembre
    assert 0 < out["share_elapsed"]["base"] < 1
    assert [m["month"] for m in out["monthly"]] == [10, 11, 12]
    assert out["monthly"][0]["elapsed"] == 1.0
    assert out["monthly"][1]["elapsed"] == pytest.approx(0.5)
    assert out["monthly"][2]["elapsed"] == 0.0
    assert out["summary"]["projected_total"] == pytest.approx(
        out["summary"]["actual"] / out["share_elapsed"]["base"]
    )


def test_tracking_alerts_above_below_and_unforecast():
    exp = _expected_to_date(MID)
    daily = [
        (date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"] * 3)),  # vende el triple
        (date(2026, 10, 6), "XMAS-2", 0),  # no vendió nada de lo esperado
        (date(2026, 10, 7), "XMAS-9", 40),  # vende sin pronóstico
        (date(2026, 10, 8), "XMAS-8", 5),  # sin pronóstico pero muy pequeño: sin alerta
        (date(2025, 11, 1), "XMAS-1", 999),  # otra temporada: se ignora
    ]
    out = build_tracking(HISTORY, {}, daily, {}, target_year=2026, today=MID)
    by_sku = {a["sku"]: a for a in out["alerts"]}
    assert by_sku["XMAS-1"]["kind"] == "above" and by_sku["XMAS-1"]["severity"] == "danger"
    assert by_sku["XMAS-2"]["kind"] == "below" and by_sku["XMAS-2"]["gap"] < 0
    assert by_sku["XMAS-9"]["kind"] == "unforecast" and by_sku["XMAS-9"]["deviation"] is None
    assert "XMAS-8" not in by_sku
    assert out["summary"]["verdict"] in {"fair", "off"}
    rows = {r["sku"]: r for r in out["rows"]}
    assert rows["XMAS-1"]["actual"] == round(exp["XMAS-1"] * 3)  # no suma 2025
    assert rows["XMAS-9"]["status"] == "unforecast" and rows["XMAS-1"]["status"] == "above"
    assert rows["XMAS-2"]["status"] == "below"


def test_tracking_complete_season_projects_actual():
    daily = [(date(2026, 11, 20), "XMAS-1", 300)]
    out = build_tracking(HISTORY, {}, daily, {}, target_year=2026, today=date(2027, 1, 5))
    assert out["complete"] is True and out["as_of"] == "2026-12-31"
    assert out["summary"]["projected_total"] == 300.0
    assert out["share_elapsed"]["base"] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_tracking_report_from_db(maker):
    async with maker() as s:
        out = await season_tracking_report(s, target_year=2026, today=date(2026, 12, 22))
    assert out["status"] == "ok" and out["target_year"] == 2026
    assert out["summary"]["actual"] == 0  # no hay ventas diarias cargadas
    assert out["accuracy"]["below"] >= 1  # esperaba ventas y no hubo


def test_forecast_xlsx_in_both_languages():
    forecast = build_season_forecast(HISTORY, {}, {}, target_year=2027, today=TODAY)
    exp = _expected_to_date(MID)
    tracking = build_tracking(
        HISTORY,
        {},
        [(date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"] * 3))],
        {},
        target_year=2026,
        today=MID,
    )
    es = load_workbook(BytesIO(forecast_xlsx(forecast, tracking, "es")))
    en = load_workbook(BytesIO(forecast_xlsx(forecast, tracking, "en")))
    assert es.sheetnames == [
        "Resumen",
        "Por SKU",
        "Curva mensual",
        "Efectivo por mes",
        "Seguimiento",
        "Seguimiento por SKU",
        "Alertas de desvío",
    ]
    assert en.sheetnames == [
        "Summary",
        "By SKU",
        "Monthly curve",
        "Cash by month",
        "Tracking",
        "Tracking by SKU",
        "Deviation alerts",
    ]
    assert en["Deviation alerts"]["B2"].value == "Selling more than forecast"
    assert es["Alertas de desvío"]["B2"].value == "Vende más de lo pronosticado"
    # sin seguimiento solo salen las hojas del pronóstico
    assert len(load_workbook(BytesIO(forecast_xlsx(forecast))).sheetnames) == 4
    assert len(load_workbook(BytesIO(forecast_xlsx(forecast, {"status": "not_started"}))).sheetnames) == 4


@pytest.mark.asyncio
async def test_tracking_and_export_endpoints(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        t = await c.get("/api/season-forecast/tracking", params={"target_year": 2026})
        bad = await c.get("/api/season-forecast/tracking", params={"target_year": 1999})
        x = await c.get(
            "/api/season-forecast/export",
            params={"target_year": 2027, "tracking_year": 2026},
            headers={"Accept-Language": "en"},
        )
    assert t.status_code == 200 and t.json()["target_year"] == 2026
    assert bad.status_code == 422
    assert x.status_code == 200
    assert "spreadsheetml" in x.headers["content-type"]
    assert "pronostico_temporada_2027.xlsx" in x.headers["content-disposition"]
    assert load_workbook(BytesIO(x.content)).sheetnames[0] == "Summary"


# ------------------------------------------------------------------------------ reposición, exactitud y alertas


def _on_target(exp):
    return [
        (date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"])),
        (date(2026, 10, 6), "XMAS-2", round(exp["XMAS-2"])),
    ]


def _tracking_with(daily, today=MID):
    return build_tracking(HISTORY, {}, daily, {}, target_year=2026, today=today)


def test_reorder_advice_triggers_only_when_pace_deviates():
    exp = _expected_to_date(MID)
    calm = _tracking_with(_on_target(exp))
    assert (
        reorder_advice(calm, {}, today=MID, lead_days=10, safety_pct=0.1)["status"]
        == "on_track"
    )
    hot = _tracking_with(
        [
            (date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"] * 2)),
            (date(2026, 10, 6), "XMAS-2", round(exp["XMAS-2"] * 2)),
        ]
    )
    stock = {"XMAS-1": {"available": 0, "fob": 4.0, "landed": 1.0}}
    out = reorder_advice(hot, stock, today=MID, lead_days=10, safety_pct=0.1)
    assert out["status"] == "triggered" and out["pace"] > 1.15
    row = {r["sku"]: r for r in out["rows"]}["XMAS-1"]
    assert row["suggest"] > 0 and row["cash"] == pytest.approx(row["suggest"] * 5.0)
    assert out["too_late"] is False
    # con stock de sobra no hay nada que reponer
    rich = {"XMAS-1": {"available": 10_000, "fob": 4.0, "landed": 1.0}}
    again = reorder_advice(hot, rich, today=MID, lead_days=10, safety_pct=0.1)
    assert all(r["suggest"] == 0 for r in again["rows"] if r["sku"] == "XMAS-1")
    # un plazo que pasa del fin de la temporada llega tarde y no sugiere nada
    late = reorder_advice(hot, stock, today=MID, lead_days=90, safety_pct=0.1)
    assert late["too_late"] is True and late["total_suggest"] == 0
    # temporada cerrada o sin seguimiento: inactiva
    assert reorder_advice({"status": "not_started"}, {}, today=MID, lead_days=1, safety_pct=0)["status"] == "inactive"


def test_accuracy_history_per_season_and_worst_skus():
    hist = [
        (2023, 11, "XMAS-1", 100, 0.0),
        (2024, 11, "XMAS-1", 100, 0.0),
        (2025, 11, "XMAS-1", 400, 0.0),  # se disparó: el pronóstico se queda corto
        (2023, 11, "XMAS-2", 50, 0.0),
        (2024, 11, "XMAS-2", 50, 0.0),
        (2025, 11, "XMAS-2", 50, 0.0),
    ]
    out = accuracy_history(hist, [2023, 2024, 2025])
    assert [s["year"] for s in out["seasons"]] == [2024, 2025]  # 2023 no tiene años previos
    s25 = out["seasons"][1]
    assert s25["actual"] == 450 and s25["bias"] < 0 and s25["wape"] > 0.3
    worst = {w["sku"]: w for w in out["worst_skus"]}
    assert worst["XMAS-1"]["direction"] == "under" and worst["XMAS-1"]["seasons"] == 2
    assert worst["XMAS-1"]["wape"] > worst["XMAS-2"]["wape"]
    assert accuracy_history([], [2025]) == {"seasons": [], "worst_skus": []}


def test_season_alerts_in_both_languages():
    exp = _expected_to_date(MID)
    tr_ = _tracking_with(
        [
            (date(2026, 10, 5), "XMAS-1", round(exp["XMAS-1"] * 3)),
            (date(2026, 10, 6), "XMAS-2", 0),
        ]
    )
    tr_["reorder"] = {"total_suggest": 120}
    es = season_alerts_from(tr_, "es")
    en = season_alerts_from(tr_, "en")
    assert [a["id"] for a in es] == ["forecast:pace", "forecast:skus"]
    assert all(a["category"] == "inventory" for a in es)
    assert "Reposición sugerida" in es[0]["detail"] and "Suggested restock" in en[0]["detail"]
    assert "selling more than forecast" in en[1]["detail"]
    assert season_alerts_from({"status": "not_started"}) == []
    assert season_alerts_from(_tracking_with(_on_target(exp))) == []


@pytest.mark.asyncio
async def test_accuracy_endpoint_and_tracking_reorder(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        acc = await c.get("/api/season-forecast/accuracy")
        trk = await c.get("/api/season-forecast/tracking", params={"target_year": 2026, "lead_days": 20})
    assert acc.status_code == 200 and "seasons" in acc.json() and "worst_skus" in acc.json()
    assert trk.status_code == 200


# ------------------------------------------------------------------------------------------ por semana y por canal
HIST_CH = [
    (2024, "XMAS-1", "amazon", 200),
    (2025, "XMAS-1", "amazon", 300),
    (2025, "XMAS-1", "walmart", 100),
    (2025, "XMAS-2", "amazon", 400),
]


def _weekly(daily=(), today=MID, new_channel=None, tracked=("amazon", "tiktok_shop", "walmart")):
    return build_weekly(HISTORY, HIST_CH, new_channel or {}, list(daily), set(tracked), {}, target_year=2026, today=today)


def test_season_weeks_cover_the_92_days_from_monday_to_sunday():
    weeks = season_weeks(2026)
    assert weeks[0]["start"] == "2026-09-28" and weeks[0]["first"] == date(2026, 10, 1) and weeks[0]["days"] == 4
    assert weeks[-1]["last"] == date(2026, 12, 31) and len(weeks) == 14
    assert sum(w["days"] for w in weeks) == 92
    assert all(date.fromisoformat(w["start"]).weekday() == 0 for w in weeks)


def test_day_shares_sum_to_one_per_scenario():
    curve = build_season_forecast(HISTORY, {}, {}, target_year=2026, today=TODAY)["curve"]
    for scenario, shares in day_shares(curve, 2026).items():
        assert sum(shares.values()) == pytest.approx(1.0), scenario


def test_weekly_forecast_adds_up_to_the_season_and_splits_by_channel():
    out = _weekly(new_channel={"XMAS-1": 40})
    assert out["status"] == "ok" and len(out["weeks"]) == 14
    total = out["totals"]["expected"]
    assert sum(w["expected"]["base"] for w in out["weeks"]) == pytest.approx(total, abs=1.5)
    assert sum(r["total_expected"] for r in out["skus"]) == pytest.approx(total, abs=1.5)
    channels = {c["channel"]: c for c in out["channels"]}
    assert set(channels) == {"amazon", "walmart", "tiktok_shop"}
    assert sum(c["total_expected"] for c in channels.values()) == pytest.approx(total, abs=1.5)
    assert channels["tiktok_shop"]["total_expected"] == pytest.approx(40, abs=1.5)  # el canal nuevo es lo que ya suma el pronóstico
    lows = sum(w["expected"]["low"] for w in out["weeks"])
    highs = sum(w["expected"]["high"] for w in out["weeks"])
    assert lows <= total <= highs


def test_weekly_actuals_stop_at_yesterday_and_untracked_channels_stay_unknown():
    daily = [
        (date(2026, 10, 5), "amazon", "XMAS-1", 30),
        (date(2026, 10, 6), "walmart", "XMAS-2", 5),
        (date(2026, 11, 2), "amazon", "XMAS-1", 9),  # hoy es 16/11: la semana del 2/11 ya pasó
        (date(2026, 11, 20), "amazon", "XMAS-1", 99),  # futuro respecto de MID: no cuenta
    ]
    out = _weekly(daily, tracked=("amazon", "tiktok_shop"))  # walmart sin ventas diarias en el sistema
    weeks = {w["start"]: w for w in out["weeks"]}
    assert weeks["2026-10-05"]["actual"] == 35 and weeks["2026-11-02"]["actual"] == 9
    assert weeks["2026-11-16"]["actual"] is None and weeks["2026-11-16"]["covered_days"] == 0
    assert weeks["2026-11-09"]["covered_days"] == 7 and weeks["2026-11-09"]["actual"] == 0
    assert out["totals"]["actual"] == 44
    sku = {r["sku"]: r for r in out["skus"]}["XMAS-1"]
    assert sku["total_actual"] == 39 and sku["actual"][-1] is None
    walmart = {c["channel"]: c for c in out["channels"]}["walmart"]
    assert walmart["tracked"] is False and walmart["total_actual"] is None and set(walmart["actual"]) == {None}


def test_weekly_partial_week_compares_only_the_days_that_passed():
    today = date(2026, 10, 8)  # ayer = jueves 7: la semana del 5/10 lleva 3 de 7 días
    out = _weekly(today=today)
    week = {w["start"]: w for w in out["weeks"]}["2026-10-05"]
    assert week["covered_days"] == 3
    assert 0 < week["expected_to_date"] < week["expected"]["base"]


def test_weekly_without_prior_history_is_reported():
    out = build_weekly([], [], {}, [], set(), {}, target_year=2026, today=TODAY)
    assert out["status"] == "no_history"


@pytest.mark.asyncio
async def test_weekly_endpoint(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        ok = await c.get("/api/season-forecast/weekly", params={"target_year": 2026})
        bad = await c.get("/api/season-forecast/weekly", params={"target_year": 1999})
    assert ok.status_code == 200 and ok.json()["status"] in {"ok", "no_history"}
    assert bad.status_code == 422
