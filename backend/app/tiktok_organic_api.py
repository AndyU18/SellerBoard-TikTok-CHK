"""Endpoints del apartado TikTok orgánico (la cuenta de contenido de CHK, no TikTok Shop).

Solo lectura, salvo la conexión OAuth (`/connect`, `/disconnect`), que exige `sync.run`. Ninguna respuesta
incluye tokens, secretos ni el archivo de tokens.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require
from app.connectors.tiktok_organic import (
    HTTP_TIMEOUT_SECONDS,
    REQUIRED_SCOPES,
    STATE_TTL_SECONDS,
    TikTokOrganicError,
    TikTokOrganicSettings,
    TokenRecord,
    TokenStore,
    build_authorize_url,
    connection_status,
    discover_accounts,
    exchange_code,
    make_state,
    verify_state,
)
from app.db import get_session
from app.models import TikTokOrganicAccount
from app.tiktok_organic_analytics import (
    SortKey,
    hashtags,
    list_accounts,
    overview,
    performance,
    posting_times,
    videos_list,
    vs_shop,
)

router = APIRouter(prefix="/api/tiktok-organic")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
VIEW = [Depends(require("profit.view"))]
CONNECT = [Depends(require("sync.run", writes=True))]
Days = Annotated[int, Query(ge=7, le=365)]
AccountQ = Annotated[str | None, Query(max_length=80, description="@usuario de la cuenta; sin él, la de más seguidores")]
DEFAULT_DAYS = 90
NOT_CONFIGURED = "Faltan las claves TIKTOK_ORGANIC_* del entorno activo en backend/.env"


# --- dependencias (se sustituyen en las pruebas) -----------------------------------------------------------


def organic_settings() -> TikTokOrganicSettings | None:
    """Las claves de la app, o None si no están en el entorno."""
    try:
        return TikTokOrganicSettings()
    except ValidationError:
        return None


def organic_http() -> Iterator[httpx.Client]:
    """Cliente HTTP para canjear el código; se cierra al terminar la petición."""
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
        yield client


SettingsDep = Annotated[TikTokOrganicSettings | None, Depends(organic_settings)]
HttpDep = Annotated[httpx.Client, Depends(organic_http)]


def _require_settings(cfg: TikTokOrganicSettings | None) -> TikTokOrganicSettings:
    if cfg is None:
        raise HTTPException(409, NOT_CONFIGURED)
    return cfg


def _read_tokens(path: Path) -> tuple[TokenRecord | None, str | None]:
    """Tokens guardados y, si el archivo está dañado, el motivo (sin romper el estado)."""
    try:
        return TokenStore(path).load(), None
    except TikTokOrganicError as exc:
        return None, str(exc)


ACCOUNT_STATUS_KEYS = (
    "connected",
    "needs_reauthorization",
    "scopes",
    "missing_scopes",
    "access_expires_at",
    "refresh_expires_at",
    "refresh_days_left",
)


async def _account_entries(session: AsyncSession, cfg: TikTokOrganicSettings, now: float) -> list[dict[str, Any]]:
    """Una entrada por cuenta autorizada: su estado de conexión y, si ya hay datos, su @usuario y seguidores.

    Nunca incluye tokens ni la ruta del archivo. `open_id` identifica la cuenta para desconectarla."""
    entries: list[dict[str, Any]] = []
    for found in discover_accounts(cfg):
        record, token_error = _read_tokens(found.path)
        status_ = connection_status(found.settings(cfg), record, now)
        entry: dict[str, Any] = {"open_id": found.open_id or None, "token_file_error": token_error}
        entry.update({k: status_[k] for k in ACCOUNT_STATUS_KEYS})
        entry.update({"account_key": None, "username": None, "followers": None, "last_snapshot_date": None})
        if found.open_id:
            last = await session.scalar(
                select(TikTokOrganicAccount)
                .where(TikTokOrganicAccount.open_id == found.open_id)
                .order_by(TikTokOrganicAccount.snapshot_date.desc())
                .limit(1)
            )
            if last is not None:
                entry.update(
                    account_key=last.account_key,
                    username=last.username,
                    followers=last.follower_count,
                    last_snapshot_date=last.snapshot_date,
                )
        entries.append(entry)
    return entries


# --- conexión ---------------------------------------------------------------------------------------------


class ConnectBody(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=512)


@router.get("/status", dependencies=VIEW)
async def status(session: SessionDep, cfg: SettingsDep) -> dict[str, Any]:
    """Entorno, claves, y el estado de CADA cuenta autorizada (`accounts`) con los pasos pendientes.

    Los campos de nivel superior (`connected`, `scopes`, `username`...) resumen la conexión: conectada si
    alguna cuenta lo está; permisos, usuario y vencimiento son los de la primera cuenta."""
    now = time.time()
    accounts = await _account_entries(session, cfg, now) if cfg is not None else []
    first = accounts[0] if accounts else None
    out = connection_status(cfg, None, now)  # configured, env, redirect_uri y pasos base (sin cuentas)
    if first is not None:
        out.update({k: first[k] for k in ACCOUNT_STATUS_KEYS})
        out["pending_steps"] = [s for s in out["pending_steps"] if not s.startswith("Autorizar")]
    out["connected"] = any(a["connected"] for a in accounts)
    out["needs_reauthorization"] = bool(accounts) and not out["connected"] and any(
        a["needs_reauthorization"] for a in accounts
    )
    for a in accounts:
        who = f"@{a['username']}" if a["username"] else "una cuenta"
        if a["token_file_error"]:
            out["pending_steps"].append(f"Volver a autorizar {who}: el archivo de tokens está dañado")
        elif a["needs_reauthorization"]:
            out["pending_steps"].append(f"Volver a autorizar {who}: la autorización venció")
        elif a["missing_scopes"]:
            out["pending_steps"].append(f"Volver a autorizar {who} concediendo: {', '.join(a['missing_scopes'])}")
    out["accounts"] = accounts
    out["username"] = first["username"] if first else None
    out["last_snapshot_date"] = first["last_snapshot_date"] if first else None
    out["token_file_error"] = next((a["token_file_error"] for a in accounts if a["token_file_error"]), None)
    return out


@router.get("/accounts", dependencies=VIEW)
async def get_accounts(session: SessionDep) -> list[dict[str, Any]]:
    """Cuentas con datos guardados (para elegir cuál ver): @usuario, seguidores y videos."""
    return await list_accounts(session)


@router.get("/authorize-url", dependencies=VIEW)
async def authorize_url(cfg: SettingsDep) -> dict[str, Any]:
    """URL para que el dueño autorice la app, con un `state` firmado que vence en 15 minutos."""
    settings = _require_settings(cfg)
    try:
        state = make_state(settings.client_secret, time.time())
        url = build_authorize_url(state, settings)
    except TikTokOrganicError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "authorize_url": url,
        "redirect_uri": settings.redirect_uri,
        "state": state,
        "scopes": list(REQUIRED_SCOPES),
        "expires_in_seconds": STATE_TTL_SECONDS,
    }


@router.post("/connect", dependencies=CONNECT)
async def connect(body: ConnectBody, cfg: SettingsDep, http: HttpDep) -> dict[str, Any]:
    """Canjea el `code` del callback por tokens y los guarda. Nunca devuelve tokens."""
    settings = _require_settings(cfg)
    if not verify_state(settings.client_secret, body.state, time.time()):
        raise HTTPException(400, "El parámetro state no es válido o venció: genera una URL de autorización nueva")
    try:
        record = await asyncio.to_thread(partial(exchange_code, per_account=True), body.code, settings, http)
    except TikTokOrganicError as exc:
        raise HTTPException(409 if exc.code == "no_redirect_uri" else 400, str(exc)) from exc
    return connection_status(settings, record, time.time())


@router.post("/disconnect", dependencies=CONNECT)
async def disconnect(cfg: SettingsDep, open_id: Annotated[str, Query(min_length=1, max_length=128)]) -> dict[str, Any]:
    """Quita UNA cuenta: borra su archivo de tokens (idempotente). Lo ya sincronizado se conserva.

    `open_id` solo sirve para elegir entre las cuentas autorizadas; la ruta nunca sale de lo que llegue en
    la petición. La autorización también se puede quitar desde TikTok."""
    settings = _require_settings(cfg)
    target = next((f for f in discover_accounts(settings) if f.open_id == open_id), None)
    removed = TokenStore(target.path).delete() if target else False
    return {"disconnected": True, "had_tokens": removed}


# --- análisis ---------------------------------------------------------------------------------------------


@router.get("/overview", dependencies=VIEW)
async def get_overview(session: SessionDep, account: AccountQ = None, days: Days = DEFAULT_DAYS) -> dict[str, Any]:
    """Seguidores, crecimiento 7/30 días, vistas totales, engagement y ritmo de publicación."""
    return await overview(session, days=days, account_key=account)


@router.get("/videos", dependencies=VIEW)
async def get_videos(
    session: SessionDep,
    sort: SortKey = "recent",
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    account: AccountQ = None,
) -> dict[str, Any]:
    """Videos con portada, métricas, engagement, vistas por día y crecimiento reciente."""
    return await videos_list(session, sort=sort, q=q, limit=limit, offset=offset, account_key=account)


@router.get("/performance", dependencies=VIEW)
async def get_performance(session: SessionDep, account: AccountQ = None, days: Days = DEFAULT_DAYS) -> dict[str, Any]:
    """Series diarias, top videos, videos que explotan frente a la mediana y distribución de vistas."""
    return await performance(session, days=days, account_key=account)


@router.get("/posting-times", dependencies=VIEW)
async def get_posting_times(session: SessionDep, account: AccountQ = None, days: Days = 180) -> dict[str, Any]:
    """Mapa de calor día x hora de publicación contra vistas medias y mejores franjas."""
    return await posting_times(session, days=days, account_key=account)


@router.get("/hashtags", dependencies=VIEW)
async def get_hashtags(session: SessionDep, account: AccountQ = None, days: Days = 180) -> dict[str, Any]:
    """Hashtags y menciones con su rendimiento, y vistas por rango de duración."""
    return await hashtags(session, days=days, account_key=account)


@router.get("/vs-shop", dependencies=VIEW)
async def get_vs_shop(session: SessionDep, account: AccountQ = None, days: Days = DEFAULT_DAYS) -> dict[str, Any]:
    """Ventas de TikTok Shop atribuidas a videos orgánicos (si coinciden los ids)."""
    return await vs_shop(session, days=days, account_key=account)
