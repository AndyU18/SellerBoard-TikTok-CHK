"""Conector de Amazon Selling Partner API (US), solo lectura: ventas por orden para el historial del simulador.

Usa el reporte `GET_FLAT_FILE_ALL_ORDERS_DATA_BY_ORDER_DATE_GENERAL` (Reports API 2021-06-30): una fila por línea de
orden con SKU, cantidad, precio y descuento. El flujo es el estándar de Reports: crear el reporte, esperar a que esté
`DONE`, pedir la URL del documento y descargarlo (puede venir comprimido en GZIP). Cada reporte cubre como máximo
`MAX_WINDOW_DAYS` días, así que una ventana larga se parte en tramos que no se solapan.

Autenticación: Login with Amazon (LWA) con el refresh token de la propia cuenta (autoservicio, un solo vendedor). Las
credenciales salen del entorno (`AMZ_CLIENT_ID`, `AMZ_CLIENT_SECRET`, `AMZ_REFRESH_TOKEN`); este módulo nunca las
imprime ni las guarda. No escribe nada en Amazon.

Lo que NO trae este reporte (y por eso lo estima quien lo usa, ver `inventory_simulator_amazon_sync`): comisiones,
reembolsos y costo del producto.
"""

from __future__ import annotations

import csv
import gzip
import io
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

LWA_URL = "https://api.amazon.com/auth/o2/token"
API_BASE = "https://sellingpartnerapi-na.amazon.com"
MARKETPLACE_US = "ATVPDKIKX0DER"
REPORT_TYPE = "GET_FLAT_FILE_ALL_ORDERS_DATA_BY_ORDER_DATE_GENERAL"
MAX_WINDOW_DAYS = 30
END_MARGIN = timedelta(
    minutes=5
)  # Amazon rechaza una ventana que termina en el futuro o en este mismo instante
PACIFIC = ZoneInfo(
    "America/Los_Angeles"
)  # Seller Central fecha las órdenes en hora del Pacífico
EXPIRY_MARGIN_SECONDS = 60
POLL_SECONDS = 15
POLL_LIMIT = 40  # 40 x 15 s = 10 min por reporte


class AmazonSettings(BaseSettings):
    """Variables AMZ_* del entorno (en Railway, no en el repositorio)."""

    client_id: str
    client_secret: str
    refresh_token: str
    marketplace_id: str = MARKETPLACE_US
    api_base: str = API_BASE

    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="AMZ_", extra="ignore"
    )


class AmazonError(RuntimeError):
    def __init__(self, status: int | str, message: str):
        self.status = status
        super().__init__(f"Amazon {status}: {message}")


@dataclass(frozen=True)
class OrderLine:
    """Ventas de un SKU en un día (hora del Pacífico), ya sumadas."""

    day: date
    sku: str
    units: int
    sales: float  # venta neta: item-price menos el descuento
    list_sales: float = 0.0  # venta a precio de lista (item-price, antes del descuento)
    promo: float = 0.0  # descuento de promoción del vendedor (item-promotion-discount)


class AmazonClient:
    """Cliente de solo lectura de Reports. El token de acceso (1 h) se renueva solo."""

    def __init__(
        self, settings: AmazonSettings | None = None, http: httpx.Client | None = None
    ) -> None:
        self.settings = settings or AmazonSettings()  # type: ignore[call-arg]
        self.http = http or httpx.Client(timeout=60)
        self._token = ""
        self._expires_at = 0.0

    def _access_token(self) -> str:
        if self._token and time.time() < self._expires_at - EXPIRY_MARGIN_SECONDS:
            return self._token
        res = self.http.post(
            LWA_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": self.settings.refresh_token,
                "client_id": self.settings.client_id,
                "client_secret": self.settings.client_secret,
            },
        )
        if res.status_code != 200:
            raise AmazonError(
                res.status_code,
                "no se pudo obtener el token (revisa las variables AMZ_*)",
            )
        body = res.json()
        self._token = body["access_token"]
        self._expires_at = time.time() + int(body.get("expires_in", 3600))
        return self._token

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = self.settings.api_base + path
        res: httpx.Response | None = None
        for attempt in range(4):
            res = self.http.request(
                method,
                url,
                headers={"x-amz-access-token": self._access_token()},
                **kwargs,
            )
            if res.status_code == 429 or res.status_code >= 500:
                time.sleep(2 ** (attempt + 1))
                continue
            if res.status_code not in (200, 202):
                raise AmazonError(res.status_code, res.text[:200])
            return res
        raise AmazonError(
            res.status_code if res else "?",
            "Amazon sigue sin responder tras 4 intentos",
        )

    def create_report(self, start: datetime, end: datetime) -> str:
        res = self._request(
            "POST",
            "/reports/2021-06-30/reports",
            json={
                "reportType": REPORT_TYPE,
                "marketplaceIds": [self.settings.marketplace_id],
                "dataStartTime": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "dataEndTime": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        return str(res.json()["reportId"])

    def wait_report(self, report_id: str) -> str | None:
        """Espera a que termine y devuelve el id del documento; None si Amazon lo canceló por no tener datos."""
        for _ in range(POLL_LIMIT):
            body = self._request(
                "GET", f"/reports/2021-06-30/reports/{report_id}"
            ).json()
            status = body.get("processingStatus")
            if status == "DONE":
                return str(body["reportDocumentId"])
            if status == "CANCELLED":
                return (
                    None  # sin órdenes en la ventana: Amazon cancela el reporte vacío
                )
            if status == "FATAL":
                raise AmazonError(
                    "FATAL", "Amazon no pudo generar el reporte de órdenes"
                )
            time.sleep(POLL_SECONDS)
        raise AmazonError(
            "timeout", "el reporte de órdenes de Amazon tardó más de 10 minutos"
        )

    def download(self, document_id: str) -> str:
        meta = self._request(
            "GET", f"/reports/2021-06-30/documents/{document_id}"
        ).json()
        # La URL ya viene firmada: se descarga SIN el token de acceso.
        raw = self.http.get(meta["url"])
        if raw.status_code != 200:
            raise AmazonError(raw.status_code, "no se pudo descargar el reporte")
        data = (
            gzip.decompress(raw.content)
            if meta.get("compressionAlgorithm") == "GZIP"
            else raw.content
        )
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252", errors="replace")

    def fetch_orders(self, start: datetime, end: datetime) -> str:
        """Texto del reporte de órdenes de [start, end) (máx. MAX_WINDOW_DAYS días); vacío si no hubo órdenes."""
        document_id = self.wait_report(self.create_report(start, end))
        return self.download(document_id) if document_id else ""


def _number(value: str | None) -> float:
    try:
        return float((value or "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def _moment(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_orders(text: str) -> list[OrderLine]:
    """Suma el reporte por (día del Pacífico, SKU). Ignora órdenes/ítems cancelados y filas sin SKU o cantidad.

    `item-price` ya es el total de la línea (cantidad incluida) sin impuestos; se le resta `item-promotion-discount`.
    Los encabezados se leen sin importar mayúsculas ni espacios, por si Amazon cambia el formato.
    """
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    totals: dict[tuple[date, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for raw in reader:
        row = {(k or "").strip().lower(): (v or "") for k, v in raw.items()}
        if row.get("order-status", "").lower().startswith("cancel") or row.get(
            "item-status", ""
        ).lower().startswith("cancel"):
            continue
        sku, units = row.get("sku", "").strip(), int(_number(row.get("quantity")))
        moment = _moment(row.get("purchase-date", ""))
        if not sku or units <= 0 or moment is None:
            continue
        bucket = totals[(moment.astimezone(PACIFIC).date(), sku)]
        bucket[0] += units
        price, promo = _number(row.get("item-price")), _number(row.get("item-promotion-discount"))
        bucket[1] += price - promo
        bucket[2] += price
        bucket[3] += promo
    return [
        OrderLine(day, sku, int(u), round(s, 2), round(listed, 2), round(promo, 2))
        for (day, sku), (u, s, listed, promo) in sorted(totals.items())
    ]


def windows(
    first_day: date, last_day: date, now: datetime
) -> list[tuple[datetime, datetime]]:
    """Tramos [inicio, fin) en UTC, sin solaparse, que cubren los días del Pacífico de first_day a last_day.

    Se parte con un día de margen a cada lado (la hora del Pacífico va por detrás de UTC); quien consume descarta lo que
    cae fuera del rango. Cada tramo respeta el máximo de días del reporte y ninguno termina en el futuro.
    """
    start = datetime.combine(
        first_day - timedelta(days=1), datetime.min.time(), tzinfo=UTC
    )
    end = min(
        datetime.combine(last_day + timedelta(days=2), datetime.min.time(), tzinfo=UTC),
        now - END_MARGIN,
    )
    out: list[tuple[datetime, datetime]] = []
    while start < end:
        stop = min(start + timedelta(days=MAX_WINDOW_DAYS), end)
        out.append((start, stop))
        start = stop
    return out
