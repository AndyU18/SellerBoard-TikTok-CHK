"""Contenido -> ventas: desfase, ranking, SKU, mezcla diaria por origen y lecturas clave (funciones puras)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.content_sales import (
    build_content,
    build_skus,
    concentration,
    daily_sources,
    findings_for,
    lag_days,
    lag_distribution,
    weighted_median,
)

POSTED = datetime(2026, 11, 10, 15, 0, tzinfo=UTC)
VIDEOS = {
    "v1": {"username": "ana", "title": "Video 1", "started_at": POSTED, "views": 2000}
}
LIVES = {
    "l1": {
        "username": "ben",
        "title": "Live",
        "started_at": datetime(2026, 11, 20, 18, 0, tzinfo=UTC),
        "views": None,
    }
}


def order(
    oid, day, ctype="VIDEO", cid="v1", sku="A", units=1, sales=20.0, creator="ana"
):
    return {
        "order_id": oid,
        "order_day": day,
        "creator": creator,
        "content_type": ctype,
        "content_id": cid,
        "sku": sku,
        "units": units,
        "sales": sales,
    }


def test_lag_days_handles_timezone_slip_and_missing_dates():
    assert lag_days(date(2026, 11, 10), POSTED) == 0
    assert lag_days(date(2026, 11, 9), POSTED) == 0  # un día de desfase de zona horaria
    assert lag_days(date(2026, 11, 8), POSTED) is None
    assert lag_days(date(2026, 12, 20), POSTED) == 40
    assert lag_days(date(2026, 12, 20), None) is None


def test_weighted_median_uses_units_as_weight():
    assert weighted_median([(0, 1), (10, 9)]) == 10.0
    assert weighted_median([(1, 5), (5, 5)]) == 1.0
    assert weighted_median([]) is None


def test_lag_distribution_buckets_and_cumulative():
    dist = lag_distribution([(0, 10), (1, 10), (5, 20), (40, 60)])
    by = {b["bucket"]: b for b in dist["buckets"]}
    assert dist["units"] == 100
    assert (
        by["0"]["units"] == 10 and by["3-7"]["units"] == 20 and by["31+"]["units"] == 60
    )
    assert by["3-7"]["cumulative"] == pytest.approx(0.4)
    assert dist["buckets"][-1]["cumulative"] == pytest.approx(1.0)
    assert dist["median_days"] == 40.0


def test_content_rows_sum_orders_units_and_skus_and_skip_unknown_content():
    orders = [
        order("o1", date(2026, 11, 11), units=2, sales=40, sku="A"),
        order("o2", date(2026, 11, 11), units=1, sales=10, sku="B"),
        order("o3", date(2026, 12, 20), units=1, sales=25, sku="A"),
        order(
            "o4",
            date(2026, 11, 22),
            ctype="LIVE",
            cid="l1",
            units=3,
            sales=60,
            creator="ben",
        ),
        order("o5", date(2026, 11, 22), cid="desconocido"),
    ]
    rows = build_content(orders, VIDEOS, LIVES)
    assert [r["id"] for r in rows] == ["v1", "l1"]  # por venta
    video = rows[0]
    assert video["units"] == 4 and video["orders"] == 3 and video["sales"] == 75.0
    assert video["sales_per_1k_views"] == pytest.approx(37.5)
    assert [s["sku"] for s in video["skus"]] == ["A", "B"] and video["skus"][0][
        "units"
    ] == 3
    assert rows[1]["sales_per_1k_views"] is None  # un LIVE no tiene vistas


def test_sku_rows_show_dependence_on_the_best_content():
    videos = {
        **VIDEOS,
        "v2": {"username": "cy", "title": None, "started_at": POSTED, "views": 10},
    }
    orders = [
        order(
            "o1",
            date(2026, 11, 11),
            cid="v1",
            sales=80,
            units=4,
            sku="A",
            creator="ana",
        ),
        order(
            "o2", date(2026, 11, 12), cid="v2", sales=20, units=1, sku="A", creator="cy"
        ),
        order(
            "o3",
            date(2026, 11, 12),
            ctype="LIVE",
            cid="l1",
            sales=10,
            units=1,
            sku="B",
            creator="ben",
        ),
    ]
    rows = build_skus(orders, videos, LIVES)
    a = next(r for r in rows if r["sku"] == "A")
    assert a["units"] == 5 and a["contents"] == 2 and a["creators"] == 2
    assert a["top_content_share"] == pytest.approx(0.8)
    assert next(r for r in rows if r["sku"] == "B")["live_units"] == 1


def test_daily_sources_split_and_other_never_negative():
    traffic = [
        (date(2026, 12, 1), "ALL", 100.0),
        (date(2026, 12, 1), "VIDEO", 60.0),
        (date(2026, 12, 1), "LIVE", 5.0),
        (date(2026, 12, 1), "PRODUCT_CARD", 25.0),
        (date(2026, 12, 2), "ALL", 10.0),
        (
            date(2026, 12, 2),
            "VIDEO",
            30.0,
        ),  # el total del origen supera a ALL: no hay "otros" negativos
    ]
    out = daily_sources(traffic)
    assert out["days"][0]["other"] == pytest.approx(10.0)
    assert out["days"][1]["other"] == 0.0
    assert out["total"] == pytest.approx(130.0)
    assert out["shares"]["video"] == pytest.approx(90 / 130, abs=1e-3)
    assert (
        daily_sources([])["total"] == 0 and daily_sources([])["shares"]["video"] == 0.0
    )


def test_concentration_of_the_top_tenth():
    contents = [{"sales": 100.0}] + [{"sales": 10.0}] * 9 + [{"sales": 0.0}]
    out = concentration(contents)
    assert out["top_n"] == 1 and out["top_share"] == pytest.approx(100 / 190, abs=1e-3)
    assert concentration([])["top_share"] is None


def test_findings_codes_and_noise_guard():
    sources = daily_sources(
        [(date(2026, 12, 1), "ALL", 100.0), (date(2026, 12, 1), "VIDEO", 80.0)]
    )
    conc = {"contents": 20, "top_n": 2, "top_share": 0.6}
    slow = lag_distribution([(40, 100)])
    fast = lag_distribution([(0, 100)])
    tiny = lag_distribution([(0, 3)])
    out = findings_for(
        sources=sources,
        conc=conc,
        lag={"video": slow, "live": tiny},
        unlinked_share=0.2,
    )
    codes = {f["code"]: f for f in out}
    assert codes["content_share"]["share"] == pytest.approx(0.8)
    assert (
        "concentrated" in codes
        and codes["slow_burn"]["kind"] == "video"
        and "unlinked" in codes
    )
    assert not any(
        f.get("kind") == "live" for f in out
    )  # 3 unidades: no se concluye nada
    assert any(
        f["code"] == "fast_decay"
        for f in findings_for(
            sources=sources, conc=conc, lag={"video": fast}, unlinked_share=0
        )
    )
