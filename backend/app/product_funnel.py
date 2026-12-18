"""Embudo por producto de TikTok Shop: impresiones → visitas → órdenes, con el origen del GMV y alertas.

Fuente: `ops.tiktok_shop_product_performance`, una foto diaria de una ventana móvil de 30 días (cada fila
`snapshot_date` trae su propia `window_start`/`window_end`). Por eso el informe usa UNA foto, no suma varias:
sumarlas contaría los mismos días hasta 30 veces.

Las tasas se recalculan aquí y NO se toman de la API:
  - CTR        = visitas a la página / impresiones (coincide con `click_through_rate` de TikTok).
  - Conversión = órdenes / visitas a la página.
`conversion_rate` de TikTok sale como órdenes / "visitantes" y esos visitantes son ~1/40 de las visitas, así que
da valores mayores a 1 que no sirven para comparar productos.

Alertas (umbrales relativos al promedio del catálogo, para que se ajusten solos a la temporada):
  - low_conversion : mucho tráfico y convierte menos de la mitad que el catálogo → revisar precio, fotos, reseñas.
  - low_ctr        : muchas impresiones y casi nadie entra → el video, la miniatura o el título no atrae.
  - no_sales       : visitas suficientes y cero órdenes.
  - poor_listing   : calidad de listing POOR/FAIR con tráfico → mejorarla antes de gastar más en tráfico.
  - scale          : convierte bien pero recibe pocas impresiones → candidato a más videos o afiliados.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TikTokShopProduct, TikTokShopProductPerformance

MIN_VIEWS = 500  # visitas mínimas para juzgar la conversión
MIN_IMPRESSIONS = 10_000  # impresiones mínimas para juzgar el CTR
LOW_CONVERSION_FACTOR = 0.5  # < 50 % de la conversión del catálogo
LOW_CTR_FACTOR = 0.6  # < 60 % del CTR del catálogo
SCALE_CONVERSION_FACTOR = 1.5  # > 150 % de la conversión del catálogo…
SCALE_IMPRESSIONS_FACTOR = 0.5  # …con < 50 % de las impresiones de un producto mediano
POOR_TIERS = ("POOR", "FAIR")
FLAGS = ("low_conversion", "low_ctr", "no_sales", "poor_listing", "scale")
HISTORY_DAYS = 60


def _f(value: object) -> float:
    return float(value) if value is not None else 0.0  # type: ignore[arg-type]


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _ratio(num: float, den: float) -> float | None:
    return num / den if den > 0 else None


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return 0.0
    mid = n // 2
    return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _row(p: dict[str, Any], product: dict[str, Any] | None) -> dict[str, Any]:
    impressions = _f(p.get("impressions"))
    views = _f(p.get("page_views"))
    orders = _f(p.get("orders"))
    gmv = _f(p.get("gmv"))
    video, live, card = (
        _f(p.get(k)) for k in ("gmv_video", "gmv_live", "gmv_product_card")
    )
    ctr = _ratio(views, impressions)
    conv = _ratio(orders, views)
    return {
        "product_id": p["product_id"],
        "title": (product or {}).get("title") or p["product_id"],
        "tier": (product or {}).get("listing_quality_tier"),
        "status": (product or {}).get("status"),
        "gmv": _r(gmv),
        "orders": int(orders),
        "units": int(_f(p.get("units_sold"))),
        "impressions": int(impressions),
        "views": int(views),
        "ctr": _r(ctr, 4) if ctr is not None else None,
        "conversion": _r(conv, 4) if conv is not None else None,
        "gmv_per_view": _r(gmv / views, 2) if views > 0 else None,
        "gmv_video": _r(video),
        "gmv_live": _r(live),
        "gmv_card": _r(card),
        "flags": [],
    }


def _flag(rows: list[dict[str, Any]], ctr: float | None, conv: float | None) -> None:
    """Marca cada fila según los promedios del catálogo (`ctr`, `conv`)."""
    median_imp = _median([r["impressions"] for r in rows if r["impressions"] > 0])
    for r in rows:
        flags: list[str] = r["flags"]
        if conv is not None and r["views"] >= MIN_VIEWS:
            if r["orders"] == 0:
                flags.append("no_sales")
            elif (
                r["conversion"] is not None
                and r["conversion"] < conv * LOW_CONVERSION_FACTOR
            ):
                flags.append("low_conversion")
        if (
            ctr is not None
            and r["impressions"] >= MIN_IMPRESSIONS
            and r["ctr"] is not None
            and r["ctr"] < ctr * LOW_CTR_FACTOR
        ):
            flags.append("low_ctr")
        if r["tier"] in POOR_TIERS and r["views"] >= MIN_VIEWS // 2:
            flags.append("poor_listing")
        if (
            conv is not None
            and r["orders"] >= 5
            and r["conversion"] is not None
            and r["conversion"] > conv * SCALE_CONVERSION_FACTOR
            and r["impressions"] < median_imp * SCALE_IMPRESSIONS_FACTOR
        ):
            flags.append("scale")


def build_product_funnel(
    products: dict[str, dict[str, Any]],
    perf: list[dict[str, Any]],
    history: list[dict[str, Any]] | None = None,
    *,
    snapshot: date | None = None,
    window: tuple[date, date] | None = None,
) -> dict[str, Any]:
    """Embudo por producto + resumen del catálogo + mezcla de origen del GMV + alertas. Función pura."""
    rows = [_row(p, products.get(p["product_id"])) for p in perf]
    rows.sort(key=lambda r: (-r["impressions"], -r["gmv"]))

    impressions = sum(r["impressions"] for r in rows)
    views = sum(r["views"] for r in rows)
    orders = sum(r["orders"] for r in rows)
    gmv = sum(r["gmv"] for r in rows)
    ctr = _ratio(views, impressions)
    conv = _ratio(orders, views)
    _flag(rows, ctr, conv)

    video, live, card = (
        sum(r[k] for r in rows) for k in ("gmv_video", "gmv_live", "gmv_card")
    )
    origin = video + live + card
    mix = [
        {
            "source": name,
            "gmv": _r(amount),
            "share": _r(amount / origin, 4) if origin > 0 else 0.0,
        }
        for name, amount in (("video", video), ("live", live), ("card", card))
    ]

    by_flag = []
    for flag in FLAGS:
        hit = [r for r in rows if flag in r["flags"]]
        if hit:
            by_flag.append(
                {
                    "flag": flag,
                    "products": len(hit),
                    "gmv": _r(sum(r["gmv"] for r in hit)),
                    "impressions": sum(r["impressions"] for r in hit),
                }
            )

    return {
        "summary": {
            "snapshot": snapshot.isoformat() if snapshot else None,
            "window_start": window[0].isoformat() if window else None,
            "window_end": window[1].isoformat() if window else None,
            "products": len(rows),
            "with_traffic": sum(1 for r in rows if r["views"] > 0),
            "flagged": sum(1 for r in rows if r["flags"]),
            "gmv": _r(gmv),
            "impressions": impressions,
            "views": views,
            "orders": orders,
            "ctr": _r(ctr, 4) if ctr is not None else None,
            "conversion": _r(conv, 4) if conv is not None else None,
            "gmv_per_view": _r(gmv / views, 2) if views > 0 else None,
            "min_views": MIN_VIEWS,
            "min_impressions": MIN_IMPRESSIONS,
        },
        "mix": mix,
        "by_flag": by_flag,
        "products": rows,
        "history": history or [],
    }


async def product_funnel_report(
    session: AsyncSession, *, snapshot: date | None = None
) -> dict[str, Any]:
    """Carga la foto pedida (por defecto la más reciente) y arma el embudo. Solo lectura."""
    perf_t = TikTokShopProductPerformance
    if snapshot is None:
        snapshot = (
            await session.execute(select(func.max(perf_t.snapshot_date)))
        ).scalar()
    if snapshot is None:
        return build_product_funnel({}, [])

    perf = [
        {
            "product_id": r.product_id,
            "gmv": r.gmv,
            "orders": r.orders,
            "units_sold": r.units_sold,
            "impressions": r.impressions,
            "page_views": r.page_views,
            "gmv_video": r.gmv_video,
            "gmv_live": r.gmv_live,
            "gmv_product_card": r.gmv_product_card,
            "window": (r.window_start, r.window_end),
        }
        for r in (
            await session.execute(
                select(perf_t).where(perf_t.snapshot_date == snapshot)
            )
        ).scalars()
    ]
    window = perf[0]["window"] if perf else None

    ids = [p["product_id"] for p in perf]
    products = {
        r.product_id: {
            "title": r.title,
            "listing_quality_tier": r.listing_quality_tier,
            "status": r.status,
        }
        for r in (
            await session.execute(
                select(TikTokShopProduct).where(TikTokShopProduct.product_id.in_(ids))
            )
        ).scalars()
    }

    # Evolución del catálogo: una fila por foto (cada una es una ventana de 30 días, no días sueltos).
    hist_rows = (
        await session.execute(
            select(
                perf_t.snapshot_date,
                func.sum(perf_t.gmv),
                func.sum(perf_t.orders),
                func.sum(perf_t.impressions),
                func.sum(perf_t.page_views),
            )
            .group_by(perf_t.snapshot_date)
            .order_by(perf_t.snapshot_date.desc())
            .limit(HISTORY_DAYS)
        )
    ).all()
    history = []
    for day, gmv, orders, imp, views in reversed(hist_rows):
        ctr = _ratio(_f(views), _f(imp))
        conv = _ratio(_f(orders), _f(views))
        history.append(
            {
                "snapshot": day.isoformat(),
                "gmv": _r(_f(gmv)),
                "orders": int(_f(orders)),
                "impressions": int(_f(imp)),
                "views": int(_f(views)),
                "ctr": _r(ctr, 4) if ctr is not None else None,
                "conversion": _r(conv, 4) if conv is not None else None,
            }
        )

    return build_product_funnel(
        products, perf, history, snapshot=snapshot, window=window
    )
