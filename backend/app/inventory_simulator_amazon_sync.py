"""Ventas diarias de Amazon (SP-API) al historial del simulador de inventario.

Amazon no pasa por la capa oro (la app no tiene sus órdenes), así que el historial diario se completa directamente
desde el reporte de órdenes (`app.connectors.amazon_sp`) para los días posteriores al último sembrado desde el Excel.

Reglas (las mismas que `inventory_simulator_history_sync`, que ocupa los demás canales):
  - Nunca toca un día anterior o igual a `seed_end`: lo sembrado manda.
  - Solo reescribe la ventana (seed_end, hoy) y SOLO las filas del canal `amazon`: correrlo dos veces da lo mismo.
  - Hoy no entra (está incompleto). Si Amazon falla, no se borra nada: se descarga todo antes de escribir.

El reporte trae unidades y ventas reales. Lo que no trae se ESTIMA con lo que ya hay sembrado de ese SKU en Amazon
(último año hasta `seed_end`), o con el promedio del canal si el SKU no tiene historia:
  fees = ventas x tasa de comisión (incluye FBA), refunds = ventas x tasa de reembolso, cogs = unidades x costo unitario.
Las estimaciones se avisan en `problems` para no confundirlas con cifras reales.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.amazon_sp import AmazonClient, OrderLine, parse_orders, windows
from app.models import AmazonPromoDaily, SalesHistoryDaily

AMAZON_CHANNEL = "amazon"
CHUNK = 500
RATE_WINDOW_DAYS = 365  # cuánto historial sembrado se usa para estimar tasas
CENT = Decimal("0.01")

Rates = tuple[
    Decimal, Decimal, Decimal
]  # comisión/venta, reembolso/venta, costo/unidad


def _rates_of(sales: Any, fees: Any, refunds: Any, cogs: Any, units: Any) -> Rates:
    s, u = Decimal(sales or 0), Decimal(units or 0)
    return (
        Decimal(fees or 0) / s if s else Decimal(0),
        Decimal(refunds or 0) / s if s else Decimal(0),
        Decimal(cogs or 0) / u if u else Decimal(0),
    )


async def _rates(
    session: AsyncSession, seed_end: date
) -> tuple[dict[str, Rates], Rates]:
    """Tasas por SKU y del canal completo, del último año sembrado."""
    t = SalesHistoryDaily
    q = (
        select(
            t.sku,
            func.sum(t.sales),
            func.sum(t.fees),
            func.sum(t.refunds),
            func.sum(t.cogs),
            func.sum(t.units),
        )
        .where(
            t.channel == AMAZON_CHANNEL,
            t.day <= seed_end,
            t.day > seed_end - timedelta(days=RATE_WINDOW_DAYS),
        )
        .group_by(t.sku)
    )
    rows = (await session.execute(q)).all()
    by_sku = {sku: _rates_of(*rest) for sku, *rest in rows}
    totals = [sum(Decimal(r[i] or 0) for r in rows) for i in range(1, 6)]
    return by_sku, _rates_of(*totals)


def _fetch(
    client: AmazonClient, first_day: date, last_day: date, now: datetime
) -> list[OrderLine]:
    """Descarga y suma todos los tramos (bloqueante: HTTP síncrono con esperas) y deja solo los días pedidos."""
    totals: dict[tuple[date, str], list[float]] = {}
    for start, end in windows(first_day, last_day, now):
        for line in parse_orders(client.fetch_orders(start, end)):
            if first_day <= line.day <= last_day:
                bucket = totals.setdefault((line.day, line.sku), [0, 0.0, 0.0, 0.0])
                bucket[0] += line.units
                bucket[1] += line.sales
                bucket[2] += line.list_sales
                bucket[3] += line.promo
    return [
        OrderLine(day, sku, int(u), round(s, 2), round(listed, 2), round(promo, 2))
        for (day, sku), (u, s, listed, promo) in sorted(totals.items())
    ]


async def _save_promo(session: AsyncSession, lines: list[OrderLine], first_day: date, last_day: date) -> str | None:
    """Reescribe el descuento por día y SKU de la misma ventana. Si falla (p. ej. falta aplicar la migración) NO daña el
    historial de ventas: el savepoint deshace solo esto y se avisa en `problems`."""
    rows = [
        {
            "day": line.day,
            "sku": line.sku,
            "units": line.units,
            "list_sales": Decimal(str(line.list_sales)).quantize(CENT),
            "promo": Decimal(str(line.promo)).quantize(CENT),
        }
        for line in lines
    ]
    try:
        async with session.begin_nested():
            await session.execute(
                delete(AmazonPromoDaily).where(AmazonPromoDaily.day >= first_day, AmazonPromoDaily.day <= last_day)
            )
            for i in range(0, len(rows), CHUNK):
                await session.execute(insert(AmazonPromoDaily), rows[i : i + CHUNK])
    except Exception as exc:  # noqa: BLE001 - cualquier fallo de la tabla de descuentos no debe tirar las ventas
        return f"no se pudieron guardar los descuentos de Amazon ({type(exc).__name__}); ¿está aplicada la migración amazon_promo_daily?"
    return None


async def refresh_amazon_history(
    session: AsyncSession,
    client: AmazonClient,
    *,
    today: date,
    days: int,
    seed_end: date,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Reescribe las filas de Amazon de (max(seed_end, hoy - days - 1), hoy). No hace commit."""
    first_day = max(seed_end, today - timedelta(days=days + 1)) + timedelta(days=1)
    last_day = today - timedelta(days=1)
    if first_day > last_day:
        return {
            "stats": {"rows": 0, "units": 0, "from": None, "to": None},
            "problems": [],
        }
    lines = await asyncio.to_thread(
        _fetch, client, first_day, last_day, now or datetime.now(UTC)
    )

    by_sku, fallback = await _rates(session, seed_end)
    unknown: set[str] = set()
    rows = []
    for line in lines:
        if line.sku not in by_sku:
            unknown.add(line.sku)
        fee_rate, refund_rate, unit_cost = by_sku.get(line.sku, fallback)
        sales = Decimal(str(line.sales))
        rows.append(
            {
                "day": line.day,
                "channel": AMAZON_CHANNEL,
                "sku": line.sku,
                "units": line.units,
                "sales": sales.quantize(CENT),
                "refunds": (sales * refund_rate).quantize(CENT),
                "fees": (sales * fee_rate).quantize(CENT),
                "cogs": (unit_cost * line.units).quantize(CENT),
            }
        )
    await session.execute(
        delete(SalesHistoryDaily).where(
            SalesHistoryDaily.channel == AMAZON_CHANNEL,
            SalesHistoryDaily.day >= first_day,
            SalesHistoryDaily.day <= last_day,
        )
    )
    for i in range(0, len(rows), CHUNK):
        await session.execute(insert(SalesHistoryDaily), rows[i : i + CHUNK])
    problems = [
        "comisiones, reembolsos y costo de Amazon estimados con el historial sembrado del mismo SKU"
    ]
    promo_problem = await _save_promo(session, lines, first_day, last_day)
    if promo_problem:
        problems.append(promo_problem)
    if unknown:
        problems.append(
            f"SKU de Amazon sin historia sembrada (se usó el promedio del canal): {', '.join(sorted(unknown))}"
        )
    return {
        "stats": {
            "rows": len(rows),
            "units": sum(r["units"] for r in rows),
            "from": first_day.isoformat(),
            "to": last_day.isoformat(),
        },
        "problems": problems,
    }
