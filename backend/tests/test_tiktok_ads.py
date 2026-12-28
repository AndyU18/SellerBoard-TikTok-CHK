"""Conector de TikTok Ads: gasto diario hacia ad_spend_daily, solo lectura, sin credenciales reales."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.connectors.tiktok_ads import (
    TikTokAdsClient,
    TikTokAdsError,
    TikTokAdsSettings,
    build_spend_frame,
    sync_tiktok_ads,
)
from app.db import create_dev_schema, make_engine
from app.models import AdSpendDaily


def _client(handler) -> TikTokAdsClient:
    settings = TikTokAdsSettings(access_token="tok", advertiser_ids="111, 222")
    http = httpx.Client(base_url="https://x.test", transport=httpx.MockTransport(handler))
    return TikTokAdsClient(settings, http)


def _row(day: str, spend: str) -> dict:
    return {"dimensions": {"stat_time_day": f"{day} 00:00:00"}, "metrics": {"spend": spend}}


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def test_settings_split_advertisers_and_require_token():
    assert TikTokAdsSettings(access_token="t", advertiser_ids="1, 2 ,").advertisers == ["1", "2"]
    with pytest.raises(ValueError):
        TikTokAdsSettings(_env_file=None, access_token="", advertiser_ids="1")


def test_build_spend_frame_sums_advertisers_and_skips_zero_days():
    frame = build_spend_frame(
        [
            {"date": date(2026, 11, 1), "amount": 10.0},
            {"date": date(2026, 11, 1), "amount": 5.5},
            {"date": date(2026, 11, 2), "amount": 0.0},
        ]
    )
    assert frame.height == 1
    row = frame.row(0, named=True)
    assert row["amount"] == 15.5 and row["channel"] == "tiktok_shop" and row["sku"] is None


def test_client_rejects_api_errors_and_only_uses_get():
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(200, json={"code": 40105, "message": "Access token is invalid"})

    with pytest.raises(TikTokAdsError, match="40105"):
        _client(handler).advertiser_info("111")
    assert methods == ["GET"]


def test_iter_daily_spend_splits_in_30_day_chunks_and_pages():
    calls: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params
        calls.append((q["start_date"], q["end_date"], q["page"]))
        assert request.headers["Access-Token"] == "tok"
        page = int(q["page"])
        rows = [_row(q["start_date"], "1.50")] if page == 1 else [_row(q["end_date"], "2.50")]
        return httpx.Response(200, json={"code": 0, "data": {"list": rows, "page_info": {"total_page": 2}}})

    out = _client(handler).iter_daily_spend("111", date(2026, 10, 1), date(2026, 11, 5))
    assert [c[:2] for c in calls] == [("2026-10-01", "2026-10-30")] * 2 + [("2026-10-31", "2026-11-05")] * 2
    assert sum(r["amount"] for r in out) == pytest.approx(8.0)


@pytest.mark.asyncio
async def test_sync_writes_spend_replaces_window_and_skips_foreign_currency(maker):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/advertiser/info/"):
            ids = request.url.params["advertiser_ids"]
            cur = "USD" if "111" in ids else "MXN"
            return httpx.Response(200, json={"code": 0, "data": {"list": [{"name": f"A{ids}", "currency": cur}]}})
        q = request.url.params  # la ventana se parte en tramos: cada fila sale solo en el tramo que la contiene
        if "start_date" not in q:  # la lista de tiendas de GMV Max: este anunciante no tiene
            return httpx.Response(200, json={"code": 0, "data": {}})
        rows = [_row(d, v) for d, v in (("2026-11-20", "30.25"), ("2026-11-21", "10")) if q["start_date"] <= d <= q["end_date"]]
        return httpx.Response(200, json={"code": 0, "data": {"list": rows}})

    async with maker() as s:
        report = await sync_tiktok_ads(s, _client(handler), days=7, today=date(2026, 11, 22))
        await s.commit()
    assert report.stats["days_with_spend"] == 2 and report.stats["spend_total"] == 40.25
    assert len(report.problems) == 1 and "MXN" in report.problems[0]

    async with maker() as s:  # segunda corrida: reemplaza, no duplica
        await sync_tiktok_ads(s, _client(handler), days=7, today=date(2026, 11, 22))
        await s.commit()
        rows = (await s.scalars(select(AdSpendDaily))).all()
    assert len(rows) == 2
    assert sum(r.spend for r in rows) == Decimal("40.25")


@pytest.mark.asyncio
async def test_sync_without_spend_imports_nothing(maker):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/advertiser/info/"):
            return httpx.Response(200, json={"code": 0, "data": {"list": [{"name": "A", "currency": "USD"}]}})
        return httpx.Response(200, json={"code": 0, "data": {"list": []}})

    async with maker() as s:
        report = await sync_tiktok_ads(s, _client(handler), days=7, today=date(2026, 11, 22))
    assert report.stats["spend_total"] == 0.0 and report.imported.inserted == 0


ITEM_ROWS = (("c1", "G1", "2026-11-20", "15.00"), ("c2", "G2", "2026-11-20", "5.00"))  # G2 no está en el catálogo


def _gmv_handler(fail_report: bool = False, items: bool = False):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/advertiser/info/"):
            return httpx.Response(200, json={"code": 0, "data": {"list": [{"name": "A", "currency": "USD"}]}})
        if path.endswith("/gmv_max/store/list/"):
            stores = [
                {"store_id": "S1", "is_gmv_max_available": True, "exclusive_authorized_advertiser_info": {"advertiser_id": "111"}},
                {"store_id": "S2", "is_gmv_max_available": False},
                {"store_id": "S3", "is_gmv_max_available": True, "exclusive_authorized_advertiser_info": {"advertiser_id": "999"}},
            ]
            return httpx.Response(200, json={"code": 0, "data": {"store_list": stores}})
        if path.endswith("/gmv_max/report/get/"):
            if fail_report:
                return httpx.Response(200, json={"code": 40002, "message": "boom"})
            assert request.url.params["store_ids"] == '["S1"]'
            q = request.url.params
            if "item_group_id" in q["dimensions"]:
                rows = [
                    {"dimensions": {"campaign_id": c, "item_group_id": g, "stat_time_day": f"{d} 00:00:00"}, "metrics": {"cost": v}}
                    for c, g, d, v in (ITEM_ROWS if items else ())
                    if q["start_date"] <= d <= q["end_date"]
                ]
                return httpx.Response(200, json={"code": 0, "data": {"list": rows}})
            rows = [
                {"dimensions": {"campaign_id": c, "stat_time_day": f"{d} 00:00:00"}, "metrics": {"cost": v}}
                for c, d, v in (("c1", "2026-11-20", "20.00"), ("c2", "2026-11-20", "5.50"), ("c1", "2026-11-21", "0.00"))
                if q["start_date"] <= d <= q["end_date"]
            ]
            return httpx.Response(200, json={"code": 0, "data": {"list": rows}})
        return httpx.Response(200, json={"code": 0, "data": {"list": []}})  # el informe normal: sin gasto

    return handler


def test_gmv_max_stores_keep_only_available_ones_of_this_advertiser():
    assert _client(_gmv_handler()).gmv_max_stores("111") == ["S1"]


@pytest.mark.asyncio
async def test_sync_loads_gmv_max_spend_summed_per_day_and_is_idempotent(maker):
    for _ in range(2):  # la segunda corrida reemplaza, no duplica
        async with maker() as s:
            report = await sync_tiktok_ads(s, _client(_gmv_handler()), days=7, today=date(2026, 11, 22))
            await s.commit()
    assert report.stats["gmv_max"] == {"stores": ["S1"], "spend_total": 25.5}
    assert report.stats["days_with_spend"] == 1 and report.stats["spend_total"] == 25.5
    assert report.imported.touched_from == date(2026, 11, 20)
    async with maker() as s:
        rows = (await s.scalars(select(AdSpendDaily))).all()
    assert len(rows) == 1 and rows[0].spend == Decimal("25.5")


@pytest.mark.asyncio
async def test_sync_imports_nothing_when_gmv_max_fails_so_loaded_spend_is_not_wiped(maker):
    async with maker() as s:
        await sync_tiktok_ads(s, _client(_gmv_handler()), days=7, today=date(2026, 11, 22))
        await s.commit()
    async with maker() as s:
        report = await sync_tiktok_ads(s, _client(_gmv_handler(fail_report=True)), days=7, today=date(2026, 11, 22))
        await s.commit()
    assert any("GMV Max" in p for p in report.problems) and report.imported.inserted == 0
    async with maker() as s:
        assert len((await s.scalars(select(AdSpendDaily))).all()) == 1


# --- gasto por SKU ---------------------------------------------------------------------------------------------


def test_allocation_keeps_daily_total_and_leaves_the_rest_unassigned():
    from app.ads_spend_allocation import allocate_by_sku

    day = date(2026, 12, 16)
    out = allocate_by_sku(
        [{"date": day, "amount": 50.0}],
        [
            {"date": day, "item_group_id": "G1", "amount": 30.0},
            {
                "date": day,
                "item_group_id": "G2",
                "amount": 10.0,
            },  # G2 no tiene SKU en el catálogo
        ],
        {"G1": ["A", "B"]},
        {"A": 300.0, "B": 100.0},  # variantes: se reparte por ventas
    )
    by = {r["sku"]: r["amount"] for r in out}
    assert by == {
        "A": 22.5,
        "B": 7.5,
        None: pytest.approx(20.0),
    }  # 10 sin SKU + 10 que TikTok no desglosa
    assert sum(by.values()) == pytest.approx(50.0)


def test_allocation_scales_down_when_items_exceed_the_campaign_total_and_splits_evenly_without_sales():
    from app.ads_spend_allocation import allocate_by_sku

    day = date(2026, 12, 16)
    out = allocate_by_sku(
        [{"date": day, "amount": 10.0}],
        [{"date": day, "item_group_id": "G1", "amount": 12.0}],
        {"G1": ["A", "B"]},
        {},
    )
    assert sum(r["amount"] for r in out) == pytest.approx(10.0)
    assert {r["sku"]: r["amount"] for r in out} == {
        "A": pytest.approx(5.0),
        "B": pytest.approx(5.0),
    }


def test_build_spend_frame_keeps_sku_rows_apart():
    frame = build_spend_frame(
        [
            {"date": date(2026, 11, 1), "amount": 4.0, "sku": "A"},
            {"date": date(2026, 11, 1), "amount": 1.0, "sku": "A"},
            {"date": date(2026, 11, 1), "amount": 2.0},
        ]
    )
    assert {(r["sku"], r["amount"]) for r in frame.iter_rows(named=True)} == {
        ("A", 5.0),
        (None, 2.0),
    }


@pytest.mark.asyncio
async def test_sync_assigns_gmv_max_spend_to_catalog_skus(maker):
    from app.models import Account, Product, TikTokShopProductSku

    async with maker() as s:
        s.add(Account(channel_code="tiktok_shop", name="tiktok_shop_us"))
        prod = Product(sku="TOR-003", name="Torre")
        s.add(prod)
        s.add(TikTokShopProductSku(sku_id="K1", product_id="G1", seller_sku="TOR-003"))
        await s.commit()
        report = await sync_tiktok_ads(
            s, _client(_gmv_handler(items=True)), days=7, today=date(2026, 11, 22)
        )
        await s.commit()
        rows = (
            await s.execute(select(AdSpendDaily.product_id, AdSpendDaily.spend))
        ).all()
        pid = prod.id
    assert {(r[0], r[1]) for r in rows} == {
        (pid, Decimal(15)),
        (None, Decimal("10.5")),
    }  # 15 a TOR-003; 5 (G2) + 5.5 sin SKU
    assert (
        report.stats["spend_total"] == 25.5
        and report.stats["spend_assigned_to_sku"] == 15.0
    )
    assert report.stats["days_with_spend"] == 1
