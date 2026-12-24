"""Distribución de inventario: existencias por tienda y canal (y el total general), bodega, reparto sugerido y plan guardado.

Es la vista "Excel" del inventario: una matriz SKU x tienda con lo que hay, lo que dura y a dónde conviene mandar la
bodega. Junta cinco fuentes, por SKU maestro:

    existencias en las tiendas  `listing_stock` (hoy Walmart; Amazon y las demás entran solas cuando su conector la llene)
                                o, si TikTok Shop no tiene filas ahí, las unidades del catálogo de TikTok (`seller_sku`)
    bodega                      `warehouse_stock` (descarga de NetSuite por el Excel del tracker), menos lo comprometido
    ritmo de venta              `order_line`: últimos 7 y 30 días por tienda, mezclados con un peso configurable
    reparto sugerido            `allocate_warehouse` del Planificador, pero por tienda en lugar de por canal
    plan guardado               `distribution_plan`: lo que el usuario fijó para cada tienda

Cada fuente declara su estado (`connected` / `no_data`) para que la pantalla diga qué falta en vez de mostrar ceros.
Las funciones puras no tocan la base. Solo recomienda y guarda un plan: nada se escribe en los marketplaces.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    DistributionPlan,
    ListingStock,
    OrderLine,
    Product,
    SalesHistoryDaily,
    SkuAlias,
    TikTokShopProductSku,
    WarehouseStock,
)
from app.planner import (
    LONG_WINDOW,
    SHORT_WINDOW,
    Params,
    allocate_warehouse,
    blend_daily,
)

STORE_SEP: Final = "|"
TIKTOK: Final = "tiktok_shop"
AMAZON: Final = "amazon"
MAX_ALLOCATIONS: Final = 50
MAX_QTY: Final = 1_000_000

# Fuentes de existencias que se informan aunque todavía no tengan datos: (clave, canal; None = bodega).
SOURCE_SPECS: Final[tuple[tuple[str, str | None], ...]] = (
    ("walmart", "walmart"),
    ("tiktok_shop", TIKTOK),
    ("amazon", "amazon"),
    ("netsuite", None),
)

Row = dict[str, Any]


class PlanError(ValueError):
    """El plan que se quiere guardar no es válido (SKU o tienda inexistente, cantidades absurdas)."""


def store_key(channel: str, account: str) -> str:
    return f"{channel}{STORE_SEP}{account}"


@dataclass
class DistInput:
    sku: str
    name: str | None = None
    stock: dict[str, int] = field(default_factory=dict)  # por tienda
    units7: dict[str, int] = field(default_factory=dict)
    units30: dict[str, int] = field(default_factory=dict)
    wh: int = 0  # bodega disponible (en mano menos comprometido)


@dataclass
class DistributionData:
    today: date
    stores: dict[str, Row]  # clave de tienda -> {key, channel, account}
    inputs: dict[str, DistInput]
    plan: dict[str, dict[str, int]]  # sku -> {tienda: unidades}
    sources: list[Row]
    unmatched: int  # SKU con existencias que no existen como producto maestro
    wh_imported_at: datetime | None


# ---------------------------------------------------------------------------------------------- funciones puras


def _cell(stock: int, daily: float, suggested: int, planned: int | None) -> Row:
    return {
        "stock": stock,
        "daily": round(daily, 3),
        "days": stock / daily if daily > 0 else None,
        "suggested": suggested,
        "planned": planned,
    }


def _sum_cells(cells: list[Row], has_plan: bool) -> Row:
    stock = sum(c["stock"] for c in cells)
    daily = sum(c["daily"] for c in cells)
    planned = sum(c["planned"] or 0 for c in cells) if has_plan else None
    return _cell(stock, daily, sum(c["suggested"] for c in cells), planned)


def plan_sku_distribution(inp: DistInput, stores: dict[str, Row], params: Params, planned: dict[str, int] | None) -> Row:
    """Matriz de un SKU: celda por tienda y por canal, total general, reparto sugerido y plan contra bodega."""
    keys = sorted(stores)
    daily_by = {k: blend_daily(inp.units7.get(k, 0), inp.units30.get(k, 0), params.recent_weight, params.multiplier) for k in keys}
    stock_by = {k: inp.stock.get(k, 0) for k in keys}
    suggested = allocate_warehouse(inp.wh, daily_by, stock_by, max(params.cover, params.lead))
    has_plan = planned is not None
    cells = {k: _cell(stock_by[k], daily_by[k], suggested.get(k, 0), (planned or {}).get(k, 0) if has_plan else None) for k in keys}
    channels = {
        ch: _sum_cells([cells[k] for k in keys if stores[k]["channel"] == ch], has_plan)
        for ch in sorted({stores[k]["channel"] for k in keys})
    }
    total = _sum_cells(list(cells.values()), has_plan)
    planned_total = total["planned"] or 0
    daily = total["daily"]
    return {
        "sku": inp.sku,
        "product_name": inp.name,
        "warehouse": inp.wh,
        "stores": cells,
        "channels": channels,
        "total": total,
        "network_days": (total["stock"] + inp.wh) / daily if daily > 0 else None,
        "suggested_total": sum(suggested.values()),
        "has_plan": has_plan,
        "planned_total": planned_total if has_plan else None,
        # Lo que el plan manda de más (supera la bodega) o lo que aún queda sin asignar.
        "planned_over": max(0, planned_total - inp.wh) if has_plan else 0,
        "unassigned": max(0, inp.wh - planned_total) if has_plan else inp.wh,
    }


def _store_summary(rows: list[Row], key: str) -> Row:
    cells = [r["stores"][key] for r in rows if key in r["stores"]]
    stock = sum(c["stock"] for c in cells)
    daily = sum(c["daily"] for c in cells)
    return {"stock": stock, "daily": round(daily, 3), "days": stock / daily if daily > 0 else None, "skus": sum(1 for c in cells if c["stock"] > 0)}


def build_distribution(data: DistributionData, params: Params) -> Row:
    rows: list[Row] = []
    for inp in data.inputs.values():
        planned = data.plan.get(inp.sku)
        if not (inp.stock or inp.wh or inp.units30 or planned):
            continue
        rows.append(plan_sku_distribution(inp, data.stores, params, planned))
    rows.sort(key=lambda r: (0 if r["suggested_total"] > 0 else 1, r["network_days"] if r["network_days"] is not None else 1e9, r["sku"]))
    stores = [
        {**data.stores[k], **_store_summary(rows, k)}
        for k in sorted(data.stores, key=lambda k: (data.stores[k]["channel"], data.stores[k]["account"]))
    ]
    channels = [
        {
            "channel": ch,
            "stock": sum(s["stock"] for s in stores if s["channel"] == ch),
            "skus": sum(s["skus"] for s in stores if s["channel"] == ch),
            "stores": [s["key"] for s in stores if s["channel"] == ch],
        }
        for ch in sorted({s["channel"] for s in stores})
    ]
    in_channels = sum(s["stock"] for s in stores)
    in_warehouse = sum(r["warehouse"] for r in rows)
    return {
        "params": {
            "lead_time_days": params.lead,
            "cover_days": params.cover,
            "demand_multiplier": params.multiplier,
            "recent_weight": params.recent_weight,
        },
        "today": data.today.isoformat(),
        "sources": data.sources,
        "warehouse": {"units": in_warehouse, "imported_at": data.wh_imported_at.isoformat() if data.wh_imported_at else None},
        "summary": {
            "skus": len(rows),
            "units_in_channels": in_channels,
            "units_in_warehouse": in_warehouse,
            "units_total": in_channels + in_warehouse,
            "suggested_units": sum(r["suggested_total"] for r in rows),
            "skus_with_plan": sum(1 for r in rows if r["has_plan"]),
            "planned_units": sum(r["planned_total"] or 0 for r in rows),
            "skus_over_plan": sum(1 for r in rows if r["planned_over"] > 0),
            "unmatched_skus": data.unmatched,
        },
        "channels": channels,
        "stores": stores,
        "rows": rows,
    }


# ---------------------------------------------------------------------------------------------- carga de datos


async def _resolver(session: AsyncSession) -> tuple[dict[str, str], dict[str, str | None]]:
    """SKU escrito de cualquier forma (mayúsculas, alias) -> SKU maestro; y nombres por SKU maestro."""
    products = (await session.execute(select(Product.id, Product.sku, Product.name))).all()
    by_id = {pid: sku for pid, sku, _ in products}
    resolve = {sku.strip().upper(): sku for sku in by_id.values()}
    for alias, pid in (await session.execute(select(SkuAlias.alias, SkuAlias.product_id))).all():
        if pid in by_id:
            resolve.setdefault(alias.strip().upper(), by_id[pid])
    return resolve, {sku: name for _, sku, name in products}


def _source(key: str, channel: str | None, *, rows: int, origin: str, stores: int = 0, as_of: datetime | None = None) -> Row:
    """Estado de una fuente: con filas está `connected` y dice de dónde vienen; sin filas, `no_data`."""
    return {
        "key": key,
        "channel": channel,
        "status": "connected" if rows > 0 else "no_data",
        "origin": origin if rows > 0 else None,
        "rows": rows,
        "stores": stores,
        "as_of": as_of.isoformat() if as_of else None,
    }


async def load_distribution(session: AsyncSession, today: date | None = None) -> DistributionData:
    today = today or datetime.now(UTC).date()
    resolve, names = await _resolver(session)
    stores: dict[str, Row] = {}
    inputs: dict[str, DistInput] = {}
    unmatched: set[str] = set()

    def register(channel: str, account: str) -> str:
        key = store_key(channel, account)
        stores.setdefault(key, {"key": key, "channel": channel, "account": account})
        return key

    def slot(sku: str) -> DistInput:
        return inputs.setdefault(sku, DistInput(sku=sku, name=names.get(sku)))

    def add_stock(raw_sku: str | None, qty: int, key: str) -> None:
        master = resolve.get((raw_sku or "").strip().upper())
        if master is None:
            if qty > 0 and raw_sku:
                unmatched.add(raw_sku)
            return
        inp = slot(master)
        inp.stock[key] = inp.stock.get(key, 0) + qty

    # existencias en las tiendas
    stock_rows: dict[str, int] = {}
    stock_stores: dict[str, set[str]] = {}
    origin: dict[str, str] = {}
    stock_q = select(ListingStock.sku, ListingStock.avail_to_sell, Account.channel_code, Account.name).join(Account, ListingStock.account_id == Account.id)
    for sku, avail, channel, account in (await session.execute(stock_q)).all():
        stock_rows[channel] = stock_rows.get(channel, 0) + 1
        stock_stores.setdefault(channel, set()).add(account)
        origin[channel] = "fba_inventory" if channel == AMAZON else "listing_stock"
        add_stock(sku, int(avail or 0), register(channel, account))

    # TikTok Shop sin filas en listing_stock: sus unidades salen del catálogo de TikTok (seller_sku)
    if not stock_rows.get(TIKTOK):
        catalog_q = (
            select(TikTokShopProductSku.seller_sku, func.sum(TikTokShopProductSku.quantity))
            .where(TikTokShopProductSku.seller_sku.is_not(None))
            .group_by(TikTokShopProductSku.seller_sku)
        )
        catalog = (await session.execute(catalog_q)).all()
        if catalog:
            account = await session.scalar(select(Account.name).where(Account.channel_code == TIKTOK).order_by(Account.name).limit(1)) or "TikTok Shop"
            key = register(TIKTOK, account)
            stock_rows[TIKTOK] = len(catalog)
            stock_stores[TIKTOK] = {account}
            origin[TIKTOK] = "tiktok_catalog"
            for sku, qty in catalog:
                add_stock(sku, int(qty or 0), key)

    # ritmo de venta por tienda
    since30, since7 = today - timedelta(days=LONG_WINDOW), today - timedelta(days=SHORT_WINDOW)
    sold_q = (
        select(
            Product.sku,
            Account.channel_code,
            Account.name,
            func.sum(case((OrderLine.order_date > since7, OrderLine.units), else_=0)),
            func.sum(OrderLine.units),
        )
        .join(Product, OrderLine.product_id == Product.id)
        .join(Account, OrderLine.account_id == Account.id)
        .where(OrderLine.order_date > since30)
        .group_by(Product.sku, Account.channel_code, Account.name)
    )
    paced: set[str] = set()
    for sku, channel, account, u7, u30 in (await session.execute(sold_q)).all():
        paced.add(channel)
        key = register(channel, account)
        inp = slot(sku)
        inp.units7[key] = int(u7 or 0)
        inp.units30[key] = int(u30 or 0)

    # Amazon no tiene líneas de orden en la app: su ritmo sale del historial diario (el mismo que usa el Planificador)
    if AMAZON not in paced:
        amazon_stores = sorted(k for k, s in stores.items() if s["channel"] == AMAZON)
        history_q = (
            select(
                SalesHistoryDaily.sku,
                func.sum(case((SalesHistoryDaily.day > since7, SalesHistoryDaily.units), else_=0)),
                func.sum(SalesHistoryDaily.units),
            )
            .where(SalesHistoryDaily.channel == AMAZON, SalesHistoryDaily.day > since30)
            .group_by(SalesHistoryDaily.sku)
        )
        history = (await session.execute(history_q)).all()
        if history:
            if amazon_stores:
                key = amazon_stores[0]
            else:
                name = await session.scalar(select(Account.name).where(Account.channel_code == AMAZON).order_by(Account.name).limit(1))
                key = register(AMAZON, name or "amazon_1")
            for raw, u7, u30 in history:
                master = resolve.get((raw or "").strip().upper())
                if master is None:
                    continue
                inp = slot(master)
                inp.units7[key] = inp.units7.get(key, 0) + int(u7 or 0)
                inp.units30[key] = inp.units30.get(key, 0) + int(u30 or 0)

    # bodega
    wh_rows = list((await session.scalars(select(WarehouseStock))).all())
    for r in wh_rows:
        master = resolve.get(r.sku.strip().upper())
        if master is None:
            if r.on_hand > 0:
                unmatched.add(r.sku)
            continue
        slot(master).wh += max(0, int(r.on_hand - r.committed))

    # plan guardado: sus tiendas también cuentan como columnas, aunque hoy no tengan existencias ni ventas
    plan: dict[str, dict[str, int]] = {}
    for p in (await session.scalars(select(DistributionPlan))).all():
        plan.setdefault(p.sku, {})[register(p.channel, p.account)] = p.qty
        if p.sku in names:
            slot(p.sku)

    wh_at = max((r.imported_at for r in wh_rows), default=None)
    sources = [
        *(
            _source(key, ch, rows=stock_rows.get(ch, 0), origin=origin.get(ch, ""), stores=len(stock_stores.get(ch, set())))
            for key, ch in SOURCE_SPECS
            if ch
        ),
        _source("netsuite", None, rows=len(wh_rows), origin="inventory_tracker", as_of=wh_at),
    ]
    return DistributionData(today, stores, inputs, plan, sources, len(unmatched), wh_at)


async def distribution_report(session: AsyncSession, params: Params, today: date | None = None) -> Row:
    return build_distribution(await load_distribution(session, today), params)


# ---------------------------------------------------------------------------------------------- plan guardado


async def save_plan(session: AsyncSession, sku: str, allocations: list[tuple[str, str, int]]) -> Row:
    """Reemplaza el plan de un SKU maestro por las unidades dadas por tienda (las de 0 se quitan). No hace commit."""
    if not await session.scalar(select(Product.id).where(Product.sku == sku)):
        raise PlanError(f"El SKU {sku} no existe como producto")
    if len(allocations) > MAX_ALLOCATIONS:
        raise PlanError("Demasiadas tiendas en el plan")
    known = {(c, n) for c, n in (await session.execute(select(Account.channel_code, Account.name))).all()}
    merged: dict[tuple[str, str], int] = {}
    for channel, account, qty in allocations:
        if (channel, account) not in known:
            raise PlanError(f"La tienda {account} ({channel}) no existe")
        if qty < 0 or qty > MAX_QTY:
            raise PlanError("Cantidad fuera de rango")
        merged[(channel, account)] = merged.get((channel, account), 0) + qty
    await session.execute(delete(DistributionPlan).where(DistributionPlan.sku == sku))
    kept = {k: q for k, q in merged.items() if q > 0}
    session.add_all(DistributionPlan(sku=sku, channel=c, account=a, qty=q) for (c, a), q in kept.items())
    await session.flush()
    return {"sku": sku, "stores": len(kept), "units": sum(kept.values())}


async def clear_plan(session: AsyncSession, sku: str) -> int:
    """Borra el plan de un SKU; devuelve cuántas tiendas tenía. No hace commit."""
    result = await session.execute(delete(DistributionPlan).where(DistributionPlan.sku == sku))
    return result.rowcount or 0
