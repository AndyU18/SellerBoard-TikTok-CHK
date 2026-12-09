"""Bloqueo de la API por pantalla (Fase 2): una ruta solo la usan quienes tienen alguna de las pantallas `nav.*`
que la llaman (mapa generado en nav_access_map.py).

Modo (CHK_NAV_ENFORCE): "off" no hace nada · "log" (por defecto) solo registra "bloquearía" · "on" responde 403.
Solo afecta a usuarios con matriz de permisos (tienen algún `nav.*`); el Dueño y los usuarios sin matriz no cambian.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import ALL, CurrentUser, bearer, current_user
from app.config import settings
from app.db import get_session
from app.nav_access_map import NAV_MAP

log = logging.getLogger("chk.nav_access")

# Rutas que a propósito no dependen de una pantalla (solo de su permiso de acción). Toda ruta nueva debe
# aparecer en NAV_MAP (regenerar con scripts/nav_access_inventory.py) o añadirse aquí con su motivo;
# lo exige tests/test_nav_access.py.
NAV_EXEMPT: dict[str, str] = {
    "/api/health": "salud: pública",
    "/api/accounts": "selector de cuentas: no es de una pantalla",
    "/api/users": "administración de usuarios: protegida por users.view/manage",
    "/api/gold/refresh": "mantenimiento: protegida por su permiso de acción",
    "/api/gold/status": "mantenimiento: protegida por su permiso de acción",
    "/api/costs/review": "aún sin pantalla que la llame: protegida por su permiso de acción",
    "/api/costs/apply-receipts": "aún sin pantalla que la llame: protegida por su permiso de acción",
    "/api/export/pnl.pdf": "descarga por enlace: protegida por su permiso de acción",
    "/api/export/summary.pdf": "descarga por enlace: protegida por su permiso de acción",
}
_PARAM = re.compile(r"\{[^}]*\}")


def normalize(path: str) -> str:
    return _PARAM.sub("{}", path)


def is_denied(user: CurrentUser, needed: tuple[str, ...]) -> bool:
    """True si el usuario (con matriz) no tiene ninguna de las pantallas que usan la ruta."""
    if ALL in user.permissions or "owner" in user.roles:
        return False
    navs = {p for p in user.permissions if p.startswith("nav.")}
    if not navs:  # sin matriz: rige el permiso de acción de siempre
        return False
    if "*" in needed:
        return False  # estructura común: basta con tener cualquier pantalla
    return not navs.intersection(needed)


async def nav_guard(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    mode = (settings.nav_enforce or "log").lower()
    if mode == "off":
        return
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if not path:
        return
    needed = NAV_MAP.get(normalize(path))
    if (
        needed is None
    ):  # OAuth, webhooks, salud, administración...: no se resuelve usuario aquí
        return
    try:
        user = await current_user(request, session, creds)
    except HTTPException:
        return  # 401/403 de sesión: lo decide la ruta como siempre
    if not is_denied(user, needed):
        return
    log.warning(
        "nav-guard %s: %s %s requiere %s (usuario %s)",
        "DENEGADO" if mode == "on" else "bloquearía",
        request.method,
        path,
        "/".join(needed),
        user.email,
    )
    if mode == "on":
        raise HTTPException(403, "Tu rol no tiene acceso a esta pantalla")
