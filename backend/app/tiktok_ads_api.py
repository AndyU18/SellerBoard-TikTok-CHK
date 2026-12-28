"""Apartado TikTok Ads (Marketing API de TikTok for Business): lectura, reportes y escritura confirmada.

Lectura (permiso `profit.view`):
  GET  /api/tiktok-ads/status            configuración, anunciantes, catálogos (métricas, objetivos, eventos)
  GET  /api/tiktok-ads/health            qué módulos de la API responden con el token
  GET  /api/tiktok-ads/overview          panorama: conteos, gasto y serie diaria
  GET  /api/tiktok-ads/campaign-history  campañas GMV Max: fechas, rendimiento, productos y cambios (?refresh=)
  GET  /api/tiktok-ads/campaign-live     campañas GMV Max encendidas: hoy, por hora, últimos días y configuración (?refresh=)
  GET  /api/tiktok-ads/structure         campañas / grupos / anuncios con métricas (?level=)
  POST /api/tiktok-ads/reports/run       reporte a medida;  POST /reports/export  (?format=csv|xlsx)
  GET/POST/PUT/DELETE /api/tiktok-ads/saved-reports
  GET  /api/tiktok-ads/creatives/library | /creatives/performance (fatiga)
  GET  /api/tiktok-ads/audiences | /pixels | /leads/forms | /actions (bitácora) | /rules
  POST /api/tiktok-ads/rules/evaluate    propuestas de las reglas (no escribe)

Escritura (permiso `ads.manage`, `confirm: true` obligatorio, todo queda en ops.ads_action_log):
  POST /status/update | /budget | /campaigns | /audiences | /audiences/delete | /creatives/upload-url |
       /creatives/upload-file | /events/test | /leads/download | /rules/apply   y   alta/cambio/baja de /rules

`TTADS_READ_ONLY=true` congela todas las escrituras; `TTADS_BUDGET_CAP` es el tope de presupuesto.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app import tiktok_ads_service as svc
from app.ads_campaign_history import campaign_history
from app.ads_live import campaign_live
from app.auth import CurrentUser, require
from app.connectors.tiktok_ads import TikTokAdsError
from app.connectors.tiktok_ads_hub import (
    AUDIENCE_KINDS,
    BUDGET_MODES,
    OBJECTIVES,
    AdsApi,
)
from app.db import get_session
from app.lang import LangDep, tr
from app.tiktok_ads_logic import DEFAULT_METRICS, LEVELS, metric_catalog, rows_to_xlsx
from app.tiktok_ads_schemas import (
    EVENTS,
    MAX_DAYS,
    ApplyBody,
    AudienceCreate,
    AudienceDelete,
    BudgetBody,
    CampaignCreate,
    Id,
    ReportDef,
    RuleIn,
    SavedReportIn,
    SendTestEvent,
    StatusBody,
    UploadByUrl,
)

router = APIRouter(prefix="/api/tiktok-ads")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
Viewer = Annotated[CurrentUser, Depends(require("profit.view"))]
Manager = Annotated[CurrentUser, Depends(require("ads.manage", writes=True))]
Editor = Annotated[CurrentUser, Depends(require("profit.view", writes=True))]
Days = Annotated[int, Query(ge=1, le=MAX_DAYS)]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_VIDEO_BYTES = 200 * 1024 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024
LOCAL_HTTP_CODES = {"bad_advertiser", "read_only", "budget_cap", "bad_budget"}


# --- dependencias (se sustituyen en las pruebas) -------------------------------------------------------------


def ads_api() -> AdsApi | None:
    """El cliente de la Marketing API, o None si faltan TTADS_ACCESS_TOKEN / TTADS_ADVERTISER_IDS."""
    try:
        return AdsApi()
    except ValidationError:
        return None


ApiDep = Annotated[AdsApi | None, Depends(ads_api)]


def _require_api(api: AdsApi | None) -> AdsApi:
    if api is None:
        raise HTTPException(409, "TikTok Ads no está configurado: faltan TTADS_ACCESS_TOKEN y TTADS_ADVERTISER_IDS en backend/.env")
    return api


def _advertiser(api: AdsApi, advertiser_id: str | None) -> str:
    chosen = advertiser_id or api.settings.advertisers[0]
    if chosen not in api.settings.advertisers:
        raise HTTPException(422, "Ese anunciante no está configurado")
    return chosen


async def _do[T](coro: Awaitable[T]) -> T:
    """Convierte los errores del servicio y de TikTok en respuestas HTTP con un mensaje claro."""
    try:
        return await coro
    except svc.AdsWriteError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    except TikTokAdsError as exc:
        raise HTTPException(422 if str(exc.code) in LOCAL_HTTP_CODES else 502, str(exc)) from exc


# --- configuración y diagnóstico ---------------------------------------------------------------------------


@router.get("/status")
async def get_status(user: Viewer, api: ApiDep) -> dict[str, Any]:
    out: dict[str, Any] = {
        "configured": api is not None, "can_manage": user.can("ads.manage"), "levels": list(LEVELS),
        "metrics": metric_catalog(), "default_metrics": list(DEFAULT_METRICS), "objectives": sorted(OBJECTIVES),
        "budget_modes": sorted(BUDGET_MODES), "audience_kinds": sorted(AUDIENCE_KINDS), "events": list(EVENTS),
        "advertisers": [], "read_only": False, "budget_cap": None,
    }
    if api is None:
        return out
    out["read_only"], out["budget_cap"] = api.settings.read_only, api.settings.budget_cap

    async def info(adv: str) -> dict[str, Any]:
        try:
            d = await asyncio.to_thread(api.advertiser_info, adv)
            return {"id": adv, "name": d.get("name"), "status": d.get("status"), "currency": d.get("currency"),
                    "timezone": d.get("timezone"), "error": None}
        except TikTokAdsError as exc:
            return {"id": adv, "name": None, "status": None, "currency": None, "timezone": None, "error": str(exc)}

    out["advertisers"] = list(await asyncio.gather(*(info(a) for a in api.settings.advertisers)))
    return out


@router.get("/health")
async def get_health(_: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> list[dict[str, Any]]:
    a = _require_api(api)
    return await _do(svc.health(a, _advertiser(a, advertiser_id)))


# --- lectura -----------------------------------------------------------------------------------------------


@router.get("/overview")
async def get_overview(_: Viewer, api: ApiDep, advertiser_id: Id | None = None, days: Days = 30) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.overview(a, _advertiser(a, advertiser_id), days))


@router.get("/campaign-history")
async def get_campaign_history(
    _: Viewer, api: ApiDep, session: SessionDep, advertiser_id: Id | None = None, refresh: bool = False
) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(campaign_history(session, a, _advertiser(a, advertiser_id), refresh))


@router.get("/campaign-live")
async def get_campaign_live(
    _: Viewer, api: ApiDep, session: SessionDep, advertiser_id: Id | None = None, refresh: bool = False
) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(campaign_live(session, a, _advertiser(a, advertiser_id), refresh))


@router.get("/structure")
async def get_structure(
    _: Viewer, api: ApiDep, level: Literal["campaign", "adgroup", "ad"] = "campaign",
    advertiser_id: Id | None = None, days: Days = 7,
    status_filter: Annotated[Literal["ENABLE", "DISABLE"] | None, Query(alias="status")] = None,
) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.structure(a, _advertiser(a, advertiser_id), level, days, status_filter))


@router.get("/creatives/library")
async def get_creative_library(_: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.creative_library(a, _advertiser(a, advertiser_id)))


@router.get("/creatives/performance")
async def get_creative_performance(_: Viewer, api: ApiDep, advertiser_id: Id | None = None,
                                   days: Annotated[int, Query(ge=7, le=90)] = 14) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.creative_performance(a, _advertiser(a, advertiser_id), days))


@router.get("/audiences")
async def get_audiences(_: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.audiences(a, _advertiser(a, advertiser_id)))


@router.get("/pixels")
async def get_pixels(_: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.pixels(a, _advertiser(a, advertiser_id)))


@router.get("/leads/forms")
async def get_lead_forms(_: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.lead_forms(a, _advertiser(a, advertiser_id)))


@router.get("/actions")
async def get_actions(_: Viewer, session: SessionDep, advertiser_id: Id | None = None,
                      limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    return await svc.recent_actions(session, advertiser_id, limit)


# --- reportes ----------------------------------------------------------------------------------------------


@router.post("/reports/run")
async def post_report(req: ReportDef, _: Viewer, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.run_report(a, _advertiser(a, advertiser_id), req))


@router.post("/reports/export")
async def export_report(req: ReportDef, _: Viewer, api: ApiDep, lang: LangDep, advertiser_id: Id | None = None,
                        format: Literal["csv", "xlsx"] = "csv") -> Response:
    from app.tiktok_report_export import table_csv

    a = _require_api(api)
    adv = _advertiser(a, advertiser_id)
    report = await _do(svc.run_report(a, adv, req))
    labels = {c["key"]: tr(lang, c["label"]) for c in report["columns"]}
    stem = f"tiktok_ads_{req.level}_{req.start.isoformat()}_{req.end.isoformat()}"
    if format == "csv":
        rows = [{labels[k]: v for k, v in r.items()} for r in report["rows"]]
        body, media = table_csv(rows), "text/csv; charset=utf-8"
    else:
        notes = [tr(lang, "TikTok Ads · anunciante {adv} · {start} a {end} · nivel {level}",
                    adv=adv, start=req.start, end=req.end, level=req.level)
                 + (tr(lang, " · por día") if req.daily else "")]
        body = rows_to_xlsx(tr(lang, "Reporte"), [(c["key"], labels[c["key"]]) for c in report["columns"]],
                            report["rows"], notes)
        media = XLSX
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{stem}.{format}"'})


@router.get("/saved-reports")
async def get_saved(user: Viewer, session: SessionDep) -> list[dict[str, Any]]:
    return await svc.list_saved(session, user)


@router.post("/saved-reports", status_code=status.HTTP_201_CREATED)
async def post_saved(data: SavedReportIn, user: Editor, session: SessionDep) -> dict[str, Any]:
    return await _do(svc.create_saved(session, user, data))


@router.put("/saved-reports/{report_id}")
async def put_saved(report_id: int, data: SavedReportIn, user: Editor, session: SessionDep) -> dict[str, Any]:
    return await _do(svc.update_saved(session, user, report_id, data))


@router.delete("/saved-reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_saved(report_id: int, user: Editor, session: SessionDep) -> Response:
    await _do(svc.delete_saved(session, user, report_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- escritura: estructura ---------------------------------------------------------------------------------


@router.post("/status/update")
async def post_status(body: StatusBody, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.set_status(session, user, a, body.advertiser_id, body.level, body.ids, body.operation))


@router.post("/budget")
async def post_budget(body: BudgetBody, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.update_budget(session, user, a, body.advertiser_id, body.level, body.entity_id, body.budget))


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def post_campaign(body: CampaignCreate, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.create_campaign(session, user, a, body.advertiser_id, body.name, body.objective,
                                         body.budget_mode, body.budget))


# --- escritura: audiencias, creativos, eventos y leads -----------------------------------------------------


@router.post("/audiences", status_code=status.HTTP_201_CREATED)
async def post_audience(body: AudienceCreate, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.create_audience(session, user, a, body.advertiser_id, body.name, body.kind,
                                         body.identifiers, body.hashed))


@router.post("/audiences/delete")
async def post_audience_delete(body: AudienceDelete, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.delete_audiences(session, user, a, body.advertiser_id, body.ids))


@router.post("/creatives/upload-url")
async def post_upload_url(body: UploadByUrl, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.upload_creative(session, user, a, body.advertiser_id, body.kind, body.file_name, url=body.url))


@router.post("/creatives/upload-file")
async def post_upload_file(
    user: Manager, session: SessionDep, api: ApiDep, file: Annotated[UploadFile, File()],
    advertiser_id: Annotated[str, Form(pattern=r"^[A-Za-z0-9_.-]{1,64}$")],
    kind: Annotated[Literal["video", "image"], Form()], confirm: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    if confirm is not True:
        raise HTTPException(422, "Falta la confirmación: esta acción modifica TikTok Ads (confirm: true)")
    a = _require_api(api)
    limit = MAX_VIDEO_BYTES if kind == "video" else MAX_IMAGE_BYTES
    content = await file.read(limit + 1)
    if not content:
        raise HTTPException(422, "El archivo está vacío")
    if len(content) > limit:
        raise HTTPException(413, f"El archivo pasa el límite de {limit // (1024 * 1024)} MB")
    name = (file.filename or f"{kind}-upload")[:100]
    return await _do(svc.upload_creative(session, user, a, advertiser_id, kind, name, content=content))


@router.post("/events/test")
async def post_test_event(body: SendTestEvent, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    return await _do(svc.send_test_event(session, user, a, body.advertiser_id, body.pixel_code, body.test_event_code,
                                         body.event, body.value, body.currency, body.email, body.phone, body.page_url))


@router.post("/leads/download")
async def post_leads_download(user: Manager, session: SessionDep, api: ApiDep, advertiser_id: Id, page_id: Id) -> Response:
    """Descarga los leads de un formulario como CSV. Contienen datos de personas: solo se entregan, no se guardan."""
    a = _require_api(api)
    rows = await _do(svc.download_leads(session, user, a, advertiser_id, page_id))
    return Response(svc.leads_csv(rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="leads_{page_id}.csv"',
                             "X-Lead-Count": str(len(rows)), "Cache-Control": "no-store"})


# --- automatización ----------------------------------------------------------------------------------------


@router.get("/rules")
async def get_rules(_: Viewer, session: SessionDep) -> list[dict[str, Any]]:
    return await svc.list_rules(session)


@router.post("/rules", status_code=status.HTTP_201_CREATED)
async def post_rule(data: RuleIn, user: Manager, session: SessionDep) -> dict[str, Any]:
    return await _do(svc.create_rule(session, user, data))


@router.put("/rules/{rule_id}")
async def put_rule(rule_id: int, data: RuleIn, _: Manager, session: SessionDep) -> dict[str, Any]:
    return await _do(svc.update_rule(session, rule_id, data))


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_rule(rule_id: int, _: Manager, session: SessionDep) -> Response:
    await _do(svc.delete_rule(session, rule_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/rules/evaluate")
async def post_evaluate(_: Viewer, session: SessionDep, api: ApiDep, advertiser_id: Id | None = None) -> dict[str, Any]:
    """Propuestas con los datos de ahora. No escribe nada en TikTok."""
    a = _require_api(api)
    return await _do(svc.evaluate_rules(session, a, _advertiser(a, advertiser_id)))


@router.post("/rules/apply")
async def post_apply(body: ApplyBody, user: Manager, session: SessionDep, api: ApiDep) -> dict[str, Any]:
    a = _require_api(api)
    items = [(i.rule_id, i.entity_id) for i in body.items]
    results = await _do(svc.apply_rules(session, user, a, body.advertiser_id, items))
    return {"results": results, "applied": sum(1 for r in results if r["status"] == "applied")}
