"""API del motor de períodos: comparar, filtros por SKU y familia, granularidades y vistas guardadas."""

from datetime import date

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.main import app

ORDERS = (
    b"date,channel,account,order_id,sku,units,sales,fees,shipping\n"
    b"2026-10-05,amazon,amazon_1,A-1,GRN-100,10,500.00,150.00,0\n"
    b"2026-11-02,tiktok_shop,tt_1,T-1,GRN-100,5,150.00,40.00,25.00\n"
    b"2026-11-03,walmart,wm_1,W-1,TOR-003,4,100.00,12.00,0\n"
    b"2026-11-10,walmart,wm_1,W-2,TOR-003,6,300.00,30.00,0\n"
)


@pytest_asyncio.fixture
async def client():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/api/import/orders", files={"file": ("o.csv", ORDERS, "text/csv")})
        assert r.status_code == 200
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


def _q(**params) -> str:
    return "&".join(f"{k}={v}" for k, v in params.items())


@pytest.mark.asyncio
async def test_compare_previous_period_zero_fills_the_axis(client):
    r = await client.get("/api/insights/compare?" + _q(start="2026-11-01", end="2026-11-14", compare="previous"))
    assert r.status_code == 200
    data = r.json()
    assert data["granularity"] == "day" and len(data["current"]["series"]) == 14  # sin huecos en el eje
    assert data["current"]["totals"]["gross_sales"] == 550.0  # 150 + 100 + 300
    assert data["comparison"]["start"] == "2026-10-18" and data["comparison"]["end"] == "2026-10-31"
    assert data["comparison"]["totals"]["gross_sales"] == 0  # la venta de octubre es del día 5
    assert data["normalized"] is False and data["per_day"] is None


@pytest.mark.asyncio
async def test_compare_variation_against_a_real_baseline(client):
    r = await client.get(
        "/api/insights/compare?"
        + _q(start="2026-11-01", end="2026-11-14", compare="custom", cmp_start="2026-10-01", cmp_end="2026-10-14")
    )
    data = r.json()
    assert data["comparison"]["totals"]["gross_sales"] == 500.0
    assert data["deltas"]["gross_sales"] == 0.1  # 550 contra 500 = +10 %
    assert data["normalized"] is False


@pytest.mark.asyncio
async def test_compare_asymmetric_ranges_are_normalized_to_daily_averages(client):
    r = await client.get(
        "/api/insights/compare?"
        + _q(start="2026-11-02", end="2026-11-03", compare="custom", cmp_start="2026-10-01", cmp_end="2026-10-31")
    )
    data = r.json()
    assert data["normalized"] is True
    assert data["per_day"]["current"]["gross_sales"] == 125.0  # 250 en 2 días
    assert data["per_day"]["comparison"]["gross_sales"] == round(500 / 31, 2)
    assert data["deltas"]["gross_sales"] is not None


@pytest.mark.asyncio
async def test_compare_filters_by_sku_and_family(client):
    base = _q(start="2026-10-01", end="2026-11-30")
    by_sku = (await client.get(f"/api/insights/compare?{base}&skus=TOR-003")).json()
    assert by_sku["current"]["totals"]["units"] == 10 and by_sku["current"]["totals"]["gross_sales"] == 400.0
    by_family = (await client.get(f"/api/insights/compare?{base}&family=victoria")).json()
    assert by_family["current"]["totals"]["gross_sales"] == 400.0  # TOR-* es Victoria; GRN-100 no
    both = (await client.get(f"/api/insights/compare?{base}&skus=GRN-100&family=victoria")).json()
    assert both["current"]["totals"]["gross_sales"] == 0  # el SKU no es de la familia: no queda nada


@pytest.mark.asyncio
async def test_compare_rolling_average_and_validation(client):
    ok = await client.get("/api/insights/compare?" + _q(start="2026-11-01", end="2026-11-14", rolling=7))
    series = ok.json()["rolling"]["series"]
    assert ok.json()["rolling"]["window"] == 7 and len(series) == 14
    assert all(p["gross_sales"] is not None for p in series)  # los días previos sirven de arranque
    bad_window = await client.get("/api/insights/compare?" + _q(start="2026-11-01", end="2026-11-14", rolling=5))
    assert bad_window.status_code == 422
    no_dates = await client.get("/api/insights/compare?" + _q(start="2026-11-01", end="2026-11-14", compare="custom"))
    assert no_dates.status_code == 422
    reversed_ = await client.get("/api/insights/compare?" + _q(start="2026-11-14", end="2026-11-01"))
    assert reversed_.status_code == 422


@pytest.mark.asyncio
async def test_compare_event_alignment_and_granularity_override(client):
    r = await client.get(
        "/api/insights/compare?"
        + _q(start="2026-11-24", end="2026-11-30", compare="event", event="black_friday", event_year=2026, granularity="week")
    )
    data = r.json()
    assert data["comparison"]["start"] == "2025-11-25" and data["granularity"] == "week"
    assert data["auto_granularity"] == "day"  # el automático sería por día; el manual lo reemplaza


@pytest.mark.asyncio
async def test_timeseries_accepts_week_and_quarter_and_filters(client):
    weeks = (await client.get("/api/profit/timeseries?interval=week")).json()
    assert weeks["interval"] == "week"
    assert all(date.fromisoformat(r["period"]).weekday() == 0 for r in weeks["rows"])  # semanas desde el lunes
    quarters = (await client.get("/api/profit/timeseries?interval=quarter")).json()
    assert {r["period"] for r in quarters["rows"]} == {"2026-10-01"}
    only = (await client.get("/api/profit/timeseries?interval=month&skus=TOR-003")).json()
    assert {r["channel"] for r in only["rows"]} == {"walmart"}
    assert (await client.get("/api/profit?group_by=product&family=victoria")).json()["rows"][0]["sku"] == "TOR-003"
    assert (await client.get("/api/profit/pareto?family=victoria")).json()["rows"][0]["sku"] == "TOR-003"


@pytest.mark.asyncio
async def test_filter_options_and_events(client):
    opts = (await client.get("/api/insights/filter-options")).json()
    assert {f["key"] for f in opts["families"]} == {"victoria", "navidad"}
    assert {s["sku"] for s in opts["skus"]} == {"GRN-100", "TOR-003"}
    events = (await client.get("/api/insights/events?year=2026")).json()
    bf = next(e for e in events["events"] if e["key"] == "black_friday")
    assert bf["date"] == "2026-11-27"
    assert next(e for e in events["previous"] if e["key"] == "black_friday")["date"] == "2025-11-28"


VIEW = {
    "name": "Victoria · MTD vs mes anterior",
    "description": "Para la junta",
    "is_shared": False,
    "config": {"preset": "mtd", "family": "victoria", "compare": "like_for_like", "rolling": 7, "skus": ["TOR-003"]},
}


@pytest.mark.asyncio
async def test_saved_views_crud_and_unique_names(client):
    created = await client.post("/api/insights/views", json=VIEW)
    assert created.status_code == 201
    view = created.json()
    assert view["config"]["compare"] == "like_for_like" and view["can_edit"] is True
    assert (await client.post("/api/insights/views", json={**VIEW, "name": VIEW["name"].upper()})).status_code == 409

    listed = (await client.get("/api/insights/views")).json()
    assert [v["name"] for v in listed] == [VIEW["name"]]

    changed = await client.put(f"/api/insights/views/{view['id']}", json={**VIEW, "is_shared": True, "name": "Victoria MTD"})
    assert changed.status_code == 200 and changed.json()["is_shared"] is True

    assert (await client.delete(f"/api/insights/views/{view['id']}")).status_code == 204
    assert (await client.get("/api/insights/views")).json() == []
    assert (await client.delete(f"/api/insights/views/{view['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_saved_view_rejects_unknown_fields_and_values(client):
    bad_field = {**VIEW, "config": {**VIEW["config"], "surprise": 1}}
    assert (await client.post("/api/insights/views", json=bad_field)).status_code == 422
    bad_rolling = {**VIEW, "config": {**VIEW["config"], "rolling": 5}}
    assert (await client.post("/api/insights/views", json=bad_rolling)).status_code == 422
    assert (await client.post("/api/insights/views", json={**VIEW, "name": ""})).status_code == 422
