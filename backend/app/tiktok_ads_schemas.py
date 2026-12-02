"""Contratos del apartado TikTok Ads: toda la validación de entrada vive aquí (pydantic).

Dos ideas de seguridad se imponen en los esquemas, antes de que el servicio toque TikTok:
- Toda escritura exige `confirm: true` (el cuadro de confirmación de la pantalla lo manda; una llamada
  directa que lo omita recibe 422).
- Nada se acepta libre: niveles, objetivos, operaciones, métricas y operadores salen de listas cerradas.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.connectors.tiktok_ads_hub import AUDIENCE_KINDS, BUDGET_MODES, OBJECTIVES
from app.tiktok_ads_logic import ACTIONS, DEFAULT_METRICS, METRICS

MAX_DAYS = 366
Level = Literal["campaign", "adgroup", "ad"]
ReportLevel = Literal["campaign", "adgroup", "ad", "advertiser"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")]
EVENTS = ("ViewContent", "AddToCart", "InitiateCheckout", "AddPaymentInfo", "CompletePayment", "PlaceAnOrder",
          "SubmitForm", "Contact", "Search", "ClickButton", "Subscribe", "CompleteRegistration", "Download")


def _confirmed(value: bool) -> bool:
    if value is not True:
        raise ValueError("Falta la confirmación: esta acción modifica TikTok Ads (confirm: true)")
    return True


Confirm = Annotated[bool, AfterValidator(_confirmed), Field(default=False, validate_default=True)]


def _known_metrics(v: list[str]) -> list[str]:
    unknown = sorted(set(v) - set(METRICS))
    if unknown:
        raise ValueError(f"Métrica desconocida(s): {', '.join(unknown)}")
    return list(dict.fromkeys(v))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- reportes ---------------------------------------------------------------------------------------------


class ReportDef(Strict):
    """Definición de un reporte: a qué nivel, qué métricas, si va por día y el periodo."""

    level: ReportLevel = "campaign"
    metrics: list[str] = Field(default_factory=lambda: list(DEFAULT_METRICS), min_length=1, max_length=len(METRICS))
    daily: bool = False
    start: date
    end: date

    _metrics = field_validator("metrics")(classmethod(lambda cls, v: _known_metrics(v)))

    @model_validator(mode="after")
    def _window(self) -> ReportDef:
        if self.start > self.end:
            raise ValueError("La fecha inicial no puede ser posterior a la final")
        if (self.end - self.start).days + 1 > MAX_DAYS:
            raise ValueError(f"El periodo no puede pasar de {MAX_DAYS} días")
        return self


class SavedReportDefinition(Strict):
    """Lo que guarda un reporte: igual que ReportDef pero con periodo relativo (últimos N días)."""

    level: ReportLevel = "campaign"
    metrics: list[str] = Field(default_factory=lambda: list(DEFAULT_METRICS), min_length=1, max_length=len(METRICS))
    daily: bool = False
    days: int = Field(default=30, ge=1, le=MAX_DAYS)

    _metrics = field_validator("metrics")(classmethod(lambda cls, v: _known_metrics(v)))


class SavedReportIn(Strict):
    name: Name
    is_shared: bool = False
    definition: SavedReportDefinition


# --- escritura: estructura --------------------------------------------------------------------------------


class StatusBody(Strict):
    advertiser_id: Id
    level: Level
    ids: list[Id] = Field(min_length=1, max_length=50)
    operation: Literal["ENABLE", "DISABLE"]
    confirm: Confirm


class BudgetBody(Strict):
    advertiser_id: Id
    level: Literal["campaign", "adgroup"]
    entity_id: Id
    budget: float = Field(gt=0, le=1_000_000)
    confirm: Confirm


class CampaignCreate(Strict):
    advertiser_id: Id
    name: Name
    objective: str
    budget_mode: str = "BUDGET_MODE_DAY"
    budget: float | None = Field(default=None, gt=0, le=1_000_000)
    confirm: Confirm

    @field_validator("objective")
    @classmethod
    def _objective(cls, v: str) -> str:
        if v not in OBJECTIVES:
            raise ValueError(f"Objetivo no soportado. Opciones: {', '.join(sorted(OBJECTIVES))}")
        return v

    @field_validator("budget_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v not in BUDGET_MODES:
            raise ValueError(f"Modo de presupuesto no soportado. Opciones: {', '.join(sorted(BUDGET_MODES))}")
        return v

    @model_validator(mode="after")
    def _needs_budget(self) -> CampaignCreate:
        if self.budget_mode != "BUDGET_MODE_INFINITE" and self.budget is None:
            raise ValueError("Ese modo de presupuesto necesita un monto")
        return self


# --- escritura: audiencias, creativos y eventos -----------------------------------------------------------


class AudienceCreate(Strict):
    """Lista de clientes. `identifiers` son correos o teléfonos en claro (se normalizan y se envían como SHA-256,
    sin guardarse) o, con hashed=true, hashes SHA-256 ya calculados."""

    advertiser_id: Id
    name: Name
    kind: str
    identifiers: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320)]] = Field(
        min_length=1, max_length=50_000)
    hashed: bool = False
    confirm: Confirm

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in AUDIENCE_KINDS:
            raise ValueError(f"Tipo de lista no soportado. Opciones: {', '.join(sorted(AUDIENCE_KINDS))}")
        return v


class AudienceDelete(Strict):
    advertiser_id: Id
    ids: list[Id] = Field(min_length=1, max_length=20)
    confirm: Confirm


class UploadByUrl(Strict):
    advertiser_id: Id
    kind: Literal["video", "image"]
    url: str = Field(max_length=2000)
    file_name: Name
    confirm: Confirm

    @field_validator("url")
    @classmethod
    def _https(cls, v: str) -> str:
        parsed = urlparse(v)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("La URL debe ser https://")
        return v


class SendTestEvent(Strict):
    """Evento de PRUEBA de la Events API: exige el test_event_code que da el Events Manager."""

    advertiser_id: Id
    pixel_code: Id
    test_event_code: Id
    event: str
    value: float | None = Field(default=None, ge=0, le=1_000_000)
    currency: Annotated[str, StringConstraints(min_length=3, max_length=3, to_upper=True)] | None = None
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=320)] | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    page_url: str | None = Field(default=None, max_length=2000)
    confirm: Confirm

    @field_validator("event")
    @classmethod
    def _event(cls, v: str) -> str:
        if v not in EVENTS:
            raise ValueError(f"Evento no soportado. Opciones: {', '.join(EVENTS)}")
        return v


# --- automatización ---------------------------------------------------------------------------------------


class Condition(Strict):
    metric: str
    op: Literal[">", ">=", "<", "<=", "=="]
    value: float

    @field_validator("metric")
    @classmethod
    def _metric(cls, v: str) -> str:
        if v not in METRICS:
            raise ValueError(f"Métrica desconocida: {v}")
        return v


class RuleIn(Strict):
    name: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    level: Level
    lookback_days: int = Field(default=3, ge=1, le=30)
    min_spend: float = Field(default=0, ge=0, le=1_000_000)
    conditions: list[Condition] = Field(min_length=1, max_length=5)
    action: str
    action_value: float | None = Field(default=None, ge=-50, le=50)
    max_budget: float | None = Field(default=None, gt=0, le=1_000_000)
    enabled: bool = True

    @field_validator("action")
    @classmethod
    def _action(cls, v: str) -> str:
        if v not in ACTIONS:
            raise ValueError(f"Acción no soportada. Opciones: {', '.join(ACTIONS)}")
        return v

    @model_validator(mode="after")
    def _coherent(self) -> RuleIn:
        if self.action == "budget_pct":
            if not self.action_value:
                raise ValueError("Cambiar el presupuesto necesita un porcentaje distinto de cero (entre -50 y 50)")
            if self.level == "ad":
                raise ValueError("El presupuesto se cambia en campañas o grupos de anuncios, no en anuncios")
        return self


class ApplyItem(Strict):
    rule_id: int = Field(gt=0)
    entity_id: Id


class ApplyBody(Strict):
    """Aplica propuestas de reglas. El servidor las vuelve a calcular con datos frescos: solo se ejecuta lo que
    sigue cumpliendo la regla en este momento, nunca lo que mande el cliente como 'acción'."""

    advertiser_id: Id
    items: list[ApplyItem] = Field(min_length=1, max_length=100)
    confirm: Confirm
