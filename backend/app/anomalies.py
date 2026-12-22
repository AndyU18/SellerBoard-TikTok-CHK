"""Detección de anomalías: días que se salen de lo normal en ventas, utilidad y razones de costo, por canal.

Para cada canal y métrica se compara cada día con el MISMO día de la semana de las últimas 6 semanas (un lunes se
compara con lunes): así el ritmo semanal no se confunde con una anomalía. La línea base es la mediana y la escala
sale de la desviación absoluta mediana (robusta a otros picos); un día es anómalo si se aleja `Z_FLAG` escalas Y el
cambio es material (relativo en importes y conteos, en puntos porcentuales en razones). Los días sin ventas dentro del
histórico del canal cuentan como cero: una caída a cero es justo lo que hay que ver.

Además: SKU cuyo costo unitario cambió, y canales cuyos datos no se han actualizado. Las temporadas (Black Friday)
aparecen como picos hacia arriba: son anomalías reales respecto a una semana normal, aunque esperadas.
Todo el cálculo es puro (recibe filas ya cargadas); solo el cargador toca la base. Solo lectura.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.lang import DEFAULT_LANG, Lang, tr
from app.models import GoldDailyProfit, Product

DEFAULT_DAYS: Final = 21
MAX_DAYS: Final = 90
BASELINE_WEEKS: Final = 6
MIN_BASELINE_POINTS: Final = 4
Z_FLAG: Final = 3.0
Z_CRITICAL: Final = 5.0
MIN_REL_CHANGE: Final = 0.30  # cambio relativo mínimo en importes y conteos
MIN_RATE_POINTS: Final = 0.05  # cambio mínimo en razones (5 puntos porcentuales)
MIN_GROSS_FOR_RATE: Final = 20.0  # con menos ventas ese día la razón no significa nada
STALE_DAYS: Final = 2
COST_DRIFT: Final = 0.15
COST_MIN_UNITS: Final = 10
COST_RECENT_DAYS: Final = 14
COST_BASE_DAYS: Final = 60
RECENT_ALERT_DAYS: Final = 3  # para alertas: solo desvíos de los últimos días del canal

# clave -> (tipo, polaridad: +1 si subir es bueno / -1 si subir es malo, base mínima para opinar, escala mínima)
METRICS: Final[dict[str, tuple[str, int, float, float]]] = {
    "sales": ("amount", 1, 50.0, 1.0),
    "orders": ("count", 1, 3.0, 0.5),
    "units": ("count", 1, 3.0, 0.5),
    "profit": ("amount", 1, 20.0, 1.0),
    "margin": ("rate", 1, 0.0, 0.01),
    "refund_rate": ("rate", -1, 0.0, 0.01),
    "fee_rate": ("rate", -1, 0.0, 0.01),
    "shipping_rate": ("rate", -1, 0.0, 0.01),
    "ad_rate": ("rate", -1, 0.0, 0.01),
    "cogs_rate": ("rate", -1, 0.0, 0.01),
}

METRIC_TEXT: Final[dict[str, str]] = {
    "sales": "las ventas",
    "orders": "las órdenes",
    "units": "las unidades",
    "profit": "la utilidad",
    "margin": "el margen",
    "refund_rate": "la tasa de reembolsos",
    "fee_rate": "la tasa de comisiones",
    "shipping_rate": "el costo de envío sobre ventas",
    "ad_rate": "el gasto en anuncios sobre ventas",
    "cogs_rate": "el costo del producto sobre ventas",
}


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def baseline_for(values: dict[date, float | None], day: date) -> list[float]:
    """Valores del mismo día de la semana en las `BASELINE_WEEKS` semanas anteriores (los que existan)."""
    out: list[float] = []
    for k in range(1, BASELINE_WEEKS + 1):
        v = values.get(day - timedelta(days=7 * k))
        if v is not None:
            out.append(v)
    return out


def judge(
    value: float, base: list[float], kind: str, floor: float, min_base: float
) -> dict[str, Any] | None:
    """Línea base y veredicto de un valor contra su base; `None` si no hay base suficiente."""
    if len(base) < MIN_BASELINE_POINTS:
        return None
    m = median(base)
    mad = median([abs(x - m) for x in base])
    scale = max(1.4826 * mad, 0.15 * abs(m), floor)
    z = (value - m) / scale
    if kind == "rate":
        material = abs(value - m) >= MIN_RATE_POINTS
    else:
        material = abs(m) >= min_base and abs(value - m) >= MIN_REL_CHANGE * abs(m)
    flagged = abs(z) >= Z_FLAG and material
    return {
        "expected": m,
        "low": m - Z_FLAG * scale,
        "high": m + Z_FLAG * scale,
        "z": z,
        "flagged": flagged,
        "severity": ("critical" if abs(z) >= Z_CRITICAL else "warning")
        if flagged
        else None,
    }


def detect_series(
    values: dict[date, float | None], window: list[date], metric: str
) -> list[dict[str, Any]]:
    """Un renglón por día de `window` con su valor, lo esperado, la banda y si es anómalo."""
    kind, polarity, min_base, floor = METRICS[metric]
    rows: list[dict[str, Any]] = []
    for day in window:
        value = values.get(day)
        if value is None:
            rows.append({"day": day.isoformat(), "value": None})
            continue
        verdict = judge(value, baseline_for(values, day), kind, floor, min_base)
        row: dict[str, Any] = {"day": day.isoformat(), "value": round(value, 4)}
        if verdict:
            direction = 1 if value > verdict["expected"] else -1
            row.update(
                {
                    "expected": round(verdict["expected"], 4),
                    "low": round(verdict["low"], 4),
                    "high": round(verdict["high"], 4),
                    "z": round(verdict["z"], 2),
                    "flagged": verdict["flagged"],
                    "severity": verdict["severity"],
                    "direction": "up" if direction > 0 else "down",
                    "good": direction * polarity > 0,
                }
            )
        rows.append(row)
    return rows


def daily_values(
    rows: list[dict[str, Any]], first: date, last: date
) -> dict[str, dict[date, float | None]]:
    """Series diarias por métrica de UN canal; los días sin fila dentro de [first, last] valen cero."""
    by_day: dict[date, dict[str, float]] = {}
    for r in rows:
        acc = by_day.setdefault(r["day"], defaultdict(float))
        for k in (
            "orders",
            "units",
            "gross",
            "fees",
            "shipping",
            "refunds",
            "ads",
            "cogs",
            "profit",
        ):
            acc[k] += r[k]
    out: dict[str, dict[date, float | None]] = {m: {} for m in METRICS}
    day = first
    while day <= last:
        d = by_day.get(day, {})
        gross = d.get("gross", 0.0)

        def ratio(x: float, g: float = gross) -> float | None:
            return x / g if g >= MIN_GROSS_FOR_RATE else None

        out["sales"][day] = gross
        out["orders"][day] = d.get("orders", 0.0)
        out["units"][day] = d.get("units", 0.0)
        out["profit"][day] = d.get("profit", 0.0)
        out["margin"][day] = ratio(d.get("profit", 0.0))
        out["refund_rate"][day] = ratio(d.get("refunds", 0.0))
        out["fee_rate"][day] = ratio(d.get("fees", 0.0))
        out["shipping_rate"][day] = ratio(d.get("shipping", 0.0))
        out["ad_rate"][day] = ratio(d.get("ads", 0.0))
        out["cogs_rate"][day] = ratio(d.get("cogs", 0.0))
        day += timedelta(days=1)
    return out


def cost_drift(rows: list[dict[str, Any]], last: date) -> list[dict[str, Any]]:
    """SKU cuyo costo unitario reciente se aleja del anterior (`rows`: sku, day, units, cogs)."""
    recent_from = last - timedelta(days=COST_RECENT_DAYS - 1)
    base_from = recent_from - timedelta(days=COST_BASE_DAYS)
    acc: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if r["day"] > last or r["day"] < base_from:
            continue
        side = "now" if r["day"] >= recent_from else "before"
        acc[r["sku"]][f"{side}_units"] += r["units"]
        acc[r["sku"]][f"{side}_cogs"] += r["cogs"]
    out: list[dict[str, Any]] = []
    for sku, a in acc.items():
        if a["now_units"] < COST_MIN_UNITS or a["before_units"] < COST_MIN_UNITS:
            continue
        now, before = (
            a["now_cogs"] / a["now_units"],
            a["before_cogs"] / a["before_units"],
        )
        if before <= 0 or now <= 0:
            continue  # sin costo cargado no hay "cambio" que medir (eso lo cubre Calidad de datos)
        change = now / before - 1
        if abs(change) >= COST_DRIFT:
            out.append(
                {
                    "sku": sku,
                    "before": round(before, 2),
                    "now": round(now, 2),
                    "change": round(change, 4),
                    "units": round(a["now_units"]),
                }
            )
    out.sort(key=lambda r: -abs(r["change"]))
    return out


def build_report(
    rows: list[dict[str, Any]],
    sku_rows: list[dict[str, Any]],
    today: date,
    days: int = DEFAULT_DAYS,
) -> dict[str, Any]:
    """Informe completo a partir de filas ya cargadas (puro)."""
    channels = sorted({r["channel"] for r in rows})
    out_channels: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    for channel in channels:
        mine = [r for r in rows if r["channel"] == channel]
        first, last = min(r["day"] for r in mine), max(r["day"] for r in mine)
        end = min(last, today - timedelta(days=1))  # el día de hoy está incompleto: no se juzga
        window = [end - timedelta(days=i) for i in range(days - 1, -1, -1)]
        window = [d for d in window if d >= first]
        values = daily_values(mine, first, last)
        series: dict[str, list[dict[str, Any]]] = {}
        for metric in METRICS:
            detected = detect_series(values[metric], window, metric)
            series[metric] = detected
            anomalies.extend(
                {"channel": channel, "metric": metric, **row}
                for row in detected
                if row.get("flagged")
            )
        out_channels.append(
            {
                "channel": channel,
                "first_day": first.isoformat(),
                "last_day": last.isoformat(),
                "stale_days": max((today - last).days, 0),
                "series": series,
            }
        )
    anomalies.sort(key=lambda a: (a["day"], abs(a["z"])), reverse=True)
    last_global = max(
        (date.fromisoformat(c["last_day"]) for c in out_channels), default=today
    )
    drift = cost_drift(sku_rows, last_global)
    return {
        "today": today.isoformat(),
        "days": days,
        "channels": out_channels,
        "anomalies": anomalies,
        "cost_drift": drift,
        "summary": {
            "anomalies": len(anomalies),
            "critical": sum(1 for a in anomalies if a["severity"] == "critical"),
            "bad": sum(1 for a in anomalies if not a["good"]),
            "stale_channels": [
                c["channel"] for c in out_channels if c["stale_days"] >= STALE_DAYS
            ],
            "cost_drift": len(drift),
        },
    }


def _fmt(metric: str, value: float) -> str:
    kind = METRICS[metric][0]
    if kind == "rate":
        return f"{value * 100:.1f} %"
    if kind == "amount":
        return f"${value:,.0f}"
    return f"{value:,.0f}"


def anomaly_alerts_from(
    report: dict[str, Any], lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Alertas: desvíos MALOS de los últimos días de cada canal, datos sin actualizar y costos que cambiaron."""
    out: list[dict[str, Any]] = []
    for c in report["channels"]:
        last = date.fromisoformat(c["last_day"])
        recent = [
            a
            for a in report["anomalies"]
            if a["channel"] == c["channel"]
            and not a["good"]
            and (last - date.fromisoformat(a["day"])).days < RECENT_ALERT_DAYS
        ]
        for a in recent[:5]:
            out.append(
                {
                    "id": f"anomaly:{a['channel']}:{a['metric']}:{a['day']}",
                    "severity": a["severity"] or "warning",
                    "category": "profit",
                    "title": tr(
                        lang,
                        "Desvío inusual en {metric} ({channel})",
                        metric=tr(lang, METRIC_TEXT[a["metric"]]),
                        channel=a["channel"],
                    ),
                    "detail": tr(
                        lang,
                        "El {day} fue {value} y lo normal para ese día de la semana es {expected}.",
                        day=a["day"],
                        value=_fmt(a["metric"], a["value"]),
                        expected=_fmt(a["metric"], a["expected"]),
                    ),
                    "channel": a["channel"],
                    "sku": None,
                }
            )
        if c["stale_days"] >= STALE_DAYS:
            out.append(
                {
                    "id": f"anomaly:stale:{c['channel']}",
                    "severity": "warning",
                    "category": "profit",
                    "title": tr(
                        lang, "Datos sin actualizar ({channel})", channel=c["channel"]
                    ),
                    "detail": tr(
                        lang,
                        "El último día con datos de utilidad es {day} (hace {days} días).",
                        day=c["last_day"],
                        days=c["stale_days"],
                    ),
                    "channel": c["channel"],
                    "sku": None,
                }
            )
    for d in report["cost_drift"][:3]:
        out.append(
            {
                "id": f"anomaly:cost:{d['sku']}",
                "severity": "warning",
                "category": "profit",
                "title": tr(lang, "El costo unitario de {sku} cambió", sku=d["sku"]),
                "detail": tr(
                    lang,
                    "Pasó de ${before} a ${now} por unidad ({pct}) en los últimos 14 días.",
                    before=f"{d['before']:.2f}",
                    now=f"{d['now']:.2f}",
                    pct=f"{d['change'] * 100:+.0f} %",
                ),
                "channel": None,
                "sku": d["sku"],
            }
        )
    return out


async def _load(
    session: AsyncSession, start: date
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    totals = await session.execute(
        select(
            GoldDailyProfit.profit_date,
            GoldDailyProfit.channel_code,
            func.sum(GoldDailyProfit.orders),
            func.sum(GoldDailyProfit.units),
            func.sum(GoldDailyProfit.gross_sales),
            func.sum(GoldDailyProfit.platform_fees),
            func.sum(GoldDailyProfit.shipping_cost),
            func.sum(GoldDailyProfit.refund_amount),
            func.sum(GoldDailyProfit.ad_spend),
            func.sum(GoldDailyProfit.cogs),
            func.sum(GoldDailyProfit.net_profit),
        )
        .where(GoldDailyProfit.profit_date >= start)
        .group_by(GoldDailyProfit.profit_date, GoldDailyProfit.channel_code)
    )
    rows = [
        {
            "day": d,
            "channel": ch,
            "orders": _f(o),
            "units": _f(u),
            "gross": _f(g),
            "fees": _f(fe),
            "shipping": _f(sh),
            "refunds": _f(rf),
            "ads": _f(ad),
            "cogs": _f(cg),
            "profit": _f(p),
        }
        for d, ch, o, u, g, fe, sh, rf, ad, cg, p in totals.all()
    ]
    per_sku = await session.execute(
        select(
            Product.sku,
            GoldDailyProfit.profit_date,
            func.sum(GoldDailyProfit.units),
            func.sum(GoldDailyProfit.cogs),
        )
        .join(Product, GoldDailyProfit.product_id == Product.id)
        .where(GoldDailyProfit.profit_date >= start)
        .group_by(Product.sku, GoldDailyProfit.profit_date)
    )
    sku_rows = [
        {"sku": s, "day": d, "units": _f(u), "cogs": _f(c)}
        for s, d, u, c in per_sku.all()
    ]
    return rows, sku_rows


async def anomalies_report(
    session: AsyncSession, *, days: int = DEFAULT_DAYS, today: date | None = None
) -> dict[str, Any]:
    """Anomalías de los últimos `days` días de cada canal (con 6 semanas de línea base antes de la ventana)."""
    today = today or datetime.now(UTC).date()
    start = today - timedelta(
        days=days + 7 * BASELINE_WEEKS + COST_BASE_DAYS + COST_RECENT_DAYS
    )
    rows, sku_rows = await _load(session, start)
    return build_report(rows, sku_rows, today, days)


async def anomaly_alerts(
    session: AsyncSession, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    return anomaly_alerts_from(await anomalies_report(session), lang)
