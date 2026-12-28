"""Conector de TikTok Ads (Marketing API de TikTok for Business): gasto publicitario diario.

SOLO LECTURA: únicamente hace GET (informe de gasto e información del anunciante); no crea ni modifica
campañas. El gasto se guarda en sales.ad_spend_daily del canal TikTok Shop (cuenta tiktok_shop_us),
así entra a la utilidad neta (columna ad_spend) igual que un CSV de publicidad.

El token de acceso de TikTok Ads no caduca mientras la autorización siga vigente; se obtiene una vez
canjeando el auth_code del anunciante (ver docs/GUIA_LOCAL.md).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import httpx
import polars as pl
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ads_spend_allocation import allocate_by_sku
from app.importers.persist import ImportResult, import_ad_spend
from app.models import Account, OrderLine, Product, SkuAlias, TikTokShopProductSku

API_BASE = "https://business-api.tiktok.com/open_api/v1.3"
CHANNEL = "tiktok_shop"
DEFAULT_ACCOUNT = "tiktok_shop_us"
MAX_DAYS_PER_REQUEST = 30  # límite de TikTok para informes por día
PAGE_SIZE = 200
CAMPAIGNS_PER_REQUEST = 20  # ids de campaña por consulta de gasto por producto
# El reporte normal (AUCTION_ADVERTISER) no incluye GMV Max: sale de /gmv_max/report/get/, una tienda a la vez. Se relee siempre
# esta ventana (el máximo diario que admite TikTok) para que el gasto quede al día aunque TikTok lo ajuste días después.
GMV_MAX_DAYS = 90

SPEND_SCHEMA = {
    "date": pl.Date,
    "channel": pl.Utf8,
    "account": pl.Utf8,
    "sku": pl.Utf8,
    "amount": pl.Float64,
}


class TikTokAdsSettings(BaseSettings):
    """Variables TTADS_* del archivo .env. Sin token o sin anunciantes la fuente cuenta como no configurada."""

    access_token: str = Field(min_length=1)
    advertiser_ids: str = Field(min_length=1)  # separados por coma
    app_id: str = ""
    app_secret: str = ""
    # Apartado TikTok Ads (escritura): tope de presupuesto diario/total que la app permite fijar, y un
    # interruptor para congelar toda escritura (TTADS_READ_ONLY=true) sin tocar permisos.
    budget_cap: float = Field(default=100.0, gt=0)
    read_only: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_prefix="TTADS_", extra="ignore")

    @property
    def advertisers(self) -> list[str]:
        return [a.strip() for a in self.advertiser_ids.split(",") if a.strip()]


class TikTokAdsError(RuntimeError):
    def __init__(self, code: int | str, message: str):
        self.code = code
        super().__init__(f"TikTok Ads {code}: {message}")


class TikTokAdsClient:
    def __init__(
        self, settings: TikTokAdsSettings | None = None, http: httpx.Client | None = None
    ) -> None:
        self.settings = settings or TikTokAdsSettings()  # type: ignore[call-arg]
        self.http = http or httpx.Client(base_url=API_BASE, timeout=60)

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        res = self.http.get(path, params=params, headers={"Access-Token": self.settings.access_token})
        if res.status_code != 200:
            raise TikTokAdsError(res.status_code, res.text[:200])
        body = res.json()
        if body.get("code") != 0:
            raise TikTokAdsError(body.get("code", "?"), str(body.get("message", ""))[:300])
        return body.get("data") or {}

    def advertiser_info(self, advertiser_id: str) -> dict[str, Any]:
        data = self.get("/advertiser/info/", {"advertiser_ids": json.dumps([advertiser_id])})
        rows = data.get("list") or []
        return rows[0] if rows else {}

    def iter_daily_spend(self, advertiser_id: str, start: date, end: date) -> list[dict[str, Any]]:
        """Filas {date, amount} del anunciante entre `start` y `end` (en tramos de 30 días)."""
        out: list[dict[str, Any]] = []
        cursor = start
        while cursor <= end:
            chunk_end = min(cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end)
            page = 1
            while True:
                data = self.get(
                    "/report/integrated/get/",
                    {
                        "advertiser_id": advertiser_id,
                        "report_type": "BASIC",
                        "data_level": "AUCTION_ADVERTISER",
                        "dimensions": json.dumps(["advertiser_id", "stat_time_day"]),
                        "metrics": json.dumps(["spend"]),
                        "start_date": cursor.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "page": page,
                        "page_size": PAGE_SIZE,
                    },
                )
                for row in data.get("list") or []:
                    out.append(
                        {
                            "date": date.fromisoformat(row["dimensions"]["stat_time_day"][:10]),
                            "amount": float(row["metrics"].get("spend") or 0),
                        }
                    )
                total_pages = int((data.get("page_info") or {}).get("total_page") or 1)
                if page >= total_pages:
                    break
                page += 1
            cursor = chunk_end + timedelta(days=1)
        return out

    def gmv_max_stores(self, advertiser_id: str) -> list[str]:
        """Tiendas con GMV Max disponible que anuncian con este anunciante."""
        data = self.get("/gmv_max/store/list/", {"advertiser_id": advertiser_id})
        stores: list[str] = []
        for s in data.get("store_list") or []:
            owner = (s.get("exclusive_authorized_advertiser_info") or {}).get("advertiser_id")
            if s.get("is_gmv_max_available") and s.get("store_id") and owner in (None, advertiser_id):
                stores.append(str(s["store_id"]))
        return stores

    def iter_gmv_max_daily_spend(self, advertiser_id: str, store_id: str, start: date, end: date) -> list[dict[str, Any]]:
        """Filas {date, amount}: el gasto (`cost`) de las campañas GMV Max de la tienda, un registro por campaña y día."""
        out: list[dict[str, Any]] = []
        cursor = start
        while cursor <= end:
            chunk_end = min(cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end)
            page = 1
            while True:
                data = self.get(
                    "/gmv_max/report/get/",
                    {
                        "advertiser_id": advertiser_id,
                        "store_ids": json.dumps([store_id]),
                        "dimensions": json.dumps(["campaign_id", "stat_time_day"]),
                        "metrics": json.dumps(["cost"]),
                        "start_date": cursor.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "page": page,
                        "page_size": PAGE_SIZE,
                    },
                )
                for row in data.get("list") or []:
                    out.append(
                        {
                            "date": date.fromisoformat(row["dimensions"]["stat_time_day"][:10]),
                            "amount": float(row["metrics"].get("cost") or 0),
                            "campaign_id": str(row["dimensions"].get("campaign_id") or ""),
                        }
                    )
                total_pages = int((data.get("page_info") or {}).get("total_page") or 1)
                if page >= total_pages:
                    break
                page += 1
            cursor = chunk_end + timedelta(days=1)
        return out

    def iter_gmv_max_item_spend(
        self, advertiser_id: str, store_id: str, campaign_ids: list[str], start: date, end: date
    ) -> list[dict[str, Any]]:
        """Filas {date, item_group_id, amount}: el gasto de las campañas por producto de TikTok y día."""
        out: list[dict[str, Any]] = []
        for i in range(0, len(campaign_ids), CAMPAIGNS_PER_REQUEST):
            group = campaign_ids[i : i + CAMPAIGNS_PER_REQUEST]
            cursor = start
            while cursor <= end:
                chunk_end = min(cursor + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end)
                page = 1
                while True:
                    data = self.get(
                        "/gmv_max/report/get/",
                        {
                            "advertiser_id": advertiser_id,
                            "store_ids": json.dumps([store_id]),
                            "dimensions": json.dumps(["campaign_id", "item_group_id", "stat_time_day"]),
                            "metrics": json.dumps(["cost"]),
                            "filtering": json.dumps({"campaign_ids": group}),
                            "start_date": cursor.isoformat(),
                            "end_date": chunk_end.isoformat(),
                            "page": page,
                            "page_size": PAGE_SIZE,
                        },
                    )
                    for row in data.get("list") or []:
                        if "item_group_id" not in row["dimensions"]:
                            continue
                        out.append(
                            {
                                "date": date.fromisoformat(row["dimensions"]["stat_time_day"][:10]),
                                "item_group_id": str(row["dimensions"]["item_group_id"]),
                                "amount": float(row["metrics"].get("cost") or 0),
                            }
                        )
                    if page >= int((data.get("page_info") or {}).get("total_page") or 1):
                        break
                    page += 1
                cursor = chunk_end + timedelta(days=1)
        return out


def build_spend_frame(rows: list[dict[str, Any]], account: str = DEFAULT_ACCOUNT) -> pl.DataFrame:
    """Un gasto por día y SKU (se suman varios anunciantes; sin `sku` = publicidad sin producto); los días sin gasto se omiten."""
    per_key: dict[tuple[date, str | None], float] = {}
    for r in rows:
        key = (r["date"], r.get("sku"))
        per_key[key] = per_key.get(key, 0.0) + r["amount"]
    records = [
        {"date": d, "channel": CHANNEL, "account": account, "sku": sku, "amount": round(a, 4)}
        for (d, sku), a in sorted(per_key.items(), key=lambda kv: (kv[0][0], kv[0][1] or ""))
        if a > 0
    ]
    return pl.DataFrame(records, schema=SPEND_SCHEMA)


async def sku_maps(session: AsyncSession, since: date) -> tuple[dict[str, list[str]], dict[str, float]]:
    """Producto de TikTok -> SKU del catálogo (por SKU de vendedor o alias) y ventas de cada SKU desde `since`."""
    master = {sku: pid for sku, pid in (await session.execute(select(Product.sku, Product.id))).all()}
    aliases = dict((await session.execute(select(SkuAlias.alias, SkuAlias.product_id))).all())
    sku_by_id = {pid: sku for sku, pid in master.items()}
    skus_of: dict[str, list[str]] = {}
    for tiktok_product, seller_sku in (
        await session.execute(select(TikTokShopProductSku.product_id, TikTokShopProductSku.seller_sku))
    ).all():
        pid = master.get(seller_sku or "") or aliases.get(seller_sku or "")
        sku = sku_by_id.get(pid) if pid else None
        if sku and sku not in skus_of.setdefault(tiktok_product, []):
            skus_of[tiktok_product].append(sku)
    sales = (
        await session.execute(
            select(OrderLine.product_id, func.sum(OrderLine.gross_sales))
            .join(Account, OrderLine.account_id == Account.id)
            .where(Account.name == DEFAULT_ACCOUNT, OrderLine.order_date >= since)
            .group_by(OrderLine.product_id)
        )
    ).all()
    return skus_of, {sku_by_id[pid]: float(total or 0) for pid, total in sales if pid in sku_by_id}


@dataclass
class AdsReport:
    days: int
    imported: ImportResult
    stats: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


async def sync_tiktok_ads(
    session: AsyncSession, client: TikTokAdsClient, days: int = 14, today: date | None = None
) -> AdsReport:
    end = today or date.today()
    # Ambos informes leen la misma ventana (la de GMV Max, siempre completa): como importar reemplaza el rango de la cuenta,
    # una ventana distinta borraría gasto ya cargado.
    start = end - timedelta(days=max(days, GMV_MAX_DAYS) - 1)
    problems: list[str] = []
    rows: list[dict[str, Any]] = []
    advertisers: list[dict[str, str]] = []
    gmv_total = 0.0
    gmv_stores: list[str] = []
    gmv_failed = False
    gmv_rows: list[dict[str, Any]] = []
    item_rows: list[dict[str, Any]] = []

    for advertiser_id in client.settings.advertisers:
        info = await asyncio.to_thread(client.advertiser_info, advertiser_id)
        currency = info.get("currency")
        name = info.get("name") or advertiser_id
        if currency and currency != "USD":
            problems.append(f"{name}: moneda {currency} (solo se admite USD); se omite")
            continue
        rows.extend(await asyncio.to_thread(client.iter_daily_spend, advertiser_id, start, end))
        advertisers.append({"id": advertiser_id, "name": str(name)})
        try:
            for store_id in await asyncio.to_thread(client.gmv_max_stores, advertiser_id):
                gmv = await asyncio.to_thread(client.iter_gmv_max_daily_spend, advertiser_id, store_id, start, end)
                gmv_total += sum(r["amount"] for r in gmv)
                gmv_stores.append(store_id)
                gmv_rows.extend(gmv)
                campaigns = sorted({r["campaign_id"] for r in gmv if r["campaign_id"] and r["amount"] > 0})
                try:
                    item_rows.extend(
                        await asyncio.to_thread(client.iter_gmv_max_item_spend, advertiser_id, store_id, campaigns, start, end)
                    )
                except TikTokAdsError as exc:  # sin el desglose el gasto se importa igual, solo que sin producto
                    problems.append(f"{name}: no se pudo leer el gasto por producto ({exc}); ese gasto queda sin SKU")
        except TikTokAdsError as exc:
            gmv_failed = True
            problems.append(f"{name}: no se pudo leer GMV Max ({exc}); no se importó nada para no borrar gasto ya cargado")

    from app.ads_campaign_history import (
        capture_snapshots,  # import tardío: ese módulo importa este conector
    )

    snapshots = 0
    for advertiser in advertisers:
        try:
            saved, problem = await capture_snapshots(session, client, advertiser["id"])
        except TikTokAdsError as exc:
            saved, problem = 0, f"{advertiser['name']}: no se pudo leer la configuración de las campañas ({exc})"
        snapshots += saved
        if problem:
            problems.append(problem)

    skus_of: dict[str, list[str]] = {}
    weights: dict[str, float] = {}
    if gmv_rows and item_rows:
        try:
            skus_of, weights = await sku_maps(session, start)
        except Exception as exc:  # noqa: BLE001 - sin el cruce el gasto se importa igual, solo que sin producto
            problems.append(f"no se pudo cruzar el gasto con los SKU ({type(exc).__name__}); queda sin SKU")
    rows.extend(allocate_by_sku(gmv_rows, item_rows, skus_of, weights))

    frame = build_spend_frame(rows)
    imported = ImportResult() if gmv_failed or not frame.height else await import_ad_spend(session, frame)
    by_sku = frame.filter(pl.col("sku").is_not_null())["amount"].sum() if frame.height else 0.0
    stats = {
        "advertisers": advertisers,
        "days_with_spend": frame["date"].n_unique() if frame.height else 0,
        "spend_assigned_to_sku": round(float(by_sku or 0), 2),
        "spend_total": round(float(frame["amount"].sum() or 0), 2) if frame.height else 0.0,
        "window": [start.isoformat(), end.isoformat()],
        "gmv_max": {"stores": gmv_stores, "spend_total": round(gmv_total, 2)},
        "campaign_snapshots": snapshots,
    }
    return AdsReport(days=days, imported=imported, stats=stats, problems=problems)
