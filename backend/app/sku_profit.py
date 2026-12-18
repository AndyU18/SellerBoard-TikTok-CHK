"""Utilidad por producto y por mes: cuánto deja cada SKU después de todo, y cuáles venden pero pierden dinero.

Misma cuenta que `order_profit.py`, agregada por SKU y mes en vez de por orden:

    ventas brutas - promo - comisiones - envío - reembolsos - COGS

- envío = shipping_cost de las líneas + etiqueta real de Redo; la etiqueta es por orden, así que se reparte
  entre las líneas de la orden según sus unidades.
- COGS = unidades x costo vigente del SKU en la fecha de la orden (app.costs.load_cost_history).
- La publicidad NO entra (no se puede atribuir a un SKU): es una contribución antes de publicidad.

Veredicto por SKU en el rango: `loss` (utilidad < 0), `thin` (margen < `THIN_MARGIN`) u `ok`. `no_cost` avisa que
el SKU no tiene costo cargado: su utilidad está inflada porque el COGS es 0. Cuando hay pérdida, `driver` dice el
costo que más pesó (COGS, comisiones, envío, reembolsos o promo), igual que en Utilidad por orden.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import load_cost_history
from app.models import (
    Account,
    Channel,
    OrderLine,
    Product,
    SalesOrder,
    ShippingLabelCost,
)

THIN_MARGIN = 0.10  # por debajo de este margen sobre ventas netas el SKU deja muy poco
COSTS = ("cogs", "fees", "shipping", "refunds", "promo")


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def verdict(profit: float, margin: float | None) -> str:
    if profit < 0:
        return "loss"
    if margin is not None and margin < THIN_MARGIN:
        return "thin"
    return "ok"


def _blank() -> dict[str, Any]:
    return {
        "units": 0,
        "gross_sales": 0.0,
        "promo": 0.0,
        "fees": 0.0,
        "shipping": 0.0,
        "refunds": 0.0,
        "cogs": 0.0,
    }


def _finish(row: dict[str, Any]) -> dict[str, Any]:
    row["net_sales"] = row["gross_sales"] - row["promo"]
    row["profit"] = (
        row["net_sales"] - row["fees"] - row["shipping"] - row["refunds"] - row["cogs"]
    )
    row["margin"] = row["profit"] / row["net_sales"] if row["net_sales"] > 0 else None
    row["unit_profit"] = row["profit"] / row["units"] if row["units"] else None
    return row


async def sku_profit_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    channel: Channel | None = None,
    account: str | None = None,
    q: str | None = None,
    only_loss: bool = False,
) -> dict[str, Any]:
    query = (
        select(
            OrderLine.order_id,
            SalesOrder.external_order_id,
            Product.id,
            Product.sku,
            Product.name,
            OrderLine.order_date,
            OrderLine.units,
            OrderLine.gross_sales,
            OrderLine.promo,
            OrderLine.platform_fees,
            OrderLine.shipping_cost,
            OrderLine.refund_amount,
        )
        .join(SalesOrder, OrderLine.order_id == SalesOrder.id)
        .join(Account, OrderLine.account_id == Account.id)
        .join(Product, OrderLine.product_id == Product.id)
    )
    if start:
        query = query.where(OrderLine.order_date >= start)
    if end:
        query = query.where(OrderLine.order_date <= end)
    if channel:
        query = query.where(Account.channel_code == channel.value)
    if account:
        query = query.where(Account.name == account)
    text = (q or "").strip().lower()
    fetched = [
        r
        for r in (await session.execute(query)).all()
        if not text or text in r[3].lower() or text in (r[4] or "").lower()
    ]

    labels: dict[str, float] = defaultdict(float)
    for oid, amount in (
        await session.execute(
            select(ShippingLabelCost.external_order_id, ShippingLabelCost.amount)
        )
    ).all():
        labels[oid] += _f(amount)
    costs = await load_cost_history(session)

    order_units: dict[int, int] = defaultdict(int)
    for r in fetched:
        order_units[r[0]] += r[6]

    skus: dict[str, dict[str, Any]] = {}
    cells: dict[tuple[str, str], dict[str, Any]] = {}
    totals: dict[str, dict[str, Any]] = {}
    for (
        order_id,
        ext_id,
        pid,
        sku,
        name,
        day,
        units,
        gross,
        promo,
        fees,
        ship,
        refund,
    ) in fetched:
        label = (
            labels.get(ext_id, 0.0) * units / order_units[order_id]
            if order_units[order_id]
            else 0.0
        )
        unit_cost = float(costs.unit_cost(pid, day))
        month = day.strftime("%Y-%m")
        sk = skus.setdefault(
            sku, {"sku": sku, "name": name, "no_cost": False, **_blank()}
        )
        cell = cells.setdefault((sku, month), _blank())
        tot = totals.setdefault(month, _blank())
        if unit_cost <= 0:
            sk["no_cost"] = True
        for bucket in (sk, cell, tot):
            bucket["units"] += units
            bucket["gross_sales"] += _f(gross)
            bucket["promo"] += _f(promo)
            bucket["fees"] += _f(fees)
            bucket["shipping"] += _f(ship) + label
            bucket["refunds"] += _f(refund)
            bucket["cogs"] += units * unit_cost

    months = sorted(totals)
    rows = []
    for sku, row in skus.items():
        _finish(row)
        row["verdict"] = verdict(row["profit"], row["margin"])
        parts = {k: row[k] for k in COSTS}
        row["driver"] = (
            max(parts, key=lambda k: parts[k]) if row["profit"] < 0 else None
        )
        row["months"] = {
            m: {"units": c["units"], "profit": c["profit"], "margin": c["margin"]}
            for m in months
            if (c := cells.get((sku, m))) and _finish(c)
        }
        rows.append(row)
    rows.sort(key=lambda r: r["profit"])
    losers = [r for r in rows if r["verdict"] == "loss"]
    summary = {
        "skus": len(rows),
        "loss_skus": len(losers),
        "thin_skus": sum(1 for r in rows if r["verdict"] == "thin"),
        "no_cost_skus": sum(1 for r in rows if r["no_cost"]),
        "loss_total": -sum(r["profit"] for r in losers),
        "profit_total": sum(r["profit"] for r in rows),
        "net_sales": sum(r["net_sales"] for r in rows),
        "thin_margin": THIN_MARGIN,
    }
    return {
        "months": months,
        "summary": summary,
        "by_month": [
            {"month": m, "units": totals[m]["units"], **_pick(_finish(totals[m]))}
            for m in months
        ],
        "rows": losers if only_loss else rows,
    }


def _pick(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row[k] for k in ("net_sales", "profit", "margin")}
