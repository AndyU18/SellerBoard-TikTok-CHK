"""Servicio del apartado TikTok Ads: orquesta el cliente de la Marketing API, la lógica pura y la base.

- Lecturas: panorama, estructura con métricas, reportes, fatiga creativa, audiencias, píxeles, leads. Cada
  sub-consulta falla por separado (se reporta en `problems`) para que un módulo sin permiso no tire la pantalla.
- Escrituras: TODAS pasan por `audited()`: se ejecutan en un hilo, se registran en `ops.ads_action_log` (ok,
  error o bloqueada) y, si fallan, levantan `AdsWriteError` con un mensaje claro. Las reglas nunca escriben por
  su cuenta: `apply_rules` vuelve a evaluarlas con datos frescos y ejecuta solo lo que sigue cumpliéndose.
- Nada de lo que lee (leads, identificadores) se guarda.

El cliente HTTP es síncrono: aquí se llama con `asyncio.to_thread`.
"""

from __future__ import annotations

import asyncio
import csv
import io
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser
from app.connectors.tiktok_ads import TikTokAdsError
from app.connectors.tiktok_ads_hub import ID_DIMENSION, AdsApi, sha256_normalized
from app.models import AdsActionLog, AdsRule, AdsSavedReport
from app.tiktok_ads_logic import (
    DEFAULT_METRICS,
    METRICS,
    Rule,
    aggregate,
    evaluate_rule,
    fatigue,
    merge_metrics,
    normalize_custom_audience,
    normalize_entity,
    normalize_image,
    normalize_page,
    normalize_pixel,
    normalize_portfolio,
    normalize_saved_audience,
    normalize_video,
    totals,
)
from app.tiktok_ads_schemas import ReportDef, RuleIn, SavedReportIn

Row = dict[str, Any]
ADMIN_PERMISSION = "settings.edit"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
# Códigos de error que genera la propia app antes de llamar a TikTok: la acción queda 'bloqueada', no 'fallida'.
LOCAL_CODES = {"read_only", "budget_cap", "bad_budget", "bad_advertiser", "bad_operation", "bad_objective",
               "bad_budget_mode", "no_budget", "bad_audience_kind", "bad_hashes", "no_test_code", "bad_level"}
PROBES: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("Campañas", "/campaign/get/", {}),
    ("Grupos de anuncios", "/adgroup/get/", {}),
    ("Anuncios", "/ad/get/", {}),
    ("Audiencias de clientes", "/dmp/custom_audience/list/", {}),
    ("Audiencias guardadas", "/dmp/saved_audience/list/", {}),
    ("Píxeles", "/pixel/list/", {}),
    ("Videos del Asset Library", "/file/video/ad/search/", {}),
    ("Imágenes del Asset Library", "/file/image/ad/search/", {}),
    ("Portfolios creativos", "/creative/portfolio/list/", {}),
    ("Formularios de leads", "/page/get/", {}),
)


class AdsWriteError(Exception):
    """Una escritura que no se hizo. `status` es el código HTTP que corresponde (404, 409, 422 o 502)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


async def call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    return await asyncio.to_thread(lambda: fn(*args, **kwargs))


async def safe(label: str, problems: list[str], fn: Callable[..., Any], *args: Any, default: Any = None) -> Any:
    """Corre una lectura; si TikTok la rechaza, anota el problema y devuelve `default`."""
    try:
        return await call(fn, *args)
    except TikTokAdsError as exc:
        problems.append(f"{label}: {exc}")
        return default


def period(days: int, today: date | None = None) -> tuple[date, date]:
    end = today or datetime.now(UTC).date()
    return end - timedelta(days=days - 1), end


# --- lecturas ---------------------------------------------------------------------------------------------


async def health(api: AdsApi, advertiser_id: str) -> list[Row]:
    """Qué módulos de la Marketing API responden con el token actual (una llamada barata por módulo)."""
    api.check_advertiser(advertiser_id)

    def probe(path: str, extra: dict[str, Any]) -> Row:
        try:
            data = api.get(path, {"advertiser_id": advertiser_id, "page_size": 1, **extra})
            return {"ok": True, "error": None, "count": (data.get("page_info") or {}).get("total_number")}
        except TikTokAdsError as exc:
            return {"ok": False, "error": str(exc), "count": None}

    results = await asyncio.gather(*(call(probe, path, extra) for _, path, extra in PROBES))
    return [{"module": name, "endpoint": path, **res} for (name, path, _), res in zip(PROBES, results, strict=True)]


def _status_counts(entities: list[Row]) -> Row:
    enabled = sum(1 for e in entities if e["status"] == "ENABLE")
    return {"total": len(entities), "enabled": enabled, "paused": sum(1 for e in entities if e["status"] == "DISABLE")}


async def overview(api: AdsApi, advertiser_id: str, days: int) -> Row:
    api.check_advertiser(advertiser_id)
    start, end = period(days)
    problems: list[str] = []
    metrics = ["spend", "impressions", "clicks", "ctr", "cpc", "conversion", "cost_per_conversion", "reach"]
    info, camps, groups, ads, series, pixels, audiences, videos = await asyncio.gather(
        safe("anunciante", problems, api.advertiser_info, advertiser_id, default={}),
        safe("campañas", problems, api.structure, advertiser_id, "campaign", default=[]),
        safe("grupos de anuncios", problems, api.structure, advertiser_id, "adgroup", default=[]),
        safe("anuncios", problems, api.structure, advertiser_id, "ad", default=[]),
        safe("reporte", problems, api.report, advertiser_id, "advertiser", ["advertiser_id", "stat_time_day"], metrics,
             start, end, default=[]),
        safe("píxeles", problems, api.pixels, advertiser_id, default=[]),
        safe("audiencias", problems, api.custom_audiences, advertiser_id, default=[]),
        safe("videos", problems, api.videos, advertiser_id, default=[]),
    )
    daily = sorted(aggregate(series, ("stat_time_day",), metrics), key=lambda r: r["stat_time_day"])
    fields = ("advertiser_id", "name", "status", "currency", "timezone", "country", "company", "balance")
    return {
        "advertiser": {k: info.get(k) for k in fields} if info else None,
        "window": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
        "counts": {"campaigns": _status_counts([normalize_entity("campaign", r) for r in camps]),
                   "adgroups": _status_counts([normalize_entity("adgroup", r) for r in groups]),
                   "ads": _status_counts([normalize_entity("ad", r) for r in ads])},
        "assets": {"pixels": len(pixels), "audiences": len(audiences), "videos": len(videos)},
        "totals": totals(series, metrics),
        "series": daily,
        "problems": problems,
    }


async def structure(api: AdsApi, advertiser_id: str, level: str, days: int, status: str | None) -> Row:
    """Campañas / grupos / anuncios con sus métricas del periodo."""
    start, end = period(days)
    metrics = list(DEFAULT_METRICS)
    problems: list[str] = []
    raw = await call(api.structure, advertiser_id, level)
    entities = [normalize_entity(level, r) for r in raw]
    if status:
        entities = [e for e in entities if e["status"] == status]
    report = await safe("reporte", problems, api.report, advertiser_id, level, [ID_DIMENSION[level]], metrics, start, end,
                        default=[])
    rows = merge_metrics(entities, report, level, metrics)
    rows.sort(key=lambda r: -(r["metrics"].get("spend") or 0))
    return {"level": level, "window": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
            "metrics": metrics, "items": rows, "totals": totals(report, metrics), "problems": problems}


BASE_METRICS = ("spend", "impressions", "clicks", "conversion")  # de aquí salen las razones (CTR, CPC, CPM, CPA)


async def run_report(api: AdsApi, advertiser_id: str, req: ReportDef) -> Row:
    """Reporte a medida: nivel + métricas + (opcional) por día. Devuelve columnas, filas y totales.

    Se piden también las métricas base y las razones se recalculan desde sumas, así las filas y los totales
    usan la misma cuenta aunque el usuario solo haya elegido, por ejemplo, el CTR."""
    level = req.level
    id_dim = ID_DIMENSION[level]
    keys = (id_dim, "stat_time_day") if req.daily else (id_dim,)
    wanted = list(dict.fromkeys([*req.metrics, *BASE_METRICS]))
    raw = await call(api.report, advertiser_id, level, list(keys), wanted, req.start, req.end)
    names: dict[str, str | None] = {}
    if level != "advertiser":
        structure_rows = await call(api.structure, advertiser_id, level)
        names = {e["id"]: e["name"] for e in (normalize_entity(level, r) for r in structure_rows)}
    out = []
    for r in aggregate(raw, keys, req.metrics):
        item: Row = {"name": names.get(str(r.get(id_dim))), "id": r.get(id_dim)}
        if req.daily:
            item["day"] = r["stat_time_day"]
        item.update({m: r.get(m) for m in req.metrics})
        out.append(item)
    out.sort(key=lambda r: (r.get("day") or "", -(r.get("spend") or 0)))
    columns = [{"key": "name", "label": "Nombre"}, {"key": "id", "label": "ID"}]
    if req.daily:
        columns.append({"key": "day", "label": "Día"})
    columns += [{"key": m, "label": METRICS[m][0]} for m in req.metrics]
    return {"columns": columns, "rows": out, "totals": totals(raw, req.metrics), "level": level, "daily": req.daily,
            "window": {"start": req.start.isoformat(), "end": req.end.isoformat()}}


async def creative_performance(api: AdsApi, advertiser_id: str, days: int) -> Row:
    """Rendimiento por anuncio y su fatiga (CTR de la primera mitad del periodo contra la segunda)."""
    start, end = period(days)
    problems: list[str] = []
    daily = await safe("reporte por anuncio y día", problems, api.report, advertiser_id, "ad", ["ad_id", "stat_time_day"],
                       ["spend", "impressions", "clicks", "conversion"], start, end, default=[])
    ads = await safe("anuncios", problems, api.structure, advertiser_id, "ad", default=[])
    by_id = {e["id"]: e for e in (normalize_entity("ad", r) for r in ads)}
    agg = {r["ad_id"]: r for r in aggregate(daily, ("ad_id",), ["spend", "impressions", "clicks", "ctr", "conversion"])}
    items = []
    for f in fatigue(daily):
        ad = by_id.get(f["ad_id"], {})
        items.append({**f, "name": ad.get("name"), "ad_status": ad.get("status"), "video_id": ad.get("video_id"),
                      **{k: agg.get(f["ad_id"], {}).get(k) for k in ("spend", "clicks", "ctr", "conversion")}})
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("fatigado", "en_riesgo", "estable", "sin_datos")}
    return {"window": {"start": start.isoformat(), "end": end.isoformat(), "days": days}, "items": items,
            "summary": summary, "problems": problems}


async def creative_library(api: AdsApi, advertiser_id: str) -> Row:
    problems: list[str] = []
    videos, images, portfolios = await asyncio.gather(
        safe("videos", problems, api.videos, advertiser_id, default=[]),
        safe("imágenes", problems, api.images, advertiser_id, default=[]),
        safe("portfolios", problems, api.portfolios, advertiser_id, default=[]),
    )
    return {"videos": [normalize_video(v) for v in videos], "images": [normalize_image(i) for i in images],
            "portfolios": [normalize_portfolio(p) for p in portfolios], "problems": problems}


async def audiences(api: AdsApi, advertiser_id: str) -> Row:
    problems: list[str] = []
    custom, saved = await asyncio.gather(
        safe("audiencias de clientes", problems, api.custom_audiences, advertiser_id, default=[]),
        safe("audiencias guardadas", problems, api.saved_audiences, advertiser_id, default=[]),
    )
    return {"custom": [normalize_custom_audience(a) for a in custom], "saved": [normalize_saved_audience(a) for a in saved],
            "problems": problems}


async def pixels(api: AdsApi, advertiser_id: str) -> Row:
    problems: list[str] = []
    px = await safe("píxeles", problems, api.pixels, advertiser_id, default=[])
    codes = [str(p.get("pixel_code") or p.get("pixel_id")) for p in px if p.get("pixel_code") or p.get("pixel_id")]
    conv = await safe("conversiones personalizadas", problems, api.custom_conversions, advertiser_id, codes, default=[]) if codes else []
    return {"pixels": [normalize_pixel(p) for p in px], "custom_conversions": conv, "problems": problems}


async def lead_forms(api: AdsApi, advertiser_id: str) -> Row:
    problems: list[str] = []
    pages = await safe("formularios", problems, api.lead_pages, advertiser_id, default=[])
    return {"forms": [normalize_page(p) for p in pages], "problems": problems}


def leads_csv(rows: list[Row]) -> bytes:
    """CSV (UTF-8 con BOM) de los leads, con texto neutralizado contra fórmulas. Solo para descargar: no se guarda."""
    from app.exports import BOM, FORMULA_STARTS

    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(cols)
    for r in rows:
        writer.writerow(["'" + v if isinstance(v, str) and v.startswith(FORMULA_STARTS) else v
                         for v in (r.get(c, "") for c in cols)])
    return (BOM + buf.getvalue()).encode("utf-8")


# --- bitácora y escrituras --------------------------------------------------------------------------------


async def log_action(
    session: AsyncSession, user: CurrentUser, advertiser_id: str, action: str, target_type: str | None,
    target_ids: list[str], request: Row, before: Any, status: str, error: str | None, source: str,
) -> None:
    session.add(AdsActionLog(user_id=user.id, user_email=user.email, advertiser_id=advertiser_id, action=action,
                             target_type=target_type, target_ids=target_ids, request=request, before_state=before,
                             status=status, error=error, source=source))
    await session.commit()


async def audited(
    session: AsyncSession, user: CurrentUser, advertiser_id: str, action: str, target_type: str | None,
    target_ids: list[str], request: Row, before: Any, fn: Callable[..., Any], *args: Any, source: str = "manual",
) -> Any:
    """Ejecuta una escritura y la deja en la bitácora, salga bien o mal."""
    try:
        result = await call(fn, *args)
    except TikTokAdsError as exc:
        local = str(exc.code) in LOCAL_CODES
        await log_action(session, user, advertiser_id, action, target_type, target_ids, request, before,
                         "blocked" if local else "error", str(exc), source)
        raise AdsWriteError(422 if local else 502, str(exc)) from exc
    await log_action(session, user, advertiser_id, action, target_type, target_ids, request, before, "ok", None, source)
    return result


async def _before(api: AdsApi, advertiser_id: str, level: str, ids: list[str]) -> list[Row]:
    """Estado actual de las entidades a tocar (para la bitácora). Si alguna no existe, no se ejecuta nada."""
    raw = await call(api.structure, advertiser_id, level)
    found = {e["id"]: e for e in (normalize_entity(level, r) for r in raw)}
    missing = [i for i in ids if i not in found]
    if missing:
        raise AdsWriteError(404, f"No existe en TikTok Ads: {', '.join(missing)}")
    return [{k: found[i][k] for k in ("id", "name", "status", "budget", "budget_mode")} for i in ids]


async def set_status(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, level: str,
                     ids: list[str], operation: str, source: str = "manual") -> Row:
    api.check_advertiser(advertiser_id)
    before = await _before(api, advertiser_id, level, ids)
    await audited(session, user, advertiser_id, "set_status", level, ids, {"operation": operation}, before,
                  api.set_status, advertiser_id, level, ids, operation, source=source)
    return {"changed": ids, "operation": operation, "before": before}


async def update_budget(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, level: str,
                        entity_id: str, budget: float, source: str = "manual") -> Row:
    api.check_advertiser(advertiser_id)
    before = await _before(api, advertiser_id, level, [entity_id])
    await audited(session, user, advertiser_id, "update_budget", level, [entity_id], {"budget": budget}, before,
                  api.update_budget, advertiser_id, level, entity_id, budget, source=source)
    return {"entity_id": entity_id, "budget": budget, "before": before[0]["budget"]}


async def create_campaign(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, name: str,
                          objective: str, budget_mode: str, budget: float | None) -> Row:
    api.check_advertiser(advertiser_id)
    request = {"name": name, "objective": objective, "budget_mode": budget_mode, "budget": budget}
    result = await audited(session, user, advertiser_id, "create_campaign", "campaign", [], request, None,
                           api.create_campaign, advertiser_id, name, objective, budget_mode, budget)
    return {"created": result, "status": "DISABLE", "note": "La campaña se creó APAGADA: enciéndela cuando esté lista."}


def prepare_hashes(identifiers: list[str], kind: str, already_hashed: bool) -> tuple[list[str], int]:
    """Identificadores -> SHA-256 normalizados y sin repetir. Devuelve (hashes, descartados)."""
    out: dict[str, None] = {}
    rejected = 0
    for raw in identifiers:
        h = ""
        if already_hashed:
            h = raw.strip().lower()
            h = h if HEX64.match(h) else ""
        elif kind == "EMAIL_SHA256":
            if "@" in raw and "." in raw.split("@")[-1]:
                h = sha256_normalized(raw)
        else:
            digits = "".join(ch for ch in raw if ch.isdigit())
            if 7 <= len(digits) <= 15:
                h = sha256_normalized(raw, digits_only=True)
        if h:
            out[h] = None
        else:
            rejected += 1
    return list(out), rejected


async def create_audience(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, name: str,
                          kind: str, identifiers: list[str], hashed: bool) -> Row:
    api.check_advertiser(advertiser_id)
    hashes, rejected = prepare_hashes(identifiers, kind, hashed)
    request = {"name": name, "kind": kind, "submitted": len(hashes), "rejected": rejected}  # nunca los identificadores
    if not hashes:
        await log_action(session, user, advertiser_id, "create_audience", "audience", [], request, None, "blocked",
                         "ningún identificador válido", "manual")
        raise AdsWriteError(422, "Ningún identificador válido: revisa que sean correos o teléfonos")
    result = await audited(session, user, advertiser_id, "create_audience", "audience", [], request, None,
                           api.create_custom_audience, advertiser_id, name, hashes, kind)
    return {"created": result, "submitted": len(hashes), "rejected": rejected}


async def delete_audiences(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str,
                           ids: list[str]) -> Row:
    api.check_advertiser(advertiser_id)
    existing = {a["id"]: a for a in (normalize_custom_audience(r) for r in await call(api.custom_audiences, advertiser_id))}
    missing = [i for i in ids if i not in existing]
    if missing:
        raise AdsWriteError(404, f"No existe la audiencia: {', '.join(missing)}")
    await audited(session, user, advertiser_id, "delete_audience", "audience", ids, {}, [existing[i] for i in ids],
                  api.delete_custom_audiences, advertiser_id, ids)
    return {"deleted": ids}


async def upload_creative(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, kind: str,
                          file_name: str, *, url: str | None = None, content: bytes | None = None) -> Row:
    api.check_advertiser(advertiser_id)
    if url:
        request: Row = {"kind": kind, "file_name": file_name, "source": "url", "url": url}
        fn = api.upload_video_url if kind == "video" else api.upload_image_url
        args: tuple[Any, ...] = (advertiser_id, url, file_name)
    else:
        request = {"kind": kind, "file_name": file_name, "source": "file", "bytes": len(content or b"")}
        fn = api.upload_video_file if kind == "video" else api.upload_image_file
        args = (advertiser_id, content or b"", file_name)
    result = await audited(session, user, advertiser_id, "upload_creative", "creative", [], request, None, fn, *args)
    return {"uploaded": result}


async def send_test_event(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str, pixel_code: str,
                          test_event_code: str, event: str, value: float | None, currency: str | None,
                          email: str | None, phone: str | None, page_url: str | None) -> Row:
    api.check_advertiser(advertiser_id)
    props: Row = {k: v for k, v in (("value", value), ("currency", currency)) if v is not None}
    request = {"pixel_code": pixel_code, "event": event, "properties": props, "has_email": bool(email),
               "has_phone": bool(phone), "test": True}
    result = await audited(session, user, advertiser_id, "test_event", "event", [pixel_code], request, None,
                           api.track_test_event, pixel_code, test_event_code, event, props, email, phone, page_url)
    return {"sent": result, "note": "Evento de prueba enviado: míralo en Events Manager → Probar eventos."}


async def download_leads(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str,
                         page_id: str) -> list[Row]:
    """Descarga los leads de un formulario. Queda en bitácora (de qué formulario), nunca su contenido."""
    api.check_advertiser(advertiser_id)
    return await audited(session, user, advertiser_id, "download_leads", "lead_form", [page_id], {}, None,
                         api.download_leads, advertiser_id, page_id)


# --- reglas de automatización -----------------------------------------------------------------------------


def to_rule(row: AdsRule) -> Rule:
    return Rule(id=row.id, name=row.name, level=row.level, lookback_days=row.lookback_days,
                min_spend=float(row.min_spend), conditions=tuple(row.conditions), action=row.action,
                action_value=float(row.action_value) if row.action_value is not None else None,
                max_budget=float(row.max_budget) if row.max_budget is not None else None)


def rule_out(row: AdsRule) -> Row:
    return {"id": row.id, "name": row.name, "description": row.description, "level": row.level,
            "lookback_days": row.lookback_days, "min_spend": float(row.min_spend), "conditions": row.conditions,
            "action": row.action, "action_value": float(row.action_value) if row.action_value is not None else None,
            "max_budget": float(row.max_budget) if row.max_budget is not None else None, "enabled": row.enabled,
            "owner_email": row.owner_email,
            "updated_at": row.updated_at.isoformat(timespec="seconds") if row.updated_at else None}


async def list_rules(session: AsyncSession) -> list[Row]:
    return [rule_out(r) for r in await session.scalars(select(AdsRule).order_by(func.lower(AdsRule.name)))]


async def _unique_rule_name(session: AsyncSession, name: str, exclude: int | None) -> None:
    stmt = select(AdsRule.id).where(func.lower(AdsRule.name) == name.lower())
    if exclude is not None:
        stmt = stmt.where(AdsRule.id != exclude)
    if await session.scalar(stmt.limit(1)) is not None:
        raise AdsWriteError(409, f"Ya existe una regla llamada «{name}»")


def _apply_rule_fields(row: AdsRule, data: RuleIn) -> None:
    row.name, row.description, row.level = data.name, data.description, data.level
    row.lookback_days, row.min_spend = data.lookback_days, Decimal(str(data.min_spend))
    row.conditions = [c.model_dump() for c in data.conditions]
    row.action = data.action
    row.action_value = Decimal(str(data.action_value)) if data.action_value is not None else None
    row.max_budget = Decimal(str(data.max_budget)) if data.max_budget is not None else None
    row.enabled = data.enabled
    row.updated_at = datetime.now(UTC)


async def create_rule(session: AsyncSession, user: CurrentUser, data: RuleIn) -> Row:
    await _unique_rule_name(session, data.name, None)
    row = AdsRule(owner_id=user.id, owner_email=user.email)
    _apply_rule_fields(row, data)
    session.add(row)
    await session.commit()
    return rule_out(row)


async def update_rule(session: AsyncSession, rule_id: int, data: RuleIn) -> Row:
    row = await session.get(AdsRule, rule_id)
    if row is None:
        raise AdsWriteError(404, "Regla no encontrada")
    await _unique_rule_name(session, data.name, rule_id)
    _apply_rule_fields(row, data)
    await session.commit()
    return rule_out(row)


async def delete_rule(session: AsyncSession, rule_id: int) -> None:
    row = await session.get(AdsRule, rule_id)
    if row is None:
        raise AdsWriteError(404, "Regla no encontrada")
    await session.delete(row)
    await session.commit()


async def evaluate_rules(session: AsyncSession, api: AdsApi, advertiser_id: str,
                         rule_ids: list[int] | None = None) -> Row:
    """Propuestas de las reglas activas con datos de TikTok de este momento. No escribe nada."""
    api.check_advertiser(advertiser_id)
    stmt = select(AdsRule).where(AdsRule.enabled.is_(True))
    if rule_ids:
        stmt = stmt.where(AdsRule.id.in_(rule_ids))
    rules = [to_rule(r) for r in await session.scalars(stmt.order_by(AdsRule.id))]
    problems: list[str] = []
    entities_by_level: dict[str, list[Row]] = {}
    reports: dict[tuple[str, int], list[Row]] = {}
    proposals: list[Row] = []
    cap = api.settings.budget_cap
    for rule in rules:
        if rule.level not in entities_by_level:
            raw = await safe(f"estructura {rule.level}", problems, api.structure, advertiser_id, rule.level, default=[])
            entities_by_level[rule.level] = [normalize_entity(rule.level, r) for r in raw]
        key = (rule.level, rule.lookback_days)
        if key not in reports:
            start, end = period(rule.lookback_days)
            reports[key] = await safe(f"reporte {rule.level}", problems, api.report, advertiser_id, rule.level,
                                      [ID_DIMENSION[rule.level]], list(METRICS), start, end, default=[])
        entities = merge_metrics(entities_by_level[rule.level], reports[key], rule.level, list(METRICS))
        proposals += evaluate_rule(rule, entities, cap)
    return {"rules_evaluated": len(rules), "proposals": proposals, "budget_cap": cap,
            "read_only": api.settings.read_only, "problems": problems}


async def apply_rules(session: AsyncSession, user: CurrentUser, api: AdsApi, advertiser_id: str,
                      items: list[tuple[int, str]]) -> list[Row]:
    """Aplica propuestas elegidas. Se recalculan: solo se ejecuta lo que HOY sigue cumpliendo la regla."""
    current = await evaluate_rules(session, api, advertiser_id, sorted({rid for rid, _ in items}))
    index = {(p["rule_id"], p["entity_id"]): p for p in current["proposals"]}
    results: list[Row] = []
    for rule_id, entity_id in items:
        p = index.get((rule_id, entity_id))
        base = {"rule_id": rule_id, "entity_id": entity_id}
        if p is None:
            results.append({**base, "status": "skipped", "message": "Ya no cumple la regla (o la regla está apagada)."})
            continue
        try:
            if p["action"] in ("pause", "enable"):
                await set_status(session, user, api, advertiser_id, p["level"], [entity_id], p["to"], source="rule")
            elif p["action"] == "budget_pct":
                await update_budget(session, user, api, advertiser_id, p["level"], entity_id, float(p["to"]),
                                    source="rule")
            else:
                results.append({**base, "status": "skipped", "message": "Regla de aviso: no cambia nada en TikTok."})
                continue
            results.append({**base, "status": "applied", "action": p["action"], "from": p["from"], "to": p["to"]})
        except AdsWriteError as exc:
            results.append({**base, "status": "failed", "message": exc.message})
    return results


# --- reportes guardados -----------------------------------------------------------------------------------


def can_edit(row: AdsSavedReport, user: CurrentUser) -> bool:
    return user.can(ADMIN_PERMISSION) or row.owner_id == user.id


def saved_out(row: AdsSavedReport, user: CurrentUser) -> Row:
    return {"id": row.id, "name": row.name, "definition": row.definition, "is_shared": row.is_shared,
            "owner_email": row.owner_email, "can_edit": can_edit(row, user),
            "updated_at": row.updated_at.isoformat(timespec="seconds") if row.updated_at else None}


async def list_saved(session: AsyncSession, user: CurrentUser) -> list[Row]:
    rows = await session.scalars(select(AdsSavedReport).order_by(func.lower(AdsSavedReport.name)))
    return [saved_out(r, user) for r in rows if r.is_shared or can_edit(r, user)]


async def _saved_row(session: AsyncSession, user: CurrentUser, report_id: int) -> AdsSavedReport:
    row = await session.get(AdsSavedReport, report_id)
    if row is None or not (row.is_shared or can_edit(row, user)):
        raise AdsWriteError(404, "Reporte no encontrado")
    return row


async def _unique_saved_name(session: AsyncSession, owner_id: Any, name: str, exclude: int | None) -> None:
    own = AdsSavedReport.owner_id.is_(None) if owner_id is None else AdsSavedReport.owner_id == owner_id
    stmt = select(AdsSavedReport.id).where(own, func.lower(AdsSavedReport.name) == name.lower())
    if exclude is not None:
        stmt = stmt.where(AdsSavedReport.id != exclude)
    if await session.scalar(stmt.limit(1)) is not None:
        raise AdsWriteError(409, f"Ya tienes un reporte llamado «{name}»")


async def create_saved(session: AsyncSession, user: CurrentUser, data: SavedReportIn) -> Row:
    await _unique_saved_name(session, user.id, data.name, None)
    row = AdsSavedReport(name=data.name, definition=data.definition.model_dump(), owner_id=user.id,
                         owner_email=user.email, is_shared=data.is_shared)
    session.add(row)
    await session.commit()
    return saved_out(row, user)


async def update_saved(session: AsyncSession, user: CurrentUser, report_id: int, data: SavedReportIn) -> Row:
    row = await _saved_row(session, user, report_id)
    if not can_edit(row, user):
        raise AdsWriteError(403, "Solo quien lo creó (o un administrador) puede cambiarlo")
    await _unique_saved_name(session, row.owner_id, data.name, row.id)
    row.name, row.definition, row.is_shared = data.name, data.definition.model_dump(), data.is_shared
    row.updated_at = datetime.now(UTC)
    await session.commit()
    return saved_out(row, user)


async def delete_saved(session: AsyncSession, user: CurrentUser, report_id: int) -> None:
    row = await _saved_row(session, user, report_id)
    if not can_edit(row, user):
        raise AdsWriteError(403, "Solo quien lo creó (o un administrador) puede borrarlo")
    await session.delete(row)
    await session.commit()


async def recent_actions(session: AsyncSession, advertiser_id: str | None, limit: int) -> list[Row]:
    stmt = select(AdsActionLog).order_by(AdsActionLog.id.desc()).limit(limit)
    if advertiser_id:
        stmt = stmt.where(AdsActionLog.advertiser_id == advertiser_id)
    return [{"id": a.id, "at": a.created_at.isoformat(timespec="seconds"), "user": a.user_email,
             "advertiser_id": a.advertiser_id, "action": a.action, "target_type": a.target_type,
             "target_ids": a.target_ids, "request": a.request, "before": a.before_state, "status": a.status,
             "error": a.error, "source": a.source}
            for a in await session.scalars(stmt)]
