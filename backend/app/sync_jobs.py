"""Sincronización de las plataformas: ejecución registrada y programación automática.

Cada ejecución (manual o programada) queda en `ops.sync_run`. El programador despierta cada pocos
minutos y sincroniza solo las fuentes cuya última ejecución es más vieja que el intervalo; así un
reinicio o varios procesos del backend no duplican trabajo. Todos los conectores son de solo lectura.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.amazon_fba_sync import refresh_fba_stock
from app.config import settings
from app.connectors.amazon_sp import AmazonClient, AmazonSettings
from app.connectors.redo import RedoClient, RedoSettings, sync_redo
from app.connectors.tiktok_ads import (
    TikTokAdsClient,
    TikTokAdsSettings,
    sync_tiktok_ads,
)
from app.connectors.tiktok_creator import TikTokCreatorClient, TikTokCreatorSettings
from app.connectors.tiktok_creator_market import CreatorMarketClient
from app.connectors.tiktok_organic import (
    ConnectedTikTokOrganicSettings,
    OrganicSnapshot,
    TikTokOrganicClient,
    TikTokOrganicError,
    TikTokOrganicSettings,
    discover_accounts,
    fetch_snapshot,
)
from app.connectors.tiktok_shop import TikTokShopClient, TikTokShopSettings
from app.connectors.tiktok_shop_extra import sync_tiktok_shop_extra
from app.connectors.tiktok_shop_sync import sync_tiktok_shop
from app.connectors.walmart import WalmartClient, WalmartSettings, sync_walmart
from app.connectors.walmart_insights import sync_walmart_insights
from app.gold import refresh_daily_profit
from app.inventory_simulator_amazon_sync import refresh_amazon_history
from app.inventory_simulator_backtest import backtest_report
from app.inventory_simulator_history_sync import refresh_sim_history
from app.inventory_simulator_monitor import (
    WEEKLY_SIMS,
    compare,
    latest_snapshots,
    snapshot,
)
from app.lang import DEFAULT_LANG, Lang
from app.models import SyncRun
from app.platform_text import platform_error
from app.tiktok_creator_market_ops import sync_creator_market
from app.tiktok_creator_ops import sync_creator
from app.tiktok_organic_ops import save_snapshot as save_tiktok_organic
from app.tiktok_service_ops import sync_service

log = logging.getLogger("chk.sync")

# Orden: primero las órdenes, después las etiquetas de Redo, que se unen a ellas.
SOURCES = ("tiktok_shop", "tiktok_ads", "walmart", "redo", "walmart_insights", "tiktok_organic", "tiktok_shop_extra", "tiktok_creator", "tiktok_service", "tiktok_creator_market", "sim_history", "amazon_sales", "amazon_fba", "sim_backtest")
LABELS = {
    "tiktok_shop": "TikTok Shop",
    "tiktok_ads": "TikTok Ads (publicidad)",
    "walmart": "Walmart",
    "redo": "Redo (etiquetas)",
    "walmart_insights": "Walmart (calidad, WFS, feeds)",
    "tiktok_organic": "TikTok orgánico (perfil y videos)",
    "tiktok_shop_extra": "TikTok Shop (catálogo, promociones, paquetes, pagos)",
    "tiktok_creator": "TikTok Creator (catálogo de afiliados y pedidos)",
    "tiktok_service": "TikTok Shop (servicio al cliente)",
    "tiktok_creator_market": "TikTok Shop (mercado de creadores y colaboraciones)",
    "sim_history": "Historial del simulador de inventario (ventas diarias)",
    "amazon_sales": "Amazon (ventas diarias para el simulador de inventario)",
    "amazon_fba": "Amazon (existencias FBA para el planificador)",
    "sim_backtest": "Simulador de inventario (backtest semanal de confiabilidad)",
}
# Plataforma a la que pertenece cada fuente (la pantalla y la actualización manual eligen por plataforma, no por fuente).
PLATFORMS = {
    "tiktok_shop": ("tiktok_shop", "tiktok_shop_extra", "tiktok_service", "tiktok_creator_market"),
    "tiktok_ads": ("tiktok_ads",),
    "tiktok_organic": ("tiktok_organic", "tiktok_creator"),
    "walmart": ("walmart", "walmart_insights"),
    "amazon": ("amazon_sales", "amazon_fba"),
    "redo": ("redo",),
    "simulator": ("sim_history", "sim_backtest"),
}
SOURCE_PLATFORM = {s: p for p, sources in PLATFORMS.items() for s in sources}
STALE_RUNNING = timedelta(minutes=30)  # una ejecución "en curso" más vieja que esto se considera caída

Runner = Callable[[AsyncSession, int], Awaitable[dict[str, Any]]]


def _public(result: Any) -> dict[str, Any]:
    out = asdict(result)
    out.pop("touched_from", None)
    out.pop("touched_to", None)
    return out


# Varias plataformas pueden leerse a la vez (actualización manual), pero la utilidad diaria se recalcula de una en una.
_PROFIT_REFRESH_LOCK = asyncio.Lock()


async def _refresh(session: AsyncSession, touched_from: date | None, days: int, reason: str) -> None:
    async with _PROFIT_REFRESH_LOCK:
        await refresh_daily_profit(
            session, touched_from or date.today() - timedelta(days=days + 1), None, reason=reason
        )
        await session.commit()


async def run_tiktok(session: AsyncSession, days: int) -> dict[str, Any]:
    report = await sync_tiktok_shop(session, TikTokShopClient(), days=days)
    await _refresh(session, report.imported.touched_from, days, "sync_tiktok_shop")
    return {"days": report.days, "stats": report.stats, "imported": _public(report.imported)}


async def run_tiktok_ads(session: AsyncSession, days: int) -> dict[str, Any]:
    report = await sync_tiktok_ads(session, TikTokAdsClient(), days=days)
    await _refresh(session, report.imported.touched_from, days, "sync_tiktok_ads")
    return {
        "days": report.days,
        "stats": report.stats,
        "imported": _public(report.imported),
        "problems": report.problems,
    }


async def run_walmart(session: AsyncSession, days: int) -> dict[str, Any]:
    report = await sync_walmart(session, WalmartClient(), days=days)
    await _refresh(session, report.imported.touched_from, days, "sync_walmart")
    return {
        "days": report.days,
        "stats": report.stats,
        "imported": _public(report.imported),
        "problems": report.problems,
    }


async def run_redo(session: AsyncSession, days: int) -> dict[str, Any]:
    result, stats = await sync_redo(session, RedoClient())
    if result.touched_from:
        await refresh_daily_profit(session, result.touched_from, result.touched_to, reason="sync_redo")
    await session.commit()
    return {**_public(result), "stats": asdict(stats)}


async def run_walmart_insights(session: AsyncSession, days: int) -> dict[str, Any]:
    """Calidad, WFS, feeds, repricer, plantillas y reportes de Walmart. `days` no aplica: son fotos de hoy."""
    stats, problems = await sync_walmart_insights(session, WalmartClient())
    return {"days": days, "stats": stats, "problems": problems}


def organic_account_settings() -> list[TikTokOrganicSettings]:
    """Una configuración por cada cuenta orgánica autorizada en el entorno activo (un archivo de tokens c/u)."""
    base = TikTokOrganicSettings()
    return [found.settings(base) for found in discover_accounts(base)]


def _read_organic_account(cfg: TikTokOrganicSettings, today: date) -> tuple[OrganicSnapshot, str]:
    """Lee una cuenta (bloqueante). Devuelve la foto y el open_id del token, para ubicar la cuenta si el perfil falla."""
    client = TikTokOrganicClient(cfg)
    return fetch_snapshot(client, today), str(getattr(client, "open_id", "") or "")


async def run_tiktok_organic(session: AsyncSession, days: int) -> dict[str, Any]:
    """Foto de hoy del perfil y los videos de CADA cuenta orgánica autorizada.

    `days` no aplica: la API solo da valores actuales. Una cuenta con problemas (token vencido, permiso
    faltante) se reporta y no frena a las demás; si TODAS fallan, la corrida falla.
    """
    today = datetime.now(UTC).date()
    configs = organic_account_settings()
    if not configs:
        raise TikTokOrganicError("not_connected", "no hay ninguna cuenta de TikTok orgánico autorizada")
    totals = {"accounts": 0, "account": 0, "videos": 0, "metrics": 0}
    problems: list[str] = []
    failures: list[str] = []
    for cfg in configs:
        label = cfg.tokens_file.name
        try:
            # La lectura es HTTP síncrono (con renovación de token): fuera del bucle de eventos.
            snapshot, open_id = await asyncio.to_thread(_read_organic_account, cfg, today)
        except TikTokOrganicError as exc:
            failures.append(f"{label}: {exc}")
            continue
        if snapshot.account is not None:
            label = f"@{snapshot.account.get('username') or snapshot.account['account_key']}"
        stats = await save_tiktok_organic(session, snapshot, today, datetime.now(UTC), open_id=open_id)
        totals["accounts"] += 1
        for key in ("account", "videos", "metrics"):
            totals[key] += stats[key]
        problems += [f"{label}: {p}" for p in snapshot.problems]
    if not totals["accounts"]:
        raise TikTokOrganicError("sync_failed", "; ".join(failures))
    return {"days": days, "stats": totals, "problems": problems + failures}


async def run_tiktok_shop_extra(session: AsyncSession, days: int) -> dict[str, Any]:
    """Catálogo, rendimiento, promociones, cupones, paquetes, pagos, retiros, almacenes y webhooks de TikTok Shop.

    `days` fija la ventana de paquetes (máx. 90); lo demás son fotos de hoy o historiales completos.
    """
    stats, problems = await sync_tiktok_shop_extra(session, TikTokShopClient(), days)
    return {"days": days, "stats": stats, "problems": problems}


async def run_tiktok_creator(session: AsyncSession, days: int) -> dict[str, Any]:
    """Cuenta de creador propia: perfil, vitrina, pedidos y catálogo de afiliados (solo lectura).

    `days` no aplica: la API no filtra pedidos por fecha. El modo (completo semanal / ligero diario) lo decide
    `sync_creator` según la última carga completa registrada en `ops.sync_run`.
    """
    result = await sync_creator(session, TikTokCreatorClient())
    return {**result, "days": days}


async def run_tiktok_service(session: AsyncSession, days: int) -> dict[str, Any]:
    """Servicio al cliente de TikTok Shop: SOLO cifras y metadatos (nunca texto, nombres ni ids de comprador).

    Incremental y con tope por corrida (ver `app.tiktok_service_ops`): la carga inicial se completa en varias
    corridas. `days` no aplica: la ventana es fija (HISTORY_DAYS).
    """
    stats, problems = await sync_service(session, TikTokShopClient())
    return {"days": days, "stats": stats, "problems": problems}


async def run_tiktok_creator_market(session: AsyncSession, days: int) -> dict[str, Any]:
    """Mercado de creadores y colaboraciones del vendedor (solo lectura), ligero con carga amplia semanal.

    `days` no aplica: la API no filtra por fecha. Los topes por corrida y el modo (completo semanal / ligero)
    los decide `sync_creator_market`.
    """
    return {**await sync_creator_market(session, CreatorMarketClient(TikTokShopClient())), "days": days}


async def run_sim_history(session: AsyncSession, days: int) -> dict[str, Any]:
    """Pasa las ventas nuevas de la capa oro al historial diario del simulador (solo después del último día sembrado)."""
    out = await refresh_sim_history(
        session, today=datetime.now(UTC).date(), days=days, seed_end=settings.sim_history_seed_end
    )
    await session.commit()
    return out


async def run_amazon_sales(session: AsyncSession, days: int) -> dict[str, Any]:
    """Ventas diarias de Amazon (SP-API, reporte de órdenes) al historial del simulador, solo después del último día sembrado."""
    out = await refresh_amazon_history(
        session, AmazonClient(), today=datetime.now(UTC).date(), days=days, seed_end=settings.sim_history_seed_end
    )
    await session.commit()
    return out


async def run_amazon_fba(session: AsyncSession, days: int) -> dict[str, Any]:
    """Foto de las existencias FBA de Amazon (SP-API) en `listing_stock`, que lee el planificador. `days` no aplica."""
    return {**await refresh_fba_stock(session, AmazonClient()), "days": days}


async def run_sim_backtest(session: AsyncSession, days: int) -> dict[str, Any]:
    """Backtest del simulador con el historial actual; guarda un resumen y marca la corrida como parcial si empeoró."""
    report = await backtest_report(session, n_sims=WEEKLY_SIMS)
    snap = snapshot(report)
    if snap is None:
        return {"stats": {}, "problems": [], "days": days}
    previous = (await latest_snapshots(session, 1) or [None])[0]
    findings = compare(previous, snap)
    return {
        "stats": {"snapshot": snap, "findings": findings},
        "problems": [],
        "days": days,
    }


RUNNERS: dict[str, Runner] = {
    "tiktok_shop": run_tiktok,
    "tiktok_ads": run_tiktok_ads,
    "walmart": run_walmart,
    "redo": run_redo,
    "walmart_insights": run_walmart_insights,
    "tiktok_organic": run_tiktok_organic,
    "tiktok_shop_extra": run_tiktok_shop_extra,
    "tiktok_creator": run_tiktok_creator,
    "tiktok_service": run_tiktok_service,
    "tiktok_creator_market": run_tiktok_creator_market,
    "sim_history": run_sim_history,
    "sim_backtest": run_sim_backtest,
    "amazon_sales": run_amazon_sales,
    "amazon_fba": run_amazon_fba,
}
SETTINGS: dict[str, Callable[[], Any]] = {
    "tiktok_shop": TikTokShopSettings,
    "tiktok_ads": TikTokAdsSettings,
    "walmart": WalmartSettings,
    "redo": RedoSettings,
    "walmart_insights": WalmartSettings,
    "tiktok_shop_extra": TikTokShopSettings,
    "tiktok_organic": ConnectedTikTokOrganicSettings,  # exige archivo de tokens: sin autorización se omite
    "tiktok_service": TikTokShopSettings,
    "tiktok_creator_market": TikTokShopSettings,
    "amazon_fba": AmazonSettings,
    "amazon_sales": AmazonSettings,  # sin AMZ_CLIENT_ID/CLIENT_SECRET/REFRESH_TOKEN la fuente no cuenta como configurada
    "tiktok_creator": TikTokCreatorSettings,  # idem: sin tokens_creator.json la fuente no cuenta como configurada
}


# Fuentes sin credenciales (leen la propia base): se encienden con una variable de entorno y están apagadas por defecto.
LOCAL_SOURCES: dict[str, Callable[[], bool]] = {
    "sim_history": lambda: settings.sim_history_autosync,
    "sim_backtest": lambda: settings.sim_backtest_weekly,
}


def is_configured(source: str) -> bool:
    """¿Hay credenciales de esta fuente en el entorno (o, para una fuente local, está encendida)?"""
    if source in LOCAL_SOURCES:
        return LOCAL_SOURCES[source]()
    try:
        SETTINGS[source]()
    except ValidationError:
        return False
    return True


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


async def run_source(
    session: AsyncSession, source: str, days: int, triggered_by: str = "manual"
) -> dict[str, Any]:
    """Ejecuta una fuente y deja constancia en `ops.sync_run`. Relanza el error si falla."""
    run = SyncRun(job_type=source, triggered_by=triggered_by, status="running")
    session.add(run)
    await session.commit()
    run_id = run.id
    try:
        out = await RUNNERS[source](session, days)
    except Exception as exc:
        await session.rollback()
        await session.execute(
            update(SyncRun)
            .where(SyncRun.id == run_id)
            .values(status="failed", finished_at=datetime.now(UTC), error=str(exc)[:500])
        )
        await session.commit()
        raise
    problems = out.get("problems") or []
    await session.execute(
        update(SyncRun)
        .where(SyncRun.id == run_id)
        .values(
            status="partial" if problems else "success",
            finished_at=datetime.now(UTC),
            error="; ".join(problems)[:500] or None,
            stats=out.get("stats") or {},
        )
    )
    await session.commit()
    return out


async def close_stale_runs(session: AsyncSession, now: datetime | None = None) -> int:
    """Cierra como fallidas las corridas "en curso" que ya pasaron de `STALE_RUNNING` (un reinicio o un corte las dejó huérfanas).

    Sin esto quedan para siempre como "en curso" en el historial. Devuelve cuántas cerró.
    """
    now = now or datetime.now(UTC)
    result = await session.execute(
        update(SyncRun)
        .where(SyncRun.status == "running", SyncRun.started_at < now - STALE_RUNNING)
        .values(status="failed", finished_at=now, error="Interrumpida: el servidor se reinició o se cortó antes de terminar")
    )
    await session.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def last_runs(session: AsyncSession) -> dict[str, SyncRun]:
    """Última ejecución de cada fuente."""
    runs = (await session.scalars(select(SyncRun).order_by(SyncRun.started_at.desc()).limit(200))).all()
    latest: dict[str, SyncRun] = {}
    for run in runs:
        latest.setdefault(run.job_type, run)
    return latest


async def last_success(session: AsyncSession) -> dict[str, datetime]:
    runs = (
        await session.scalars(
            select(SyncRun)
            .where(SyncRun.status.in_(("success", "partial")))
            .order_by(SyncRun.started_at.desc())
            .limit(200)
        )
    ).all()
    out: dict[str, datetime] = {}
    for run in runs:
        started = _aware(run.started_at)
        if started is not None:
            out.setdefault(run.job_type, started)
    return out


# Fuentes que no se revisan cada intervalo general: el backtest pesa y sus cifras solo cambian con datos nuevos.
SOURCE_INTERVAL = {"sim_backtest": timedelta(days=7)}


def interval(source: str | None = None) -> timedelta:
    if source in SOURCE_INTERVAL:
        return SOURCE_INTERVAL[source]
    return timedelta(minutes=settings.auto_sync_interval_minutes)


async def is_due(
    session: AsyncSession, source: str, now: datetime | None = None, *, force: bool = False
) -> bool:
    """Toca sincronizar si no hay ejecución reciente (ni una en curso que siga viva).

    `force=True` (al arrancar el backend) ignora el intervalo, pero nunca pisa una ejecución en curso que siga viva.
    """
    now = now or datetime.now(UTC)
    run = (await last_runs(session)).get(source)
    if run is None:
        return True
    started = _aware(run.started_at) or now
    if run.status == "running":
        return now - started > STALE_RUNNING
    # El arranque se salta el intervalo, pero no si la última corrida es de hace minutos: `uvicorn --reload`
    # reinicia el backend con cada cambio de código y no debe disparar una sincronización completa cada vez.
    # Las fuentes con intervalo propio lo respetan también al arrancar (un backtest por reinicio sería carísimo).
    return now - started >= (STARTUP_MIN_GAP if force and source not in SOURCE_INTERVAL else interval(source))


STARTUP_MIN_GAP = timedelta(minutes=10)

# Máximo de días que cada fuente deja leer hacia atrás (los límites de sus endpoints manuales).
CATCH_UP_CAP = {"tiktok_shop": 365, "tiktok_ads": 180, "walmart": 180, "sim_history": 365, "amazon_sales": 90}


async def catch_up_days(session: AsyncSession, source: str, now: datetime | None = None) -> int:
    """Días que hay que releer: la ventana normal, o más si la última corrida exitosa quedó más atrás.

    Así, si el backend estuvo apagado una semana o un mes, al volver a arrancar se recupera todo ese hueco
    (más 2 días de traslape por las órdenes que cambian de estado) sin pedir una carga manual.
    """
    now = now or datetime.now(UTC)
    last = (await last_success(session)).get(source)
    base = settings.auto_sync_days
    if last is None:
        return base
    gap = (now - last).days + 2
    return min(max(base, gap), CATCH_UP_CAP.get(source, base))


async def run_due(
    factory: async_sessionmaker[AsyncSession], now: datetime | None = None, *, force: bool = False
) -> dict[str, str]:
    """Sincroniza cada fuente configurada que toque. Un fallo no detiene a las demás.

    `force=True` es la corrida de arranque: todas las fuentes, sin esperar el intervalo.
    """
    results: dict[str, str] = {}
    async with factory() as session:
        closed = await close_stale_runs(session, now)
    if closed:
        log.info("Corridas huérfanas cerradas: %s", closed)
    for source in SOURCES:
        if not is_configured(source):
            continue
        async with factory() as session:
            if not await is_due(session, source, now, force=force):
                continue
            try:
                days = await catch_up_days(session, source, now)
                await run_source(session, source, days, "schedule")
                results[source] = "ok"
            except Exception as exc:  # noqa: BLE001 - queda registrado en sync_run
                log.warning("Sincronización de %s falló: %s", source, exc)
                results[source] = "failed"
    return results


async def auto_sync_loop(factory: async_sessionmaker[AsyncSession]) -> None:
    """Tarea de fondo: revisa periódicamente qué fuentes tocan. Se cancela al apagar el backend."""
    await asyncio.sleep(settings.auto_sync_start_delay_seconds)
    first = True  # la primera vuelta (arranque) sincroniza todo y recupera lo que quedó sin leer mientras estuvo apagado
    while True:
        try:
            done = await run_due(factory, force=first)
            first = False
            if done:
                log.info("Sincronización automática: %s", done)
        except Exception:
            log.exception("Fallo inesperado en la sincronización automática")
        await asyncio.sleep(settings.auto_sync_check_seconds)


async def sync_status(session: AsyncSession, lang: Lang = DEFAULT_LANG) -> dict[str, Any]:
    """Estado de cada fuente; el error guardado se muestra en `lang` (lo que no se reconoce pasa sin cambios)."""
    latest = await last_runs(session)
    now = datetime.now(UTC)
    rows = []
    for source in SOURCES:
        run = latest.get(source)
        started = _aware(run.started_at) if run else None
        rows.append(
            {
                "source": source,
                "label": LABELS[source],
                "platform": SOURCE_PLATFORM[source],
                "configured": is_configured(source),
                "status": run.status if run else None,
                "triggered_by": run.triggered_by if run else None,
                "started_at": started,
                "finished_at": _aware(run.finished_at) if run else None,
                "error": platform_error(lang, run.error) if run else None,
                "next_due_at": (started + interval(source)) if (started and settings.auto_sync_enabled) else None,
                "overdue": bool(started and now - started > interval(source) * 2),
            }
        )
    return {
        "auto_enabled": settings.auto_sync_enabled,
        "interval_minutes": settings.auto_sync_interval_minutes,
        "days": settings.auto_sync_days,
        "sources": rows,
    }
