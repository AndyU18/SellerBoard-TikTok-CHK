"""Lectura de las campañas GMV Max de TikTok Ads (solo GET): lista, configuración, rendimiento y productos.

Todo el gasto de la cuenta es GMV Max y el reporte normal no lo incluye, así que el hub (que lee campañas
normales) no ve nada. Aquí se leen los cuatro datos que sí entrega /gmv_max/*:
  - /gmv_max/campaign/get/      lista (nombre, estado, creada, modificada)
  - /campaign/gmv_max/info/     configuración (presupuesto, ROAS objetivo, productos, calendario)
  - /gmv_max/report/get/        rendimiento (gasto, pedidos, ingresos, ROI) por campaña, por día y por producto
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.connectors.tiktok_ads import (
    MAX_DAYS_PER_REQUEST,
    TikTokAdsClient,
    TikTokAdsError,
)

PROMOTION_TYPES = ["PRODUCT_GMV_MAX", "LIVE_GMV_MAX"]
METRICS = ["cost", "orders", "gross_revenue", "roi"]
PAGE = 1000
WORKERS = 4
RETRIES = 3
HISTORY_DAYS = 400  # tope de lectura hacia atrás desde hoy


@dataclass
class RawCampaigns:
    """Lo leído tal cual de TikTok, sin interpretar. `problems` dice qué pieza no se pudo leer."""

    campaigns: list[dict[str, Any]] = field(default_factory=list)
    infos: dict[str, dict[str, Any]] = field(default_factory=dict)
    totals: dict[str, dict[str, Any]] = field(default_factory=dict)
    items: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    daily: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _get(client: TikTokAdsClient, path: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET con reintentos ante cortes de red (TikTok a veces cierra la conexión sin responder)."""
    for attempt in range(RETRIES):
        try:
            return client.get(path, params)
        except httpx.HTTPError:
            if attempt == RETRIES - 1:
                raise TikTokAdsError(
                    "network", f"sin respuesta de TikTok en {path}"
                ) from None
            time.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")


def list_campaigns(client: TikTokAdsClient, advertiser_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = 1
    while True:
        data = _get(
            client,
            "/gmv_max/campaign/get/",
            {
                "advertiser_id": advertiser_id,
                "filtering": json.dumps({"gmv_max_promotion_types": PROMOTION_TYPES}),
                "page": page,
                "page_size": 100,
            },
        )
        out.extend(data.get("list") or [])
        if page >= int((data.get("page_info") or {}).get("total_page") or 1):
            return out
        page += 1


def campaign_info(
    client: TikTokAdsClient, advertiser_id: str, campaign_id: str
) -> dict[str, Any]:
    return _get(
        client,
        "/campaign/gmv_max/info/",
        {"advertiser_id": advertiser_id, "campaign_id": campaign_id},
    )


def _report(
    client: TikTokAdsClient,
    advertiser_id: str,
    store_id: str,
    dimensions: list[str],
    start: date,
    end: date,
    campaign_ids: list[str] | None = None,
    metrics: list[str] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = 1
    while True:
        params: dict[str, Any] = {
            "advertiser_id": advertiser_id,
            "store_ids": json.dumps([store_id]),
            "dimensions": json.dumps(dimensions),
            "metrics": json.dumps(metrics or METRICS),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "page": page,
            "page_size": PAGE,
        }
        if campaign_ids:
            params["filtering"] = json.dumps({"campaign_ids": campaign_ids})
        data = _get(client, "/gmv_max/report/get/", params)
        out.extend(data.get("list") or [])
        if page >= int((data.get("page_info") or {}).get("total_page") or 1):
            return out
        page += 1


def _parallel(fn: Callable[[str], Any], ids: list[str]) -> dict[str, Any]:
    """fn(id) para cada id en hilos; un fallo no tumba al resto (queda como TikTokAdsError en el resultado)."""

    def one(i: str) -> Any:
        # TikTok limita las peticiones simultáneas: se reintenta con espera antes de dar la pieza por fallida.
        for attempt in range(RETRIES):
            try:
                return fn(i)
            except TikTokAdsError as exc:
                if attempt == RETRIES - 1:
                    return exc
                time.sleep(1.5 * (attempt + 1))

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return dict(zip(ids, pool.map(one, ids), strict=True))


def _created(campaign: dict[str, Any], floor: date) -> date:
    try:
        return max(date.fromisoformat(str(campaign.get("create_time"))[:10]), floor)
    except ValueError:
        return floor


def fetch_raw(client: TikTokAdsClient, advertiser_id: str, today: date) -> RawCampaigns:
    raw = RawCampaigns(campaigns=list_campaigns(client, advertiser_id))
    if not raw.campaigns:
        return raw
    ids = [str(c["campaign_id"]) for c in raw.campaigns]
    floor = today - timedelta(days=HISTORY_DAYS)
    start = min(_created(c, floor) for c in raw.campaigns)

    for cid, res in _parallel(
        lambda i: campaign_info(client, advertiser_id, i), ids
    ).items():
        if isinstance(res, TikTokAdsError):
            raw.problems.append(f"info:{cid}")
        else:
            raw.infos[cid] = res

    by_id = {str(c["campaign_id"]): c for c in raw.campaigns}
    try:
        stores = client.gmv_max_stores(advertiser_id)
    except TikTokAdsError:
        raw.problems.append("stores")
        return raw
    for store_id in stores:
        try:
            for row in _report(
                client, advertiser_id, store_id, ["campaign_id"], start, today
            ):
                raw.totals[str(row["dimensions"]["campaign_id"])] = row["metrics"]
            cursor = start
            while cursor <= today:
                chunk_end = min(
                    cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1), today
                )
                raw.daily.extend(
                    _report(
                        client,
                        advertiser_id,
                        store_id,
                        ["campaign_id", "stat_time_day"],
                        cursor,
                        chunk_end,
                    )
                )
                cursor = chunk_end + timedelta(days=1)
        except TikTokAdsError:
            raw.problems.append(f"report:{store_id}")
            continue

        def items_of(cid: str, store_id: str = store_id) -> list[dict[str, Any]]:
            return _report(
                client,
                advertiser_id,
                store_id,
                ["campaign_id", "item_group_id"],
                _created(by_id[cid], floor),
                today,
                [cid],
            )

        for cid, res in _parallel(
            items_of, [i for i in ids if raw.totals.get(i)]
        ).items():
            if isinstance(res, TikTokAdsError):
                raw.problems.append(f"items:{cid}")
            else:
                raw.items.setdefault(cid, []).extend(res)
    return raw


# --- en vivo -------------------------------------------------------------------------------------------------

LIVE_METRICS = [
    *METRICS,
    "live_views",
    "live_follows",
    "10_second_live_views",
]  # las de LIVE solo a nivel campaña
RECENT_DAYS = 7


@dataclass
class RawLive:
    day: date
    timezone: str
    as_of: str
    campaigns: list[dict[str, Any]] = field(default_factory=list)
    infos: dict[str, dict[str, Any]] = field(default_factory=dict)
    today: dict[str, dict[str, Any]] = field(default_factory=dict)
    lifetime: dict[str, dict[str, Any]] = field(default_factory=dict)
    hourly: list[dict[str, Any]] = field(default_factory=list)
    recent: list[dict[str, Any]] = field(default_factory=list)
    items_today: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    items_life: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def advertiser_now(info: dict[str, Any]) -> tuple[datetime, str]:
    """Hora actual en la zona del anunciante (los informes por día y por hora se cortan en esa zona, no en la del servidor).
    TikTok la da como 'Etc/GMT+9' (= UTC-9, signo invertido); si el sistema no la conoce se calcula el desfase a mano."""
    name = str(info.get("timezone") or "UTC")
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(name)), name
    except Exception:  # noqa: BLE001 - sin base de zonas horarias (p. ej. Windows sin tzdata)
        try:
            offset = -int(name.removeprefix("Etc/GMT"))
        except ValueError:
            offset = 0
        return datetime.now(timezone(timedelta(hours=offset))), name


def fetch_live(client: TikTokAdsClient, advertiser_id: str) -> RawLive:
    now, tz_name = advertiser_now(client.advertiser_info(advertiser_id))
    today = now.date()
    raw = RawLive(
        day=today,
        timezone=tz_name,
        as_of=now.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
    )
    raw.campaigns = list_campaigns(client, advertiser_id)
    if not raw.campaigns:
        return raw
    start = min(
        _created(c, today - timedelta(days=HISTORY_DAYS)) for c in raw.campaigns
    )
    try:
        stores = client.gmv_max_stores(advertiser_id)
    except TikTokAdsError:
        raw.problems.append("stores")
        return raw
    by_id = {str(c["campaign_id"]): c for c in raw.campaigns}
    for store_id in stores:
        try:
            for row in _report(
                client,
                advertiser_id,
                store_id,
                ["campaign_id"],
                today,
                today,
                metrics=LIVE_METRICS,
            ):
                raw.today[str(row["dimensions"]["campaign_id"])] = row["metrics"]
            for row in _report(
                client, advertiser_id, store_id, ["campaign_id"], start, today
            ):
                raw.lifetime[str(row["dimensions"]["campaign_id"])] = row["metrics"]
            raw.hourly.extend(
                _report(
                    client,
                    advertiser_id,
                    store_id,
                    ["campaign_id", "stat_time_hour"],
                    today,
                    today,
                )
            )
            raw.recent.extend(
                _report(
                    client,
                    advertiser_id,
                    store_id,
                    ["campaign_id", "stat_time_day"],
                    today - timedelta(days=RECENT_DAYS - 1),
                    today,
                )
            )
        except TikTokAdsError:
            raw.problems.append(f"report:{store_id}")
            continue
        # Solo las campañas encendidas o con gasto hoy: leer la configuración y los productos de las 30 sería lento sin aportar.
        live = [
            str(c["campaign_id"])
            for c in raw.campaigns
            if c.get("operation_status") == "ENABLE"
            or _spent(raw.today.get(str(c["campaign_id"])))
        ]
        for cid, res in _parallel(
            lambda i: campaign_info(client, advertiser_id, i), live
        ).items():
            if isinstance(res, TikTokAdsError):
                raw.problems.append(f"info:{cid}")
            else:
                raw.infos[cid] = res

        def items(
            cid: str, since: date, store_id: str = store_id
        ) -> list[dict[str, Any]]:
            return _report(
                client,
                advertiser_id,
                store_id,
                ["campaign_id", "item_group_id"],
                since,
                today,
                [cid],
            )

        for cid, res in _parallel(lambda i: items(i, today), live).items():
            if not isinstance(res, TikTokAdsError):
                raw.items_today.setdefault(cid, []).extend(res)
        for cid, res in _parallel(
            lambda i: items(
                i, _created(by_id[i], today - timedelta(days=HISTORY_DAYS))
            ),
            live,
        ).items():
            if not isinstance(res, TikTokAdsError):
                raw.items_life.setdefault(cid, []).extend(res)
    return raw


def _spent(metrics: dict[str, Any] | None) -> bool:
    try:
        return float((metrics or {}).get("cost") or 0) > 0
    except (TypeError, ValueError):
        return False
