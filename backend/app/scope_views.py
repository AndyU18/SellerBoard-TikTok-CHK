"""Vistas guardadas: combinaciones de filtros con nombre (período, comparación, familia, SKU, canal...).

Se guardan en `ops.report_template` con `report_type = 'scope_view'`, la misma tabla (y las mismas reglas de
dueño / compartida / unicidad de nombre) que las plantillas del reporte mensual, así que no requiere migración.

- Ver: las propias y las compartidas (`is_shared`). Quien tiene `settings.edit` ve todas.
- Editar o borrar: solo el dueño o quien tiene `settings.edit`.
Las funciones hacen `flush`, no `commit`: la API confirma la transacción.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser
from app.models import ReportTemplate
from app.report_templates import ADMIN_PERMISSION, TemplateError
from app.time_intel import ROLLING_WINDOWS, CompareMode

VIEW_TYPE = "scope_view"
Sku = Annotated[str, Field(min_length=1, max_length=60)]


class ScopeConfig(BaseModel):
    """Lo que se guarda de una vista: los filtros tal como los eligió la persona."""

    model_config = ConfigDict(extra="forbid")

    preset: Literal["7d", "30d", "90d", "mtd", "qtd", "ytd", "all", "custom", "last_month"] = "30d"
    start: date | None = None
    end: date | None = None
    channel: str | None = Field(default=None, max_length=20)
    account: str | None = Field(default=None, max_length=80)
    family: Literal["victoria", "navidad"] | None = None
    skus: list[Sku] = Field(default_factory=list, max_length=200)
    granularity: Literal["auto", "day", "week", "month", "quarter"] = "auto"
    compare: CompareMode = "none"
    cmp_start: date | None = None
    cmp_end: date | None = None
    event: str | None = Field(default=None, max_length=30)
    rolling: Literal[7, 28, 90] | None = None


assert set(ROLLING_WINDOWS) == {7, 28, 90}  # el Literal de arriba debe seguir al catálogo


class ViewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)]
    description: Annotated[str | None, Field(max_length=500)] = None
    is_shared: bool = False
    config: ScopeConfig


class ViewOut(BaseModel):
    id: str
    name: str
    description: str | None
    is_shared: bool
    owner_email: str | None
    can_edit: bool
    config: ScopeConfig
    updated_at: str | None = None


def _can_edit(row: ReportTemplate, user: CurrentUser) -> bool:
    return user.can(ADMIN_PERMISSION) or row.owner_id == user.id


def _can_view(row: ReportTemplate, user: CurrentUser) -> bool:
    return row.is_shared or _can_edit(row, user)


def _own(owner_id: Any) -> Any:
    return ReportTemplate.owner_id.is_(None) if owner_id is None else ReportTemplate.owner_id == owner_id


def _out(row: ReportTemplate, user: CurrentUser) -> ViewOut:
    return ViewOut(
        id=str(row.id), name=row.name, description=row.description, is_shared=row.is_shared,
        owner_email=row.owner_email, can_edit=_can_edit(row, user), config=ScopeConfig.model_validate(row.config),
        updated_at=row.updated_at.isoformat(timespec="seconds") if row.updated_at else None,
    )


async def list_views(session: AsyncSession, user: CurrentUser) -> list[ViewOut]:
    stmt = select(ReportTemplate).where(ReportTemplate.report_type == VIEW_TYPE)
    if not user.can(ADMIN_PERMISSION):
        stmt = stmt.where(or_(ReportTemplate.is_shared.is_(True), _own(user.id)))
    rows = await session.scalars(stmt.order_by(func.lower(ReportTemplate.name), ReportTemplate.id))
    out: list[ViewOut] = []
    for row in rows:
        try:
            out.append(_out(row, user))
        except ValueError:
            continue  # una vista de una versión anterior que ya no valida no debe romper la lista
    return out


async def _get(session: AsyncSession, view_id: str) -> ReportTemplate:
    try:
        pk = int(view_id)
    except ValueError as exc:
        raise TemplateError(404, "Vista no encontrada") from exc
    row = await session.get(ReportTemplate, pk)
    if row is None or row.report_type != VIEW_TYPE:
        raise TemplateError(404, "Vista no encontrada")
    return row


async def _unique_name(session: AsyncSession, owner_id: Any, name: str, exclude_id: int | None) -> None:
    stmt = select(ReportTemplate.id).where(
        ReportTemplate.report_type == VIEW_TYPE, _own(owner_id), func.lower(ReportTemplate.name) == name.lower()
    )
    if exclude_id is not None:
        stmt = stmt.where(ReportTemplate.id != exclude_id)
    if await session.scalar(stmt.limit(1)) is not None:
        raise TemplateError(409, f"Ya tienes una vista llamada «{name}»")


async def create_view(session: AsyncSession, user: CurrentUser, data: ViewIn) -> ViewOut:
    await _unique_name(session, user.id, data.name, None)
    now = datetime.now(UTC)
    row = ReportTemplate(
        report_type=VIEW_TYPE, name=data.name, description=data.description, config=data.config.model_dump(mode="json"),
        owner_id=user.id, owner_email=user.email, is_shared=data.is_shared, created_at=now, updated_at=now,
    )
    session.add(row)
    await session.flush()
    return _out(row, user)


async def update_view(session: AsyncSession, user: CurrentUser, view_id: str, data: ViewIn) -> ViewOut:
    row = await _get(session, view_id)
    if not _can_view(row, user):
        raise TemplateError(404, "Vista no encontrada")  # no revela que existe
    if not _can_edit(row, user):
        raise TemplateError(403, "Solo quien creó la vista (o un administrador) puede cambiarla")
    await _unique_name(session, row.owner_id, data.name, row.id)
    row.name, row.description, row.is_shared = data.name, data.description, data.is_shared
    row.config = data.config.model_dump(mode="json")
    row.updated_at = datetime.now(UTC)
    await session.flush()
    return _out(row, user)


async def delete_view(session: AsyncSession, user: CurrentUser, view_id: str) -> None:
    row = await _get(session, view_id)
    if not _can_view(row, user):
        raise TemplateError(404, "Vista no encontrada")
    if not _can_edit(row, user):
        raise TemplateError(403, "Solo quien creó la vista (o un administrador) puede borrarla")
    await session.delete(row)
    await session.flush()
