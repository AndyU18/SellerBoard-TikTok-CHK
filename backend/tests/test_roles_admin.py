"""Matriz de permisos, roles personalizados y correos pre-aprobados (reutiliza las claves de test_auth)."""

import uuid

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_auth import ADMIN, ANALYST, OWNER, PERMS, ROLES, URL, bearer

from app import auth
from app.config import settings
from app.db import create_dev_schema, get_session, make_engine
from app.models import Permission, Profile, Role, RolePermission, UserInvite, UserRole
from app.roles_admin_api import router

app = FastAPI()
app.include_router(router)
EXISTING = uuid.uuid4()
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def client(monkeypatch):
    from test_auth import PRIVATE

    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "supabase_url", URL)
    monkeypatch.setattr(auth, "_signing_key", lambda _token: PRIVATE.public_key())
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        perms = {c: Permission(code=c, category="x", description="d") for c in PERMS}
        roles = {c: Role(code=c, name=c.title(), is_system=True) for c in ROLES}
        s.add_all([*perms.values(), *roles.values()])
        await s.flush()
        s.add_all(RolePermission(role_id=roles[r].id, permission_id=perms[c].id) for r, cs in ROLES.items() for c in cs)
        for uid, email in ((OWNER, "o@chk.test"), (ADMIN, "a@chk.test"), (ANALYST, "n@chk.test"), (EXISTING, "ya@chk.test")):
            s.add(Profile(user_id=uid, email=email, is_active=True))
        await s.flush()
        for uid, role in ((OWNER, "owner"), (ADMIN, "admin"), (ANALYST, "analyst")):
            s.add(UserRole(user_id=uid, role_id=roles[role].id))
        await s.commit()

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    app.state.maker = maker
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_matrix_lists_roles_and_marks_owner_not_editable(client):
    r = await client.get("/api/roles/matrix", headers=bearer(ADMIN))
    assert r.status_code == 200
    roles = {x["code"]: x for x in r.json()["roles"]}
    assert roles["owner"]["editable"] is False and roles["analyst"]["editable"] is True
    assert "profit.view" in roles["analyst"]["permissions"]
    assert all(not a["code"].startswith("nav.") for a in r.json()["actions"])


async def test_only_owner_edits_permissions_and_nav_codes_are_created(client):
    body = {"permissions": ["profit.view", "nav.pareto", "nav.tiktok.orders"]}
    assert (await client.put("/api/roles/analyst/permissions", json=body, headers=bearer(ADMIN))).status_code == 403
    ok = await client.put("/api/roles/analyst/permissions", json=body, headers=bearer(OWNER))
    assert ok.status_code == 200
    m = await client.get("/api/roles/matrix", headers=bearer(OWNER))
    analyst = next(x for x in m.json()["roles"] if x["code"] == "analyst")
    assert analyst["permissions"] == ["nav.pareto", "nav.tiktok.orders", "profit.view"]


async def test_permission_edits_are_validated(client):
    def put(code, perms):
        return client.put(f"/api/roles/{code}/permissions", json={"permissions": perms}, headers=bearer(OWNER))

    assert (await put("owner", ["profit.view"])).status_code == 400  # el Dueño no se edita
    assert (await put("analyst", ["roles.manage"])).status_code == 400  # nunca para otros roles
    assert (await put("analyst", ["no.existe"])).status_code == 400
    assert (await put("analyst", ["nav.mal codigo!"])).status_code == 400
    assert (await put("fantasma", [])).status_code == 404


async def test_custom_role_lifecycle(client):
    def mk(**kw):
        return client.post("/api/roles", json=kw, headers=bearer(OWNER))

    assert (await mk(code="Bad Code", name="x")).status_code == 400
    assert (await mk(code="finanzas", name="Finanzas")).status_code == 201
    assert (await mk(code="finanzas", name="Otra")).status_code == 409
    assert (await client.post("/api/roles", json={"code": "zzz", "name": "z"}, headers=bearer(ADMIN))).status_code == 403
    assert (await client.delete("/api/roles/analyst", headers=bearer(OWNER))).status_code == 400  # de fábrica
    await client.post("/api/users/invites", json={"email": "nuevo@chk.test", "role": "finanzas"}, headers=bearer(OWNER))
    assert (await client.delete("/api/roles/finanzas", headers=bearer(OWNER))).status_code == 400  # con invitación
    invites = (await client.get("/api/users/invites", headers=bearer(OWNER))).json()
    assert (await client.delete(f"/api/users/invites/{invites[0]['id']}", headers=bearer(ADMIN))).status_code == 200
    assert (await client.delete("/api/roles/finanzas", headers=bearer(OWNER))).status_code == 200


async def test_invite_for_new_email_is_stored_lowercase_and_replaced(client):
    def mk(email, role):
        return client.post("/api/users/invites", json={"email": email, "role": role}, headers=bearer(ADMIN))

    r = await mk(" Nuevo@CHK.test ", "analyst")
    assert r.status_code == 201 and r.json() == {"email": "nuevo@chk.test", "role": "analyst", "applied": False}
    await mk("nuevo@chk.test", "admin")  # la segunda reemplaza a la primera
    invites = (await client.get("/api/users/invites", headers=bearer(ADMIN))).json()
    assert [(i["email"], i["role"]) for i in invites] == [("nuevo@chk.test", "admin")]
    assert (await mk("sin-arroba", "admin")).status_code == 400
    assert (await mk("otro@chk.test", "fantasma")).status_code == 404


async def test_invite_for_registered_user_applies_role_now_and_owner_role_needs_owner(client):
    r = await client.post("/api/users/invites", json={"email": "YA@chk.test", "role": "analyst"}, headers=bearer(ADMIN))
    assert r.json()["applied"] is True
    async with app.state.maker() as s:
        q = select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == EXISTING)
        assert (await s.scalars(q)).all() == ["analyst"]
        assert (await s.scalar(select(UserInvite.id))) is None

    def invite_owner(who):
        return client.post("/api/users/invites", json={"email": "x@chk.test", "role": "owner"}, headers=bearer(who))

    assert (await invite_owner(ADMIN)).status_code == 403
    assert (await invite_owner(OWNER)).status_code == 201
