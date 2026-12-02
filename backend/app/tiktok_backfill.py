"""Carga histórica de TikTok Shop: desde la primera venta (o desde `--since`) hasta hoy, por tramos.

Uso (desde backend/):
    uv run python -m app.tiktok_backfill --dry-run            # solo detecta la primera venta
    uv run python -m app.tiktok_backfill                       # carga todo el historial
    uv run python -m app.tiktok_backfill --since 2026-01-01    # desde una fecha

Solo LEE de TikTok Shop. Cada tramo se guarda y confirma por separado (si se corta, se puede repetir: las cargas son
idempotentes por orden). La analítica de tráfico, LIVE y videos no se trae aquí: TikTok solo la guarda 60-90 días y la
sincronización normal ya la cubre. Al final se recalcula la utilidad diaria de todo el periodo cargado.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, date, datetime, time, timedelta

from app.connectors.tiktok_shop import TikTokShopClient, TikTokShopError
from app.connectors.tiktok_shop_sync import sync_tiktok_shop
from app.db import SessionLocal
from app.gold import refresh_daily_profit

log = logging.getLogger("tiktok_backfill")

# Solo el punto de partida de la búsqueda de la primera orden: TikTok Shop US es posterior a esta fecha.
SEARCH_FLOOR = date(2023, 1, 1)


def _utc(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def first_order_date(client: TikTokShopClient, floor: date = SEARCH_FLOOR) -> date | None:
    """Fecha de la orden más antigua de la tienda (se piden en orden ascendente; basta la primera)."""
    for order in client.iter_orders(_utc(floor), datetime.now(UTC)):
        created = order.get("create_time")
        if created:
            return datetime.fromtimestamp(int(created), UTC).date()
    return None


def chunks(start: date, end: date, size_days: int) -> list[tuple[datetime, datetime]]:
    """Tramos consecutivos [inicio, fin) que cubren desde `start` hasta `end` (inclusive)."""
    out: list[tuple[datetime, datetime]] = []
    cursor = start
    while cursor <= end:
        upper = min(cursor + timedelta(days=size_days), end + timedelta(days=1))
        out.append((_utc(cursor), _utc(upper)))
        cursor = upper
    return out


async def run(since: date | None, chunk_days: int, dry_run: bool) -> None:
    client = TikTokShopClient()
    first = await asyncio.to_thread(first_order_date, client)
    if first is None:
        print("TikTok Shop no devolvió ninguna orden: no hay nada que cargar.")
        return
    start = max(since, first) if since else first
    today = datetime.now(UTC).date()
    plan = chunks(start, today, chunk_days)
    print(f"Primera orden de la tienda: {first}. Se cargará de {start} a {today} en {len(plan)} tramo(s) de {chunk_days} días.")
    if dry_run:
        return

    totals: dict[str, int] = {}
    touched_from: date | None = None
    for index, (lo, hi) in enumerate(plan, start=1):
        async with SessionLocal() as session:
            try:
                report = await sync_tiktok_shop(session, client, days=chunk_days, start=lo, end=hi, historical=True)
            except TikTokShopError as exc:
                await session.rollback()
                print(f"[{index}/{len(plan)}] {lo.date()} a {hi.date()}: ERROR {exc}. Se detiene; repite el comando para continuar.")
                raise SystemExit(1) from exc
        for key, value in report.stats.items():
            totals[key] = totals.get(key, 0) + int(value)
        if report.imported.touched_from:
            touched_from = min(touched_from, report.imported.touched_from) if touched_from else report.imported.touched_from
        print(
            f"[{index}/{len(plan)}] {lo.date()} a {hi.date()}: "
            f"{report.stats.get('order_snapshots', 0)} órdenes, {report.stats.get('settlements', 0)} liquidaciones"
        )

    async with SessionLocal() as session:
        await refresh_daily_profit(session, touched_from or start, None, reason="backfill_tiktok_shop")
        await session.commit()
    print("Listo. Totales:", {k: v for k, v in sorted(totals.items()) if v})


def main() -> None:
    parser = argparse.ArgumentParser(description="Carga histórica de TikTok Shop (solo lectura en TikTok).")
    parser.add_argument("--since", type=date.fromisoformat, help="fecha inicial YYYY-MM-DD (por omisión, la primera venta)")
    parser.add_argument("--chunk-days", type=int, default=30, help="tamaño de cada tramo (1-60)")
    parser.add_argument("--dry-run", action="store_true", help="solo detecta la primera venta y muestra el plan")
    args = parser.parse_args()
    if not 1 <= args.chunk_days <= 60:
        parser.error("--chunk-days debe estar entre 1 y 60")
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run(args.since, args.chunk_days, args.dry_run))


if __name__ == "__main__":
    main()
