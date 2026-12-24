"""Confianza en las cifras: qué tan completo y fresco está el dato detrás de cada KPI, para el rango y filtros activos.

`data_quality.py` revisa la base entera; aquí se califica CADA INDICADOR del encabezado según lo que se está viendo.
Se usa la misma capa oro y los mismos filtros que los KPI (`load_gold_frame`), así la insignia habla de la cifra exacta.

Problemas que se detectan (código -> qué cifras afecta):

* `stale`         datos atrasados: el canal no tiene datos hasta el final del rango          -> todas
* `gaps`          días sin datos DENTRO del rango (huecos de sincronización)                 -> todas
* `today_partial` el rango incluye hoy, que aún está incompleto                              -> todas
* `missing_cost`  unidades vendidas de SKU sin costo (COGS = 0): la utilidad sale inflada    -> COGS, contribución, ganancia
* `zero_fees`     ventas sin comisión registrada: las tarifas salen subestimadas            -> tarifas, contribución, ganancia
* `ads_missing`   un canal que invierte en publicidad vende pero no tiene gasto registrado          -> publicidad, contribución, ganancia
* `refunds_open`  el rango toca los últimos días, donde aún pueden llegar reembolsos        -> reembolsos, contribución, ganancia

El cálculo es puro (`assess`); el cargador solo lee. Los textos los arma el cliente con códigos y cifras.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.gold import UNASSIGNED_SKU, load_gold_frame
from app.models import Channel, GoldDailyProfit

STALE_WARN: Final = 2  # días de atraso para avisar
STALE_DANGER: Final = 5
GAPS_DANGER_SHARE: Final = (
    0.2  # parte de los días esperados sin datos para marcarlo grave
)
COST_WARN_SHARE: Final = 0.02  # parte de las unidades sin costo
COST_DANGER_SHARE: Final = 0.2
FEES_WARN_SHARE: Final = 0.1  # parte de las ventas sin comisión
FEES_DANGER_SHARE: Final = 0.4
SPARSE_COVERAGE: Final = 0.7  # un canal con datos en menos de esta parte de sus días vende de forma esporádica: un día sin ventas no es un hueco
# Fuente que trae las órdenes de cada canal: si se leyó hace poco, los días sin ventas son días sin ventas, no datos atrasados.
CHANNEL_SOURCE: Final = {"tiktok_shop": "tiktok_shop", "walmart": "walmart", "amazon": "amazon_sales"}
# Canales donde se sabe que hay publicidad (GMV Max): con ventas y gasto cero, el gasto no está llegando.
ADS_CHANNELS: Final = ("tiktok_shop",)
REFUND_OPEN_DAYS: Final = 14
TOP_SKUS: Final = 8
MAX_GAP_DAYS: Final = 10

LEVEL_ORDER: Final = {"ok": 0, "info": 1, "warning": 2, "danger": 3}

# KPI -> problemas que le afectan
BASE: Final = ("stale", "gaps", "today_partial")
KPI_ISSUES: Final[dict[str, tuple[str, ...]]] = {
    "net_sales": BASE,
    "units": BASE,
    "refunds": (*BASE, "refunds_open"),
    "ads": (*BASE, "ads_missing"),
    "net_profit": (*BASE, "missing_cost", "zero_fees", "ads_missing", "refunds_open"),
    "shipping": BASE,
    "fees": (*BASE, "zero_fees"),
    "cogs": (*BASE, "missing_cost"),
    "contribution": (*BASE, "missing_cost", "zero_fees", "ads_missing", "refunds_open"),
}


def _worse(a: str, b: str) -> str:
    return a if LEVEL_ORDER[a] >= LEVEL_ORDER[b] else b


def _share_level(share: float, warn: float, danger: float) -> str:
    return "danger" if share >= danger else "warning" if share >= warn else "ok"


def effective_end(end: date, today: date) -> date:
    """Último día que debería tener datos completos: ayer (hoy está incompleto)."""
    return min(end, today - timedelta(days=1))


def channel_freshness(
    rows: list[dict[str, Any]],
    last_days: dict[str, date],
    start: date,
    end: date,
    today: date,
    synced: dict[str, date] | None = None,
) -> list[dict[str, Any]]:
    """Por canal: último día con datos, atraso contra el fin esperado y huecos dentro del rango.

    `synced` = día de la última lectura exitosa de cada canal: esa lectura cubre hasta el día anterior, así que un canal
    leído hoy no está atrasado aunque no haya vendido en los últimos días.
    """
    expected_end = effective_end(end, today)
    present: dict[str, set[date]] = defaultdict(set)
    for r in rows:
        present[r["channel"]].add(r["date"])
    out: list[dict[str, Any]] = []
    for channel in sorted(set(last_days) | set(present)):
        last = last_days.get(channel)
        read = synced.get(channel) if synced else None
        covered = max(last, read - timedelta(days=1)) if last and read else last
        stale = max((expected_end - covered).days, 0) if covered else None
        # los huecos solo se miden entre el primer y el último día con datos del canal dentro del rango
        days = sorted(d for d in present[channel] if start <= d <= expected_end)
        gaps: list[date] = []
        if days:
            span = (days[-1] - days[0]).days + 1
            have = set(days)
            gaps = [
                days[0] + timedelta(days=i)
                for i in range(span)
                if days[0] + timedelta(days=i) not in have
            ]
        out.append(
            {
                "channel": channel,
                "last_day": last.isoformat() if last else None,
                "stale_days": stale,
                "days_with_data": len(days),
                "gap_days": len(gaps),
                "gaps": [g.isoformat() for g in gaps[:MAX_GAP_DAYS]],
                "span_days": ((days[-1] - days[0]).days + 1) if days else 0,
                "sparse": bool(days) and len(days) / ((days[-1] - days[0]).days + 1) < SPARSE_COVERAGE,
            }
        )
    return out


def detect_issues(
    rows: list[dict[str, Any]],
    last_days: dict[str, date],
    start: date,
    end: date,
    today: date,
    synced: dict[str, date] | None = None,
) -> list[dict[str, Any]]:
    """Lista de problemas con su nivel y cifras (sin texto)."""
    issues: list[dict[str, Any]] = []
    fresh = channel_freshness(rows, last_days, start, end, today, synced)

    stale = [c for c in fresh if (c["stale_days"] or 0) >= STALE_WARN]
    if stale:
        worst = max(c["stale_days"] for c in stale)
        issues.append(
            {
                "code": "stale",
                "level": "danger" if worst >= STALE_DANGER else "warning",
                "channels": [
                    {
                        "channel": c["channel"],
                        "last_day": c["last_day"],
                        "days": c["stale_days"],
                    }
                    for c in stale
                ],
            }
        )
    gappy = [c for c in fresh if c["gap_days"] and not c["sparse"]]
    if gappy:
        share = max(c["gap_days"] / c["span_days"] for c in gappy if c["span_days"])
        issues.append(
            {
                "code": "gaps",
                "level": "danger" if share >= GAPS_DANGER_SHARE else "warning",
                "channels": [
                    {"channel": c["channel"], "days": c["gap_days"], "dates": c["gaps"]}
                    for c in gappy
                ],
            }
        )
    if start <= today <= end:
        issues.append(
            {"code": "today_partial", "level": "info", "day": today.isoformat()}
        )

    units = sum(r["units"] for r in rows if r["sku"] != UNASSIGNED_SKU)
    no_cost: dict[str, dict[str, float]] = defaultdict(
        lambda: {"units": 0.0, "sales": 0.0}
    )
    for r in rows:
        if r["sku"] != UNASSIGNED_SKU and r["units"] > 0 and not r["cogs"]:
            no_cost[r["sku"]]["units"] += r["units"]
            no_cost[r["sku"]]["sales"] += r["gross_sales"]
    if no_cost and units:
        missing_units = sum(v["units"] for v in no_cost.values())
        share = missing_units / units
        level = _share_level(share, COST_WARN_SHARE, COST_DANGER_SHARE)
        if level != "ok":
            top = sorted(no_cost.items(), key=lambda kv: -kv[1]["sales"])[:TOP_SKUS]
            issues.append(
                {
                    "code": "missing_cost",
                    "level": level,
                    "share": round(share, 4),
                    "units": round(missing_units),
                    "sales": round(sum(v["sales"] for v in no_cost.values()), 2),
                    "skus": [
                        {
                            "sku": s,
                            "units": round(v["units"]),
                            "sales": round(v["sales"], 2),
                        }
                        for s, v in top
                    ],
                    "sku_count": len(no_cost),
                }
            )

    sales = sum(r["gross_sales"] for r in rows if r["gross_sales"] > 0)
    no_fee = sum(
        r["gross_sales"]
        for r in rows
        if r["gross_sales"] > 0 and not r["platform_fees"]
    )
    if sales > 0:
        share = no_fee / sales
        level = _share_level(share, FEES_WARN_SHARE, FEES_DANGER_SHARE)
        if level != "ok":
            by_channel: dict[str, float] = defaultdict(float)
            for r in rows:
                if r["gross_sales"] > 0 and not r["platform_fees"]:
                    by_channel[r["channel"]] += r["gross_sales"]
            issues.append(
                {
                    "code": "zero_fees",
                    "level": level,
                    "share": round(share, 4),
                    "sales": round(no_fee, 2),
                    "channels": [
                        {"channel": c, "sales": round(v, 2)}
                        for c, v in sorted(by_channel.items(), key=lambda kv: -kv[1])
                    ],
                }
            )

    no_ads = [
        ch
        for ch in ADS_CHANNELS
        if any(r["channel"] == ch and r["gross_sales"] > 0 for r in rows)
        and not any(r["channel"] == ch and r.get("ad_spend") for r in rows)
    ]
    if no_ads:
        issues.append({"code": "ads_missing", "level": "warning", "channels": no_ads})

    if end >= today - timedelta(days=REFUND_OPEN_DAYS) and start <= today:
        issues.append(
            {"code": "refunds_open", "level": "info", "days": REFUND_OPEN_DAYS}
        )
    return issues


def kpi_levels(issues: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Nivel y problemas que afectan a cada KPI."""
    by_code = {i["code"]: i for i in issues}
    out: dict[str, dict[str, Any]] = {}
    for kpi, codes in KPI_ISSUES.items():
        hit = [c for c in codes if c in by_code]
        level = "ok"
        for c in hit:
            level = _worse(level, by_code[c]["level"])
        out[kpi] = {"level": level, "issues": hit}
    return out


def assess(
    rows: list[dict[str, Any]],
    last_days: dict[str, date],
    start: date,
    end: date,
    today: date,
    synced: dict[str, date] | None = None,
) -> dict[str, Any]:
    """Informe completo (puro)."""
    issues = detect_issues(rows, last_days, start, end, today, synced)
    kpis = kpi_levels(issues)
    levels = [k["level"] for k in kpis.values()]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "today": today.isoformat(),
        "kpis": kpis,
        "issues": issues,
        "channels": channel_freshness(rows, last_days, start, end, today, synced),
        "summary": {
            "level": max(levels, key=lambda lv: LEVEL_ORDER[lv], default="ok"),
            "kpis_affected": sum(lv != "ok" for lv in levels),
            "kpis_total": len(levels),
            "danger": sum(lv == "danger" for lv in levels),
            "warning": sum(lv == "warning" for lv in levels),
            "info": sum(lv == "info" for lv in levels),
        },
    }


async def _last_days(session: AsyncSession, channel: Channel | None) -> dict[str, date]:
    q = select(
        GoldDailyProfit.channel_code, func.max(GoldDailyProfit.profit_date)
    ).group_by(GoldDailyProfit.channel_code)
    if channel:
        q = q.where(GoldDailyProfit.channel_code == channel.value)
    return {c: d for c, d in (await session.execute(q)).all() if d}


async def _synced_days(session: AsyncSession) -> dict[str, date]:
    """Día de la última lectura exitosa de la fuente de órdenes de cada canal."""
    from app.sync_jobs import (
        last_success,  # import tardío: sync_jobs arrastra a todos los conectores
    )

    done = await last_success(session)
    return {ch: done[src].date() for ch, src in CHANNEL_SOURCE.items() if src in done}


async def data_trust_report(
    session: AsyncSession,
    *,
    start: date,
    end: date,
    channel: Channel | None = None,
    account: str | None = None,
    skus: list[str] | None = None,
    family: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Confianza de las cifras del rango `start`..`end` con los mismos filtros que los KPI (solo lectura)."""
    today = today or datetime.now(UTC).date()
    df = await load_gold_frame(
        session,
        start=start,
        end=end,
        channel=channel,
        account=account,
        skus=skus,
        family=family,
    )
    return assess(df.to_dicts(), await _last_days(session, channel), start, end, today, await _synced_days(session))
