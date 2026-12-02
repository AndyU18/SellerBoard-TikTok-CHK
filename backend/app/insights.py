"""Lógica del motor de comparación de rentabilidad (la API vive en insights_api.py).

Toma el DataFrame de la capa oro (una fila por día, canal, cuenta y SKU), lo agrupa en cubos de tiempo
(día / semana / mes / trimestre) y lo compara con otro período resuelto por `time_intel`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import polars as pl

from app import time_intel as ti
from app.profit import overall, summarize

METRICS = (
    "units", "gross_sales", "promo", "platform_fees", "shipping_cost", "refund_amount",
    "ad_spend", "cogs", "allocated_expenses", "net_profit",
)
RATIOS = ("unit_profit", "margin", "roi", "tacos")
# Métricas sobre las que se proyecta el cierre del período abierto y se calculan variaciones.
HEADLINE = ("gross_sales", "units", "net_profit", "ad_spend", "refund_amount")


def parse_list(raw: str | None) -> list[str] | None:
    """'A, B,,C' -> ['A', 'B', 'C'] (None si no queda nada)."""
    items = [p.strip() for p in (raw or "").split(",") if p.strip()]
    return items or None


def add_period(df: pl.DataFrame, granularity: ti.Granularity) -> pl.DataFrame:
    """Agrega la columna `period` (primer día del cubo; semanas de lunes a domingo, trimestres naturales)."""
    d = pl.col("date")
    if granularity == "day":
        expr = d
    elif granularity == "week":
        expr = d.dt.truncate("1w")
    elif granularity == "month":
        expr = d.dt.truncate("1mo")
    else:
        expr = pl.date(d.dt.year(), (d.dt.month() - 1) // 3 * 3 + 1, 1)
    return df.with_columns(expr.alias("period"))


def _zero_row() -> dict[str, Any]:
    return {**{m: 0 for m in METRICS}, **{r: None for r in RATIOS}}


def clip(df: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    return df.filter((pl.col("date") >= start) & (pl.col("date") <= end))


def series(df: pl.DataFrame, start: date, end: date, granularity: ti.Granularity) -> list[dict[str, Any]]:
    """Un punto por cubo del rango, también los vacíos (con ceros), en orden cronológico."""
    window = clip(df, start, end)
    by_period: dict[date, dict[str, Any]] = {}
    if window.height:
        for row in summarize(add_period(window, granularity), ["period"]).to_dicts():
            by_period[row.pop("period")] = row
    return [{"period": b.isoformat(), **by_period.get(b, _zero_row())} for b in ti.buckets(start, end, granularity)]


def totals(df: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    window = clip(df, start, end)
    return (overall(window) if window.height else None) or _zero_row()


def per_day(row: dict[str, Any], days: int) -> dict[str, float]:
    """Promedio diario de los montos (para períodos de distinta duración)."""
    return {m: round(float(row.get(m) or 0) / days, 2) for m in METRICS} if days else {}


def rolling_series(df: pl.DataFrame, start: date, end: date, window: int) -> list[dict[str, Any]]:
    """Media móvil diaria de ventas y utilidad sobre el rango actual, usando los días previos como arranque."""
    lead = start - timedelta(days=window - 1)
    days = ti.buckets(lead, end, "day")
    daily = {r["period"]: r for r in series(df, lead, end, "day")}
    out: dict[str, list[float | None]] = {}
    for metric in ("gross_sales", "net_profit"):
        out[metric] = ti.rolling_average([float(daily[d.isoformat()][metric] or 0) for d in days], window)
    return [
        {"period": d.isoformat(), "gross_sales": out["gross_sales"][i], "net_profit": out["net_profit"][i]}
        for i, d in enumerate(days)
        if d >= start
    ]


def build_comparison(
    df: pl.DataFrame,
    resolved: ti.Resolved,
    granularity: ti.Granularity,
    rolling: int | None = None,
) -> dict[str, Any]:
    cur = totals(df, resolved.start, resolved.end)
    out: dict[str, Any] = {
        "granularity": granularity,
        "auto_granularity": ti.auto_granularity(resolved.start, resolved.end),
        "mode": resolved.mode,
        "note": resolved.note,
        "open_period": resolved.open_period,
        "normalized": resolved.normalized,
        "current": {
            "start": resolved.start.isoformat(), "end": resolved.end.isoformat(), "days": resolved.days,
            "totals": cur, "series": series(df, resolved.start, resolved.end, granularity),
        },
        "comparison": None,
        "deltas": {},
        "per_day": None,
        "run_rate": None,
        "rolling": None,
    }
    if resolved.cmp_start and resolved.cmp_end:
        prev = totals(df, resolved.cmp_start, resolved.cmp_end)
        out["comparison"] = {
            "start": resolved.cmp_start.isoformat(), "end": resolved.cmp_end.isoformat(),
            "days": resolved.cmp_days, "totals": prev,
            "series": series(df, resolved.cmp_start, resolved.cmp_end, granularity),
        }
        if resolved.normalized:
            # Duran distinto: las variaciones se calculan sobre promedios diarios, no sobre totales.
            cur_pd, prev_pd = per_day(cur, resolved.days), per_day(prev, resolved.cmp_days or 0)
            out["per_day"] = {"current": cur_pd, "comparison": prev_pd}
            out["deltas"] = {m: ti.pct_change(cur_pd.get(m, 0), prev_pd.get(m)) for m in HEADLINE}
        else:
            out["deltas"] = {m: ti.pct_change(float(cur[m] or 0), float(prev[m] or 0)) for m in HEADLINE}
    if resolved.open_period:
        projected = {
            m: ti.run_rate(float(cur[m] or 0), resolved.days, resolved.full_days)
            for m in ("gross_sales", "units", "net_profit")
        }
        out["run_rate"] = {
            "elapsed_days": resolved.days,
            "period_days": resolved.full_days,
            "end": resolved.full_end.isoformat(),
            **projected,
        }
    if rolling:
        out["rolling"] = {"window": rolling, "series": rolling_series(df, resolved.start, resolved.end, rolling)}
    return out
