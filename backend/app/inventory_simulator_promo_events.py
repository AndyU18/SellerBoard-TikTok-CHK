"""Eventos del simulador a partir de las promociones reales de TikTok Shop.

Los eventos del simulador (inventory_simulator_events.py) son un supuesto que el usuario escribe a mano. TikTok Shop ya
trae las promociones con sus fechas y productos, y las ventas diarias permiten medir qué hizo cada una. Este módulo mide
el efecto de cada promoción y propone eventos con un factor de demanda respaldado por esa medición.

Medir una promoción es comparar sus unidades por día contra los 14 días previos, y eso es observacional: el simulador
multiplica el factor del evento SOBRE la curva de temporada, así que el uplift se divide primero por lo que la temporada
habría subido sola esos días (si no, la temporada se contaría dos veces). Una medición solo se acepta si es creíble:

  * hubo ventas suficientes en los 14 días previos (y en al menos 7 de ellos),
  * duró entre 3 y 45 días con fecha de fin conocida (las de meses o sin fin son estructurales),
  * no empezó o terminó otra promoción del mismo alcance dentro de esa ventana (se confundirían).

Lo demás se clasifica con un código (`verdict`) que la pantalla traduce, y nunca se inventa un factor: si no hay una
medición creíble ni un valor típico de su tipo (mediana de al menos 3 mediciones creíbles), la promoción queda sin sugerencia.
Funciones puras para clasificar y sugerir; la lectura de la base está en `promo_events_report`.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import build_shape, load_history, thanksgiving
from app.inventory_simulator_events import LIFT_MAX, LIFT_MIN, MAX_EVENTS, NAME_MAX
from app.models import TikTokShopPromotion, TikTokShopPromotionProduct
from app.tiktok_extra_analytics import DailyUnits, build_crosswalk

BASELINE_DAYS: Final = 14  # días previos contra los que se compara (los mismos que el ROI de la pantalla de promociones)
MIN_BASE_UNITS: Final = 20  # unidades en esos días para que la base sea creíble
MIN_BASE_DAYS: Final = 7  # días con ventas dentro de la base
MIN_DAYS: Final = 3
MAX_DAYS: Final = 45
MIN_POOL: Final = 3  # mediciones creíbles de un tipo para dar su valor típico
OPEN_END_YEARS: Final = 1  # un fin a más de un año se trata como "sin fin"
FUTURE_DAYS: Final = (
    14  # largo de un evento sugerido para una promoción sin fin cercano
)
ANALYSIS_DAYS: Final = 365
THIN_HISTORY_DAYS: Final = (
    90  # menos días de ventas de TikTok que esto avisa que la base es corta
)
VERDICTS: Final = (
    "measured",
    "not_started",
    "open_ended",
    "too_short",
    "too_long",
    "no_history",
    "thin_base",
    "overlap",
)


@dataclass(frozen=True)
class Promo:
    activity_id: str
    title: str
    kind: str
    status: str
    begin: date | None
    end: date | None
    masters: frozenset[int] | None  # None = toda la tienda
    products: int = 0

    @property
    def days(self) -> int | None:
        return (self.end - self.begin).days + 1 if self.begin and self.end else None


Daily = Callable[[frozenset[int] | None, date, date], dict[date, tuple[float, float]]]


def season_ratio(
    shape: dict[int, float], base: list[date], during: list[date]
) -> float | None:
    """Cuánto sube la curva de temporada entre la base y la promoción (None si algún día queda fuera de la curva)."""
    first = during[0] if during else None
    if first is None or not base:
        return None
    t = thanksgiving(first.year if first.month > 1 else first.year - 1)
    kb = [(d - t).days for d in base]
    kd = [(d - t).days for d in during]
    if any(x not in shape for x in (*kb, *kd)):
        return None
    mb = sum(shape[x] for x in kb) / len(kb)
    md = sum(shape[x] for x in kd) / len(kd)
    return md / mb if mb > 0 and md > 0 else None


def _overlaps(a: Promo, b: Promo) -> bool:
    """¿`b` empezó o terminó dentro de la ventana de `a` (base y promoción) y toca los mismos productos?

    Una promoción que ya corría durante toda la ventana no cambia nada entre la base y la promoción, así que no cuenta."""
    if a is b or a.begin is None or a.end is None:
        return False
    if (b.begin, b.end, b.masters) == (a.begin, a.end, a.masters):
        return False  # el mismo evento cargado dos veces no es un rival
    lo, hi = a.begin - timedelta(days=BASELINE_DAYS), a.end
    if not any(d is not None and lo <= d <= hi for d in (b.begin, b.end)):
        return False
    return a.masters is None or b.masters is None or bool(a.masters & b.masters)


def assess(
    p: Promo,
    all_promos: list[Promo],
    daily: Daily,
    shape: dict[int, float],
    today: date,
) -> dict[str, Any]:
    """Veredicto de una promoción y, si es creíble, su uplift bruto y ajustado por temporada."""
    out: dict[str, Any] = {
        "activity_id": p.activity_id,
        "title": p.title,
        "type": p.kind,
        "status": p.status,
        "begin": p.begin.isoformat() if p.begin else None,
        "end": p.end.isoformat() if p.end else None,
        "days": p.days,
        "products": p.products,
        "scope": "shop" if p.masters is None else "products",
        "verdict": "not_started",
        "raw_uplift": None,
        "season_ratio": None,
        "lift": None,
        "season_adjusted": False,
        "base_units": None,
        "units_per_day_before": None,
        "units_per_day_during": None,
    }
    if p.begin is None or p.begin > today:
        return out
    if p.end is None or p.end.year > today.year + OPEN_END_YEARS:
        out["verdict"] = "open_ended"
        return out
    if (p.days or 0) < MIN_DAYS:
        out["verdict"] = "too_short"
        return out
    if (p.days or 0) > MAX_DAYS:
        out["verdict"] = "too_long"
        return out
    last = min(p.end, today)
    during = [p.begin + timedelta(days=i) for i in range((last - p.begin).days + 1)]
    base = [p.begin - timedelta(days=i) for i in range(BASELINE_DAYS, 0, -1)]
    series = daily(p.masters, base[0], last)
    base_units = sum(series.get(d, (0.0, 0.0))[0] for d in base)
    base_days = sum(1 for d in base if series.get(d, (0.0, 0.0))[0] > 0)
    out["base_units"] = round(base_units, 1)
    if base_days < MIN_BASE_DAYS:
        out["verdict"] = "no_history" if base_units == 0 else "thin_base"
        return out
    if base_units < MIN_BASE_UNITS:
        out["verdict"] = "thin_base"
        return out
    if any(_overlaps(p, b) for b in all_promos):
        out["verdict"] = "overlap"
        return out
    rate_before = base_units / BASELINE_DAYS
    rate_during = sum(series.get(d, (0.0, 0.0))[0] for d in during) / len(during)
    raw = rate_during / rate_before
    ratio = season_ratio(shape, base, during)
    lift = raw / ratio if ratio else raw
    out.update(
        verdict="measured",
        units_per_day_before=round(rate_before, 3),
        units_per_day_during=round(rate_during, 3),
        raw_uplift=round(raw - 1, 4),
        season_ratio=round(ratio, 4) if ratio else None,
        season_adjusted=ratio is not None,
        lift=round(min(max(lift, LIFT_MIN), LIFT_MAX), 4),
    )
    return out


def pools(rows: list[dict[str, Any]]) -> dict[str, dict[str, float | int | bool]]:
    """Valor típico del factor por tipo de promoción (`typical` solo con `MIN_POOL` mediciones creíbles o más)."""
    by_type: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r["verdict"] == "measured":
            by_type[r["type"] or "—"].append(r["lift"])
    out: dict[str, dict[str, float | int | bool]] = {}
    for kind, vals in by_type.items():
        vals.sort()
        q = (
            statistics.quantiles(vals, n=4, method="inclusive")
            if len(vals) >= 2
            else [vals[0]] * 3
        )
        out[kind] = {
            "n": len(vals),
            "median": round(statistics.median(vals), 4),
            "p25": round(q[0], 4),
            "p75": round(q[2], 4),
            "typical": len(vals) >= MIN_POOL,
        }
    return out


def suggest(
    row: dict[str, Any], pool: dict[str, dict[str, float | int | bool]], today: date
) -> dict[str, Any] | None:
    """Evento propuesto para el simulador: factor medido de la propia promoción o el típico de su tipo.

    Una promoción que ya terminó sirve de plantilla (`template`): la pantalla pide la fecha en que se repetiría. Una que sigue
    vigente propone sus fechas reales, recortadas a `FUTURE_DAYS` si no tiene un fin cercano.
    """
    kind = row["type"] or "—"
    if row["verdict"] == "measured":
        lift, source = row["lift"], "measured"
    elif kind in pool and pool[kind]["typical"]:
        lift, source = pool[kind]["median"], "typical"
    else:
        return None
    lift = round(min(max(float(lift), LIFT_MIN), LIFT_MAX), 4)
    begin = date.fromisoformat(row["begin"]) if row["begin"] else None
    end = date.fromisoformat(row["end"]) if row["end"] else None
    if begin is None:
        return None
    name = (row["title"] or kind)[:NAME_MAX]
    if row["status"] == "ONGOING" and (end is None or end >= today):
        start = max(begin, today)
        cap = start + timedelta(days=FUTURE_DAYS - 1)
        stop = min(end, cap) if end else cap
        return {
            "name": name,
            "start": start.isoformat(),
            "end": stop.isoformat(),
            "lift": lift,
            "source": source,
            "template": False,
            "days": (stop - start).days + 1,
        }
    return {
        "name": name,
        "start": None,
        "end": None,
        "lift": lift,
        "source": source,
        "template": True,
        "days": min(row["days"] or FUTURE_DAYS, FUTURE_DAYS * 3),
    }


def findings(
    rows: list[dict[str, Any]],
    history_days: int,
    pool: dict[str, dict[str, float | int | bool]],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    measured = [r for r in rows if r["verdict"] == "measured"]
    if history_days < THIN_HISTORY_DAYS:
        out.append({"code": "thin_history", "days": history_days})
    if len(measured) < MIN_POOL:
        out.append({"code": "few_measured", "n": len(measured), "total": len(rows)})
    unadjusted = [r for r in measured if not r["season_adjusted"]]
    if unadjusted:
        out.append({"code": "season_unadjusted", "n": len(unadjusted)})
    overlapped = sum(1 for r in rows if r["verdict"] == "overlap")
    if overlapped:
        out.append({"code": "overlap", "n": overlapped})
    if measured and not any(v["typical"] for v in pool.values()):
        out.append({"code": "no_typical"})
    return out


def build_report(
    promos: list[Promo],
    daily: Daily,
    shape: dict[int, float],
    first_sale: date | None,
    today: date,
) -> dict[str, Any]:
    """Informe completo a partir de las promociones y una función de ventas diarias (pura, sin base de datos)."""
    rows = [assess(p, promos, daily, shape, today) for p in promos]
    pool = pools(rows)
    for r in rows:
        r["suggestion"] = suggest(r, pool, today)
    history_days = (today - first_sale).days + 1 if first_sale else 0
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in VERDICTS}
    suggestions = [
        r["suggestion"] | {"activity_id": r["activity_id"]}
        for r in rows
        if r["suggestion"]
    ]
    # primero lo medido y lo vigente: son las propuestas con más respaldo
    suggestions.sort(
        key=lambda s: (s["source"] != "measured", s["template"], -s["lift"])
    )
    return {
        "available": bool(rows),
        "today": today.isoformat(),
        "history": {
            "first_day": first_sale.isoformat() if first_sale else None,
            "days": history_days,
        },
        "summary": {
            "activities": len(rows),
            "measured": counts["measured"],
            "by_verdict": counts,
        },
        "pools": [
            {"type": k, **v}
            for k, v in sorted(pool.items(), key=lambda kv: -int(kv[1]["n"]))
        ],
        "limits": {
            "baseline_days": BASELINE_DAYS,
            "min_base_units": MIN_BASE_UNITS,
            "min_base_days": MIN_BASE_DAYS,
            "min_days": MIN_DAYS,
            "max_days": MAX_DAYS,
            "min_pool": MIN_POOL,
            "max_events": MAX_EVENTS,
        },
        "activities": rows,
        "suggestions": suggestions,
        "findings": findings(rows, history_days, pool),
    }


def _day(value: datetime | None) -> date | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).date()


async def promo_events_report(
    session: AsyncSession, today: date | None = None
) -> dict[str, Any]:
    """Lee las promociones, el mapa producto→maestro y las ventas diarias de TikTok y arma el informe."""
    today = today or datetime.now(UTC).date()
    acts = list(
        await session.scalars(
            select(TikTokShopPromotion).order_by(TikTokShopPromotion.begin_at.desc())
        )
    )
    links: dict[str, list[str]] = defaultdict(list)
    for link in await session.scalars(select(TikTokShopPromotionProduct)):
        links[link.activity_id].append(link.product_id)
    cross = await build_crosswalk(session, today - timedelta(days=ANALYSIS_DAYS), today)
    promos = []
    for a in acts:
        pids = links.get(a.activity_id, [])
        masters = frozenset(
            cross.sku_to_master[s]
            for pid in pids
            for s in cross.skus_by_product.get(pid, [])
            if s in cross.sku_to_master
        )
        # sin productos = toda la tienda; con productos pero ninguno ligado a un maestro queda un conjunto vacío (no se mide)
        scope = None if not pids else masters
        promos.append(
            Promo(
                a.activity_id,
                a.title or "",
                a.activity_type or "",
                a.status or "",
                _day(a.begin_at),
                _day(a.end_at),
                scope,
                len(pids),
            )
        )
    starts = [p.begin for p in promos if p.begin and p.begin <= today]
    units = (
        await DailyUnits.load(
            session, min(starts) - timedelta(days=BASELINE_DAYS), today
        )
        if starts
        else DailyUnits([])
    )
    rows, _ = await load_history(session)
    shape = {int(k): v for k, v in build_shape(rows).get("shape", {}).items()}
    first_sale = min((d for d, (u, _s) in units.total.items() if u > 0), default=None)
    return build_report(
        promos, lambda m, s, e: units.slice(m, s, e), shape, first_sale, today
    )
