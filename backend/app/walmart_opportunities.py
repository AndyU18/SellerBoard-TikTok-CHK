"""Oportunidades de Walmart por SKU: cuánto dinero se escapa o está en riesgo por stock, Buy Box, precio y listado.

Cruza, por SKU maestro: utilidad y unidades de la capa oro, el último reporte ITEM (publicación, Buy Box, precio,
calificación), el inventario WFS (cobertura) y el precio mínimo real (`min_price`). Solo lectura.

Cada problema trae un monto semanal y un tipo:
  * `leaking`  -> dinero que ya se pierde: sin stock con ventas, o vendido bajo el precio mínimo real.
  * `at_risk`  -> utilidad semanal que depende de arreglar algo: poco stock, sin Buy Box, listado caído o calificación baja.
Los montos son estimaciones con el ritmo de la ventana, no una promesa: la utilidad negativa no se cuenta como pérdida
por falta de stock. La calidad del listado de Walmart es de TODA la cuenta (por ítem exige un POST, y la app es de solo
lectura), así que aquí se usa la calificación promedio de cada ítem como señal del SKU.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.walmart import CHANNEL
from app.min_price import min_price_report
from app.models import Channel, GoldDailyProfit, Product, WalmartItemSnapshot
from app.walmart_analytics import LOW_COVER_DAYS, _window, master_sku_map, wfs_inventory

LEAKING: Final = "leaking"
AT_RISK: Final = "at_risk"
LOW_RATING: Final = (
    4.0  # calificación promedio bajo la cual el listado frena la conversión
)
MIN_UNITS_WEEK: Final = (
    0.5  # por debajo de esto el SKU casi no vende: no se le calcula dinero en juego
)
FLOOR_WINDOW_DAYS: Final = (
    90  # ventana del precio mínimo real (la misma que usa el repricer)
)


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def issues_for(
    *,
    units_week: float,
    profit_week: float,
    item: dict[str, Any] | None,
    wfs: dict[str, Any] | None,
    floor: dict[str, Any] | None,
    low_cover_days: int = LOW_COVER_DAYS,
) -> list[dict[str, Any]]:
    """Problemas de un SKU con su monto semanal (en dólares). Puro: recibe los datos ya cargados."""
    if units_week < MIN_UNITS_WEEK:
        return []
    gain = max(
        profit_week, 0.0
    )  # sin utilidad no hay nada que "perder" por falta de stock
    out: list[dict[str, Any]] = []
    if wfs is not None:
        if wfs["avail"] <= 0:
            out.append({"code": "out_of_stock", "kind": LEAKING, "amount": gain})
        elif wfs["cover_days"] is not None and wfs["cover_days"] < low_cover_days:
            short = (low_cover_days - wfs["cover_days"]) / low_cover_days
            out.append(
                {
                    "code": "low_stock",
                    "kind": AT_RISK,
                    "amount": gain * short,
                    "cover_days": wfs["cover_days"],
                }
            )
    if (
        floor is not None
        and floor["status"] == "below"
        and floor.get("min_price")
        and floor.get("realized_price")
    ):
        gap = float(floor["min_price"]) - float(floor["realized_price"])
        if gap > 0:
            out.append(
                {
                    "code": "below_floor",
                    "kind": LEAKING,
                    "amount": gap * units_week,
                    "gap": gap,
                }
            )
    if item is not None:
        if (
            item["publish_status"] != "PUBLISHED"
            and item["lifecycle_status"] == "ACTIVE"
        ):
            out.append(
                {
                    "code": "unpublished",
                    "kind": AT_RISK,
                    "amount": gain,
                    "status": item["publish_status"],
                }
            )
        elif item["buybox_eligible"] is False:
            out.append({"code": "no_buybox", "kind": AT_RISK, "amount": gain})
        elif (
            item["buybox_price"] is not None
            and item["price"] is not None
            and item["buybox_price"] < item["price"]
        ):
            out.append(
                {
                    "code": "buybox_cheaper",
                    "kind": AT_RISK,
                    "amount": gain,
                    "price": item["price"],
                    "buybox_price": item["buybox_price"],
                }
            )
        if item["rating"] is not None and 0 < item["rating"] < LOW_RATING:
            out.append(
                {
                    "code": "low_rating",
                    "kind": AT_RISK,
                    "amount": gain,
                    "rating": item["rating"],
                }
            )
    for issue in out:
        issue["amount"] = round(issue["amount"], 2)
    return out


def build_rows(
    sales: dict[str, dict[str, float]],
    items: dict[str, dict[str, Any]],
    wfs: dict[str, dict[str, Any]],
    floors: dict[str, dict[str, Any]],
    days: int,
    low_cover_days: int = LOW_COVER_DAYS,
) -> list[dict[str, Any]]:
    """Un renglón por SKU con problemas, el de más dinero primero (lo que ya se pierde pesa más que lo que está en riesgo)."""
    rows: list[dict[str, Any]] = []
    for sku, s in sales.items():
        units_week = s["units"] / days * 7
        profit_week = s["profit"] / days * 7
        item = items.get(sku)
        issues = issues_for(
            units_week=units_week,
            profit_week=profit_week,
            item=item,
            wfs=wfs.get(sku),
            floor=floors.get(sku),
            low_cover_days=low_cover_days,
        )
        if not issues:
            continue
        leaking = sum(i["amount"] for i in issues if i["kind"] == LEAKING)
        # El riesgo no se suma por problema: la misma utilidad en juego no se cuenta dos veces.
        at_risk = max(
            (i["amount"] for i in issues if i["kind"] == AT_RISK), default=0.0
        )
        if any(i["code"] == "out_of_stock" for i in issues):
            at_risk = 0.0  # sin stock no hay venta que proteger: esa utilidad ya cuenta como pérdida
        rows.append(
            {
                "sku": sku,
                "product_name": (item or {}).get("product_name"),
                "units_week": round(units_week, 1),
                "profit_week": round(profit_week, 2),
                "leaking_week": round(leaking, 2),
                "at_risk_week": round(at_risk, 2),
                "issues": issues,
            }
        )
    rows.sort(key=lambda r: (-r["leaking_week"], -r["at_risk_week"], r["sku"]))
    return rows


async def _sales(
    session: AsyncSession, days: int, today: date | None
) -> dict[str, dict[str, float]]:
    start, end = _window(days, today)
    result = await session.execute(
        select(
            Product.sku,
            func.sum(GoldDailyProfit.units),
            func.sum(GoldDailyProfit.net_profit),
        )
        .join(Product, GoldDailyProfit.product_id == Product.id)
        .where(
            GoldDailyProfit.channel_code == CHANNEL,
            GoldDailyProfit.profit_date >= start,
            GoldDailyProfit.profit_date <= end,
        )
        .group_by(Product.sku)
    )
    return {sku: {"units": _f(u), "profit": _f(p)} for sku, u, p in result.all() if sku}


async def walmart_opportunities_report(
    session: AsyncSession, *, days: int = 30, today: date | None = None
) -> dict[str, Any]:
    """Dinero que se escapa o está en riesgo por SKU en Walmart (ver el docstring del módulo)."""
    master = await master_sku_map(session)
    sales = await _sales(session, days, today)

    items: dict[str, dict[str, Any]] = {}
    for it in (await session.scalars(select(WalmartItemSnapshot))).all():
        items[master.get(it.sku, it.sku)] = {
            "product_name": it.product_name,
            "publish_status": it.publish_status,
            "lifecycle_status": it.lifecycle_status,
            "buybox_eligible": it.buybox_eligible,
            "price": float(it.price) if it.price is not None else None,
            "buybox_price": float(it.buybox_price)
            if it.buybox_price is not None
            else None,
            "rating": float(it.average_rating)
            if it.average_rating is not None
            else None,
        }

    stock = await wfs_inventory(session, days=days, today=today)
    avail: dict[str, int] = defaultdict(int)
    daily: dict[str, float] = {}
    for r in stock["rows"]:
        key = master.get(r["sku"], r["sku"])
        avail[key] += r["avail_to_sell"]
        daily[key] = r["daily_units"]
    wfs = {
        sku: {
            "avail": units,
            "cover_days": round(units / daily[sku], 1) if daily.get(sku) else None,
        }
        for sku, units in avail.items()
    }

    report = await min_price_report(
        session,
        days=FLOOR_WINDOW_DAYS,
        target_margin=0.0,
        channel=Channel.walmart,
        today=today,
    )
    floors = {r["sku"]: r for r in report["rows"] if r["channel"] == CHANNEL}

    rows = build_rows(sales, items, wfs, floors, days)
    return {
        "days": days,
        "summary": {
            "skus": len(sales),
            "with_issues": len(rows),
            "leaking_week": round(sum(r["leaking_week"] for r in rows), 2),
            "at_risk_week": round(sum(r["at_risk_week"] for r in rows), 2),
            "profit_week": round(
                sum(s["profit"] for s in sales.values()) / days * 7, 2
            ),
        },
        "rows": rows,
    }
