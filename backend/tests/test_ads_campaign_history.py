"""Historial de campañas GMV Max: fechas, rendimiento, productos y cambios detectados entre fotos."""

from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import ads_campaign_history as hist
from app import ads_live as hist_live
from app.connectors.tiktok_ads_campaigns import RawCampaigns
from app.db import create_dev_schema, make_engine
from app.models import AdsActionLog, AdsCampaignSnapshot

ADV = "7639"


def _campaign(
    cid="C1",
    status="DISABLE",
    name="XMAS-8006 - Holiday Haul",
    created="2026-12-02 03:33:56",
    modified="2026-12-14 11:49:27",
):
    return {
        "campaign_id": cid,
        "campaign_name": name,
        "create_time": created,
        "modify_time": modified,
        "operation_status": status,
    }


def _info(
    budget=30, roas=15, items=("P1",), status="DISABLE", end="2036-11-29 03:33:36"
):
    return {
        "campaign_name": "XMAS-8006 - Holiday Haul",
        "operation_status": status,
        "budget": budget,
        "roas_bid": roas,
        "deep_bid_type": "VO_MIN_ROAS",
        "product_specific_type": "CUSTOMIZED_PRODUCTS",
        "item_group_ids": list(items),
        "roi_protection_enabled": True,
        "auto_budget": {"auto_budget_enabled": False},
        "promotion_days": {"is_enabled": False},
        "schedule_start_time": "2026-12-02 03:33:36",
        "schedule_end_time": end,
        "shopping_ads_type": "PRODUCT",
    }


def _day(cid, day, cost, orders=0, revenue=0.0):
    return {
        "dimensions": {"campaign_id": cid, "stat_time_day": f"{day} 00:00:00"},
        "metrics": {
            "cost": str(cost),
            "orders": str(orders),
            "gross_revenue": str(revenue),
            "roi": "0",
        },
    }


def _raw():
    return RawCampaigns(
        campaigns=[_campaign()],
        infos={"C1": _info(items=("P1", "P2"))},
        totals={
            "C1": {
                "cost": "100.00",
                "orders": "4",
                "gross_revenue": "300.00",
                "roi": "3.0",
            }
        },
        items={
            "C1": [
                {
                    "dimensions": {"campaign_id": "C1", "item_group_id": "P1"},
                    "metrics": {
                        "cost": "90.00",
                        "orders": "4",
                        "gross_revenue": "300.00",
                    },
                }
            ]
        },
        daily=[
            _day("C1", "2026-12-05", 60, 3, 200),
            _day("C1", "2026-12-03", 40, 1, 100),
            _day("C1", "2026-12-09", 0),
        ],
    )


def test_state_ignores_endless_schedule_and_normalizes_numbers():
    state = hist.state_of(_campaign(), _info(budget="30.00"))
    assert state["budget"] == 30.0
    assert state["schedule_end"] is None
    assert state["item_group_ids"] == ["P1"]
    assert (
        hist.state_of(_campaign(), _info(end="2026-12-31 00:00:00"))["schedule_end"]
        == "2026-12-31"
    )


def test_diff_reports_scalar_and_product_changes():
    old = hist.state_of(_campaign(), _info())
    new = hist.state_of(_campaign(), _info(budget=50, roas=4, items=("P1", "P2")))
    changes = {c["field"]: c for c in hist.diff_states(old, new)}
    assert changes["budget"]["old"] == 30.0 and changes["budget"]["new"] == 50.0
    assert changes["roas_bid"]["new"] == 4.0
    assert (
        changes["products"]["added"] == ["P2"] and changes["products"]["removed"] == []
    )
    assert hist.diff_states(old, old) == []


def test_modify_time_alone_is_not_a_change():
    old = hist.state_of(_campaign(), _info())
    new = hist.state_of(_campaign(modified="2026-12-20 00:00:00"), _info())
    assert hist.diff_states(old, new) == []


def test_history_dates_performance_and_products():
    out = hist.build_history(
        _raw(), {"P1": {"title": "Santa 18in", "thumb": "u"}}, [], []
    )
    c = out["campaigns"][0]
    assert (c["start"], c["end"], c["active_days"]) == (
        "2026-12-03",
        "2026-12-05",
        2,
    )  # el día sin gasto no cuenta
    assert (c["spend"], c["orders"], c["revenue"], c["roas"], c["cpa"]) == (
        100.0,
        4,
        300.0,
        3.0,
        25.0,
    )
    assert [d[0] for d in c["daily"]] == ["2026-12-03", "2026-12-05"]
    assert [p["product_id"] for p in c["products"]] == ["P1", "P2"]
    assert (
        c["products"][0]["title"] == "Santa 18in" and c["products"][1]["spend"] == 0
    )  # P2 elegido pero sin gasto
    assert (
        out["totals"]["spend"] == 100.0
        and out["totals"]["active"] == 0
        and out["totals"]["first_day"] == "2026-12-03"
    )


def test_active_campaign_has_no_end_date_and_no_last_spend_event():
    raw = _raw()
    raw.campaigns[0]["operation_status"] = "ENABLE"
    raw.infos["C1"]["operation_status"] = "ENABLE"
    c = hist.build_history(raw, {}, [], [])["campaigns"][0]
    assert c["end"] is None
    assert "last_spend" not in [e["kind"] for e in c["events"]]


def test_events_merge_snapshots_and_app_actions():
    first = AdsCampaignSnapshot(
        advertiser_id=ADV,
        campaign_id="C1",
        state=hist.state_of(_campaign(), _info()),
        captured_at=datetime(2026, 12, 10, 9, tzinfo=UTC),
    )
    second = AdsCampaignSnapshot(
        advertiser_id=ADV,
        campaign_id="C1",
        state=hist.state_of(_campaign(), _info(budget=50)),
        captured_at=datetime(2026, 12, 11, 9, tzinfo=UTC),
    )
    action = AdsActionLog(
        advertiser_id=ADV,
        action="status_update",
        target_ids=["C1"],
        status="ok",
        user_email="a@b.c",
        source="manual",
        request={"operation": "DISABLE", "secret": "x"},
        created_at=datetime(2026, 12, 14, 11, tzinfo=UTC),
    )
    out = hist.build_history(_raw(), {}, [action], [first, second])
    events = out["campaigns"][0]["events"]
    kinds = [e["kind"] for e in events]
    assert (
        kinds.count("tracking_started") == 1
        and kinds.count("change") == 1
        and kinds.count("app_action") == 1
    )
    change = next(e for e in events if e["kind"] == "change")
    assert (change["field"], change["old"], change["new"]) == ("budget", 30.0, 50.0)
    assert next(e for e in events if e["kind"] == "app_action")["request"] == {
        "operation": "DISABLE"
    }  # sin campos ajenos
    assert [e["at"] for e in events] == sorted(e["at"] for e in events)
    assert out["tracking_since"] == "2026-12-10 09:00:00"


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.mark.asyncio
async def test_capture_saves_only_when_something_changed(maker, monkeypatch):
    campaigns = [
        _campaign("C1", status="ENABLE"),
        _campaign("C2", modified="2026-12-01 00:00:00"),
    ]
    infos = {"C1": _info(status="ENABLE"), "C2": _info()}
    monkeypatch.setattr(hist, "list_campaigns", lambda _c, _a: campaigns)
    monkeypatch.setattr(hist, "campaign_info", lambda _c, _a, cid: infos[cid])

    async with maker() as s:
        saved, problem = await hist.capture_snapshots(s, None, ADV)
        await s.commit()
        assert (saved, problem) == (2, None)  # primera vez: una foto por campaña

        saved, _ = await hist.capture_snapshots(s, None, ADV)
        await s.commit()
        assert saved == 0  # nada cambió

        infos["C1"] = _info(budget=80, status="ENABLE")
        saved, _ = await hist.capture_snapshots(s, None, ADV)
        await s.commit()
        assert saved == 1
        rows = list(
            await s.scalars(
                select(AdsCampaignSnapshot).where(
                    AdsCampaignSnapshot.campaign_id == "C1"
                )
            )
        )
        assert len(rows) == 2 and rows[-1].state["budget"] == 80.0


@pytest.mark.asyncio
async def test_capture_reports_missing_table_without_raising(maker, monkeypatch):
    monkeypatch.setattr(hist, "list_campaigns", lambda _c, _a: [_campaign()])
    monkeypatch.setattr(hist, "campaign_info", lambda _c, _a, _cid: _info())
    async with maker() as s:

        async def boom(*_a, **_k):
            raise RuntimeError("no such table")

        monkeypatch.setattr(s, "scalars", boom)
        saved, problem = await hist.capture_snapshots(s, None, ADV)
    assert saved == 0 and "ads_campaign_snapshot" in problem


# --- en vivo -------------------------------------------------------------------------------------------------


def _hour(cid, hour, cost):
    return {
        "dimensions": {"campaign_id": cid, "stat_time_hour": f"2026-12-28 {hour:02d}:00:00"},
        "metrics": {"cost": str(cost), "orders": "0", "gross_revenue": "0"},
    }


def _live_raw():
    from datetime import date

    from app.connectors.tiktok_ads_campaigns import RawLive

    on, off, idle = _campaign("ON", status="ENABLE"), _campaign("OFF"), _campaign("IDLE")
    item = {"dimensions": {"campaign_id": "ON", "item_group_id": "P1"}, "metrics": {"cost": "5", "orders": "1", "gross_revenue": "20"}}
    return RawLive(
        day=date(2026, 12, 28),
        timezone="Etc/GMT+9",
        as_of="2026-12-28 17:00:00",
        campaigns=[on, off, idle],
        # IDLE está apagada y no gastó hoy: no trae configuración y no debe salir
        infos={"ON": _info(budget=50, status="ENABLE", items=("P1", "P2")), "OFF": _info()},
        today={
            "ON": {"cost": "10.00", "orders": "2", "gross_revenue": "35.00", "net_cost": "10.00"},
            "OFF": {"cost": "2.00", "orders": "0", "gross_revenue": "0"},
        },
        lifetime={"ON": {"cost": "100", "orders": "9", "gross_revenue": "400"}},
        hourly=[_hour("ON", 5, 4), _hour("ON", 3, 6)],
        recent=[_day("ON", "2026-12-27", 8, 1, 20)],
        items_today={"ON": [item]},
        items_life={"ON": [item]},
    )


def test_live_lists_running_and_spent_today_with_pacing():
    out = hist_live.build_live(_live_raw(), {"P1": {"title": "Santa", "thumb": None}})
    assert [c["campaign_id"] for c in out["campaigns"]] == ["ON", "OFF"]  # la encendida primero; IDLE no sale
    on = out["campaigns"][0]
    assert on["today"]["spend"] == 10.0 and on["today"]["roas"] == 3.5 and on["today"]["cpa"] == 5.0
    assert on["budget"] == 50.0 and on["budget_used"] == 0.2
    assert on["life"]["spend"] == 100.0
    assert [h[0] for h in on["hourly"]] == ["2026-12-28T03", "2026-12-28T05"]  # ordenadas
    assert on["recent"] == [["2026-12-27", 8.0, 1, 20.0]]
    assert [p["product_id"] for p in on["products"]] == ["P1", "P2"]
    assert on["products"][0]["today"]["spend"] == 5.0 and on["products"][1]["selected"] is True
    assert "advertiser_id" not in on["settings"] and "identity_list" not in on["settings"]
    assert out["totals"] == {
        "running": 1, "spent_today": 2, "spend": 12.0, "orders": 2, "revenue": 35.0, "roas": 2.92,
        "budget": 50.0, "budget_used": 0.2,
    }  # fmt: skip


def test_advertiser_now_reads_tiktok_timezone_names():
    from app.connectors.tiktok_ads_campaigns import advertiser_now

    now, name = advertiser_now({"timezone": "Etc/GMT+9"})
    assert name == "Etc/GMT+9" and now.utcoffset().total_seconds() == -9 * 3600
    assert advertiser_now({})[0].utcoffset().total_seconds() == 0
