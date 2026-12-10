"""Alertas de afiliados: productos de NUESTRA vitrina de creador que dejaron de rendir (agotados, rechazados, ocultos o
con la comisión recortada), listos para Alertas y el resumen diario.

Usa la categoría `affiliate` con el id `affiliate:showcase`. Solo mira la vitrina (barata); el catálogo completo de ~10.000
productos se puntúa únicamente en el Plan de afiliados, no en cada consulta de alertas. La función que arma la alerta es
pura (recibe las filas ya revisadas) para probarla con datos a mano.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate_plan import (
    ISSUE_COMMISSION_DROP,
    ISSUE_HIDDEN,
    ISSUE_OUT_OF_STOCK,
    ISSUE_REJECTED,
    showcase_review,
)
from app.lang import DEFAULT_LANG, Lang, tr

CATEGORY: Final = "affiliate"
LISTED: Final = 6  # productos que se nombran en la alerta
TITLE_MAX: Final = 40

# Texto de cada problema (en español; `tr` lo traduce). El recorte de comisión lleva su porcentaje y se arma aparte.
ISSUE_TEXT: Final[dict[str, str]] = {
    ISSUE_OUT_OF_STOCK: "sin inventario",
    ISSUE_REJECTED: "rechazado por TikTok",
    ISSUE_HIDDEN: "oculto",
}


def _issue_text(lang: Lang, row: dict[str, Any], code: str) -> str:
    if code == ISSUE_COMMISSION_DROP:
        return tr(lang, "comisión −{pct} %", pct=f"{row['commission_drop_pct']:g}")
    return tr(lang, ISSUE_TEXT[code])


def affiliate_alerts_from(review: list[dict[str, Any]], lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    """Una alerta con los productos de la vitrina que necesitan revisión (nada si no hay ninguno)."""
    if not review:
        return []
    items = [
        tr(
            lang,
            "{title} ({issues})",
            title=(row["title"] or row["product_id"])[:TITLE_MAX],
            issues=", ".join(_issue_text(lang, row, code) for code in row["issues"]),
        )
        for row in review
    ]
    shown = ", ".join(items[:LISTED]) + (tr(lang, " y {n} más", n=len(items) - LISTED) if len(items) > LISTED else "")
    return [
        {
            "id": "affiliate:showcase",
            "severity": "warning",
            "category": CATEGORY,
            "title": tr(lang, "{count} productos de tu vitrina de afiliado necesitan revisión", count=len(review)),
            "detail": tr(lang, "Revísalos en TikTok → Plan de afiliados: {items}.", items=shown),
            "channel": "tiktok",
            "sku": None,
        }
    ]


async def affiliate_alerts(session: AsyncSession, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    _total, review = await showcase_review(session)
    return affiliate_alerts_from(review, lang)
