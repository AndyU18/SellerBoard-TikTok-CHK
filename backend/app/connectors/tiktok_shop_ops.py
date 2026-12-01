"""TikTok Shop -> devoluciones/cancelaciones (RMA) y envíos (logística).

Funciones puras: reciben los JSON de la API y devuelven filas listas para guardar
(ver app/ops_data.py).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

# Las órdenes sin pagar no son ventas ni envíos.
SKIP_STATUSES = {"UNPAID"}


def _f(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _ts(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def _refund(node: dict[str, Any] | None) -> float:
    return _f((node or {}).get("refund_total"))


PACIFIC = ZoneInfo("America/Los_Angeles")  # Seller Center fecha las órdenes en hora del Pacífico
SNAPSHOT_MONEY = (
    ("sub_total", "sub_total"),
    ("list_value", "original_total_product_price"),
    ("seller_discount", "seller_discount"),
    ("platform_discount", "platform_discount"),
    ("shipping_fee", "shipping_fee"),
    ("tax", "tax"),
    ("total_amount", "total_amount"),
)


def _l1_state(order: dict[str, Any]) -> str | None:
    """Estado de destino (nivel L1). Solo el estado: nunca se guarda la dirección."""
    for level in (order.get("recipient_address") or {}).get("district_info") or []:
        if level.get("address_level") == "L1" and level.get("address_name"):
            return str(level["address_name"]).strip() or None
    return None


def build_order_snapshots(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una fila por orden (liquidada o no) con los importes de `payment` y sus unidades.

    Es la base del GMV de Seller Center: sub_total = precio de lista - descuento del vendedor -
    descuento de TikTok. Solo campos comerciales; nada que identifique al comprador."""
    rows: list[dict[str, Any]] = []
    for o in orders:
        ordered_at = _ts(o.get("create_time"))
        if ordered_at is None or not o.get("id"):
            continue
        pay = o.get("payment") or {}
        lines = o.get("line_items") or []
        carrier = o.get("shipping_provider") or next(
            (i.get("shipping_provider_name") for i in lines if i.get("shipping_provider_name")), None
        )
        rows.append(
            {
                "external_order_id": str(o["id"]),
                "order_date": ordered_at.astimezone(PACIFIC).date(),
                "ordered_at": ordered_at,
                "status": o.get("status"),
                "is_sample": bool(o.get("is_sample_order")),
                "ship_state": _l1_state(o),
                "carrier": carrier,
                **{col: _f(pay.get(key)) for col, key in SNAPSHOT_MONEY},
                "items": [
                    {
                        "seller_sku": i.get("seller_sku") or None,
                        "product_name": (i.get("product_name") or "")[:120],
                        "original_price": _f(i.get("original_price")),
                        "sale_price": _f(i.get("sale_price")),
                        "seller_discount": _f(i.get("seller_discount")),
                        "platform_discount": _f(i.get("platform_discount")),
                    }
                    for i in lines
                ],
            }
        )
    return rows


def sku_by_order_line(orders: list[dict[str, Any]]) -> dict[str, str]:
    """id de la línea de orden -> SKU del vendedor (las cancelaciones solo traen el id de línea)."""
    return {
        str(item["id"]): item.get("seller_sku") or str(item.get("sku_id") or "(sin sku)")
        for order in orders
        for item in order.get("line_items", [])
        if item.get("id")
    }


def build_return_cases(
    returns: list[dict[str, Any]],
    cancellations: list[dict[str, Any]],
    sku_lookup: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Devoluciones y cancelaciones -> una fila por caso, con sus líneas."""
    sku_lookup = sku_lookup or {}
    cases: list[dict[str, Any]] = []

    for r in returns:
        created = _ts(r.get("create_time"))
        if created is None:
            continue
        cases.append(
            {
                "external_id": str(r["return_id"]),
                "kind": "return",
                "case_type": r.get("return_type"),
                "status": r.get("return_status"),
                "reason": r.get("return_reason_text") or r.get("return_reason"),
                "reason_code": r.get("return_reason"),
                "initiated_by": str(r.get("role") or "").lower() or None,
                "external_order_id": str(r["order_id"]),
                "created_at": created,
                "updated_at": _ts(r.get("update_time")),
                "case_date": created.date(),
                "refund_total": _refund(r.get("refund_amount")),
                "lines": [
                    {
                        "sku": li.get("seller_sku")
                        or sku_lookup.get(str(li.get("order_line_item_id")))
                        or str(li.get("sku_id") or "(sin sku)"),
                        "product_name": li.get("product_name"),
                        "units": 1,
                        "refund_total": _refund(li.get("refund_amount")),
                    }
                    for li in r.get("return_line_items", [])
                ],
            }
        )

    for c in cancellations:
        created = _ts(c.get("create_time"))
        if created is None:
            continue
        cases.append(
            {
                "external_id": str(c["cancel_id"]),
                "kind": "cancellation",
                "case_type": c.get("cancel_type"),
                "status": c.get("cancel_status") or "complete",
                "reason": c.get("cancel_reason_text") or c.get("cancel_reason"),
                "reason_code": c.get("cancel_reason"),
                "initiated_by": str(c.get("role") or "").lower() or None,
                "external_order_id": str(c["order_id"]),
                "created_at": created,
                "updated_at": _ts(c.get("update_time")),
                "case_date": created.date(),
                "refund_total": _refund(c.get("refund_amount")),
                "lines": [
                    {
                        "sku": sku_lookup.get(str(li.get("order_line_item_id")))
                        or str(li.get("sku_id") or "(sin sku)"),
                        "product_name": li.get("product_name"),
                        "units": 1,
                        "refund_total": _refund(li.get("refund_amount")),
                    }
                    for li in c.get("cancel_line_items", [])
                ],
            }
        )
    return cases


def _money(node: dict[str, Any] | None) -> float | None:
    """{'amount': '5.65', 'currency': 'USD'} -> 5.65; {} -> None (aún no liquidado)."""
    amount = (node or {}).get("amount")
    return _f(amount) if amount not in (None, "") else None


def build_sample_lines(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Productos enviados en las órdenes de muestra (no canceladas)."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for o in orders:
        if not o.get("is_sample_order") or o.get("status") in {"CANCELLED", "UNPAID"}:
            continue
        created = _ts(o.get("create_time"))
        if created is None:
            continue
        for item in o.get("line_items", []):
            sku = item.get("seller_sku") or str(item.get("sku_id") or "(sin sku)")
            row = rows.setdefault(
                (str(o["id"]), sku),
                {
                    "external_order_id": str(o["id"]),
                    "order_date": created.date(),
                    "sku": sku,
                    "product_name": item.get("product_name"),
                    "units": 0,
                },
            )
            row["units"] += 1
    return list(rows.values())


def build_sample_applications(apps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Solicitudes de muestra de creadores (embudo)."""
    rows = []
    for a in apps:
        creator = a.get("creator") or {}
        order_id = str(a.get("order_id") or "")
        rows.append(
            {
                "external_id": str(a["id"]),
                "creator_username": creator.get("username"),
                "follower_count": creator.get("follower_count"),
                "creator_gmv": _money(creator.get("gmv")),
                "status": a.get("status"),
                "external_order_id": order_id if order_id not in ("", "0") else None,
                "product_title": (a.get("product") or {}).get("title"),
                "commission_rate": _f(a.get("commission_rate")) if a.get("commission_rate") else None,
            }
        )
    return rows


def build_affiliate_orders(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una fila por producto de cada orden atribuida a un creador."""
    rows = []
    for o in orders:
        created = _ts(o.get("create_time"))
        if created is None:
            continue
        for s in o.get("skus", []):
            actual_commission = _money(s.get("actual_paid_commission"))
            actual_base = _money(s.get("actual_commission_base"))
            est_commission = _money(s.get("estimated_paid_commission"))
            est_base = _money(s.get("estimated_commission_base"))
            rate = _f(s.get("commission_rate")) / 10000  # TikTok lo manda en puntos base (1450 = 14.5%)
            rows.append(
                {
                    "external_order_id": str(o["id"]),
                    "sku_id": str(s.get("sku_id") or ""),
                    "order_date": created.date(),
                    "creator_username": s.get("creator_username"),
                    "content_type": s.get("content_type"),
                    "content_id": s.get("content_id"),
                    "sku": s.get("seller_sku"),
                    "units": int(_f(s.get("quantity")) or 1),
                    "commission_base": actual_base if actual_base is not None else (est_base or 0.0),
                    "commission": actual_commission if actual_commission is not None else (est_commission or 0.0),
                    "commission_rate": rate or None,
                    "settlement_status": s.get("settlement_status"),
                }
            )
    return rows


SOURCES = ("LIVE", "VIDEO", "PRODUCT_CARD")


def _by_type(items: list[dict[str, Any]] | None, key: str = "amount") -> dict[str, Any]:
    return {i.get("type"): i.get(key) for i in (items or [])}


def _int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def build_traffic(intervals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Intervalos diarios de analytics -> filas por día y origen (ALL + LIVE/VIDEO/PRODUCT_CARD)."""
    rows: list[dict[str, Any]] = []
    for iv in intervals:
        try:
            day = datetime.strptime(iv["start_date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        rows.append(
            {
                "day": day,
                "source": "ALL",
                "impressions": _int(iv.get("product_impressions")),
                "page_views": _int(iv.get("product_page_views")),
                "visitors": _int(iv.get("avg_product_page_visitors")),
                "buyers": _int(iv.get("buyers")),
                "orders": _int(iv.get("orders")),
                "units": _int(iv.get("units_sold")),
                "gmv": _money(iv.get("gmv")),
            }
        )
        impressions = _by_type(iv.get("product_impression_breakdowns"))
        views = _by_type(iv.get("product_page_view_breakdowns"))
        visitors = _by_type(iv.get("avg_product_page_visitor_breakdowns"))
        buyers = _by_type(iv.get("buyer_breakdowns"))
        gmv = _by_type(iv.get("gmv_breakdowns"))
        for source in SOURCES:
            rows.append(
                {
                    "day": day,
                    "source": source,
                    "impressions": _int(impressions.get(source)),
                    "page_views": _int(views.get(source)),
                    "visitors": _int(visitors.get(source)),
                    "buyers": _int(buyers.get(source)),
                    "orders": None,
                    "units": None,
                    "gmv": _f(gmv.get(source)) if source in gmv else None,
                }
            )
    return rows


def _pct(value: Any) -> float | None:
    """'21.43%' -> 0.2143; '0.0196' -> 0.0196."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    return _f(text[:-1]) / 100 if text.endswith("%") else _f(text)


def build_live_sessions(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sesiones LIVE de analytics -> filas."""
    rows = []
    for s in sessions:
        p = s.get("sales_performance") or {}
        rows.append(
            {
                "external_id": str(s["id"]),
                "username": s.get("username"),
                "title": s.get("title") or None,
                "start_at": _ts(s.get("start_time")),
                "end_at": _ts(s.get("end_time")),
                "gmv": _money(p.get("gmv")) or 0.0,
                "gmv_24h": _money(p.get("24h_live_gmv")) or 0.0,
                "orders": _int(p.get("sku_orders")) or 0,
                "customers": _int(p.get("customers")) or 0,
                "units": _int(p.get("unit_sold")) or 0,
                "products_added": _int(p.get("products_added")) or 0,
                "products_sold": _int(p.get("different_products_sold")) or 0,
                "click_to_order_rate": _pct(p.get("click_to_order_rate")),
                "avg_price": _money(p.get("avg_price")),
            }
        )
    return rows


def build_video_performance(
    videos: list[dict[str, Any]], start: date, end: date
) -> list[dict[str, Any]]:
    """Videos de analytics -> filas (la ventana se guarda para saber de qué periodo son las vistas)."""
    rows = []
    for v in videos:
        try:
            posted = datetime.strptime(v["video_post_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        except (KeyError, ValueError, TypeError):
            posted = None
        rows.append(
            {
                "video_id": str(v["id"]),
                "username": v.get("username"),
                "title": v.get("title"),
                "posted_at": posted,
                "views": _int(v.get("views")),
                "click_through_rate": _pct(v.get("click_through_rate")),
                "gmv": _money(v.get("gmv")) or 0.0,
                "orders": _int(v.get("sku_orders")) or 0,
                "units": _int(v.get("units_sold")) or 0,
                "window_start": start,
                "window_end": end,
            }
        )
    return rows


def build_shipments(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Una fila por orden con sus tiempos de envío."""
    rows: list[dict[str, Any]] = []
    for o in orders:
        if o.get("status") in SKIP_STATUSES:
            continue
        ordered_at = _ts(o.get("create_time"))
        if ordered_at is None:
            continue
        first = (o.get("line_items") or [{}])[0]
        rows.append(
            {
                "external_order_id": str(o["id"]),
                "order_date": ordered_at.date(),
                "status": o.get("status"),
                "shipping_type": o.get("shipping_type"),
                "fulfillment_type": o.get("fulfillment_type"),
                "delivery_option": o.get("delivery_option_name"),
                "carrier": first.get("shipping_provider_name"),
                "tracking_number": first.get("tracking_number"),
                "is_sample": bool(o.get("is_sample_order")),
                "ordered_at": ordered_at,
                "rts_at": _ts(o.get("rts_time")),
                "collected_at": _ts(o.get("collection_time")),
                "delivered_at": _ts(o.get("delivery_time")),
                "due_at": _ts(o.get("shipping_due_time")),
            }
        )
    return rows
