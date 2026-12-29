"""Alertas: lo que requiere atención hoy, calculado al vuelo con los reportes que ya existen.

No se guardan: siempre reflejan el estado actual de los datos. Cada alerta trae una severidad
(critical | warning | info), una categoría y, cuando aplica, el canal y el SKU afectados.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import polars as pl
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate_alerts import affiliate_alerts
from app.anomalies import anomaly_alerts
from app.cost_review import GROUPS, cost_review
from app.gold import load_gold_frame
from app.inventory_simulator_deviation import deviation_alerts
from app.inventory_simulator_monitor import model_alerts
from app.label_coverage import label_coverage_alerts
from app.lang import DEFAULT_LANG, Lang, tr
from app.planner_alerts import planner_alerts
from app.platform_text import platform_error, publication_reasons, publication_status
from app.profit import summarize
from app.reports import (
    cashflow_report,
    inventory_report,
    logistics_report,
    returns_report,
    seller_performance_report,
)
from app.season_alerts import season_alerts
from app.sync_jobs import sync_status
from app.token_alerts import token_alerts

LOSS_MIN_UNITS = 3  # una pérdida con menos unidades vendidas es ruido
LOSS_CRITICAL = -50.0  # pérdida acumulada desde la que es crítica
RETURN_RATE_ALERT = 0.20
RETURN_MIN_UNITS = 2
MAX_PER_CATEGORY = 8
COST_LISTED = 6  # SKUs que se nombran en una alerta de costos
COST_GAP_CRITICAL_SALES = 500.0  # ventas sin costo desde las que la alerta es crítica
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def _money(value: float) -> str:
    return f"${value:,.2f}" if value >= 0 else f"-${abs(value):,.2f}"


def _alert(
    key: str,
    severity: str,
    category: str,
    title: str,
    detail: str,
    channel: str | None = None,
    sku: str | None = None,
) -> dict[str, Any]:
    return {
        "id": key,
        "severity": severity,
        "category": category,
        "title": title,
        "detail": detail,
        "channel": channel,
        "sku": sku,
    }


async def _profit_alerts(session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    df = await load_gold_frame(session, start=today - timedelta(days=30), end=today)
    if not df.height:
        return []
    names = df.group_by("sku").agg(pl.col("product_name").drop_nulls().first())
    rows = summarize(df, ["channel", "sku"]).join(names, on="sku", how="left").to_dicts()
    out: list[dict[str, Any]] = []

    losers = sorted(
        (r for r in rows if r["net_profit"] < 0 and r["units"] >= LOSS_MIN_UNITS),
        key=lambda r: r["net_profit"],
    )
    for r in losers[:MAX_PER_CATEGORY]:
        out.append(
            _alert(
                f"loss:{r['channel']}:{r['sku']}",
                "critical" if r["net_profit"] <= LOSS_CRITICAL else "warning",
                "profit",
                tr(lang, "{sku} pierde dinero en {channel}", sku=r["sku"], channel=r["channel"]),
                tr(
                    lang,
                    "{units} unidades en 30 días: utilidad {profit} ({unit} por unidad). Revisa precio, promoción y costos.",
                    units=r["units"],
                    profit=_money(r["net_profit"]),
                    unit=_money(r["unit_profit"] or 0),
                ),
                r["channel"],
                r["sku"],
            )
        )
    if len(losers) > MAX_PER_CATEGORY:
        rest = losers[MAX_PER_CATEGORY:]
        out.append(
            _alert(
                "loss:more",
                "warning",
                "profit",
                tr(lang, "{count} productos más pierden dinero", count=len(rest)),
                tr(
                    lang,
                    "Pérdida acumulada de {amount} en 30 días. Filtra Pareto ABC por utilidad para verlos todos.",
                    amount=_money(sum(r["net_profit"] for r in rest)),
                ),
            )
        )

    by_sku = summarize(df, ["sku"]).to_dicts()
    sold = [r for r in by_sku if r["units"] > 0 and r["gross_sales"] > 0]
    missing = [r for r in sold if r["cogs"] == 0]
    if missing:
        total = sum(r["gross_sales"] for r in sold)
        share = sum(r["gross_sales"] for r in missing) / total if total else 0
        out.append(
            _alert(
                "cogs:missing",
                "warning",
                "costs",
                tr(lang, "{count} productos vendidos sin costo", count=len(missing)),
                tr(
                    lang,
                    "Representan {share} de las ventas de 30 días; su utilidad aparece inflada. "
                    "Cárgalos en Costos (COGS) o importa el CSV.",
                    share=f"{share:.0%}",
                ),
            )
        )
    return out


def _listed(lang: Lang, items: list[str]) -> str:
    """Los primeros elementos separados por coma y, si hay más, cuántos faltan."""
    shown = ", ".join(items[:COST_LISTED])
    return shown + (tr(lang, " y {n} más", n=len(items) - COST_LISTED) if len(items) > COST_LISTED else "")


async def _cost_alerts(session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    """Costos por revisar (ver `cost_review`): productos sin costo con o sin fuente, variantes y desvíos."""
    review = await cost_review(session, today)
    out: list[dict[str, Any]] = []
    fillable, variant, no_source, drift = (review[g] for g in GROUPS)
    if fillable:
        out.append(
            _alert(
                "cost:fillable",
                "warning",
                "costs",
                tr(lang, "{count} productos sin costo se pueden llenar con recepciones", count=len(fillable)),
                tr(
                    lang,
                    "Ya hay recepciones de contenedor con su costo puesto en bodega: {skus}. "
                    "Aplica las recepciones en Costos para llenarlos.",
                    skus=_listed(lang, [r["sku"] for r in fillable]),
                ),
            )
        )
    if variant:
        out.append(
            _alert(
                "cost:variant",
                "warning",
                "costs",
                tr(lang, "{count} productos sin costo tienen una variante con costo", count=len(variant)),
                tr(
                    lang,
                    "Parecen el mismo producto: {pairs}. Unifica los SKU duplicados o carga el costo.",
                    pairs=_listed(lang, [f"{r['sku']} ← {r['from_sku']} ({_money(r['suggested'])})" for r in variant]),
                ),
            )
        )
    if no_source:
        sales = sum(r["sales"] for r in no_source)
        out.append(
            _alert(
                "cost:no_source",
                "critical" if sales >= COST_GAP_CRITICAL_SALES else "warning",
                "costs",
                tr(lang, "{count} productos vendidos sin costo ni fuente para obtenerlo", count=len(no_source)),
                tr(
                    lang,
                    "Vendieron {sales} en {days} días y no hay recepción ni variante con costo: {skus}. "
                    "Cárgalos en Costos (COGS).",
                    sales=_money(sales),
                    days=review["days"],
                    skus=_listed(lang, [r["sku"] for r in no_source]),
                ),
            )
        )
    if drift:
        out.append(
            _alert(
                "cost:drift",
                "info",
                "costs",
                tr(lang, "{count} productos con un costo distinto al de su última recepción", count=len(drift)),
                tr(
                    lang,
                    "Revisa si el costo cargado quedó desactualizado: {pairs}.",
                    pairs=_listed(
                        lang,
                        [
                            tr(
                                lang,
                                "{sku} (costo {current} frente a {received} en la recepción)",
                                sku=r["sku"],
                                current=_money(r["current"]),
                                received=_money(r["suggested"]),
                            )
                            for r in drift
                        ],
                    ),
                ),
            )
        )
    return out


async def _inventory_alerts(session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    inv = await inventory_report(session, today=today)
    rows = inv["rows"]
    out: list[dict[str, Any]] = []
    for r in [x for x in rows if x["status"] == "out_of_stock"][:MAX_PER_CATEGORY]:
        out.append(
            _alert(
                f"stock:out:{r['account']}:{r['sku']}",
                "critical",
                "inventory",
                tr(lang, "{sku} agotado y se estaba vendiendo", sku=r["sku"]),
                tr(
                    lang,
                    "{units} unidades en {days} días (~{daily} de ventas al día que se pierden sin existencias).",
                    units=r["units_sold"],
                    days=inv["days"],
                    daily=_money(r["sales"] / inv["days"]),
                ),
                r["channel"],
                r["sku"],
            )
        )
    for r in [x for x in rows if x["status"] == "low"][:MAX_PER_CATEGORY]:
        out.append(
            _alert(
                f"stock:low:{r['account']}:{r['sku']}",
                "warning",
                "inventory",
                tr(lang, "{sku} se agota en {days} días", sku=r["sku"], days=f"{r['days_of_cover']:.0f}"),
                tr(
                    lang,
                    "{available} unidades disponibles y se venden ~{daily} al día. Programa la reposición.",
                    available=r["avail_to_sell"],
                    daily=f"{r['daily_units']:.1f}",
                ),
                r["channel"],
                r["sku"],
            )
        )
    blocked = [x for x in rows if x["status"] == "unpublished" and (x["avail_to_sell"] or 0) > 0]
    for r in blocked[:MAX_PER_CATEGORY]:
        out.append(
            _alert(
                f"stock:blocked:{r['account']}:{r['sku']}",
                "warning",
                "inventory",
                tr(
                    lang,
                    "{sku} tiene {available} unidades pero no está publicado",
                    sku=r["sku"],
                    available=r["avail_to_sell"],
                ),
                tr(lang, "Estado {status}", status=publication_status(lang, r["published_status"]) or tr(lang, "desconocido"))
                + (f" ({publication_reasons(lang, r['unpublished_reasons'])})" if r["unpublished_reasons"] else "")
                + tr(lang, ". No se puede comprar hasta corregirlo en el Seller Center."),
                r["channel"],
                r["sku"],
            )
        )
    if len(blocked) > MAX_PER_CATEGORY:
        out.append(
            _alert(
                "stock:blocked:more",
                "warning",
                "inventory",
                tr(
                    lang,
                    "{count} publicaciones más bloqueadas con existencias",
                    count=len(blocked) - MAX_PER_CATEGORY,
                ),
                tr(lang, "Ábrelas en Inventario, filtro “Sin publicar”."),
            )
        )
    return out


async def _performance_alerts(session: AsyncSession, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    perf = await seller_performance_report(session)
    t = perf["targets"]
    out: list[dict[str, Any]] = []
    for acc in perf["accounts"]:
        w = next((x for x in acc["windows"] if x["window_days"] == 30), None)
        if not w:
            continue
        checks = (
            ("otd", "Entrega a tiempo", "min", 10.0),
            ("ots", "Envío a tiempo", "min", 5.0),
            ("vtr", "Guía de rastreo válida", "min", 5.0),
            ("cancellation_seller_fault", "Cancelaciones por tu culpa", "max", 2.0),
        )
        for key, label, kind, margin in checks:
            value, target = w.get(key), t.get(key)
            if value is None or target is None:
                continue
            bad = value < target if kind == "min" else value > target
            if not bad:
                continue
            gap = (target - value) if kind == "min" else (value - target)
            out.append(
                _alert(
                    f"perf:{acc['account']}:{key}",
                    "critical" if gap >= margin else "warning",
                    "performance",
                    tr(
                        lang,
                        "{label} en {value}% ({account})",
                        label=tr(lang, label),
                        value=f"{value:.1f}",
                        account=acc["account"],
                    ),
                    tr(
                        lang,
                        "Meta de referencia {target}%{bound}, ventana de 30 días. "
                        "Walmart puede limitar la cuenta si se mantiene.",
                        target=f"{target:.0f}",
                        bound=tr(lang, " o más" if kind == "min" else " como máximo"),
                    ),
                    acc["channel"],
                )
            )
    return out


async def _operations_alerts(session: AsyncSession, today: date, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ret = await returns_report(session, today - timedelta(days=90), today)
    risky = [
        p
        for p in ret["by_product"]
        if p["returned_units"] >= RETURN_MIN_UNITS and (p["return_rate"] or 0) >= RETURN_RATE_ALERT
    ]
    for p in sorted(risky, key=lambda p: p["return_rate"], reverse=True)[:MAX_PER_CATEGORY]:
        out.append(
            _alert(
                f"returns:{p['sku']}",
                "warning",
                "returns",
                tr(lang, "{sku} se devuelve mucho ({rate})", sku=p["sku"], rate=f"{p['return_rate']:.0%}"),
                tr(
                    lang,
                    "{returned} de {sold} unidades devueltas en 90 días ({refunded} reembolsados). "
                    "Revisa descripción, fotos y empaque.",
                    returned=p["returned_units"],
                    sold=p["units_sold"],
                    refunded=_money(p["returned_refund"]),
                ),
                sku=p["sku"],
            )
        )
    overdue = (await logistics_report(session, today - timedelta(days=30), today))["summary"]["overdue_now"]
    if overdue:
        out.append(
            _alert(
                "logistics:overdue",
                "critical",
                "logistics",
                tr(lang, "{count} órdenes por enviar ya pasaron su fecha límite", count=overdue),
                tr(lang, "La plataforma puede cancelarlas y penalizarte. Envíalas hoy."),
            )
        )
    failed = (await cashflow_report(session, today - timedelta(days=90), today))["summary"]["failed"]
    if failed:
        out.append(
            _alert(
                "cashflow:failed",
                "critical",
                "cashflow",
                tr(lang, "Pagos fallidos por {amount}", amount=_money(failed)),
                tr(lang, "La plataforma no pudo depositar. Revisa la cuenta bancaria en su panel de vendedor."),
            )
        )
    return out


async def _sync_alerts(session: AsyncSession, lang: Lang = DEFAULT_LANG) -> list[dict[str, Any]]:
    status = await sync_status(session)
    out: list[dict[str, Any]] = []
    for s in status["sources"]:
        if not s["configured"]:
            continue
        if s["status"] == "failed":
            out.append(
                _alert(
                    f"sync:failed:{s['source']}",
                    "critical",
                    "sync",
                    tr(lang, "La última sincronización de {source} falló", source=s["label"]),
                    (platform_error(lang, s["error"]) or tr(lang, "Sin detalle"))
                    + tr(lang, ". Los datos de esta fuente pueden estar desactualizados."),
                )
            )
        elif s["status"] is None or s["overdue"]:
            out.append(
                _alert(
                    f"sync:stale:{s['source']}",
                    "warning",
                    "sync",
                    tr(lang, "{source} no se sincroniza desde hace tiempo", source=s["label"])
                    if s["status"]
                    else tr(lang, "{source} nunca se ha sincronizado", source=s["label"]),
                    tr(lang, "Sincroniza desde Importar o revisa que la sincronización automática esté activa."),
                )
            )
    return out


async def build_alerts(
    session: AsyncSession, today: date | None = None, lang: Lang = DEFAULT_LANG
) -> dict[str, Any]:
    """Alertas de hoy; los títulos y detalles salen en `lang` (el resto de los campos no cambia)."""
    today = today or datetime.now(UTC).date()
    alerts: list[dict[str, Any]] = []
    for part in (
        await _sync_alerts(session, lang),
        await _profit_alerts(session, today, lang),
        await _cost_alerts(session, today, lang),
        await _inventory_alerts(session, today, lang),
        await _performance_alerts(session, lang),
        await _operations_alerts(session, today, lang),
        await label_coverage_alerts(session, today, lang),
        await planner_alerts(session, today, lang),
        token_alerts(lang=lang),
        await season_alerts(session, lang),
        await model_alerts(session, lang),
        await deviation_alerts(session, lang),
        await affiliate_alerts(session, lang),
        await anomaly_alerts(session, lang),
    ):
        alerts.extend(part)
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["category"], a["id"]))
    counts = {s: sum(1 for a in alerts if a["severity"] == s) for s in SEVERITY_ORDER}
    return {"generated_at": datetime.now(UTC), "counts": counts, "alerts": alerts}
