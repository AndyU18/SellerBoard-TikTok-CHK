"""Contratos del reporte mensual de TikTok: filtros, petición del reporte y configuración de plantillas.

Toda la validación vive aquí (pydantic): ids de hojas, tablas, métricas y canales contra el catálogo,
ventanas de fechas y periodos de plantilla. Un error se convierte en 422 con un mensaje claro, tanto
en la petición directa como al guardar una plantilla, así que ambas usan exactamente las mismas reglas.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.tiktok_monthly_report import (
    CHANNELS,
    METRIC_IDS,
    SECTION_BY_ID,
    TABLE_IDS,
    ReportParams,
    previous_window,
)

MAX_DAYS = 366
Sku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
PeriodMode = Literal["previous_month", "current_month", "custom"]


def _known(values: list[str] | None, allowed: frozenset[str] | set[str], label: str) -> list[str] | None:
    if values is None:
        return None
    unknown = sorted(set(values) - set(allowed))
    if unknown:
        raise ValueError(f"{label} desconocido(s): {', '.join(unknown)}")
    return sorted(set(values))


def _check_window(a: date, b: date, label: str) -> None:
    if a > b:
        raise ValueError(f"{label}: la fecha inicial no puede ser posterior a la final")
    if (b - a).days + 1 > MAX_DAYS:
        raise ValueError(f"{label}: la ventana no puede pasar de {MAX_DAYS} días")


def _check_compare(prev_start: date | None, prev_end: date | None) -> None:
    if (prev_start is None) != (prev_end is None):
        raise ValueError("La ventana de comparación necesita fecha inicial y final")
    if prev_start and prev_end:
        _check_window(prev_start, prev_end, "Ventana de comparación")


class ReportFilters(BaseModel):
    """Filtros y selección de contenido. `None` en una lista = todas / sin filtro."""

    model_config = ConfigDict(extra="forbid")

    family: Literal["victoria", "navidad"] | None = None
    include_cancelled: bool = True
    skus: list[Sku] | None = Field(default=None, max_length=200)
    channels: list[str] | None = Field(default=None, max_length=len(CHANNELS))
    sections: list[str] | None = Field(default=None, max_length=50)
    tables: list[str] | None = Field(default=None, max_length=200)
    metrics: list[str] | None = Field(default=None, max_length=100)

    @field_validator("skus")
    @classmethod
    def _skus(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return sorted(set(v)) or None  # lista vacía = sin filtro

    @field_validator("channels")
    @classmethod
    def _channels(cls, v: list[str] | None) -> list[str] | None:
        out = _known(v, set(CHANNELS), "Canal")
        if out is not None and not out:
            raise ValueError("Elige al menos un canal (o quita el filtro de canal)")
        return out

    @field_validator("sections")
    @classmethod
    def _sections(cls, v: list[str] | None) -> list[str] | None:
        return _known(v, set(SECTION_BY_ID), "Sección")

    @field_validator("tables")
    @classmethod
    def _tables(cls, v: list[str] | None) -> list[str] | None:
        return _known(v, TABLE_IDS, "Tabla")

    @field_validator("metrics")
    @classmethod
    def _metrics(cls, v: list[str] | None) -> list[str] | None:
        return _known(v, METRIC_IDS, "Métrica")

    def filters(self) -> dict:
        return self.model_dump(include=set(ReportFilters.model_fields))


class ReportRequest(ReportFilters):
    """Petición del reporte: ventana, comparación opcional (por defecto la anterior) y filtros."""

    start: date
    end: date
    prev_start: date | None = None
    prev_end: date | None = None

    @model_validator(mode="after")
    def _windows(self) -> ReportRequest:
        _check_window(self.start, self.end, "Ventana del reporte")
        _check_compare(self.prev_start, self.prev_end)
        return self

    def to_params(self) -> ReportParams:
        if self.prev_start and self.prev_end:
            prev_start, prev_end = self.prev_start, self.prev_end
        else:
            prev_start, prev_end = previous_window(self.start, self.end)

        def as_set(v: list[str] | None) -> frozenset[str] | None:
            return frozenset(v) if v is not None else None

        return ReportParams(
            start=self.start, end=self.end, prev_start=prev_start, prev_end=prev_end, family=self.family,
            include_cancelled=self.include_cancelled, sections=as_set(self.sections), tables=as_set(self.tables),
            metrics=as_set(self.metrics), skus=as_set(self.skus), channels=as_set(self.channels),
        )


def period_window(mode: PeriodMode, today: date, start: date | None = None, end: date | None = None
                  ) -> tuple[date, date]:
    """Ventana de una plantilla: el mes anterior completo, el mes en curso (hasta hoy) o fechas fijas."""
    if mode == "previous_month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if mode == "current_month":
        return today.replace(day=1), today
    if start is None or end is None:
        raise ValueError("Un periodo personalizado necesita fecha inicial y final")
    return start, end


class TemplateConfig(ReportFilters):
    """Lo que guarda una plantilla: un periodo relativo (o fijo), comparación opcional y filtros."""

    period: PeriodMode = "previous_month"
    start: date | None = None
    end: date | None = None
    prev_start: date | None = None
    prev_end: date | None = None

    @model_validator(mode="after")
    def _period(self) -> TemplateConfig:
        if self.period == "custom":
            if self.start is None or self.end is None:
                raise ValueError("Un periodo personalizado necesita fecha inicial y final")
            _check_window(self.start, self.end, "Periodo de la plantilla")
        else:
            self.start = self.end = None  # un periodo relativo se calcula cada vez que se usa
        _check_compare(self.prev_start, self.prev_end)
        return self

    def window(self, today: date) -> tuple[date, date]:
        return period_window(self.period, today, self.start, self.end)

    def to_request(self, today: date) -> ReportRequest:
        start, end = self.window(today)
        return ReportRequest(**self.filters(), start=start, end=end, prev_start=self.prev_start,
                             prev_end=self.prev_end)


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    description: Description | None = None
    is_shared: bool = False
    config: TemplateConfig


class TemplateOut(BaseModel):
    id: str  # "builtin:<clave>" o el id numérico como texto
    name: str
    description: str | None
    builtin: bool
    is_shared: bool
    owner_email: str | None
    can_edit: bool
    config: TemplateConfig
    window: tuple[date, date]  # periodo resuelto para hoy
    updated_at: str | None = None
