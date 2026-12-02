"""Cliente completo de la Marketing API de TikTok (TikTok for Business) para el apartado TikTok Ads.

Extiende `TikTokAdsClient` (que solo lee el gasto diario) con lectura de campañas, grupos de anuncios, anuncios,
reportes, audiencias, creativos, píxeles y leads, y con ESCRITURA acotada:

- Toda escritura pasa por `_write()`, que se niega si `TTADS_READ_ONLY=true` y solo acepta métodos con nombre
  (no hay un "post" genérico expuesto): encender/pausar, presupuesto, crear campaña (siempre apagada), subir
  creativos, crear/borrar audiencias de clientes, enviar eventos de PRUEBA y descargar leads.
- Los presupuestos se validan contra `settings.budget_cap` antes de salir.
- No se guarda nada de lo que devuelve (leads, identificadores de audiencia): solo pasa por memoria.
- Los errores de TikTok se levantan como `TikTokAdsError` con su código y mensaje (nunca incluyen el token).

Las rutas siguen la Marketing API v1.3; cada llamada devuelve el `data` de TikTok tal cual. Lo que no se pudo
comprobar contra la cuenta real queda cubierto por pruebas con transporte simulado.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import time
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import httpx

from app.connectors.tiktok_ads import (
    MAX_DAYS_PER_REQUEST,
    TikTokAdsClient,
    TikTokAdsError,
    TikTokAdsSettings,
)

PAGE_SIZE = 200
# TikTok limita el tamaño de página por endpoint (pedir más devuelve 40002): píxeles 20; audiencias, creativos,
# portfolios, formularios y conversiones 100; estructura y reportes aceptan más.
PAGE_SIZES = {"/pixel/list/": 20, "/dmp/custom_audience/list/": 100, "/dmp/saved_audience/list/": 100,
              "/file/video/ad/search/": 100, "/file/image/ad/search/": 100, "/creative/portfolio/list/": 100,
              "/page/get/": 100, "/custom_conversion/list/": 100}
MAX_PAGES = 60  # tope de seguridad: con páginas de 100, 6.000 filas por consulta
LEVELS = {"campaign": "AUCTION_CAMPAIGN", "adgroup": "AUCTION_ADGROUP", "ad": "AUCTION_AD", "advertiser": "AUCTION_ADVERTISER"}
ID_DIMENSION = {"campaign": "campaign_id", "adgroup": "adgroup_id", "ad": "ad_id", "advertiser": "advertiser_id"}
OPERATIONS = {"ENABLE", "DISABLE"}  # DELETE no se expone: borrar es irreversible
BUDGET_MODES = {"BUDGET_MODE_DAY", "BUDGET_MODE_TOTAL", "BUDGET_MODE_INFINITE"}
OBJECTIVES = {
    "TRAFFIC", "WEB_CONVERSIONS", "REACH", "VIDEO_VIEWS", "LEAD_GENERATION", "APP_PROMOTION", "PRODUCT_SALES",
    "ENGAGEMENT",
}
AUDIENCE_KINDS = {"EMAIL_SHA256", "PHONE_SHA256"}
HASH_EXPECTED_LEN = 64  # hex de SHA-256


class AdsApi(TikTokAdsClient):
    """Lectura completa + escritura acotada de la Marketing API."""

    def __init__(self, settings: TikTokAdsSettings | None = None, http: httpx.Client | None = None) -> None:
        super().__init__(settings, http)

    # --- transporte -------------------------------------------------------------------------------------------

    def check_advertiser(self, advertiser_id: str) -> str:
        """El anunciante pedido debe ser uno de los configurados: la API nunca opera sobre uno ajeno."""
        if advertiser_id not in self.settings.advertisers:
            raise TikTokAdsError("bad_advertiser", "ese anunciante no está configurado en TTADS_ADVERTISER_IDS")
        return advertiser_id

    def _read_only_guard(self) -> None:
        if self.settings.read_only:
            raise TikTokAdsError("read_only", "las escrituras están congeladas (TTADS_READ_ONLY=true)")

    def _unwrap(self, res: httpx.Response) -> dict[str, Any]:
        if res.status_code != 200:
            raise TikTokAdsError(res.status_code, res.text[:200])
        try:
            body = res.json()
        except ValueError as exc:
            raise TikTokAdsError("bad_json", "la respuesta de TikTok no es JSON") from exc
        if body.get("code") != 0:
            raise TikTokAdsError(body.get("code", "?"), str(body.get("message", ""))[:300])
        return body.get("data") or {}

    def _write(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        data: dict[str, Any] | None = None,
        files: dict[str, tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        """Única puerta de escritura: JSON (`body`) o formulario con archivos (`data` + `files`)."""
        self._read_only_guard()
        headers = {"Access-Token": self.settings.access_token}
        if files is not None:
            res = self.http.post(path, data=data, files=files, headers=headers)
        else:
            res = self.http.post(path, json=body, headers=headers)
        return self._unwrap(res)

    def iter_list(
        self, path: str, params: dict[str, Any], list_key: str = "list", max_pages: int = MAX_PAGES
    ) -> Iterator[dict[str, Any]]:
        """Recorre un listado paginado de TikTok (`page` / `page_size` / `page_info.total_page`)."""
        page = 1
        while page <= max_pages:
            data = self.get(path, {**params, "page": page, "page_size": PAGE_SIZES.get(path, PAGE_SIZE)})
            rows = data.get(list_key) or []
            yield from rows
            total = int((data.get("page_info") or {}).get("total_page") or 1)
            if page >= total or not rows:
                return
            page += 1

    # --- estructura: campañas, grupos y anuncios ---------------------------------------------------------------

    def structure(self, advertiser_id: str, level: str) -> list[dict[str, Any]]:
        path = {"campaign": "/campaign/get/", "adgroup": "/adgroup/get/", "ad": "/ad/get/"}[level]
        return list(self.iter_list(path, {"advertiser_id": self.check_advertiser(advertiser_id)}))

    # --- reportes ---------------------------------------------------------------------------------------------

    def report(
        self,
        advertiser_id: str,
        level: str,
        dimensions: list[str],
        metrics: list[str],
        start: date,
        end: date,
        max_pages: int = MAX_PAGES,
    ) -> list[dict[str, Any]]:
        """Filas planas {dimensión: texto, métrica: número}. Con `stat_time_day` se pide en tramos de 30 días."""
        self.check_advertiser(advertiser_id)
        daily = "stat_time_day" in dimensions
        spans: list[tuple[date, date]] = []
        cursor = start
        while cursor <= end:
            stop = min(cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end) if daily else end
            spans.append((cursor, stop))
            cursor = stop + timedelta(days=1)
        out: list[dict[str, Any]] = []
        for a, b in spans:
            params = {
                "advertiser_id": advertiser_id,
                "report_type": "BASIC",
                "data_level": LEVELS[level],
                "dimensions": json.dumps(dimensions),
                "metrics": json.dumps(metrics),
                "start_date": a.isoformat(),
                "end_date": b.isoformat(),
            }
            for row in self.iter_list("/report/integrated/get/", params, max_pages=max_pages):
                flat: dict[str, Any] = dict(row.get("dimensions") or {})
                if "stat_time_day" in flat:
                    flat["stat_time_day"] = str(flat["stat_time_day"])[:10]
                for name, value in (row.get("metrics") or {}).items():
                    flat[name] = _number(value)
                out.append(flat)
        return out

    # --- audiencias -------------------------------------------------------------------------------------------

    def custom_audiences(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/dmp/custom_audience/list/", {"advertiser_id": self.check_advertiser(advertiser_id)}))

    def custom_audience_details(self, advertiser_id: str, ids: list[str]) -> list[dict[str, Any]]:
        data = self.get("/dmp/custom_audience/get/", {"advertiser_id": self.check_advertiser(advertiser_id),
                                                      "custom_audience_ids": json.dumps(ids)})
        return data.get("list") or []

    def saved_audiences(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/dmp/saved_audience/list/", {"advertiser_id": self.check_advertiser(advertiser_id)},
                                   list_key="saved_audiences"))

    def create_custom_audience(self, advertiser_id: str, name: str, hashes: list[str], kind: str) -> dict[str, Any]:
        """Lista de clientes ya en SHA-256 (una por línea) -> subida del archivo -> audiencia.

        Los hashes solo pasan por memoria; ni se guardan ni se escriben a disco."""
        self.check_advertiser(advertiser_id)
        if kind not in AUDIENCE_KINDS:
            raise TikTokAdsError("bad_audience_kind", f"tipo de lista no soportado: {kind}")
        if not hashes or any(len(h) != HASH_EXPECTED_LEN for h in hashes):
            raise TikTokAdsError("bad_hashes", "cada identificador debe ser un SHA-256 de 64 caracteres")
        payload = ("\n".join(hashes) + "\n").encode("utf-8")
        signature = hashlib.md5(payload).hexdigest()
        uploaded = self._write(
            "/dmp/custom_audience/file/upload/",
            data={"advertiser_id": advertiser_id, "file_signature": signature, "calculate_type": kind},
            files={"file": ("audience.txt", payload)},
        )
        file_path = uploaded.get("file_path")
        if not file_path:
            raise TikTokAdsError("upload_failed", "TikTok no devolvió la ruta del archivo subido")
        return self._write(
            "/dmp/custom_audience/create/",
            {"advertiser_id": advertiser_id, "custom_audience_name": name, "file_paths": [file_path],
             "calculate_type": kind},
        )

    def delete_custom_audiences(self, advertiser_id: str, ids: list[str]) -> dict[str, Any]:
        return self._write("/dmp/custom_audience/delete/",
                           {"advertiser_id": self.check_advertiser(advertiser_id), "custom_audience_ids": ids})

    # --- creativos --------------------------------------------------------------------------------------------

    def videos(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/file/video/ad/search/", {"advertiser_id": self.check_advertiser(advertiser_id)}))

    def images(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/file/image/ad/search/", {"advertiser_id": self.check_advertiser(advertiser_id)}))

    def portfolios(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/creative/portfolio/list/", {"advertiser_id": self.check_advertiser(advertiser_id)},
                                   list_key="creative_portfolios"))

    def upload_video_url(self, advertiser_id: str, url: str, file_name: str) -> dict[str, Any]:
        return self._write("/file/video/ad/upload/", {"advertiser_id": self.check_advertiser(advertiser_id),
                                                     "upload_type": "UPLOAD_BY_URL", "video_url": url,
                                                     "file_name": file_name})

    def upload_image_url(self, advertiser_id: str, url: str, file_name: str) -> dict[str, Any]:
        return self._write("/file/image/ad/upload/", {"advertiser_id": self.check_advertiser(advertiser_id),
                                                     "upload_type": "UPLOAD_BY_URL", "image_url": url,
                                                     "file_name": file_name})

    def upload_video_file(self, advertiser_id: str, content: bytes, file_name: str) -> dict[str, Any]:
        self.check_advertiser(advertiser_id)
        return self._write(
            "/file/video/ad/upload/",
            data={"advertiser_id": advertiser_id, "upload_type": "UPLOAD_BY_FILE", "file_name": file_name,
                  "video_signature": hashlib.md5(content).hexdigest()},
            files={"video_file": (file_name, content)},
        )

    def upload_image_file(self, advertiser_id: str, content: bytes, file_name: str) -> dict[str, Any]:
        self.check_advertiser(advertiser_id)
        return self._write(
            "/file/image/ad/upload/",
            data={"advertiser_id": advertiser_id, "upload_type": "UPLOAD_BY_FILE", "file_name": file_name,
                  "image_signature": hashlib.md5(content).hexdigest()},
            files={"image_file": (file_name, content)},
        )

    # --- píxeles y eventos ------------------------------------------------------------------------------------

    def pixels(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/pixel/list/", {"advertiser_id": self.check_advertiser(advertiser_id)},
                                   list_key="pixels"))

    def custom_conversions(self, advertiser_id: str, pixel_ids: list[str]) -> list[dict[str, Any]]:
        """Conversiones personalizadas de cada píxel (TikTok las pide por fuente de eventos, no por anunciante)."""
        self.check_advertiser(advertiser_id)
        out: list[dict[str, Any]] = []
        for pixel in pixel_ids:
            out += self.iter_list("/custom_conversion/list/", {"advertiser_id": advertiser_id,
                                                               "event_source_type": "PIXEL", "event_source_id": pixel})
        return out

    def track_test_event(
        self,
        pixel_code: str,
        test_event_code: str,
        event: str,
        properties: dict[str, Any] | None = None,
        email: str | None = None,
        phone: str | None = None,
        page_url: str | None = None,
        clock: Any = time.time,
    ) -> dict[str, Any]:
        """Events API: UN evento de PRUEBA (exige `test_event_code`, así no ensucia las conversiones reales).

        Email y teléfono se normalizan y se envían solo como SHA-256."""
        if not test_event_code:
            raise TikTokAdsError("no_test_code", "los eventos de la app son solo de prueba: falta el test_event_code")
        user: dict[str, str] = {}
        if email:
            user["email"] = sha256_normalized(email)
        if phone:
            user["phone_number"] = sha256_normalized(phone, digits_only=True)
        item: dict[str, Any] = {"event": event, "event_time": int(clock()), "user": user,
                                "properties": properties or {}}
        if page_url:
            item["page"] = {"url": page_url}
        return self._write("/event/track/", {"event_source": "WEB", "event_source_id": pixel_code,
                                             "test_event_code": test_event_code, "data": [item]})

    # --- leads ------------------------------------------------------------------------------------------------

    def lead_pages(self, advertiser_id: str) -> list[dict[str, Any]]:
        return list(self.iter_list("/page/get/", {"advertiser_id": self.check_advertiser(advertiser_id)}))

    def download_leads(
        self, advertiser_id: str, page_id: str, poll_seconds: float = 1.0, attempts: int = 10
    ) -> list[dict[str, str]]:
        """Crea la tarea de descarga de leads de un formulario y devuelve las filas (solo en memoria)."""
        self.check_advertiser(advertiser_id)
        task = self._write("/page/lead/task/create/", {"advertiser_id": advertiser_id, "page_id": page_id})
        task_id = task.get("task_id")
        if not task_id:
            raise TikTokAdsError("no_task", "TikTok no devolvió el id de la tarea de descarga")
        for _ in range(attempts):
            res = self.http.get("/page/lead/task/download/", params={"advertiser_id": advertiser_id, "task_id": task_id},
                                headers={"Access-Token": self.settings.access_token})
            if res.status_code == 200 and "json" not in res.headers.get("content-type", ""):
                return list(csv.DictReader(io.StringIO(res.text)))
            if res.status_code == 200:  # JSON = error o tarea aún en proceso
                body = res.json()
                if body.get("code") not in (0, 40100, 40800):  # 40100/40800: todavía procesando
                    raise TikTokAdsError(body.get("code", "?"), str(body.get("message", ""))[:300])
            time.sleep(poll_seconds)
        raise TikTokAdsError("task_pending", "la descarga de leads sigue en proceso; reintenta en un minuto")

    # --- escritura de estructura -------------------------------------------------------------------------------

    def set_status(self, advertiser_id: str, level: str, ids: list[str], operation: str) -> dict[str, Any]:
        """Enciende (ENABLE) o pausa (DISABLE). Borrar no está disponible a propósito."""
        if operation not in OPERATIONS:
            raise TikTokAdsError("bad_operation", "solo ENABLE o DISABLE")
        path, key = {"campaign": ("/campaign/status/update/", "campaign_ids"),
                     "adgroup": ("/adgroup/status/update/", "adgroup_ids"),
                     "ad": ("/ad/status/update/", "ad_ids")}[level]
        return self._write(path, {"advertiser_id": self.check_advertiser(advertiser_id), key: ids,
                                  "operation_status": operation})

    def update_budget(self, advertiser_id: str, level: str, entity_id: str, budget: float) -> dict[str, Any]:
        self.check_advertiser(advertiser_id)
        check_budget(budget, self.settings.budget_cap)
        if level == "campaign":
            return self._write("/campaign/update/", {"advertiser_id": advertiser_id, "campaign_id": entity_id,
                                                    "budget": budget})
        if level == "adgroup":
            return self._write("/adgroup/budget/update/", {"advertiser_id": advertiser_id,
                                                          "budget": [{"adgroup_id": entity_id, "budget": budget}]})
        raise TikTokAdsError("bad_level", "el presupuesto se cambia en campañas o grupos de anuncios")

    def create_campaign(
        self, advertiser_id: str, name: str, objective: str, budget_mode: str, budget: float | None
    ) -> dict[str, Any]:
        """Crea una campaña SIEMPRE apagada (DISABLE): encenderla es un paso aparte y confirmado."""
        self.check_advertiser(advertiser_id)
        if objective not in OBJECTIVES:
            raise TikTokAdsError("bad_objective", f"objetivo no soportado: {objective}")
        if budget_mode not in BUDGET_MODES:
            raise TikTokAdsError("bad_budget_mode", f"modo de presupuesto no soportado: {budget_mode}")
        body: dict[str, Any] = {"advertiser_id": advertiser_id, "campaign_name": name, "objective_type": objective,
                                "budget_mode": budget_mode, "operation_status": "DISABLE"}
        if budget_mode != "BUDGET_MODE_INFINITE":
            if budget is None:
                raise TikTokAdsError("no_budget", "ese modo de presupuesto necesita un monto")
            check_budget(budget, self.settings.budget_cap)
            body["budget"] = budget
        return self._write("/campaign/create/", body)


# --- utilidades puras ---------------------------------------------------------------------------------------


def _number(value: Any) -> Any:
    """TikTok devuelve las métricas como texto: a número cuando se puede; '-' o vacío -> None."""
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def check_budget(amount: float, cap: float) -> None:
    if not (amount > 0):
        raise TikTokAdsError("bad_budget", "el presupuesto debe ser mayor que cero")
    if amount > cap:
        raise TikTokAdsError("budget_cap", f"el presupuesto ({amount:,.2f}) pasa el tope permitido ({cap:,.2f}); "
                                           "súbelo con TTADS_BUDGET_CAP si es intencional")


def sha256_normalized(value: str, digits_only: bool = False) -> str:
    """SHA-256 del valor normalizado como pide TikTok: minúsculas y sin espacios (teléfono: solo dígitos con +)."""
    text = value.strip().lower()
    if digits_only:
        digits = "".join(ch for ch in text if ch.isdigit())
        text = "+" + digits if digits else ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""
