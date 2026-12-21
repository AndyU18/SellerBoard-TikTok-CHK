"""Actualiza solo el historial diario del simulador con las ventas que ya sincronizan los conectores.

`ops.sales_history_daily` se sembró una vez desde el Excel de Mateo (hasta `sim_history_seed_end`). Desde esa fecha, lo
nuevo sale de la capa oro (`gold.daily_profit`, que ya consolidan las sincronizaciones de TikTok Shop, Walmart…): así el
simulador, el forecast y el backtest ven las ventas del día sin que nadie suba un archivo.

Reglas para no mezclar ni duplicar:
  - Nunca toca un día anterior o igual a `seed_end`: lo sembrado manda.
  - Solo reescribe la ventana (seed_end, hoy): borra esos días y los vuelve a insertar, así que correrlo dos veces da lo
    mismo y los cambios tardíos (reembolsos, estados) se reflejan.
  - El día de hoy no entra (está incompleto).
  - `sales` es lo que pagó el comprador (venta bruta menos promociones propias); `refunds`, `fees` y `cogs` positivos.

Se programa como una fuente más de `sync_jobs` (ver `run_sim_history`), apagada por defecto: `CHK_SIM_HISTORY_AUTOSYNC=true`.
No lee ni escribe nada fuera de la base.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator_amazon_sync import AMAZON_CHANNEL
from app.models import GoldDailyProfit, Product, SalesHistoryDaily

CHUNK = 500


async def refresh_sim_history(
    session: AsyncSession, *, today: date, days: int, seed_end: date
) -> dict[str, Any]:
    """Reescribe el historial de (max(seed_end, hoy - days - 1), hoy). No hace commit."""
    start = max(
        seed_end, today - timedelta(days=days + 1)
    )  # exclusivo: el día `start` no se toca
    end = today  # exclusivo: hoy está incompleto
    if start >= end - timedelta(days=1):
        return {"stats": {"rows": 0, "from": None, "to": None}, "problems": []}
    day, units = GoldDailyProfit.profit_date, func.sum(GoldDailyProfit.units)
    q = (
        select(
            day,
            GoldDailyProfit.channel_code,
            Product.sku,
            units,
            func.sum(GoldDailyProfit.gross_sales - GoldDailyProfit.promo),
            func.sum(GoldDailyProfit.refund_amount),
            func.sum(GoldDailyProfit.platform_fees),
            func.sum(GoldDailyProfit.cogs),
        )
        .join(Product, GoldDailyProfit.product_id == Product.id)
        .where(day > start, day < end)
        .group_by(day, GoldDailyProfit.channel_code, Product.sku)
        .having(units > 0)
    )
    rows = [
        {
            "day": d,
            "channel": channel,
            "sku": sku,
            "units": int(u),
            "sales": Decimal(sales or 0),
            "refunds": Decimal(refunds or 0),
            "fees": Decimal(fees or 0),
            "cogs": Decimal(cogs or 0),
        }
        for d, channel, sku, u, sales, refunds, fees, cogs in (
            await session.execute(q)
        ).all()
    ]
    # Amazon no sale de la capa oro: lo escribe `inventory_simulator_amazon_sync`, y aquí no se le toca.
    await session.execute(
        delete(SalesHistoryDaily).where(
            SalesHistoryDaily.day > start,
            SalesHistoryDaily.day < end,
            SalesHistoryDaily.channel != AMAZON_CHANNEL,
        )
    )
    for i in range(0, len(rows), CHUNK):
        await session.execute(insert(SalesHistoryDaily), rows[i : i + CHUNK])
    return {
        "stats": {
            "rows": len(rows),
            "from": (start + timedelta(days=1)).isoformat(),
            "to": (end - timedelta(days=1)).isoformat(),
        },
        "problems": [],
    }
