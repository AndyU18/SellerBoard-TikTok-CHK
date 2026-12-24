"""Actualización manual de datos por plataforma: elegir qué plataformas se leen ahora, sin esperar a la sincronización automática.

La sincronización automática (sync_jobs.auto_sync_loop) lee cada fuente cuando le toca. Aquí se agrupan las fuentes por
plataforma (TikTok Shop, TikTok Ads, Walmart…) y se lanza la lectura de las elegidas en segundo plano: la petición responde
al instante con lo que arrancó y lo que se saltó (y por qué), y el avance se sigue en `GET /api/sync/status` (cada fuente
deja su fila en `ops.sync_run` con `triggered_by = "manual"`). Una fuente que ya está corriendo no se lanza dos veces.

Las lecturas son solo lectura en las plataformas; lo único que se escribe es la base propia. Piezas puras (`expand`,
`plan`) para probarlas sin base de datos; el lanzamiento en segundo plano queda en `start`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.sync_jobs import (
    CATCH_UP_CAP,
    PLATFORMS,
    SOURCE_PLATFORM,
    SOURCES,
    STALE_RUNNING,
    _aware,
    catch_up_days,
    is_configured,
    last_runs,
    run_source,
)

log = logging.getLogger(__name__)

MAX_DAYS: Final = 365
MAX_PARALLEL: Final = 3  # plataformas leyéndose a la vez (el pool de conexiones es corto)
# Lo que depende de que las órdenes ya estén cargadas se lee al final, después de las demás plataformas.
AFTER_ORDERS: Final = ("redo", "simulator")

_active: set[str] = (
    set()
)  # fuentes que este proceso ya lanzó y siguen corriendo (cubre el instante antes de que exista su fila)
_tasks: set[asyncio.Task[None]] = (
    set()
)  # referencias para que el recolector no cancele las lecturas en curso


class UnknownPlatformError(ValueError):
    """Una plataforma que no existe. El mensaje es un código ('unknown_platform'): el API lo traduce."""


def expand(platforms: Iterable[str]) -> list[str]:
    """Fuentes de las plataformas pedidas, en el orden de `SOURCES` (las órdenes primero, lo que depende de ellas después)."""
    wanted = set(platforms)
    unknown = wanted - set(PLATFORMS)
    if unknown:
        raise UnknownPlatformError("unknown_platform")
    return [s for s in SOURCES if SOURCE_PLATFORM.get(s) in wanted]


def plan(
    sources: list[str],
    configured: dict[str, bool],
    running: set[str],
) -> tuple[list[str], dict[str, str]]:
    """Qué se lanza y qué se salta: `(a_lanzar, {fuente: motivo})`. Los motivos son códigos para la pantalla."""
    go: list[str] = []
    skipped: dict[str, str] = {}
    for s in sources:
        if not configured.get(s, False):
            skipped[s] = "not_configured"
        elif s in running:
            skipped[s] = "already_running"
        else:
            go.append(s)
    return go, skipped


def days_for(source: str, requested: int | None, default: int) -> int:
    """Días a releer: los pedidos (acotados al máximo de la fuente) o los que corresponden por el hueco desde la última lectura."""
    if requested is None:
        return default
    return max(1, min(requested, CATCH_UP_CAP.get(source, MAX_DAYS)))


async def running_sources(
    session: AsyncSession, now: datetime | None = None
) -> set[str]:
    """Fuentes con una ejecución en curso que sigue viva (una vieja se considera caída, como en `is_due`)."""
    now = now or datetime.now(UTC)
    out = set(_active)
    for source, run in (await last_runs(session)).items():
        if (
            run.status == "running"
            and now - (_aware(run.started_at) or now) <= STALE_RUNNING
        ):
            out.add(source)
    return out


async def _run_one(
    factory: async_sessionmaker[AsyncSession], source: str, requested: int | None
) -> None:
    try:
        async with factory() as session:
            default = await catch_up_days(session, source)
            await run_source(session, source, days_for(source, requested, default), "manual")
    except Exception as exc:  # noqa: BLE001 - ya quedó registrado en sync_run
        log.warning("Actualización manual de %s falló: %s", source, exc)
    finally:
        _active.discard(source)


async def _run_group(
    factory: async_sessionmaker[AsyncSession],
    sources: list[str],
    requested: int | None,
    gate: asyncio.Semaphore,
) -> None:
    """Las fuentes de una plataforma, una tras otra (comparten cuota y límites de la misma API)."""
    async with gate:
        for source in sources:
            await _run_one(factory, source, requested)


def split_stages(sources: list[str]) -> tuple[list[list[str]], list[str]]:
    """`(grupos_en_paralelo, al_final)`: una lista por plataforma que se lee ya y las fuentes que esperan a las órdenes."""
    groups: dict[str, list[str]] = {}
    late: list[str] = []
    for s in sources:
        platform = SOURCE_PLATFORM[s]
        if platform in AFTER_ORDERS:
            late.append(s)
        else:
            groups.setdefault(platform, []).append(s)
    return list(groups.values()), late


async def _run_all(
    factory: async_sessionmaker[AsyncSession], sources: list[str], requested: int | None
) -> None:
    """Las plataformas se leen en paralelo (cada una por dentro en orden) y Redo y el simulador al final.

    Un fallo queda en `ops.sync_run` y no detiene a las demás.
    """
    try:
        groups, late = split_stages(sources)
        gate = asyncio.Semaphore(MAX_PARALLEL)
        await asyncio.gather(*(_run_group(factory, g, requested, gate) for g in groups))
        for source in late:
            await _run_one(factory, source, requested)
    finally:
        _active.difference_update(sources)


async def start(
    factory: async_sessionmaker[AsyncSession],
    platforms: list[str],
    days: int | None = None,
) -> dict[str, Any]:
    """Lanza en segundo plano la lectura de las plataformas elegidas y responde con lo que arrancó y lo que se saltó."""
    sources = expand(platforms)
    async with factory() as session:
        running = await running_sources(session)
    go, skipped = plan(sources, {s: is_configured(s) for s in sources}, running)
    if go:
        _active.update(go)
        task = asyncio.create_task(_run_all(factory, go, days))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    return {
        "started": go,
        "skipped": skipped,
        "platforms": sorted({SOURCE_PLATFORM[s] for s in go}),
    }
