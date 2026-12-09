"""Guard de pantallas: el mapa, la decisión y los modos off/log/on."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import nav_access
from app.auth import CurrentUser
from app.nav_access_map import NAV_MAP


def user(*perms: str, roles: tuple[str, ...] = ("analyst",)) -> CurrentUser:
    return CurrentUser(None, "x@y.z", frozenset(perms), roles)


def test_mapa_tiene_rutas_clave():
    assert NAV_MAP["/api/pnl"] == ("nav.pnl",)
    assert "nav.cashflow" in NAV_MAP["/api/cashflow/projection"]


def test_is_denied_reglas():
    needed = ("nav.pnl",)
    assert not nav_access.is_denied(user("nav.pnl"), needed)
    assert nav_access.is_denied(user("nav.sales"), needed)
    assert not nav_access.is_denied(
        user("profit.view"), needed
    )  # sin matriz: no cambia
    assert not nav_access.is_denied(
        user("nav.sales"), ("*",)
    )  # común: cualquier pantalla
    assert not nav_access.is_denied(user("nav.sales", roles=("owner",)), needed)
    assert not nav_access.is_denied(user("*"), needed)


def _request(path: str):
    return SimpleNamespace(
        scope={"route": SimpleNamespace(path=path)},
        method="GET",
        state=SimpleNamespace(),
    )


async def _run(monkeypatch, mode: str, u: CurrentUser, path: str = "/api/pnl"):
    async def fake(request, session, creds):
        return u

    monkeypatch.setattr(nav_access, "current_user", fake)
    monkeypatch.setattr(nav_access.settings, "nav_enforce", mode)
    await nav_access.nav_guard(_request(path), None, None)


@pytest.mark.asyncio
async def test_modo_log_no_bloquea(monkeypatch):
    await _run(monkeypatch, "log", user("nav.sales"))


@pytest.mark.asyncio
async def test_modo_off_no_bloquea(monkeypatch):
    await _run(monkeypatch, "off", user("nav.sales"))


@pytest.mark.asyncio
async def test_modo_on_bloquea_y_permite(monkeypatch):
    with pytest.raises(HTTPException) as exc:
        await _run(monkeypatch, "on", user("nav.sales"))
    assert exc.value.status_code == 403
    await _run(monkeypatch, "on", user("nav.pnl"))


@pytest.mark.asyncio
async def test_ruta_fuera_del_mapa_no_resuelve_usuario(monkeypatch):
    async def boom(*a):
        raise AssertionError("no debía resolverse el usuario")

    monkeypatch.setattr(nav_access, "current_user", boom)
    monkeypatch.setattr(nav_access.settings, "nav_enforce", "on")
    await nav_access.nav_guard(_request("/api/health"), None, None)
