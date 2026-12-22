"""Vigilancia del simulador: backtest semanal comparado con el anterior y confiabilidad por producto.

Piezas puras (sin base de datos) para probarlas con datos a mano:
- `snapshot`: resume un backtest en pocas cifras (lo que se guarda en `ops.sync_run.stats`).
- `compare`: contrasta dos resúmenes y devuelve códigos de aviso (el texto lo arman las alertas / el cliente).
- `reliability_for`: puntaje 0-100 y motivos de un producto a partir de los avisos de su calibración y, si existe, de cómo
  le fue en el último backtest.
El acceso a datos (`reliability_report`, `latest_snapshots`) queda abajo, sin tabla nueva: el resumen vive en `sync_run`.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    build_calibration,
    load_history,
    params_to_sim,
    sku_list,
    warnings_for,
)
from app.inventory_simulator_backtest import (
    BIAS_TOLERANCE,
    COVERAGE_TOLERANCE,
    MIN_SKUS_FOR_STATS,
    NOMINAL_COVERAGE,
)
from app.lang import DEFAULT_LANG, Lang, tr
from app.models import SyncRun

JOB: Final = "sim_backtest"
CATEGORY: Final = "inventory"
WEEKLY_SIMS: Final = (
    1000  # menos simulaciones que el panel: es un chequeo de rutina, no el informe
)
COVERAGE_DROP: Final = (
    0.10  # caída de cobertura entre corridas que ya es un empeoramiento
)
WAPE_RISE: Final = (
    0.20  # el error relativo sube más de esto (en proporción) entre corridas
)
RELIABILITY_SKUS: Final = 25
HIGH_LEVEL: Final = 75
MEDIUM_LEVEL: Final = 50
MISSED_BAND_PENALTY: Final = 20

# Cuánto resta cada aviso de calibración al puntaje (los que no están no restan: solo informan).
PENALTY: Final[dict[str, int]] = {
    "few_years": 15,
    "thin_history": 30,
    "family_economics": 10,
    "no_cost": 15,
    "cost_partial": 8,
    "no_ads_history": 5,
    "ads_prior": 5,
    "elasticity_prior": 5,
    "lost_demand": 10,
    "growth_high": 15,
}


def snapshot(report: dict[str, Any]) -> dict[str, Any] | None:
    """Resumen compacto del backtest del año más reciente; `None` si no hubo con qué evaluar."""
    holdouts = report.get("holdouts") or []
    if not holdouts:
        return None
    last = holdouts[-1]
    summary = last.get("summary") or {}
    if summary.get("coverage_80") is None:
        return None
    return {
        "year": last["year"],
        "n": summary["n"],
        "coverage_80": summary["coverage_80"],
        "bias": summary.get("bias"),
        "wape": summary.get("wape"),
        "by_sku": {
            s["scope"]: {
                "in_band": bool(s["in_band"]),
                "ratio": round(s["ratio"], 3) if s.get("ratio") is not None else None,
            }
            for s in last.get("skus", [])
        },
    }


def compare(prev: dict[str, Any] | None, cur: dict[str, Any]) -> list[dict[str, Any]]:
    """Avisos si el modelo empeoró frente a la corrida anterior o se salió de su rango esperado (códigos + cifras)."""
    out: list[dict[str, Any]] = []
    if cur["n"] < MIN_SKUS_FOR_STATS:
        return out  # con tan pocos productos los porcentajes bailan: no se avisa
    cov = cur["coverage_80"]
    if cov < NOMINAL_COVERAGE - COVERAGE_TOLERANCE:
        out.append({"code": "overconfident", "coverage": cov})
    elif cov > NOMINAL_COVERAGE + COVERAGE_TOLERANCE:
        out.append({"code": "underconfident", "coverage": cov})
    bias = cur.get("bias")
    if bias is not None and abs(bias) > BIAS_TOLERANCE:
        out.append({"code": "biased", "bias": bias})
    if prev is None or prev["year"] != cur["year"] or prev["n"] < MIN_SKUS_FOR_STATS:
        return out
    if prev["coverage_80"] - cov >= COVERAGE_DROP:
        out.append(
            {"code": "coverage_dropped", "before": prev["coverage_80"], "now": cov}
        )
    if (
        prev.get("wape")
        and cur.get("wape")
        and cur["wape"] > prev["wape"] * (1 + WAPE_RISE)
    ):
        out.append({"code": "error_rose", "before": prev["wape"], "now": cur["wape"]})
    return out


def reliability_for(
    warnings: list[dict[str, Any]], backtest: dict[str, Any] | None
) -> dict[str, Any]:
    """Puntaje 0-100, nivel y motivos (códigos) de un producto.

    `backtest` es la entrada del producto en el último backtest (`in_band`, `ratio`) o `None` si no estuvo en él."""
    score = 100
    reasons: list[dict[str, Any]] = []
    for w in warnings:
        score -= PENALTY.get(w["code"], 0)
        if w["code"] in PENALTY or w["code"] == "partial_season":
            reasons.append(w)
    if backtest is not None and not backtest["in_band"]:
        score -= MISSED_BAND_PENALTY
        reasons.append({"code": "missed_band", "ratio": backtest.get("ratio")})
    score = max(0, score)
    level = (
        "high" if score >= HIGH_LEVEL else "medium" if score >= MEDIUM_LEVEL else "low"
    )
    return {
        "score": score,
        "level": level,
        "reasons": reasons,
        "backtest": backtest,
    }


def model_alerts_from(
    findings: list[dict[str, Any]], snap: dict[str, Any], lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Una alerta de categoría `inventory` si el último backtest semanal marcó algo (nada si todo va bien)."""
    lines: list[str] = []
    for f in findings:
        code = f["code"]
        if code == "overconfident":
            lines.append(
                tr(
                    lang,
                    "el rango de 10 % a 90 % contuvo lo real solo en {pct} de los productos (esperado 80 %)",
                    pct=f"{f['coverage'] * 100:.0f} %",
                )
            )
        elif code == "underconfident":
            lines.append(
                tr(
                    lang,
                    "el rango de 10 % a 90 % contuvo lo real en {pct} de los productos: el rango sobra",
                    pct=f"{f['coverage'] * 100:.0f} %",
                )
            )
        elif code == "biased":
            lines.append(
                tr(
                    lang,
                    "el modelo tiene un sesgo de {pct} frente a lo vendido",
                    pct=f"{f['bias'] * 100:+.0f} %",
                )
            )
        elif code == "coverage_dropped":
            lines.append(
                tr(
                    lang,
                    "la cobertura bajó de {before} a {now} desde la corrida anterior",
                    before=f"{f['before'] * 100:.0f} %",
                    now=f"{f['now'] * 100:.0f} %",
                )
            )
        elif code == "error_rose":
            lines.append(
                tr(
                    lang,
                    "el error subió de {before} a {now} desde la corrida anterior",
                    before=f"{f['before'] * 100:.0f} %",
                    now=f"{f['now'] * 100:.0f} %",
                )
            )
    if not lines:
        return []
    worse = any(
        f["code"] in ("coverage_dropped", "error_rose", "overconfident")
        for f in findings
    )
    return [
        {
            "id": "model:backtest",
            "severity": "warning" if worse else "info",
            "category": CATEGORY,
            "title": tr(lang, "El pronóstico del simulador perdió confiabilidad")
            if worse
            else tr(lang, "El pronóstico del simulador necesita ajuste"),
            "detail": tr(
                lang,
                "Backtest semanal de {year} ({n} productos): {lines}. Revisa Confiabilidad en el simulador.",
                year=snap["year"],
                n=snap["n"],
                lines="; ".join(lines),
            ),
            "channel": None,
            "sku": None,
        }
    ]


async def model_alerts(
    session: AsyncSession, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Lee el último backtest semanal guardado y arma su alerta."""
    runs = (
        (
            await session.execute(
                select(SyncRun)
                .where(
                    SyncRun.job_type == JOB, SyncRun.status.in_(("success", "partial"))
                )
                .order_by(SyncRun.started_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    stats = (runs.stats or {}) if runs else {}
    if not stats.get("snapshot"):
        return []
    return model_alerts_from(stats.get("findings") or [], stats["snapshot"], lang)


async def latest_snapshots(
    session: AsyncSession, count: int = 2
) -> list[dict[str, Any]]:
    """Los últimos resúmenes guardados (más reciente primero) de corridas terminadas con éxito."""
    runs = (
        await session.execute(
            select(SyncRun)
            .where(SyncRun.job_type == JOB, SyncRun.status.in_(("success", "partial")))
            .order_by(SyncRun.started_at.desc())
            .limit(count)
        )
    ).scalars()
    out: list[dict[str, Any]] = []
    for run in runs:
        snap = (run.stats or {}).get("snapshot")
        if snap:
            out.append({**snap, "at": run.started_at})
    return out


def _reliability_rows(
    rows: list[Any], ads: list[Any], today: Any, by_sku: dict[str, Any]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in sku_list(rows)[:RELIABILITY_SKUS]:
        cal = build_calibration(rows, ads, sku=item["sku"], today=today)
        if cal.get("error"):
            continue
        warnings = warnings_for(cal, params_to_sim(cal, {}))
        out.append(
            {
                "sku": item["sku"],
                "season_units": item["season_units"],
                **reliability_for(warnings, by_sku.get(item["sku"])),
            }
        )
    out.sort(key=lambda r: (r["score"], -r["season_units"]))
    return out


async def reliability_report(
    session: AsyncSession, today: Any = None
) -> dict[str, Any]:
    """Confiabilidad por producto (los de más ventas) + el último backtest guardado para contexto."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    snaps = await latest_snapshots(session)
    last = snaps[0] if snaps else None
    skus = await asyncio.to_thread(
        _reliability_rows, rows, ads, today, (last or {}).get("by_sku", {})
    )
    levels = {
        lv: sum(1 for s in skus if s["level"] == lv) for lv in ("high", "medium", "low")
    }
    brief = None
    if last:
        brief = {
            k: last.get(k) for k in ("year", "n", "coverage_80", "bias", "wape", "at")
        }
    return {
        "today": today.isoformat(),
        "levels": levels,
        "skus": skus,
        "backtest": brief,
        "warnings": compare(snaps[1] if len(snaps) > 1 else None, last) if last else [],
    }
