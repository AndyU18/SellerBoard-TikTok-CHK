"""Conector de TikTok Shop Partner API (versión 202309).

- Firma HMAC-SHA256 de cada petición.
- Renueva el access token automáticamente y guarda los tokens nuevos en
  `tts_tokens.json` (ignorado por git), porque el refresh token rota.
- Solo lectura: órdenes, tiendas y finanzas.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from itertools import islice
from pathlib import Path
from typing import Any

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

API_BASE = "https://open-api.tiktokglobalshop.com"
AUTH_BASE = "https://auth.tiktok-shops.com"
EXPIRY_MARGIN_SECONDS = 300
ORDER_IDS_BATCH = 50  # órdenes por llamada a /order/202309/orders


class TikTokShopSettings(BaseSettings):
    """Variables TTS_* del archivo .env."""

    app_key: str
    app_secret: str
    access_token: str = ""
    refresh_token: str = ""
    access_token_expire_in: int = 0
    shop_cipher: str = ""
    tokens_file: Path = Path("tts_tokens.json")

    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="TTS_", extra="ignore"
    )


class TikTokShopError(RuntimeError):
    def __init__(self, code: int | str, message: str):
        self.code = code
        super().__init__(f"TikTok Shop {code}: {message}")


def sign_request(secret: str, path: str, params: dict[str, str], body: str = "") -> str:
    """Firma oficial: secret + path + params ordenados (sin sign/access_token) + body + secret."""
    items = sorted(
        (k, v) for k, v in params.items() if k not in {"sign", "access_token"}
    )
    base = secret + path + "".join(f"{k}{v}" for k, v in items) + body + secret
    return hmac.new(secret.encode(), base.encode(), hashlib.sha256).hexdigest()


class TikTokShopClient:
    def __init__(
        self,
        settings: TikTokShopSettings | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or TikTokShopSettings()
        self._http = http or httpx.Client(timeout=30)
        self._tokens = self._load_tokens()

    # --- tokens -----------------------------------------------------------
    def _load_tokens(self) -> dict[str, Any]:
        file = self.settings.tokens_file
        if file.exists():
            return json.loads(file.read_text())
        s = self.settings
        return {
            "access_token": s.access_token,
            "refresh_token": s.refresh_token,
            "access_token_expire_in": s.access_token_expire_in,
            "shop_cipher": s.shop_cipher,
        }

    def _save_tokens(self) -> None:
        self.settings.tokens_file.write_text(json.dumps(self._tokens))

    def refresh(self) -> None:
        r = self._http.get(
            f"{AUTH_BASE}/api/v2/token/refresh",
            params={
                "app_key": self.settings.app_key,
                "app_secret": self.settings.app_secret,
                "refresh_token": self._tokens["refresh_token"],
                "grant_type": "refresh_token",
            },
        ).json()
        if r.get("code") != 0:
            raise TikTokShopError(
                r.get("code"), r.get("message", "no se pudo renovar el token")
            )
        d = r["data"]
        for key in (
            "access_token",
            "access_token_expire_in",
            "refresh_token",
            "refresh_token_expire_in",
        ):
            self._tokens[key] = d[key]
        self._save_tokens()

    def _ensure_token(self) -> None:
        expires = int(self._tokens.get("access_token_expire_in") or 0)
        if (
            not self._tokens.get("access_token")
            or expires - time.time() < EXPIRY_MARGIN_SECONDS
        ):
            self.refresh()

    # --- peticiones -------------------------------------------------------
    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        *,
        shop: bool = True,
    ) -> dict[str, Any]:
        self._ensure_token()
        query = {
            "app_key": self.settings.app_key,
            "timestamp": str(int(time.time())),
            **{k: str(v) for k, v in (params or {}).items()},
        }
        if shop:
            query["shop_cipher"] = self.shop_cipher()
        raw = json.dumps(body, separators=(",", ":")) if body is not None else ""
        query["sign"] = sign_request(self.settings.app_secret, path, query, raw)
        resp = self._http.request(
            method,
            f"{API_BASE}{path}",
            params=query,
            content=raw.encode() if raw else None,
            headers={
                "x-tts-access-token": self._tokens["access_token"],
                "Content-Type": "application/json",
            },
        )
        payload = resp.json()
        if payload.get("code") != 0:
            raise TikTokShopError(payload.get("code"), payload.get("message", ""))
        return payload.get("data") or {}

    def shops(self) -> list[dict[str, Any]]:
        return self.request("GET", "/authorization/202309/shops", shop=False).get(
            "shops", []
        )

    def shop_cipher(self) -> str:
        if not self._tokens.get("shop_cipher"):
            shops = self.shops()
            if not shops:
                raise TikTokShopError(
                    "no_shop", "No hay tiendas autorizadas para este token"
                )
            self._tokens["shop_cipher"] = shops[0]["cipher"]
            self._save_tokens()
        return self._tokens["shop_cipher"]

    # --- datos ------------------------------------------------------------
    def _paginate(
        self,
        method: str,
        path: str,
        items_key: str,
        params: dict[str, Any],
        body: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        token = ""
        while True:
            page = {**params, **({"page_token": token} if token else {})}
            data = self.request(method, path, page, body)
            yield from data.get(items_key, [])
            token = data.get("next_page_token") or ""
            if not token:
                return

    def iter_orders(self, start: datetime, end: datetime) -> Iterator[dict[str, Any]]:
        yield from self._paginate(
            "POST",
            "/order/202309/orders/search",
            "orders",
            {"page_size": 100, "sort_field": "create_time", "sort_order": "ASC"},
            {
                "create_time_ge": int(start.timestamp()),
                "create_time_lt": int(end.timestamp()),
            },
        )

    def orders_by_ids(self, ids: list[str], batch: int = ORDER_IDS_BATCH) -> list[dict[str, Any]]:
        """Detalle de órdenes concretas (mismo formato que la búsqueda). Sirve para refrescar las que ya salieron de la ventana."""
        out: list[dict[str, Any]] = []
        for i in range(0, len(ids), batch):
            out.extend(self.request("GET", "/order/202309/orders", {"ids": ",".join(ids[i : i + batch])}).get("orders", []))
        return out

    def iter_returns(self, start: datetime, end: datetime) -> Iterator[dict[str, Any]]:
        """Devoluciones/reembolsos con actividad en la ventana (por fecha de actualización)."""
        yield from self._paginate(
            "POST",
            "/return_refund/202309/returns/search",
            "return_orders",
            {"page_size": 50},
            {"update_time_ge": int(start.timestamp()), "update_time_lt": int(end.timestamp())},
        )

    def iter_cancellations(
        self, start: datetime, end: datetime
    ) -> Iterator[dict[str, Any]]:
        yield from self._paginate(
            "POST",
            "/return_refund/202309/cancellations/search",
            "cancellations",
            {"page_size": 50},
            {"update_time_ge": int(start.timestamp()), "update_time_lt": int(end.timestamp())},
        )

    def iter_sample_applications(self) -> Iterator[dict[str, Any]]:
        """Todas las solicitudes de muestra de creadores (lectura)."""
        yield from self._paginate(
            "POST",
            "/affiliate_seller/202508/sample_applications/search",
            "sample_applications",
            {"page_size": 50},
            {},
        )

    def iter_affiliate_orders(
        self, start: datetime, end: datetime
    ) -> Iterator[dict[str, Any]]:
        """Órdenes atribuidas a creadores, creadas en la ventana (lectura).

        TikTok limita cada consulta a 3 meses, así que la ventana se parte en tramos de 80 días.
        """
        chunk = timedelta(days=80)
        cursor = start
        while cursor < end:
            upper = min(cursor + chunk, end)
            yield from self._paginate(
                "POST",
                "/affiliate_seller/202410/orders/search",
                "orders",
                {"page_size": 50},
                {"create_time_ge": int(cursor.timestamp()), "create_time_lt": int(upper.timestamp())},
            )
            cursor = upper

    # --- analytics (límites de TikTok: tráfico 90 días, LIVE 90, videos 60) ---------------
    def shop_traffic(self, start: date, end: date) -> list[dict[str, Any]]:
        """Rendimiento diario de la tienda: impresiones, vistas, compradores y GMV por origen."""
        data = self.request(
            "GET",
            "/analytics/202405/shop/performance",
            {
                "start_date_ge": start.isoformat(),
                "end_date_lt": end.isoformat(),
                "granularity": "1D",
                "currency": "USD",
            },
        )
        return data.get("performance", {}).get("intervals", [])

    def iter_live_sessions(
        self, start: date, end: date, limit: int = 600
    ) -> Iterator[dict[str, Any]]:
        """Sesiones LIVE con más GMV de la ventana (hasta `limit`)."""
        pages = self._paginate(
            "GET",
            "/analytics/202508/shop_lives/performance",
            "live_stream_sessions",
            {
                "start_date_ge": start.isoformat(),
                "end_date_lt": end.isoformat(),
                "currency": "USD",
                "page_size": 100,
                "sort_field": "gmv",
                "sort_order": "DESC",
            },
        )
        yield from islice(pages, limit)

    def iter_video_performance(
        self, start: date, end: date, limit: int = 300
    ) -> Iterator[dict[str, Any]]:
        """Videos con más GMV de la ventana (hasta `limit`); la ventana no puede pasar de 60 días."""
        pages = self._paginate(
            "GET",
            "/analytics/202409/shop_videos/performance",
            "videos",
            {
                "start_date_ge": start.isoformat(),
                "end_date_lt": end.isoformat(),
                "currency": "USD",
                "page_size": 100,
                "sort_field": "gmv",
                "sort_order": "DESC",
            },
        )
        yield from islice(pages, limit)

    def iter_statements(
        self, start: datetime, end: datetime
    ) -> Iterator[dict[str, Any]]:
        yield from self._paginate(
            "GET",
            "/finance/202309/statements",
            "statements",
            {
                "page_size": 100,
                "sort_field": "statement_time",
                "statement_time_ge": int(start.timestamp()),
                "statement_time_lt": int(end.timestamp()),
            },
        )

    def iter_statement_fee_breakdown(
        self, statement_id: str
    ) -> Iterator[dict[str, Any]]:
        """Desglose fino de comisiones (versión 202501): incluye Smart Promotion, que la 202309 no separa."""
        yield from self._paginate(
            "GET",
            f"/finance/202501/statements/{statement_id}/statement_transactions",
            "transactions",
            {"page_size": 100, "sort_field": "order_create_time"},
        )

    def iter_statement_transactions(
        self, statement_id: str
    ) -> Iterator[dict[str, Any]]:
        yield from self._paginate(
            "GET",
            f"/finance/202309/statements/{statement_id}/statement_transactions",
            "statement_transactions",
            {"page_size": 100, "sort_field": "order_create_time"},
        )
