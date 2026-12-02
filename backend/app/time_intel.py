"""Inteligencia de períodos: comparaciones justas, granularidad automática, medias móviles y eventos móviles.

Funciones PURAS (sin base de datos ni reloj propio: `today` se recibe), para poder probarlas con fechas fijas.

Qué evita cada regla (el error típico de un tablero comercial es comparar fechas crudas):
  * `yoy_weekday`   compara con el mismo día de la semana del año anterior (52 semanas = 364 días atrás), no con
                    la misma fecha: un martes contra un martes, un fin de semana contra un fin de semana.
  * `like_for_like` si el período es un mes natural todavía abierto (MTD), la comparación se corta en el mismo día
                    del mes anterior (1-15 dic contra 1-15 nov) en vez de contra 15 días arbitrarios o el mes completo.
  * normalización   si los dos períodos duran distinto (campaña de 3 días vs mes de 30), las cifras absolutas no
                    son comparables: se pasa a promedio diario.
  * eventos         Black Friday, Navidad, Semana Santa, Buen Fin... cambian de fecha cada año: se alinea el día 0.

Limitación honesta: la capa oro guarda ventas POR DÍA, así que la granularidad mínima es el día (no hay curva por
hora) y el recorte de períodos abiertos se hace por días completos, no por hora.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

Granularity = Literal["day", "week", "month", "quarter"]
GRANULARITIES: tuple[Granularity, ...] = ("day", "week", "month", "quarter")
CompareMode = Literal["none", "previous", "like_for_like", "yoy_weekday", "yoy_calendar", "custom", "event"]
COMPARE_MODES: tuple[CompareMode, ...] = (
    "none", "previous", "like_for_like", "yoy_weekday", "yoy_calendar", "custom", "event",
)
ROLLING_WINDOWS = (7, 28, 90)


class PeriodError(ValueError):
    """Parámetros de período inválidos (el API los devuelve como 422)."""


# --------------------------------------------------------------------------------------- utilidades de fecha
def days_in(start: date, end: date) -> int:
    return (end - start).days + 1


def shift_year(d: date, years: int) -> date:
    """Misma fecha otro año (el 29 de febrero cae en el 28 si el año no es bisiesto)."""
    year = d.year + years
    return d.replace(year=year, day=min(d.day, calendar.monthrange(year, d.month)[1]))


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def previous_month_start(d: date) -> date:
    return month_start(month_start(d) - timedelta(days=1))


# --------------------------------------------------------------------------------------- granularidad
def auto_granularity(start: date, end: date) -> Granularity:
    """Granularidad que no satura el eje X: hasta 45 días por día, hasta 180 por semana, más por mes.

    (El tramo de ≤ 48 horas pediría horas; con datos diarios la menor unidad es el día.)
    """
    days = days_in(start, end)
    if days <= 45:
        return "day"
    if days <= 180:
        return "week"
    return "month"


def bucket_start(d: date, granularity: Granularity) -> date:
    """Primer día del cubo (semana de lunes a domingo, mes o trimestre natural) al que pertenece `d`."""
    if granularity == "day":
        return d
    if granularity == "week":
        return d - timedelta(days=d.weekday())
    if granularity == "month":
        return d.replace(day=1)
    return d.replace(month=3 * ((d.month - 1) // 3) + 1, day=1)


def next_bucket(d: date, granularity: Granularity) -> date:
    if granularity == "day":
        return d + timedelta(days=1)
    if granularity == "week":
        return d + timedelta(days=7)
    months = 1 if granularity == "month" else 3
    index = d.year * 12 + (d.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def buckets(start: date, end: date, granularity: Granularity) -> list[date]:
    """Todos los cubos que tocan el rango, también los que no tuvieron ventas (para no dejar huecos en el eje)."""
    out: list[date] = []
    cursor = bucket_start(start, granularity)
    while cursor <= end:
        out.append(cursor)
        cursor = next_bucket(cursor, granularity)
    return out


# --------------------------------------------------------------------------------------- eventos móviles
def easter(year: int) -> date:
    """Domingo de Pascua (algoritmo gregoriano anónimo)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month = (h + el - 7 * m + 114) // 31
    day = (h + el - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def thanksgiving(year: int) -> date:
    return _nth_weekday(year, 11, 3, 4)  # cuarto jueves de noviembre


# Cada evento da la fecha de su "día 0" en un año.
EVENTS: dict[str, tuple[str, Callable[[int], date]]] = {
    "black_friday": ("Black Friday", lambda y: thanksgiving(y) + timedelta(days=1)),
    "cyber_monday": ("Cyber Monday", lambda y: thanksgiving(y) + timedelta(days=4)),
    "buen_fin": ("Buen Fin (viernes)", lambda y: _nth_weekday(y, 11, 0, 3) - timedelta(days=3)),
    "christmas": ("Navidad", lambda y: date(y, 12, 25)),
    "semana_santa": ("Semana Santa (domingo de Ramos)", lambda y: easter(y) - timedelta(days=7)),
    "valentines": ("San Valentín", lambda y: date(y, 2, 14)),
    "mothers_day": ("Día de las Madres (EE. UU.)", lambda y: _nth_weekday(y, 5, 6, 2)),
}


def event_date(key: str, year: int) -> date:
    if key not in EVENTS:
        raise PeriodError(f"Evento desconocido: {key}")
    return EVENTS[key][1](year)


def event_catalog(year: int) -> list[dict[str, str]]:
    return [{"key": k, "label": label, "date": fn(year).isoformat()} for k, (label, fn) in EVENTS.items()]


# --------------------------------------------------------------------------------------- comparaciones
@dataclass(frozen=True)
class Resolved:
    """Rangos ya resueltos: el actual (recortado si aún está abierto) y el de comparación."""

    start: date
    end: date
    cmp_start: date | None
    cmp_end: date | None
    mode: CompareMode
    open_period: bool  # el rango pedido llegaba más allá de hoy y se recortó a hoy
    full_end: date  # fin del período completo pedido (para la proyección de cierre)
    normalized: bool  # duran distinto: usar promedios diarios
    note: str

    @property
    def days(self) -> int:
        return days_in(self.start, self.end)

    @property
    def full_days(self) -> int:
        return days_in(self.start, self.full_end)

    @property
    def cmp_days(self) -> int | None:
        return days_in(self.cmp_start, self.cmp_end) if self.cmp_start and self.cmp_end else None


def _calendar_month_span(start: date, end: date) -> bool:
    """¿El rango pedido es exactamente un mes natural (del 1 al último día)?"""
    return start.day == 1 and end == month_end(start)


def resolve(
    start: date,
    end: date,
    mode: CompareMode,
    today: date,
    *,
    cmp_start: date | None = None,
    cmp_end: date | None = None,
    event: str | None = None,
    event_year: int | None = None,
) -> Resolved:
    """Calcula el rango de comparación sin comparar fechas crudas (ver el docstring del módulo)."""
    if end < start:
        raise PeriodError("La fecha final no puede ser anterior a la inicial")
    if mode not in COMPARE_MODES:
        raise PeriodError(f"Modo de comparación desconocido: {mode}")

    full_end = end
    open_period = end > today
    # Un período totalmente futuro no tiene datos todavía: se queda en su primer día.
    cur_end = max(min(end, today) if open_period else end, start)
    n = days_in(start, cur_end)

    if mode == "none":
        return Resolved(start, cur_end, None, None, mode, open_period, full_end, False, "")

    if mode == "previous":
        prev_end = start - timedelta(days=1)
        a, b = prev_end - timedelta(days=n - 1), prev_end
        note = "Período inmediatamente anterior de la misma duración"
    elif mode == "like_for_like":
        if start.day == 1 and (_calendar_month_span(start, end) or open_period):
            a = previous_month_start(start)
            b = min(a + timedelta(days=n - 1), month_end(a))
            note = f"Mismo tramo del mes anterior ({n} día(s)): {a.isoformat()} a {b.isoformat()}"
        else:
            b = start - timedelta(days=1)
            a = b - timedelta(days=n - 1)
            note = "Período inmediatamente anterior de la misma duración"
    elif mode == "yoy_weekday":
        a, b = start - timedelta(days=364), cur_end - timedelta(days=364)
        note = "Año anterior alineado por día de la semana (52 semanas atrás)"
    elif mode == "yoy_calendar":
        a, b = shift_year(start, -1), shift_year(cur_end, -1)
        note = "Mismas fechas del año anterior"
    elif mode == "custom":
        if cmp_start is None or cmp_end is None:
            raise PeriodError("La comparación libre necesita fechas de inicio y fin")
        if cmp_end < cmp_start:
            raise PeriodError("El rango de comparación tiene la fecha final antes de la inicial")
        a, b = cmp_start, cmp_end
        note = "Rango de comparación elegido"
    else:  # event
        if not event:
            raise PeriodError("Elige el evento con el que se alinea el día 0")
        year = event_year or end.year
        offset = event_date(event, year - 1) - event_date(event, year)
        a, b = start + offset, cur_end + offset
        note = f"Día 0 de {EVENTS[event][0]} {year} alineado con el de {year - 1}"

    return Resolved(start, cur_end, a, b, mode, open_period, full_end, days_in(a, b) != n, note)


# --------------------------------------------------------------------------------------- cálculos sobre series
def rolling_average(values: list[float], window: int) -> list[float | None]:
    """Media móvil de cola; los primeros `window - 1` puntos quedan en None (no hay ventana completa)."""
    if window not in ROLLING_WINDOWS:
        raise PeriodError(f"La media móvil admite {', '.join(map(str, ROLLING_WINDOWS))} días")
    out: list[float | None] = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= window:
            running -= values[i - window]
        out.append(round(running / window, 4) if i >= window - 1 else None)
    return out


def run_rate(total_to_date: float, elapsed_days: int, period_days: int) -> float | None:
    """Proyección lineal al cierre del período (None si aún no hay días transcurridos)."""
    if elapsed_days <= 0:
        return None
    return round(total_to_date / elapsed_days * period_days, 2)


def pct_change(current: float, previous: float | None) -> float | None:
    """Variación relativa; None si no hay base de comparación (no se inventa +∞ %)."""
    if previous is None or previous == 0:
        return None
    return round((current - previous) / abs(previous), 4)
