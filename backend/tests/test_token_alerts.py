"""Alertas de vencimiento de tokens: reglas puras con fechas a mano, lectura de archivos y el flujo hasta Alertas (ES y EN)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_planner import env  # noqa: F401  (fixture con la base en memoria)

from app.alerts import build_alerts
from app.token_alerts import TokenSource, refresh_expiries, token_alerts_from

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _in(days: float) -> datetime:
    return NOW + timedelta(days=days)


def test_only_expired_or_soon_expiring_tokens_alert_with_the_right_severity():
    alerts = token_alerts_from(
        {"tiktok_shop": _in(-2), "tiktok_creator": _in(5), "tiktok_organic": _in(20), "other": _in(90)}, NOW
    )
    by_id = {a["id"]: a for a in alerts}
    assert set(by_id) == {"token:expired:tiktok_shop", "token:expiring:tiktok_creator", "token:expiring:tiktok_organic"}
    assert by_id["token:expired:tiktok_shop"]["severity"] == "critical"
    assert by_id["token:expiring:tiktok_creator"]["severity"] == "critical"  # quedan 5 d (<= 7)
    assert by_id["token:expiring:tiktok_organic"]["severity"] == "warning"
    assert all(a["category"] == "sync" for a in alerts)
    assert "vence en 5 d" in by_id["token:expiring:tiktok_creator"]["title"]
    assert _in(5).date().isoformat() in by_id["token:expiring:tiktok_creator"]["detail"]


def test_boundaries_and_empty_input():
    assert token_alerts_from({}, NOW) == []
    assert token_alerts_from({"tiktok_shop": _in(31)}, NOW) == []
    assert token_alerts_from({"tiktok_shop": _in(30)}, NOW)[0]["severity"] == "warning"
    assert token_alerts_from({"tiktok_shop": _in(7)}, NOW)[0]["severity"] == "critical"
    assert token_alerts_from({"tiktok_shop": NOW}, NOW)[0]["id"] == "token:expired:tiktok_shop"  # vence justo ahora
    assert "vence en 1 d" in token_alerts_from({"tiktok_shop": _in(0.2)}, NOW)[0]["title"]  # nunca "0 d"


def test_alerts_are_translated_to_english():
    es = token_alerts_from({"tiktok_creator": _in(-1), "tiktok_organic": _in(12)}, NOW)
    en = token_alerts_from({"tiktok_creator": _in(-1), "tiktok_organic": _in(12)}, NOW, "en")
    assert [a["id"] for a in es] == [a["id"] for a in en]
    text = " ".join(a["title"] + " " + a["detail"] for a in en)
    assert "TikTok Creator must be re-authorized: its refresh token has expired" in text
    assert "The TikTok organic refresh token expires in 12 d" in text
    assert "Re-authorize the account before then" in text
    assert "vence" not in text and "orgánico" not in text and "renovación" not in text


def _write(path, **data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_refresh_expiries_reads_dates_only_and_takes_the_earliest_account(tmp_path):
    shop = _write(tmp_path / "shop.json", access_token="A", refresh_token="R", refresh_token_expire_in=int(_in(40).timestamp()))
    first = _write(tmp_path / "o1.json", access_token="A", refresh_token="R", refresh_expires_at=_in(9).timestamp())
    second = _write(tmp_path / "o2.json", access_token="A", refresh_token="R", refresh_expires_at=_in(300).timestamp())
    no_refresh = _write(tmp_path / "o3.json", access_token="A", refresh_expires_at=_in(1).timestamp())
    sources = [
        TokenSource("tiktok_shop", (shop,), "refresh_token_expire_in"),
        TokenSource("tiktok_organic", (second, first, no_refresh, tmp_path / "missing.json"), "refresh_expires_at"),
    ]
    found = refresh_expiries(sources)
    assert set(found) == {"tiktok_shop", "tiktok_organic"}
    assert abs((found["tiktok_organic"] - _in(9)).total_seconds()) < 1  # la primera en vencer, no la última
    assert abs((found["tiktok_shop"] - _in(40)).total_seconds()) < 1
    assert all(isinstance(v, datetime) for v in found.values())  # solo fechas, nunca un token


@pytest.mark.asyncio
async def test_token_alert_flows_into_build_alerts(env, monkeypatch, tmp_path):  # noqa: F811
    _client, maker = env
    expiring = _write(
        tmp_path / "creator.json",
        access_token="A",
        refresh_token="R",
        refresh_token_expire_in=int((datetime.now(UTC) + timedelta(days=3)).timestamp()),
    )
    monkeypatch.setattr(
        "app.token_alerts.default_sources", lambda: [TokenSource("tiktok_creator", (expiring,), "refresh_token_expire_in")]
    )
    async with maker() as s:
        es = (await build_alerts(s))["alerts"]
        en = (await build_alerts(s, lang="en"))["alerts"]
    ids = [a["id"] for a in es if a["id"].startswith("token:")]
    assert ids == ["token:expiring:tiktok_creator"] == [a["id"] for a in en if a["id"].startswith("token:")]
    assert next(a for a in es if a["id"] == ids[0])["severity"] == "critical"
    assert "refresh token expires in 3 d" in next(a for a in en if a["id"] == ids[0])["title"]
