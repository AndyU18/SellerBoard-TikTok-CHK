"""Alertas de desvío del pronóstico de temporada, listas para Alertas y el resumen diario (correo, Slack o webhook).

Usa la categoría `inventory` (la que ya muestra la pantalla de Alertas) con ids `forecast:*`. Solo hay alertas con la
temporada en curso y ventas contra las que comparar. La función que arma las alertas es pura (recibe el seguimiento ya
calculado) para probarla con datos a mano; los textos salen en el idioma pedido con `tr`.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.lang import DEFAULT_LANG, Lang, tr
from app.season_tracking import DANGER_PCT, REORDER_TRIGGER, season_tracking_report

CATEGORY: Final = "inventory"
LISTED: Final = 6  # SKU que se nombran en la alerta

KIND_TEXT: Final[dict[str, str]] = {
    "above": "vende más de lo pronosticado",
    "below": "vende menos de lo pronosticado",
    "unforecast": "vende sin pronóstico",
}


def season_alerts_from(
    tracking: dict[str, Any], lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Hasta dos alertas: el ritmo general de la temporada y los SKU que se desvían (nada si todo va en rango)."""
    if tracking.get("status") != "ok" or tracking["complete"]:
        return []
    out: list[dict[str, Any]] = []
    pace = tracking["summary"]["pace"]
    if pace is not None and abs(pace - 1) >= REORDER_TRIGGER:
        reorder = tracking.get("reorder") or {}
        detail = tr(
            lang,
            "Al {date} se vendió {actual} u. contra {expected} esperadas ({pct} del ritmo).",
            date=tracking["as_of"],
            actual=f"{tracking['summary']['actual']:,}",
            expected=f"{round(tracking['summary']['expected']['base']):,}",
            pct=f"{pace * 100:.0f} %",
        )
        if reorder.get("total_suggest"):
            detail += " " + tr(
                lang,
                "Reposición sugerida: {units} u. (revisa Pronóstico de temporada).",
                units=f"{reorder['total_suggest']:,}",
            )
        out.append(
            {
                "id": "forecast:pace",
                "severity": "critical" if abs(pace - 1) >= DANGER_PCT else "warning",
                "category": CATEGORY,
                "title": tr(lang, "La temporada va por encima del pronóstico")
                if pace > 1
                else tr(lang, "La temporada va por debajo del pronóstico"),
                "detail": detail,
                "channel": None,
                "sku": None,
            }
        )
    alerts = tracking["alerts"]
    if alerts:
        items = [
            tr(
                lang,
                "{sku} ({kind}, {gap} u.)",
                sku=a["sku"],
                kind=tr(lang, KIND_TEXT[a["kind"]]),
                gap=f"{a['gap']:+,.0f}",
            )
            for a in alerts[:LISTED]
        ]
        more = (
            tr(lang, " y {n} más", n=len(alerts) - LISTED)
            if len(alerts) > LISTED
            else ""
        )
        out.append(
            {
                "id": "forecast:skus",
                "severity": "warning",
                "category": CATEGORY,
                "title": tr(
                    lang,
                    "{count} productos se desvían del pronóstico de temporada",
                    count=len(alerts),
                ),
                "detail": ", ".join(items) + more + ".",
                "channel": None,
                "sku": None,
            }
        )
    return out


async def season_alerts(
    session: AsyncSession, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    return season_alerts_from(await season_tracking_report(session), lang)
