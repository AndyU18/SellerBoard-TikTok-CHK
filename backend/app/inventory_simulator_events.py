"""Eventos configurables del simulador: promociones, picos o caídas con fecha de inicio y fin y un efecto sobre la demanda.

Cada evento tiene un factor de demanda (`lift`: 1.5 = +50 %, 0.7 = -30 %) y, opcionalmente, un descuento de precio. El
descuento baja el precio de esos días y la elasticidad del producto hace el resto; el factor actúa además de eso. Sirve
para modelar una promoción de la semana del 5 al 12 de diciembre, una publicación viral esperada o una caída por
competencia. El efecto es un supuesto del usuario, no algo medido: el reporte lo dice y muestra cuántas unidades y cuánto
dinero agrega cada evento. Funciones puras; las usa inventory_simulator.py (`expected_daily`) y el de varios canales.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

MAX_EVENTS = 8
LIFT_MIN, LIFT_MAX = 0.1, 5.0
DISCOUNT_MAX = 0.9
NAME_MAX = 60


class EventError(ValueError):
    """Un evento mal formado. El mensaje es un código ('event_dates', 'event_lift'…): el API lo traduce."""


@dataclass(frozen=True)
class SimEvent:
    name: str
    start: date
    end: date
    lift: float = 1.0  # factor de demanda sobre la demanda esperada de esos días
    discount: float = 0.0  # fracción de descuento sobre el precio de esos días

    def covers(self, day: date) -> bool:
        return self.start <= day <= self.end

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def _as_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as e:
        raise EventError("event_dates") from e


def parse_events(raw: list[Any] | None) -> list[SimEvent]:
    """Eventos del cuerpo de la petición (dicts con fechas ISO o `date`) → `SimEvent`. Valida rangos."""
    out: list[SimEvent] = []
    for item in (raw or [])[:MAX_EVENTS]:
        data = item if isinstance(item, dict) else item.model_dump()
        start, end = _as_date(data.get("start")), _as_date(data.get("end"))
        if end < start:
            raise EventError("event_dates")
        lift = float(data.get("lift", 1.0) or 1.0)
        discount = float(data.get("discount", 0.0) or 0.0)
        if not LIFT_MIN <= lift <= LIFT_MAX:
            raise EventError("event_lift")
        if not 0.0 <= discount <= DISCOUNT_MAX:
            raise EventError("event_discount")
        name = str(data.get("name") or "").strip()[:NAME_MAX]
        out.append(
            SimEvent(name=name, start=start, end=end, lift=lift, discount=discount)
        )
    return out


def event_lift(events: list[SimEvent], day: date) -> float:
    """Factor de demanda del día: el producto de los factores de los eventos que lo cubren (1.0 si no hay)."""
    factor = 1.0
    for e in events:
        if e.covers(day):
            factor *= e.lift
    return factor


def event_price_factor(events: list[SimEvent], day: date) -> float:
    """Factor de precio del día por descuentos de eventos (1.0 si no hay; descuentos que se traslapan se encadenan)."""
    factor = 1.0
    for e in events:
        if e.covers(day) and e.discount > 0:
            factor *= 1 - e.discount
    return factor


def events_to_json(events: list[SimEvent]) -> list[dict[str, Any]]:
    return [
        {
            "name": e.name,
            "start": e.start.isoformat(),
            "end": e.end.isoformat(),
            "lift": e.lift,
            "discount": e.discount,
            "days": e.days,
        }
        for e in events
    ]


def impact(
    events: list[SimEvent],
    days: list[date],
    demand_with: list[float],
    prices_with: list[float],
    without: dict[int, tuple[list[float], list[float]]],
) -> list[dict[str, Any]]:
    """Qué agrega cada evento: unidades y dinero esperados contra el mismo plan sin ese evento.

    `without[i]` es (demanda, precios) por día calculados sin el evento `i`. Eventos que se traslapan se atribuyen de uno en
    uno (cada cual contra el plan sin él), así que los efectos no suman exactamente el total del plan.
    """
    revenue_with = [m * pr for m, pr in zip(demand_with, prices_with, strict=True)]
    out = []
    for i, e in enumerate(events):
        mu, pr = without[i]
        in_range = [k for k, d in enumerate(days) if e.covers(d)]
        extra_units = sum(demand_with[k] - mu[k] for k in in_range)
        extra_revenue = sum(revenue_with[k] - mu[k] * pr[k] for k in in_range)
        out.append(
            {
                "name": e.name,
                "start": e.start.isoformat(),
                "end": e.end.isoformat(),
                "in_horizon_days": len(in_range),
                "extra_units": extra_units,
                "extra_revenue": extra_revenue,
            }
        )
    return out
