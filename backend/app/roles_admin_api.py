"""Matriz de permisos por rol, roles personalizados y correos pre-aprobados.

- GET    /api/roles/matrix              users.view: roles con sus permisos + catálogo de permisos de acción
- POST   /api/roles                     roles.manage: crea un rol personalizado
- PUT    /api/roles/{code}/permissions  roles.manage: reemplaza los permisos de un rol (el Dueño no se edita)
- DELETE /api/roles/{code}              roles.manage: borra un rol personalizado sin usuarios
- GET    /api/users/invites             users.view
- POST   /api/users/invites             users.manage: pre-aprueba un correo con un rol
- DELETE /api/users/invites/{id}        users.manage

Los permisos `nav.<pantalla>` controlan qué opciones del menú ve cada rol; los demás (profit.view, import.run…)
son los permisos de acción de siempre. Un rol personalizado nunca recibe `roles.manage` (solo el Dueño lo tiene).
"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser, require
from app.db import get_session
from app.models import Permission, Profile, Role, RolePermission, UserInvite, UserRole

router = APIRouter(prefix="/api")
SessionDep = Annotated[AsyncSession, Depends(get_session)]
RoleAdmin = Annotated[CurrentUser, Depends(require("roles.manage", writes=True))]
UserAdmin = Annotated[CurrentUser, Depends(require("users.manage", writes=True))]
OWNER = "owner"
NAV_PREFIX = "nav."
NAV_CODE = re.compile(r"^nav\.[A-Za-z0-9_.-]{1,80}$")
ROLE_CODE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FORBIDDEN_FOR_CUSTOM = {"roles.manage"}


class RoleCreate(BaseModel):
    code: str
    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=200)


class PermissionsUpdate(BaseModel):
    permissions: list[str]


class InviteCreate(BaseModel):
    email: str
    role: str


async def _role(session: AsyncSession, code: str) -> Role:
    role = await session.scalar(select(Role).where(Role.code == code))
    if role is None:
        raise HTTPException(404, "Rol no encontrado")
    return role


@router.get("/roles/matrix", dependencies=[Depends(require("users.view"))])
async def roles_matrix(session: SessionDep) -> dict:
    by_role: dict[str, list[str]] = {}
    for role_code, perm in (
        await session.execute(
            select(Role.code, Permission.code)
            .join(RolePermission, RolePermission.role_id == Role.id)
            .join(Permission, Permission.id == RolePermission.permission_id)
        )
    ).all():
        by_role.setdefault(role_code, []).append(perm)
    roles = (await session.scalars(select(Role).order_by(Role.id))).all()
    actions = (
        await session.scalars(
            select(Permission).where(~Permission.code.like(f"{NAV_PREFIX}%")).order_by(Permission.category, Permission.code)
        )
    ).all()
    return {
        "roles": [
            {
                "code": r.code,
                "name": r.name,
                "description": r.description,
                "is_system": bool(r.is_system),
                "editable": r.code != OWNER,
                "permissions": sorted(by_role.get(r.code, [])),
            }
            for r in roles
        ],
        "actions": [{"code": p.code, "category": p.category, "description": p.description} for p in actions],
    }


@router.post("/roles", status_code=201)
async def create_role(body: RoleCreate, session: SessionDep, actor: RoleAdmin) -> dict:
    code = body.code.strip().lower()
    if not ROLE_CODE.match(code):
        raise HTTPException(400, "El código del rol usa letras minúsculas, números y guion bajo (2 a 31 caracteres)")
    if await session.scalar(select(Role.id).where(Role.code == code)):
        raise HTTPException(409, "Ya existe un rol con ese código")
    session.add(Role(code=code, name=body.name.strip(), description=body.description, is_system=False))
    await session.commit()
    return {"code": code, "name": body.name.strip()}


@router.put("/roles/{code}/permissions")
async def set_role_permissions(code: str, body: PermissionsUpdate, session: SessionDep, actor: RoleAdmin) -> dict:
    role = await _role(session, code)
    if code == OWNER:
        raise HTTPException(400, "El rol Dueño siempre tiene todos los permisos")
    wanted = set(body.permissions)
    blocked = sorted(wanted & FORBIDDEN_FOR_CUSTOM)
    if blocked:
        raise HTTPException(400, f"Solo el Dueño puede tener estos permisos: {blocked}")
    nav = {c for c in wanted if c.startswith(NAV_PREFIX)}
    bad_nav = sorted(c for c in nav if not NAV_CODE.match(c))
    if bad_nav:
        raise HTTPException(400, f"Códigos de pantalla inválidos: {bad_nav}")
    existing = {p.code: p for p in (await session.scalars(select(Permission).where(Permission.code.in_(wanted)))).all()}
    unknown = sorted(c for c in wanted - nav if c not in existing)
    if unknown:
        raise HTTPException(400, f"Permisos desconocidos: {unknown}")
    for c in sorted(nav - existing.keys()):  # los permisos de pantalla se crean al usarlos por primera vez
        perm = Permission(code=c, category="nav", description="Ver pantalla del menú")
        session.add(perm)
        existing[c] = perm
    await session.flush()
    await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    session.add_all(RolePermission(role_id=role.id, permission_id=existing[c].id) for c in sorted(wanted))
    await session.commit()
    return {"code": code, "permissions": sorted(wanted)}


@router.delete("/roles/{code}")
async def delete_role(code: str, session: SessionDep, actor: RoleAdmin) -> dict:
    role = await _role(session, code)
    if role.is_system or code == OWNER:
        raise HTTPException(400, "Los roles de fábrica no se pueden borrar")
    in_use = await session.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == role.id))
    pending = await session.scalar(select(func.count()).select_from(UserInvite).where(UserInvite.role_id == role.id))
    if in_use or pending:
        raise HTTPException(400, "Hay usuarios o invitaciones con este rol: cámbialos antes de borrarlo")
    await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    await session.execute(delete(Role).where(Role.id == role.id))
    await session.commit()
    return {"code": code}


# --- correos pre-aprobados --------------------------------------------------------------------------------


@router.get("/users/invites", dependencies=[Depends(require("users.view"))])
async def list_invites(session: SessionDep) -> list[dict]:
    rows = (
        await session.execute(
            select(UserInvite.id, UserInvite.email, Role.code, Role.name)
            .join(Role, Role.id == UserInvite.role_id)
            .order_by(UserInvite.email)
        )
    ).all()
    return [{"id": i, "email": e, "role": c, "role_name": n} for i, e, c, n in rows]


@router.post("/users/invites", status_code=201)
async def create_invite(body: InviteCreate, session: SessionDep, actor: UserAdmin) -> dict:
    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(400, "Correo inválido")
    role = await _role(session, body.role)
    if role.code == OWNER and not actor.can("roles.manage"):
        raise HTTPException(403, "Solo el Dueño puede dar el rol de Dueño")
    profile = await session.scalar(select(Profile).where(func.lower(Profile.email) == email))
    if profile is not None:  # ya se registró: el rol se aplica ahora mismo
        await session.execute(delete(UserRole).where(UserRole.user_id == profile.user_id))
        session.add(UserRole(user_id=profile.user_id, role_id=role.id, assigned_by=actor.id))
        await session.commit()
        return {"email": email, "role": role.code, "applied": True}
    invite = await session.scalar(select(UserInvite).where(UserInvite.email == email))
    if invite is None:
        session.add(UserInvite(email=email, role_id=role.id, invited_by=actor.id))
    else:
        invite.role_id, invite.invited_by = role.id, actor.id
    await session.commit()
    return {"email": email, "role": role.code, "applied": False}


@router.delete("/users/invites/{invite_id}")
async def delete_invite(invite_id: int, session: SessionDep, actor: UserAdmin) -> dict:
    invite = await session.get(UserInvite, invite_id)
    if invite is None:
        raise HTTPException(404, "Invitación no encontrada")
    await session.delete(invite)
    await session.commit()
    return {"id": invite_id}
