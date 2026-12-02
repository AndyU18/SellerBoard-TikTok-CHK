"""TikTok Ads (apartado completo): lógica pura, cliente de la Marketing API y validación de entrada.

Todo con datos sintéticos y transporte HTTP simulado: ninguna prueba toca la red ni la cuenta real.
"""

import hashlib
import io
import json
from datetime import date

import httpx
import pytest
from openpyxl import load_workbook
from pydantic import ValidationError

from app import tiktok_ads_logic as lg
from app.connectors.tiktok_ads import TikTokAdsError, TikTokAdsSettings
from app.connectors.tiktok_ads_hub import AdsApi, check_budget, sha256_normalized
from app.tiktok_ads_schemas import (
    ApplyBody,
    AudienceCreate,
    BudgetBody,
    CampaignCreate,
    ReportDef,
    RuleIn,
    SendTestEvent,
    StatusBody,
    UploadByUrl,
)
from app.tiktok_ads_service import prepare_hashes

ADV = "111"


# --- cliente simulado ---------------------------------------------------------------------------------------


class Recorder:
    """Servidor de TikTok de mentira: guarda cada llamada y responde con lo que se le configure."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.responses: dict[str, object] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path.replace("/open_api/v1.3", "")
        reply = self.responses.get(path, {})
        if callable(reply):
            reply = reply(request)
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json={"code": 0, "message": "OK", "data": reply})

    def paths(self) -> list[str]:
        return [c.url.path.replace("/open_api/v1.3", "") for c in self.calls]

    def body(self, index: int = -1) -> dict:
        return json.loads(self.calls[index].content)


def make_api(rec: Recorder, **settings) -> AdsApi:
    cfg = TikTokAdsSettings(access_token="tok", advertiser_ids=f"{ADV},222", **settings)
    http = httpx.Client(base_url="https://business-api.tiktok.com/open_api/v1.3", transport=httpx.MockTransport(rec))
    return AdsApi(cfg, http)


# --- agregación y métricas ----------------------------------------------------------------------------------


def test_aggregate_sums_additive_and_recomputes_ratios():
    rows = [{"k": "a", "spend": 10, "impressions": 1000, "clicks": 20, "conversion": 1},
            {"k": "a", "spend": 30, "impressions": 3000, "clicks": 40, "conversion": 3},
            {"k": "b", "spend": 5, "impressions": 500, "clicks": 0, "conversion": 0}]
    got = {r["k"]: r for r in lg.aggregate(rows, ("k",), ["spend", "ctr", "cpc", "cpm", "cost_per_conversion", "conversion_rate"])}
    assert got["a"]["spend"] == 40 and got["a"]["ctr"] == 1.5  # 60/4000, no el promedio de 2% y 1.33%
    assert got["a"]["cpc"] == pytest.approx(40 / 60, abs=1e-3) and got["a"]["cpm"] == 10
    assert got["a"]["cost_per_conversion"] == 10 and got["a"]["conversion_rate"] == pytest.approx(6.6667, abs=1e-3)
    assert got["b"]["cpc"] is None and got["b"]["cost_per_conversion"] is None  # sin divisor: None, no 0


def test_missing_metrics_stay_none_not_zero():
    [row] = lg.aggregate([{"k": "a", "spend": 3}], ("k",), ["spend", "clicks", "ctr"])
    assert row["spend"] == 3 and row["clicks"] is None and row["ctr"] is None


def test_weighted_frequency_by_impressions():
    rows = [{"k": "a", "impressions": 1000, "frequency": 1.0}, {"k": "a", "impressions": 3000, "frequency": 2.0}]
    [row] = lg.aggregate(rows, ("k",), ["frequency"])
    assert row["frequency"] == 1.75


def test_totals_recompute_over_all_rows():
    rows = [{"spend": 10, "impressions": 1000, "clicks": 10}, {"spend": 30, "impressions": 1000, "clicks": 30}]
    t = lg.totals(rows, ["spend", "ctr"])
    assert t == {"spend": 40, "ctr": 2.0} and lg.totals([], ["spend"]) == {"spend": None}


def test_normalizers_tolerate_missing_and_alternate_fields():
    e = lg.normalize_entity("campaign", {"campaign_id": 7, "campaign_name": "X", "opt_status": "ENABLE", "budget": "12.5"})
    assert e["id"] == "7" and e["status"] == "ENABLE" and e["budget"] == 12.5 and e["adgroup_id"] is None
    ad = lg.normalize_entity("ad", {"ad_id": "a1", "adgroup_id": "g1", "campaign_id": "c1", "video_id": "v1"})
    assert ad["video_id"] == "v1" and ad["adgroup_id"] == "g1"
    pixel = lg.normalize_pixel({"pixel_id": 1, "pixel_code": "PC", "events": [{"event_type": "PURCHASE"}, "raro"]})
    assert pixel["events"] == ["PURCHASE"]
    assert lg.normalize_custom_audience({"custom_audience_id": "9", "cover_num": "1200", "is_valid": True})["size"] == 1200
    assert lg.normalize_video({"video_id": "v", "file_name": "a.mp4", "duration": "12.5"})["duration"] == 12.5


def test_merge_metrics_gives_none_to_entities_without_delivery():
    entities = [lg.normalize_entity("campaign", {"campaign_id": "c1", "campaign_name": "A"}),
                lg.normalize_entity("campaign", {"campaign_id": "c2", "campaign_name": "B"})]
    report = [{"campaign_id": "c1", "spend": 9, "impressions": 100, "clicks": 5}]
    out = lg.merge_metrics(entities, report, "campaign", ["spend", "ctr"])
    assert out[0]["metrics"] == {"spend": 9, "ctr": 5.0} and out[1]["metrics"] == {"spend": None, "ctr": None}


# --- fatiga creativa ----------------------------------------------------------------------------------------


def _days(ad_id: str, clicks: list[int], impressions: int = 1000) -> list[dict]:
    return [{"ad_id": ad_id, "stat_time_day": f"2026-11-{i + 1:02d}", "impressions": impressions, "clicks": c, "spend": 10}
            for i, c in enumerate(clicks)]


def test_fatigue_flags_ctr_collapse_and_orders_worst_first():
    daily = _days("fat", [40] * 5 + [20] * 5) + _days("ok", [30] * 10) + _days("risk", [40] * 5 + [34] * 5)
    out = {r["ad_id"]: r for r in lg.fatigue(daily)}
    assert out["fat"]["status"] == "fatigado" and out["fat"]["ctr_drop"] == 0.5
    assert out["ok"]["status"] == "estable" and out["risk"]["status"] == "en_riesgo"
    assert next(r["ad_id"] for r in lg.fatigue(daily)) == "fat"


def test_fatigue_needs_days_and_volume():
    few = lg.fatigue(_days("new", [40, 20, 10]))
    assert few[0]["status"] == "sin_datos" and few[0]["days"] == 3
    low_volume = lg.fatigue(_days("tiny", [4] * 5 + [1] * 5, impressions=100))
    assert low_volume[0]["status"] == "sin_datos"  # el CTR con 500 impresiones por mitad es ruido


# --- reglas -------------------------------------------------------------------------------------------------


def _ent(id_, status="ENABLE", budget=50.0, **metrics):
    return {"level": "campaign", "id": id_, "name": f"C{id_}", "status": status, "budget": budget, "metrics": metrics}


def _rule(**over) -> lg.Rule:
    base = {"id": 1, "name": "r", "level": "campaign", "lookback_days": 3, "min_spend": 0.0,
            "conditions": ({"metric": "spend", "op": ">=", "value": 20},), "action": "pause"}
    return lg.Rule(**{**base, **over})


def test_pause_rule_only_touches_enabled_entities_with_enough_spend():
    ents = [_ent("1", spend=40, conversion=0), _ent("2", status="DISABLE", spend=40), _ent("3", spend=5)]
    rule = _rule(min_spend=10, conditions=({"metric": "spend", "op": ">=", "value": 20},
                                           {"metric": "conversion", "op": "<=", "value": 0}))
    [p] = lg.evaluate_rule(rule, ents, 100)
    assert (p["entity_id"], p["action"], p["from"], p["to"]) == ("1", "pause", "ENABLE", "DISABLE")
    assert "Gasto >= 20" in p["reason"] and "Conversiones <= 0" in p["reason"]


def test_rule_does_not_act_on_missing_metrics():
    rule = _rule(conditions=({"metric": "cpc", "op": "<", "value": 5},))
    assert lg.evaluate_rule(rule, [_ent("1", spend=50)], 100) == []


def test_enable_and_notify_rules():
    rule = _rule(action="enable", conditions=({"metric": "ctr", "op": ">", "value": 1},))
    got = lg.evaluate_rule(rule, [_ent("1", status="DISABLE", ctr=2), _ent("2", ctr=2)], 100)
    assert [p["action"] for p in got] == ["enable"]
    [n] = lg.evaluate_rule(_rule(action="notify"), [_ent("1", spend=99)], 100)
    assert n["action"] == "notify" and n["to"] is None


def test_budget_rule_respects_step_rule_cap_and_global_cap():
    cond = ({"metric": "spend", "op": ">", "value": 0},)
    up = _rule(action="budget_pct", action_value=20.0, conditions=cond)
    [p] = lg.evaluate_rule(up, [_ent("1", budget=50, spend=10)], 100)
    assert (p["from"], p["to"]) == (50, 60.0)
    capped = lg.evaluate_rule(_rule(action="budget_pct", action_value=50.0, max_budget=70.0, conditions=cond),
                              [_ent("1", budget=60, spend=10)], 100)
    assert capped[0]["to"] == 70.0
    assert lg.evaluate_rule(up, [_ent("1", budget=100, spend=10)], 100) == []  # ya está en el tope global: no hay cambio
    down = _rule(action="budget_pct", action_value=-30.0, conditions=cond)
    assert lg.evaluate_rule(down, [_ent("1", budget=100, spend=10)], 100)[0]["to"] == 70.0


def test_budget_never_goes_below_the_minimum_and_step_is_capped():
    assert lg.next_budget(1.5, -50, None, 100) is None  # 0.75 < mínimo
    assert lg.next_budget(100, 400, None, 1000) == 150.0  # un salto máximo de 50 %
    assert lg.next_budget(10, 10, 11, 100) == 11.0


def test_budget_rule_skips_ads_and_entities_without_budget():
    cond = ({"metric": "spend", "op": ">", "value": 0},)
    rule = _rule(level="ad", action="budget_pct", action_value=10.0, conditions=cond)
    ad = {**_ent("1", spend=5), "level": "ad"}
    assert lg.evaluate_rule(rule, [ad], 100) == []
    no_budget = _rule(action="budget_pct", action_value=10.0, conditions=cond)
    assert lg.evaluate_rule(no_budget, [_ent("1", budget=None, spend=5)], 100) == []


# --- exportación --------------------------------------------------------------------------------------------


def test_xlsx_export_neutralizes_formulas():
    data = lg.rows_to_xlsx("Reporte", [("name", "Nombre"), ("spend", "Gasto")],
                           [{"name": '=HYPERLINK("x")', "spend": 3.5}, {"name": "ok", "spend": 1}], ["nota"])
    ws = load_workbook(io.BytesIO(data)).active
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "'=HYPERLINK(\"x\")" in values and 3.5 in values
    assert all(c.data_type != "f" for row in ws.iter_rows() for c in row)


# --- cliente de la API --------------------------------------------------------------------------------------


def test_structure_follows_pagination():
    rec = Recorder()
    pages = {1: {"list": [{"campaign_id": "a"}], "page_info": {"total_page": 2}},
             2: {"list": [{"campaign_id": "b"}], "page_info": {"total_page": 2}}}
    rec.responses["/campaign/get/"] = lambda r: pages[int(r.url.params["page"])]
    assert [c["campaign_id"] for c in make_api(rec).structure(ADV, "campaign")] == ["a", "b"]
    assert rec.calls[0].headers["Access-Token"] == "tok"


def test_report_chunks_daily_requests_in_30_days_and_flattens_rows():
    rec = Recorder()
    rec.responses["/report/integrated/get/"] = lambda r: {"list": [{
        "dimensions": {"campaign_id": "c1", "stat_time_day": r.url.params["start_date"] + " 00:00:00"},
        "metrics": {"spend": "1.5", "ctr": "-", "clicks": "3"}}], "page_info": {"total_page": 1}}
    rows = make_api(rec).report(ADV, "campaign", ["campaign_id", "stat_time_day"], ["spend", "ctr", "clicks"],
                                date(2026, 1, 1), date(2026, 3, 15))
    assert len(rec.calls) == 3  # 74 días -> 30 + 30 + 14
    assert rows[0] == {"campaign_id": "c1", "stat_time_day": "2026-01-01", "spend": 1.5, "ctr": None, "clicks": 3.0}
    rec2 = Recorder()
    rec2.responses["/report/integrated/get/"] = {"list": [], "page_info": {"total_page": 1}}
    make_api(rec2).report(ADV, "campaign", ["campaign_id"], ["spend"], date(2026, 1, 1), date(2026, 3, 15))
    assert len(rec2.calls) == 1  # sin día no hay tramos


def test_tiktok_error_becomes_exception_without_leaking_the_token():
    rec = Recorder()
    rec.responses["/campaign/get/"] = httpx.Response(200, json={"code": 40001, "message": "No permission"})
    with pytest.raises(TikTokAdsError) as exc:
        make_api(rec).structure(ADV, "campaign")
    assert exc.value.code == 40001 and "tok" not in str(exc.value).replace("No permission", "")


def test_only_configured_advertisers_are_allowed():
    api = make_api(Recorder())
    api.check_advertiser("222")
    with pytest.raises(TikTokAdsError, match="no está configurado"):
        api.check_advertiser("999")
    with pytest.raises(TikTokAdsError):
        api.structure("999", "campaign")


def test_set_status_payload_and_no_delete():
    rec = Recorder()
    api = make_api(rec)
    api.set_status(ADV, "campaign", ["c1", "c2"], "DISABLE")
    assert rec.paths() == ["/campaign/status/update/"]
    assert rec.body() == {"advertiser_id": ADV, "campaign_ids": ["c1", "c2"], "operation_status": "DISABLE"}
    api.set_status(ADV, "adgroup", ["g1"], "ENABLE")
    assert rec.body()["adgroup_ids"] == ["g1"]
    with pytest.raises(TikTokAdsError):
        api.set_status(ADV, "ad", ["a1"], "DELETE")  # borrar no existe en esta app
    assert len(rec.calls) == 2


def test_update_budget_by_level_and_cap():
    rec = Recorder()
    api = make_api(rec, budget_cap=100)
    api.update_budget(ADV, "campaign", "c1", 80)
    assert rec.paths()[-1] == "/campaign/update/" and rec.body()["budget"] == 80
    api.update_budget(ADV, "adgroup", "g1", 40)
    assert rec.paths()[-1] == "/adgroup/budget/update/" and rec.body()["budget"] == [{"adgroup_id": "g1", "budget": 40}]
    for bad in (0, -5, 100.01):
        with pytest.raises(TikTokAdsError):
            api.update_budget(ADV, "campaign", "c1", bad)
    with pytest.raises(TikTokAdsError):
        api.update_budget(ADV, "ad", "a1", 10)
    assert len(rec.calls) == 2  # lo bloqueado nunca llega a TikTok


def test_create_campaign_is_always_created_paused():
    rec = Recorder()
    api = make_api(rec)
    api.create_campaign(ADV, "Black Friday", "TRAFFIC", "BUDGET_MODE_DAY", 30)
    assert rec.body() == {"advertiser_id": ADV, "campaign_name": "Black Friday", "objective_type": "TRAFFIC",
                          "budget_mode": "BUDGET_MODE_DAY", "operation_status": "DISABLE", "budget": 30}
    api.create_campaign(ADV, "Infinito", "REACH", "BUDGET_MODE_INFINITE", None)
    assert "budget" not in rec.body()
    bad_args = (("x", "NOPE", "BUDGET_MODE_DAY", 5), ("x", "TRAFFIC", "OTHER", 5), ("x", "TRAFFIC", "BUDGET_MODE_DAY", None),
                ("x", "TRAFFIC", "BUDGET_MODE_DAY", 500))
    for args in bad_args:
        with pytest.raises(TikTokAdsError):
            api.create_campaign(ADV, *args)
    assert len(rec.calls) == 2


def test_read_only_blocks_every_write_before_any_request():
    rec = Recorder()
    api = make_api(rec, read_only=True)
    writes = [lambda: api.set_status(ADV, "campaign", ["c"], "ENABLE"), lambda: api.update_budget(ADV, "campaign", "c", 5),
              lambda: api.create_campaign(ADV, "n", "TRAFFIC", "BUDGET_MODE_DAY", 5),
              lambda: api.upload_video_url(ADV, "https://x/y.mp4", "y"), lambda: api.delete_custom_audiences(ADV, ["a"]),
              lambda: api.track_test_event("PC", "TEST1", "Search"), lambda: api.download_leads(ADV, "p")]
    for write in writes:
        with pytest.raises(TikTokAdsError) as exc:
            write()
        assert exc.value.code == "read_only"
    assert rec.calls == []
    rec.responses["/campaign/get/"] = {"list": []}
    assert api.structure(ADV, "campaign") == [] and len(rec.calls) == 1  # leer sigue funcionando


def test_custom_audience_uploads_hashes_then_creates():
    rec = Recorder()
    rec.responses["/dmp/custom_audience/file/upload/"] = {"file_path": "/up/1"}
    rec.responses["/dmp/custom_audience/create/"] = {"custom_audience_id": "aud1"}
    h1, h2 = sha256_normalized("A@x.com"), sha256_normalized("b@x.com")
    out = make_api(rec).create_custom_audience(ADV, "Clientes", [h1, h2], "EMAIL_SHA256")
    assert out == {"custom_audience_id": "aud1"}
    assert rec.paths() == ["/dmp/custom_audience/file/upload/", "/dmp/custom_audience/create/"]
    upload = rec.calls[0]
    assert upload.headers["content-type"].startswith("multipart/form-data")
    assert h1.encode() in upload.content and b"a@x.com" not in upload.content  # solo hashes
    assert hashlib.md5(f"{h1}\n{h2}\n".encode()).hexdigest().encode() in upload.content  # firma del archivo
    assert rec.body() == {"advertiser_id": ADV, "custom_audience_name": "Clientes", "file_paths": ["/up/1"],
                          "calculate_type": "EMAIL_SHA256"}


def test_custom_audience_rejects_raw_identifiers_and_bad_kinds():
    rec = Recorder()
    api = make_api(rec)
    with pytest.raises(TikTokAdsError, match="SHA-256"):
        api.create_custom_audience(ADV, "n", ["persona@correo.com"], "EMAIL_SHA256")
    with pytest.raises(TikTokAdsError):
        api.create_custom_audience(ADV, "n", [sha256_normalized("a@b.com")], "IDFA")
    assert rec.calls == []


def test_test_event_needs_test_code_and_hashes_pii():
    rec = Recorder()
    api = make_api(rec)
    with pytest.raises(TikTokAdsError, match="test_event_code"):
        api.track_test_event("PC", "", "Search")
    api.track_test_event("PC", "TEST9", "CompletePayment", {"value": 10, "currency": "USD"}, email=" Ana@X.com ",
                         phone="+1 (555) 010-9999", page_url="https://shop.test", clock=lambda: 1_800_000_000)
    body = rec.body()
    assert body["event_source_id"] == "PC" and body["test_event_code"] == "TEST9"
    [item] = body["data"]
    assert item["user"] == {"email": sha256_normalized("ana@x.com"),
                            "phone_number": sha256_normalized("15550109999", digits_only=True)}
    assert item["event"] == "CompletePayment" and item["event_time"] == 1_800_000_000
    raw = json.dumps(body)
    assert "ana@x" not in raw.lower() and "555" not in raw  # ni el correo ni el teléfono salen en claro


def test_creative_uploads_by_url_and_file():
    rec = Recorder()
    api = make_api(rec)
    api.upload_video_url(ADV, "https://cdn.test/a.mp4", "a")
    assert rec.paths()[-1] == "/file/video/ad/upload/" and rec.body()["upload_type"] == "UPLOAD_BY_URL"
    api.upload_image_file(ADV, b"\x89PNGdata", "pic.png")
    call = rec.calls[-1]
    assert rec.paths()[-1] == "/file/image/ad/upload/" and b"UPLOAD_BY_FILE" in call.content
    assert hashlib.md5(b"\x89PNGdata").hexdigest().encode() in call.content


def test_lead_download_waits_for_the_task_and_parses_csv():
    rec = Recorder()
    rec.responses["/page/lead/task/create/"] = {"task_id": "t1"}
    state = {"n": 0}

    def download(request):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(200, json={"code": 40800, "message": "processing"})
        return httpx.Response(200, text="name,email\nAna,ana@x.com\n", headers={"content-type": "text/csv"})

    rec.responses["/page/lead/task/download/"] = download
    rows = make_api(rec).download_leads(ADV, "p1", poll_seconds=0)
    assert rows == [{"name": "Ana", "email": "ana@x.com"}]
    rec2 = Recorder()
    rec2.responses["/page/lead/task/create/"] = {"task_id": "t1"}
    rec2.responses["/page/lead/task/download/"] = httpx.Response(200, json={"code": 40800, "message": "processing"})
    with pytest.raises(TikTokAdsError, match="sigue en proceso"):
        make_api(rec2).download_leads(ADV, "p1", poll_seconds=0, attempts=2)


# --- identificadores y validación de entrada ----------------------------------------------------------------


def test_hashing_helpers():
    assert sha256_normalized("  Ana@X.com ") == hashlib.sha256(b"ana@x.com").hexdigest()
    assert sha256_normalized("(555) 010-9999", digits_only=True) == hashlib.sha256(b"+5550109999").hexdigest()
    assert sha256_normalized("   ") == "" and sha256_normalized("abc", digits_only=True) == ""
    with pytest.raises(TikTokAdsError):
        check_budget(float("nan"), 100)


def test_prepare_hashes_dedupes_and_counts_rejects():
    emails, rej = prepare_hashes(["a@x.com", "A@X.COM", "sin-arroba", "b@x"], "EMAIL_SHA256", False)
    assert emails == [sha256_normalized("a@x.com")] and rej == 2
    phones, rej = prepare_hashes(["+1 555 010 9999", "555-010-9999", "123"], "PHONE_SHA256", False)
    assert len(phones) == 2 and rej == 1
    good = sha256_normalized("a@x.com")
    hashed, rej = prepare_hashes([good.upper(), "no-es-hash"], "EMAIL_SHA256", True)
    assert hashed == [good] and rej == 1


def test_every_write_schema_requires_confirmation():
    bodies = [(StatusBody, {"advertiser_id": ADV, "level": "campaign", "ids": ["1"], "operation": "DISABLE"}),
              (BudgetBody, {"advertiser_id": ADV, "level": "campaign", "entity_id": "1", "budget": 5}),
              (CampaignCreate, {"advertiser_id": ADV, "name": "n", "objective": "TRAFFIC", "budget": 5}),
              (AudienceCreate, {"advertiser_id": ADV, "name": "n", "kind": "EMAIL_SHA256", "identifiers": ["a@x.com"]}),
              (UploadByUrl, {"advertiser_id": ADV, "kind": "video", "url": "https://x/y.mp4", "file_name": "y"}),
              (SendTestEvent, {"advertiser_id": ADV, "pixel_code": "PC", "test_event_code": "T1", "event": "Search"}),
              (ApplyBody, {"advertiser_id": ADV, "items": [{"rule_id": 1, "entity_id": "1"}]})]
    for model, data in bodies:
        with pytest.raises(ValidationError, match="confirmación"):
            model(**data)
        with pytest.raises(ValidationError, match="confirmación"):
            model(**data, confirm=False)
        assert model(**data, confirm=True)


def test_schemas_reject_bad_input():
    ok = {"advertiser_id": ADV, "confirm": True}
    with pytest.raises(ValidationError):
        StatusBody(**ok, level="campaign", ids=["1"], operation="DELETE")
    with pytest.raises(ValidationError):
        StatusBody(**ok, level="campaign", ids=["1; drop"], operation="ENABLE")
    with pytest.raises(ValidationError):
        StatusBody(**ok, level="campaign", ids=[], operation="ENABLE")
    with pytest.raises(ValidationError):
        BudgetBody(**ok, level="ad", entity_id="1", budget=5)
    with pytest.raises(ValidationError, match="monto"):
        CampaignCreate(**ok, name="n", objective="TRAFFIC", budget_mode="BUDGET_MODE_DAY")
    with pytest.raises(ValidationError, match="https"):
        UploadByUrl(**ok, kind="video", url="http://x/y.mp4", file_name="y")
    with pytest.raises(ValidationError):
        SendTestEvent(**ok, pixel_code="PC", test_event_code="T", event="HackTheGibson")
    with pytest.raises(ValidationError):
        StatusBody(**ok, level="campaign", ids=["1"], operation="ENABLE", extra_field=1)


def test_report_and_rule_validation():
    with pytest.raises(ValidationError, match="Métrica"):
        ReportDef(start=date(2026, 1, 1), end=date(2026, 1, 2), metrics=["spend", "hack"])
    with pytest.raises(ValidationError):
        ReportDef(start=date(2026, 1, 2), end=date(2026, 1, 1))
    with pytest.raises(ValidationError, match="366"):
        ReportDef(start=date(2024, 1, 1), end=date(2026, 1, 1))
    assert ReportDef(start=date(2026, 1, 1), end=date(2026, 1, 2), metrics=["spend", "spend", "ctr"]).metrics == ["spend", "ctr"]
    cond = {"metric": "spend", "op": ">=", "value": 5}
    with pytest.raises(ValidationError, match="porcentaje"):
        RuleIn(name="r", level="campaign", conditions=[cond], action="budget_pct")
    with pytest.raises(ValidationError, match="no en anuncios"):
        RuleIn(name="r", level="ad", conditions=[cond], action="budget_pct", action_value=10)
    with pytest.raises(ValidationError):
        RuleIn(name="r", level="campaign", conditions=[cond], action="budget_pct", action_value=80)
    with pytest.raises(ValidationError):
        RuleIn(name="r", level="campaign", conditions=[{"metric": "x", "op": ">", "value": 1}], action="pause")
    with pytest.raises(ValidationError):
        RuleIn(name="r", level="campaign", conditions=[{"metric": "spend", "op": "~", "value": 1}], action="pause")
    assert RuleIn(name="r", level="campaign", conditions=[cond], action="pause").lookback_days == 3


def test_page_size_respects_each_endpoint_limit():
    """TikTok rechaza (40002) páginas más grandes que su tope por endpoint: píxeles 20, listados de biblioteca 100."""
    rec = Recorder()
    api = make_api(rec)
    api.pixels(ADV)
    api.custom_audiences(ADV)
    api.videos(ADV)
    api.structure(ADV, "campaign")
    sizes = {c.url.path.replace("/open_api/v1.3", ""): int(c.url.params["page_size"]) for c in rec.calls}
    assert sizes == {"/pixel/list/": 20, "/dmp/custom_audience/list/": 100, "/file/video/ad/search/": 100, "/campaign/get/": 200}


def test_custom_conversions_are_requested_per_pixel():
    rec = Recorder()
    rec.responses["/custom_conversion/list/"] = lambda r: {"list": [{"id": r.url.params["event_source_id"]}], "page_info": {"total_page": 1}}
    out = make_api(rec).custom_conversions(ADV, ["PX1", "PX2"])
    assert [c["id"] for c in out] == ["PX1", "PX2"] and all(c.url.params["event_source_type"] == "PIXEL" for c in rec.calls)
    assert make_api(Recorder()).custom_conversions(ADV, []) == []
