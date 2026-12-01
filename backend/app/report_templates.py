"""Plantillas del reporte mensual de TikTok: las de fábrica (en código) y las guardadas por los usuarios.

Reglas:
- Ver: las de fábrica, las propias y las compartidas (`is_shared`). Quien tiene `settings.edit` ve todas.
- Editar / borrar: solo el dueño o quien tiene `settings.edit`. Las de fábrica no se editan.
- Nombre único por usuario (sin importar mayúsculas), igual que el índice único de la migración.
- La configuración se valida con `TemplateConfig` al guardar. Al leer, si el catálogo cambió (una hoja o
  tabla que ya no existe), se descartan los ids desconocidos en lugar de romper la plantilla.

Las funciones hacen `flush`, no `commit`: la API confirma la transacción.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser
from app.models import ReportTemplate
from app.tiktok_monthly_report import CHANNELS, METRIC_IDS, SECTION_BY_ID, TABLE_IDS
from app.tiktok_report_schemas import TemplateConfig, TemplateIn, TemplateOut

REPORT_TYPE = "tiktok_monthly"
ADMIN_PERMISSION = "settings.edit"
BUILTIN_PREFIX = "builtin:"


class TemplateError(Exception):
    """Error de negocio con su código HTTP (404 no existe, 403 sin permiso, 409 nombre repetido)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Builtin:
    key: str
    name: str
    description: str
    config: TemplateConfig


BUILTINS: tuple[Builtin, ...] = (
    Builtin("full", "Presentación mensual completa",
            "Todas las hojas de la guía para el mes anterior, tienda completa.", TemplateConfig()),
    Builtin("victoria", "Presentación de marca: Victoria Cast Iron",
            "Mes anterior, solo productos Victoria (las hojas de nivel tienda lo indican).",
            TemplateConfig(family="victoria")),
    Builtin("navidad", "Temporada: Navidad (XMAS)", "Mes anterior, solo productos de Navidad.",
            TemplateConfig(family="navidad")),
    Builtin("executive", "Resumen ejecutivo",
            "Lo esencial: resumen, mezcla de productos, ventas diarias, unit economics y gasto.",
            TemplateConfig(sections=["S02", "MIX", "S08", "S15", "S16"])),
    Builtin("creators", "Creadores y muestras",
            "Embudo de creadores, contenido, campañas, Target vs Open y programa de muestras.",
            TemplateConfig(sections=["S03", "S04", "S05", "S06", "S13"])),
    Builtin("mtd", "Seguimiento del mes en curso",
            "Mes en curso hasta hoy: resumen, mezcla y ventas diarias.",
            TemplateConfig(period="current_month", sections=["S02", "MIX", "S08"])),
)
BUILTIN_BY_ID = {BUILTIN_PREFIX + b.key: b for b in BUILTINS}


# --------------------------------------------------------------------------------------- reglas
def can_edit(row: ReportTemplate, user: CurrentUser) -> bool:
    return user.can(ADMIN_PERMISSION) or row.owner_id == user.id


def can_view(row: ReportTemplate, user: CurrentUser) -> bool:
    return row.is_shared or can_edit(row, user)


def _own_clause(owner_id: Any) -> Any:
    return ReportTemplate.owner_id.is_(None) if owner_id is None else ReportTemplate.owner_id == owner_id


_ALLOWED: dict[str, frozenset[str]] = {
    "sections": frozenset(SECTION_BY_ID), "tables": TABLE_IDS, "metrics": METRIC_IDS,
    "channels": frozenset(CHANNELS),
}


def load_config(raw: dict[str, Any]) -> TemplateConfig:
    """Config guardada -> TemplateConfig. Ids que el catálogo ya no tiene se descartan (no rompe la plantilla)."""
    try:
        return TemplateConfig.model_validate(raw)
    except ValidationError:
        clean = dict(raw)
        for key, allowed in _ALLOWED.items():
            if isinstance(clean.get(key), list):
                clean[key] = [v for v in clean[key] if v in allowed] or None
        return TemplateConfig.model_validate(clean)


def _out_builtin(b: Builtin, today: date) -> TemplateOut:
    return TemplateOut(id=BUILTIN_PREFIX + b.key, name=b.name, description=b.description, builtin=True,
                       is_shared=True, owner_email=None, can_edit=False, config=b.config,
                       window=b.config.window(today))


def _out_row(row: ReportTemplate, user: CurrentUser, today: date) -> TemplateOut:
    config = load_config(row.config)
    return TemplateOut(id=str(row.id), name=row.name, description=row.description, builtin=False,
                       is_shared=row.is_shared, owner_email=row.owner_email, can_edit=can_edit(row, user),
                       config=config, window=config.window(today),
                       updated_at=row.updated_at.isoformat(timespec="seconds") if row.updated_at else None)


# --------------------------------------------------------------------------------------- consultas
async def list_templates(session: AsyncSession, user: CurrentUser, today: date) -> list[TemplateOut]:
    """Las de fábrica primero; luego las propias y las compartidas, por nombre."""
    stmt = select(ReportTemplate).where(ReportTemplate.report_type == REPORT_TYPE)
    if not user.can(ADMIN_PERMISSION):
        stmt = stmt.where(or_(ReportTemplate.is_shared.is_(True), _own_clause(user.id)))
    rows = await session.scalars(stmt.order_by(func.lower(ReportTemplate.name), ReportTemplate.id))
    return [_out_builtin(b, today) for b in BUILTINS] + [_out_row(r, user, today) for r in rows]


async def _get_row(session: AsyncSession, template_id: str) -> ReportTemplate:
    if template_id.startswith(BUILTIN_PREFIX):
        raise TemplateError(403, "Las plantillas de fábrica no se pueden modificar; guarda una copia con otro nombre")
    try:
        pk = int(template_id)
    except ValueError as exc:
        raise TemplateError(404, "Plantilla no encontrada") from exc
    row = await session.get(ReportTemplate, pk)
    if row is None or row.report_type != REPORT_TYPE:
        raise TemplateError(404, "Plantilla no encontrada")
    return row


async def get_config(session: AsyncSession, user: CurrentUser, template_id: str) -> TemplateConfig:
    """Config de una plantilla visible para el usuario (de fábrica o guardada)."""
    if template_id in BUILTIN_BY_ID:
        return BUILTIN_BY_ID[template_id].config
    row = await _get_row(session, template_id)
    if not can_view(row, user):
        raise TemplateError(404, "Plantilla no encontrada")  # no revela que existe
    return load_config(row.config)


async def _ensure_unique_name(session: AsyncSession, owner_id: Any, name: str, exclude_id: int | None) -> None:
    stmt = select(ReportTemplate.id).where(
        ReportTemplate.report_type == REPORT_TYPE, _own_clause(owner_id),
        func.lower(ReportTemplate.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(ReportTemplate.id != exclude_id)
    if await session.scalar(stmt.limit(1)) is not None:
        raise TemplateError(409, f"Ya existe una plantilla tuya llamada «{name}»")


# --------------------------------------------------------------------------------------- escritura
async def create_template(session: AsyncSession, user: CurrentUser, data: TemplateIn, today: date) -> TemplateOut:
    await _ensure_unique_name(session, user.id, data.name, None)
    now = datetime.now(UTC)
    row = ReportTemplate(report_type=REPORT_TYPE, name=data.name, description=data.description,
                         config=data.config.model_dump(mode="json"), owner_id=user.id, owner_email=user.email,
                         is_shared=data.is_shared, created_at=now, updated_at=now)
    session.add(row)
    await session.flush()
    return _out_row(row, user, today)


async def update_template(
    session: AsyncSession, user: CurrentUser, template_id: str, data: TemplateIn, today: date
) -> TemplateOut:
    row = await _get_row(session, template_id)
    if not can_view(row, user):
        raise TemplateError(404, "Plantilla no encontrada")
    if not can_edit(row, user):
        raise TemplateError(403, "Solo quien creó la plantilla (o un administrador) puede cambiarla")
    await _ensure_unique_name(session, row.owner_id, data.name, row.id)
    row.name, row.description, row.is_shared = data.name, data.description, data.is_shared
    row.config = data.config.model_dump(mode="json")
    row.updated_at = datetime.now(UTC)
    await session.flush()
    return _out_row(row, user, today)


async def delete_template(session: AsyncSession, user: CurrentUser, template_id: str) -> None:
    row = await _get_row(session, template_id)
    if not can_view(row, user):
        raise TemplateError(404, "Plantilla no encontrada")
    if not can_edit(row, user):
        raise TemplateError(403, "Solo quien creó la plantilla (o un administrador) puede borrarla")
    await session.delete(row)
    await session.flush()
