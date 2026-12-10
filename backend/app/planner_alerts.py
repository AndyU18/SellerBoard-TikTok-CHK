"""Alertas del planificador de inventario: lo que el plan y el control detectan, listo para Alertas y el resumen diario.

Usa la categoría `inventory` (la que ya muestra la pantalla de Alertas) con ids `plan:*`. Solo se generan cuando hay una
foto cargada (bodega, tránsito o producción): sin ella, «sin nada en camino» sería un hecho falso, no un hallazgo.
La función que arma las alertas es pura (recibe el plan y el control ya calculados) para probarla con números a mano.
La alerta de precio bajo el mínimo (`price:*`) no depende de la foto: sale del piso rentable con datos reales.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.lang import DEFAULT_LANG, Lang, tr
from app.planner import Params, build_report, load_planner_data
from app.planner_control import run_control
from app.price_advice import build_advice
from app.pricing import price_floor_report

LISTED = 6  # SKU que se nombran en una alerta
CATEGORY = "inventory"
SNAPSHOT_TEXT = {
    "warehouse": "la bodega",
    "production": "las órdenes en producción",
    "transit": "los embarques en tránsito",
}


def _money(value: float) -> str:
    return f"${value:,.2f}" if value >= 0 else f"-${abs(value):,.2f}"


def _alert(key: str, severity: str, title: str, detail: str) -> dict[str, Any]:
    return {
        "id": key,
        "severity": severity,
        "category": CATEGORY,
        "title": title,
        "detail": detail,
        "channel": None,
        "sku": None,
    }


def _listed(lang: Lang, items: list[str]) -> str:
    shown = ", ".join(items[:LISTED])
    return shown + (
        tr(lang, " y {n} más", n=len(items) - LISTED) if len(items) > LISTED else ""
    )


def planner_alerts_from(
    report: dict[str, Any], control: dict[str, Any], lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    if not report["snapshots"]:
        return []
    rows = report["rows"]
    out: list[dict[str, Any]] = []

    gap = sorted(
        (r for r in rows if r["gap_days"] > 0), key=lambda r: -r["daily_units"]
    )
    if gap:
        out.append(
            _alert(
                "plan:gap",
                "critical",
                tr(
                    lang,
                    "{count} productos se quedarán sin stock antes de que llegue lo que viene en camino",
                    count=len(gap),
                ),
                tr(
                    lang,
                    "Se agotan antes de su próxima llegada: {skus}. Adelanta el embarque o reparte la bodega entre los canales en el Planificador.",
                    skus=_listed(
                        lang,
                        [
                            tr(
                                lang,
                                "{sku} ({days} d sin stock)",
                                sku=r["sku"],
                                days=r["gap_days"],
                            )
                            for r in gap
                        ],
                    ),
                ),
            )
        )

    uncovered = sorted(
        (r for r in rows if r["uncovered"]), key=lambda r: -r["daily_units"]
    )
    if uncovered:
        out.append(
            _alert(
                "plan:uncovered",
                "warning",
                tr(
                    lang,
                    "{count} productos se agotarán y no tienen nada en camino",
                    count=len(uncovered),
                ),
                tr(
                    lang,
                    "Venden y su stock no alcanza para el tiempo de entrega: {skus}. Haz el pedido desde el Planificador.",
                    skus=_listed(
                        lang,
                        [
                            tr(
                                lang,
                                "{sku} (~{days} d de stock)",
                                sku=r["sku"],
                                days=round(r["network_days"] or 0),
                            )
                            for r in uncovered
                        ],
                    ),
                ),
            )
        )

    to_order = [
        r for r in rows if r["status"] in ("late", "order_now") and r["order_qty"] > 0
    ]
    if to_order:
        out.append(
            _alert(
                "plan:order",
                "warning",
                tr(
                    lang,
                    "Hay que pedir {units} unidades de {count} productos",
                    units=f"{sum(r['order_qty'] for r in to_order):,}",
                    count=len(to_order),
                ),
                tr(
                    lang,
                    "Cuestan unos {cost} a costo. Los más urgentes: {skus}.",
                    cost=_money(sum(r["order_cost"] for r in to_order)),
                    skus=_listed(lang, [r["sku"] for r in to_order]),
                ),
            )
        )

    over = sorted(
        (r for r in rows if r["status"] == "overstock"),
        key=lambda r: -r["excess_value"],
    )
    if over:
        out.append(
            _alert(
                "plan:overstock",
                "info",
                tr(lang, "{count} productos con exceso de inventario", count=len(over)),
                tr(
                    lang,
                    "Hay {value} inmovilizados por encima de lo que se necesita: {skus}. Considera bajar el precio o liquidar.",
                    value=_money(sum(r["excess_value"] for r in over)),
                    skus=_listed(lang, [r["sku"] for r in over]),
                ),
            )
        )

    issues = control["issues"]
    for i in (x for x in issues if x["code"] == "stale_snapshot"):
        kind = i["data"]["kind"]
        out.append(
            _alert(
                f"plan:stale:{kind}",
                "warning",
                tr(
                    lang,
                    "Los datos de {what} tienen {days} días",
                    what=tr(lang, SNAPSHOT_TEXT[kind]),
                    days=i["data"]["days"],
                ),
                tr(
                    lang,
                    "El plan puede estar desfasado. Vuelve a cargar el Excel del tracker en el Planificador.",
                ),
            )
        )
    dups = [x for x in issues if x["code"] == "duplicate_supply"]
    if dups:
        out.append(
            _alert(
                "plan:duplicates",
                "warning",
                tr(
                    lang,
                    "{count} líneas de órdenes o embarques parecen repetidas",
                    count=len(dups),
                ),
                tr(
                    lang,
                    "Revisa si se cuentan doble: {items}.",
                    items=_listed(
                        lang, [f"{x['sku']} ({x['data']['reference']})" for x in dups]
                    ),
                ),
            )
        )
    late = [x for x in issues if x["code"] == "overdue_supply"]
    if late:
        out.append(
            _alert(
                "plan:overdue",
                "info",
                tr(lang, "{count} llegadas atrasadas", count=len(late)),
                tr(
                    lang,
                    "Debían llegar y siguen pendientes: {items}.",
                    items=_listed(
                        lang,
                        [
                            tr(
                                lang,
                                "{sku} ({reference}, hace {days} d)",
                                sku=x["sku"],
                                reference=x["data"]["reference"],
                                days=x["data"]["days"],
                            )
                            for x in sorted(late, key=lambda x: -x["data"]["days"])
                        ],
                    ),
                ),
            )
        )
    return out


def price_alerts_from(advice: dict[str, Any], lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    """Productos que se cobran por debajo del piso con margen mínimo (la regla `raise_to_floor` de las recomendaciones)."""
    below = [r for r in advice["rows"] if r["action"] == "raise_to_floor"]
    if not below:
        return []
    below.sort(key=lambda r: (r["price_status"] != "loss", -r["units"], r["sku"]))
    severity = "critical" if any(r["price_status"] == "loss" for r in below) else "warning"
    items = [
        tr(
            lang,
            "{sku} en {channel}: cobra {price}, piso {floor}",
            sku=r["sku"],
            channel=r["channel"],
            price=_money(r["realized_price"] or 0),
            floor=_money(r["target_price"] or 0),
        )
        for r in below
    ]
    return [
        _alert(
            "price:below_floor",
            severity,
            tr(lang, "{count} productos se cobran por debajo de su precio mínimo", count=len(below)),
            tr(lang, "Revisa el precio en Precios → Recomendaciones: {items}.", items=_listed(lang, items)),
        )
    ]


async def planner_alerts(
    session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    data = await load_planner_data(session, today)
    report = build_report(data, Params())
    prices = await price_floor_report(session, today=today)
    advice = build_advice(prices, report)
    return planner_alerts_from(report, run_control(data), lang) + price_alerts_from(advice, lang)
