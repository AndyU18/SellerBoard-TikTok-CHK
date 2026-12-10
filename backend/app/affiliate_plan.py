"""Plan de afiliados: de qué productos del catálogo de Creator conviene promocionar y qué de la vitrina hay que revisar.

El puntaje de `tiktok_creator_analytics` ordena el catálogo (~10.000 productos); este módulo lo convierte en una DECISIÓN
comparando comisión y ventas, y la explica con códigos (la pantalla los traduce; este módulo no escribe texto de usuario):

  promover  desde PROMOTE_SCORE puntos, con inventario, comisión por unidad >= `min_commission`, demanda probada
            (>= `min_units` unidades vendidas), afín a nuestro negocio y sin competir con algo que ya vendemos.
  vigilar   cumple lo básico pero le falta algo: demanda sin probar, no se parece a nuestro negocio o puntaje medio.
  descartar sin inventario, ya vendemos algo equivalente (promoverlo canibalizaría lo nuestro), comisión menor al
            mínimo o puntaje muy bajo. Cada fila trae su razón.

COMISIÓN MENSUAL ESTIMADA = comisión por unidad x demanda mensual x ACHIEVABLE_SHARE. `units_sold` es un acumulado, así
que la demanda mensual es `units_sold / 12` (con piso MIN_MONTHLY_UNITS para los productos aún sin ventas) y
ACHIEVABLE_SHARE es la fracción que UNA cuenta de creador razonablemente captura: sin ella sería el mercado entero. Es una
estimación para ordenar, no una promesa; el supuesto es editable por parámetro.

Lo que ya está en NUESTRA vitrina no se vuelve a recomendar: se REVISA (agotado, rechazado por TikTok, oculto o con la
comisión recortada entre las dos últimas fotos semanales). Solo lectura: no escribe nada, ni aquí ni en TikTok.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import tiktok_creator_analytics as analytics
from app.models import (
    TikTokCreatorProduct,
    TikTokCreatorProductHistory,
    TikTokCreatorShowcaseProduct,
)

Row = dict[str, Any]
Action = Literal["promote", "watch", "skip"]
ACTIONS: Final[tuple[Action, ...]] = ("promote", "watch", "skip")

# --- estimación de comisión (la comparte el Centro de acciones) ---------------------------------------------
ACHIEVABLE_SHARE: Final = 0.02
MIN_MONTHLY_UNITS: Final = 1.0

# --- umbrales de la decisión ----------------------------------------------------------------------------------
PROMOTE_SCORE: Final = 40.0
WATCH_SCORE: Final = 15.0
MIN_COMMISSION_USD: Final = 1.0  # comisión por unidad por debajo de la cual no vale el esfuerzo de promocionar
MIN_PROVEN_UNITS: Final = 10
COMMISSION_DROP_PCT: Final = 20.0  # recorte de comisión (entre las dos últimas fotos) que obliga a revisar
EARNED_DAYS: Final = 90  # ventana de la comisión ya ganada que se muestra como contexto

# --- códigos de razón (la pantalla los traduce) --------------------------------------------------------------
NO_INVENTORY: Final = "no_inventory"
OVERLAP: Final = "overlap"
LOW_COMMISSION: Final = "low_commission"
LOW_SCORE: Final = "low_score"
NO_FIT: Final = "no_fit"
UNPROVEN_DEMAND: Final = "unproven_demand"

# --- problemas de un producto de la vitrina -------------------------------------------------------------------
ISSUE_OUT_OF_STOCK: Final = "out_of_stock"
ISSUE_REJECTED: Final = "rejected"
ISSUE_HIDDEN: Final = "hidden"
ISSUE_COMMISSION_DROP: Final = "commission_drop"
OUT_OF_STOCK_STATUS: Final = "OUT_OF_STOCK"
REJECTED_STATUSES: Final = frozenset({"REJECTED", "FAILED"})

DEFAULT_LIMIT: Final = 50
ID_CHUNK: Final = 500  # los `IN (...)` se parten para no pasar el límite de parámetros de la base


@dataclass(frozen=True, slots=True)
class PlanParams:
    """Parámetros editables de la decisión (los límites los valida la API)."""

    share: float = ACHIEVABLE_SHARE
    min_score: float = PROMOTE_SCORE
    min_commission: float = MIN_COMMISSION_USD
    min_units: int = MIN_PROVEN_UNITS

    @property
    def watch_score(self) -> float:
        """Desde aquí un producto se vigila; por debajo se descarta. Nunca más alto que el puntaje para promover."""
        return min(WATCH_SCORE, self.min_score)

    def as_dict(self) -> Row:
        return {
            "share": self.share,
            "min_score": self.min_score,
            "min_commission": self.min_commission,
            "min_units": self.min_units,
            "watch_score": self.watch_score,
        }


# --- reglas puras ---------------------------------------------------------------------------------------------


def estimated_monthly_commission(product: Row, share: float = ACHIEVABLE_SHARE) -> float:
    """Comisión mensual estimada de un producto (ver el docstring del módulo)."""
    per_unit = product["commission_per_unit"] or 0.0
    demand = max(analytics.monthly_units(product["units_sold"]), MIN_MONTHLY_UNITS)
    return per_unit * demand * share


def decide(item: Row, params: PlanParams) -> tuple[Action, list[str]]:
    """Acción y razones de un producto puntuado. Los descartes salen con UNA razón (la primera que aplica)."""
    if not item["has_inventory"]:
        return "skip", [NO_INVENTORY]
    if item["relation"]["equivalent"] is not None:
        return "skip", [OVERLAP]
    if (item["commission_per_unit"] or 0.0) < params.min_commission:
        return "skip", [LOW_COMMISSION]
    if item["score"] < params.watch_score:
        return "skip", [LOW_SCORE]
    reasons: list[str] = []
    if not item["affinity_groups"]:
        reasons.append(NO_FIT)
    if item["units_sold"] < params.min_units:
        reasons.append(UNPROVEN_DEMAND)
    if item["score"] < params.min_score:
        reasons.append(LOW_SCORE)
    return ("watch", reasons) if reasons else ("promote", [])


def commission_drop_pct(old: float | None, new: float | None) -> float | None:
    """Recorte porcentual de la comisión (positivo = bajó); None si no hay dos datos comparables o no bajó."""
    if old is None or new is None or old <= 0 or new >= old:
        return None
    return round((old - new) / old * 100, 1)


def showcase_issues(
    *, inventory_status: str | None, review_status: str | None, is_hidden: bool,
    catalog_has_inventory: bool | None, drop_pct: float | None,
) -> list[str]:
    """Qué le pasa a un producto de nuestra vitrina. `catalog_has_inventory` es None si no está en el catálogo cargado."""
    issues: list[str] = []
    if (inventory_status or "").upper() == OUT_OF_STOCK_STATUS or catalog_has_inventory is False:
        issues.append(ISSUE_OUT_OF_STOCK)
    if (review_status or "").upper() in REJECTED_STATUSES:
        issues.append(ISSUE_REJECTED)
    if is_hidden:
        issues.append(ISSUE_HIDDEN)
    if drop_pct is not None and drop_pct >= COMMISSION_DROP_PCT:
        issues.append(ISSUE_COMMISSION_DROP)
    return issues


# --- carga de datos -------------------------------------------------------------------------------------------


def _chunks(ids: Sequence[str]) -> Iterator[Sequence[str]]:
    for start in range(0, len(ids), ID_CHUNK):
        yield ids[start : start + ID_CHUNK]


def _f(value: Any) -> float | None:
    return float(value) if value is not None else None


async def _commission_drops(session: AsyncSession, ids: Sequence[str]) -> dict[str, float]:
    """Recorte de comisión por producto entre las dos últimas fotos semanales (solo los que bajaron)."""
    if not ids:
        return {}
    days = (
        await session.scalars(
            select(TikTokCreatorProductHistory.snapshot_date).distinct().order_by(TikTokCreatorProductHistory.snapshot_date.desc()).limit(2)
        )
    ).all()
    if len(days) < 2:
        return {}
    latest, previous = days
    rates: dict[str, dict[Any, float | None]] = {}
    for chunk in _chunks(ids):
        rows = await session.execute(
            select(
                TikTokCreatorProductHistory.product_id,
                TikTokCreatorProductHistory.snapshot_date,
                TikTokCreatorProductHistory.commission_rate,
            ).where(TikTokCreatorProductHistory.snapshot_date.in_(days), TikTokCreatorProductHistory.product_id.in_(chunk))
        )
        for product_id, day, rate in rows:
            rates.setdefault(product_id, {})[day] = _f(rate)
    drops = {pid: commission_drop_pct(pair.get(previous), pair.get(latest)) for pid, pair in rates.items()}
    return {pid: pct for pid, pct in drops.items() if pct is not None}


async def _showcase_rows(session: AsyncSession) -> list[TikTokCreatorShowcaseProduct]:
    return list(await session.scalars(select(TikTokCreatorShowcaseProduct).where(TikTokCreatorShowcaseProduct.active.is_(True))))


async def showcase_review(session: AsyncSession) -> tuple[int, list[Row]]:
    """(productos distintos de la vitrina, los que necesitan atención con sus problemas; más problemas primero).

    La API devuelve la misma lista para la vitrina y para el LIVE: las filas repetidas se unen por producto.
    """
    showcase = await _showcase_rows(session)
    ids = sorted({s.product_id for s in showcase})
    if not ids:
        return 0, []
    catalog: dict[str, TikTokCreatorProduct] = {}
    for chunk in _chunks(ids):
        found = await session.scalars(select(TikTokCreatorProduct).where(TikTokCreatorProduct.product_id.in_(chunk)))
        catalog.update({p.product_id: p for p in found})
    drops = await _commission_drops(session, ids)
    merged: dict[str, Row] = {}
    for s in showcase:
        product = catalog.get(s.product_id)
        issues = showcase_issues(
            inventory_status=s.inventory_status, review_status=s.review_status, is_hidden=bool(s.is_hidden),
            catalog_has_inventory=product.has_inventory if product is not None else None, drop_pct=drops.get(s.product_id),
        )
        row = merged.setdefault(
            s.product_id,
            {
                "product_id": s.product_id, "title": s.title, "image_url": s.image_url, "issues": [],
                "review_status": s.review_status, "inventory_status": s.inventory_status, "is_hidden": bool(s.is_hidden),
                "commission_rate": _f(product.commission_rate) if product is not None else None,
                "commission_drop_pct": drops.get(s.product_id),
            },
        )
        row["issues"] = list(dict.fromkeys([*row["issues"], *issues]))
    flagged = [r for r in merged.values() if r["issues"]]
    flagged.sort(key=lambda r: (-len(r["issues"]), r["title"] or r["product_id"]))
    return len(ids), flagged


async def promotion_items(session: AsyncSession, params: PlanParams, now: datetime | None = None) -> list[Row]:
    """Todo el catálogo puntuado (sin sospechosos y sin lo que ya está en la vitrina) con su decisión."""
    in_showcase = {s.product_id for s in await _showcase_rows(session)}
    rows: list[Row] = []
    for item in await analytics.scored_products(session, now=now):
        if item["product_id"] in in_showcase:
            continue
        action, reasons = decide(item, params)
        equivalent = item["relation"]["equivalent"]
        rows.append(
            {
                "product_id": item["product_id"], "title": item["title"], "image_url": item["image_url"],
                "detail_link": item["detail_link"], "category_leaf": item["category_leaf"], "price": item["price"],
                "commission_rate": item["commission_rate"], "commission_per_unit": item["commission_per_unit"],
                "units_sold": item["units_sold"], "monthly_units": round(analytics.monthly_units(item["units_sold"]), 1),
                "estimated_monthly_commission": round(estimated_monthly_commission(item, params.share), 2),
                "score": item["score"], "affinity_groups": item["affinity_groups"], "is_new": item["is_new"],
                "action": action, "reasons": reasons,
                "equivalent": (
                    {"title": equivalent["title"], "price_difference_pct": equivalent["price_difference_pct"]} if equivalent else None
                ),
            }
        )
    return rows


def _ranked(rows: list[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: (-r["estimated_monthly_commission"], -r["score"], r["product_id"]))


async def build_plan(
    session: AsyncSession, params: PlanParams, *, action: Action = "promote", limit: int = DEFAULT_LIMIT, offset: int = 0,
    now: datetime | None = None,
) -> Row:
    """Plan completo: resumen, la lista de la acción pedida (paginada), la revisión de la vitrina y los supuestos."""
    now = now or datetime.now(UTC)
    items = await promotion_items(session, params, now)
    by_action = {a: [r for r in items if r["action"] == a] for a in ACTIONS}
    chosen = _ranked(by_action[action])
    showcase_total, review = await showcase_review(session)
    earned = (await analytics.orders(session, EARNED_DAYS, now))["summary"]
    return {
        "params": params.as_dict(),
        "summary": {
            "products": len(items),
            "promote": len(by_action["promote"]),
            "watch": len(by_action["watch"]),
            "skip": len(by_action["skip"]),
            "promote_monthly_estimate": round(sum(r["estimated_monthly_commission"] for r in by_action["promote"]), 2),
            "skip_reasons": dict(Counter(r["reasons"][0] for r in by_action["skip"])),
            "showcase_products": showcase_total,
            "showcase_issues": len(review),
            "earned_days": EARNED_DAYS,
            "earned_commission": earned["commission"],
            "earned_orders": earned["orders"],
        },
        "action": action,
        "total": len(chosen),
        "limit": limit,
        "offset": offset,
        "items": chosen[offset : offset + limit],
        "showcase_review": review,
    }
