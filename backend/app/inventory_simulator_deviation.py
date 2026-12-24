"""Desvío del pronóstico por canal: ¿lo que se vendió las últimas semanas cayó dentro de lo que el simulador esperaba?

La validación por canal prueba toda la temporada hacia atrás y el monitor semanal guarda un backtest por producto. Aquí se
vigila lo de hoy: para cada canal, los últimos cortes semanales (el pronóstico que se habría hecho hace 1, 2, 3 y 4
semanas con lo que se sabía ese día) contra lo vendido de verdad en los 7 días siguientes.

Cada semana se clasifica contra el rango de 10 % a 90 % del propio pronóstico:

  * `above`  vendió por encima del rango (riesgo de quedarse sin inventario),
  * `below`  vendió por debajo del rango (revisar precio, anuncios o inventario),
  * `within` dentro del rango,
  * `quiet`  el canal vende tan poco que cualquier desvío es ruido.

Solo cuenta como desvío si además es material (al menos 15 unidades y 20 % del pronóstico). Dos semanas seguidas fuera del
rango y en el mismo sentido es un desvío persistente. Un canal cuyos datos están atrasados no se juzga (`stale`): el desvío
sería de la sincronización, no de las ventas. Las piezas son puras; la lectura de datos y la alerta están al final, con los
textos en español e inglés (`tr`). El informe tarda unos segundos, así que se guarda en memoria unos minutos.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import AdsRow, HistoryRow, load_history
from app.inventory_simulator_validation import evaluate_cutoff
from app.lang import DEFAULT_LANG, Lang, tr

HORIZON: Final = 7
CUTS: Final = 4  # semanas que se revisan por canal
N_SIMS: Final = 300
MIN_GAP_UNITS: Final = 15
MIN_GAP_PCT: Final = 0.20
QUIET_UNITS: Final = 10  # pronóstico y real por debajo de esto: ruido
PERSIST: Final = 2  # semanas seguidas fuera del rango en el mismo sentido
STALE_DAYS: Final = 3
CACHE_SECONDS: Final = 600
CATEGORY: Final = "inventory"
CHANNEL_NAMES: Final = {
    "amazon": "Amazon",
    "tiktok_shop": "TikTok Shop",
    "walmart": "Walmart",
}

_cache: dict[date, tuple[float, dict[str, Any]]] = {}
_lock = asyncio.Lock()


def classify(rec: dict[str, Any]) -> dict[str, Any]:
    """Una semana contra su rango: estado, diferencia en unidades y en proporción del pronóstico."""
    predicted, real = float(rec["predicted"]), float(rec["real"])
    gap = real - predicted
    gap_pct = gap / predicted if predicted > 0 else None
    if predicted < QUIET_UNITS and real < QUIET_UNITS:
        status = "quiet"
    else:
        material = abs(gap) >= MIN_GAP_UNITS and (
            gap_pct is None or abs(gap_pct) >= MIN_GAP_PCT
        )
        if material and real < rec["p10"]:
            status = "below"
        elif material and real > rec["p90"]:
            status = "above"
        else:
            status = "within"
    return {
        **rec,
        "status": status,
        "gap": round(gap, 1),
        "gap_pct": round(gap_pct, 4) if gap_pct is not None else None,
    }


def streak(points: list[dict[str, Any]]) -> tuple[str | None, int]:
    """Cuántas semanas seguidas, contando desde la más reciente, quedó fuera del rango en el mismo sentido."""
    if not points or points[-1]["status"] not in ("above", "below"):
        return None, 0
    direction = points[-1]["status"]
    n = 0
    for p in reversed(points):
        if p["status"] != direction:
            break
        n += 1
    return direction, n


def channel_status(points: list[dict[str, Any]], stale_days: int) -> dict[str, Any]:
    """Estado del canal a partir de sus semanas (en orden cronológico) y de qué tan atrasados están sus datos."""
    if not points:
        return {
            "status": "no_base",
            "direction": None,
            "streak": 0,
            "drift": None,
            "severity": None,
        }
    direction, n = streak(points)
    real = sum(p["real"] for p in points)
    pred = sum(p["predicted"] for p in points)
    drift = round(real / pred - 1, 4) if pred > 0 else None
    if stale_days > STALE_DAYS:
        return {
            "status": "stale",
            "direction": direction,
            "streak": n,
            "drift": drift,
            "severity": None,
        }
    if direction is None:
        status = "quiet" if all(p["status"] == "quiet" for p in points) else "within"
        return {
            "status": status,
            "direction": None,
            "streak": 0,
            "drift": drift,
            "severity": None,
        }
    return {
        "status": direction,
        "direction": direction,
        "streak": n,
        "drift": drift,
        "severity": "warning" if n >= PERSIST else "info",
    }


def findings_for(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Lecturas del canal como código y cifras (el cliente arma el texto)."""
    if c["status"] == "no_base":
        return [{"code": "no_base"}]
    out: list[dict[str, Any]] = []
    if c["status"] == "stale":
        out.append({"code": "stale", "days": c["stale_days"]})
    if c["direction"]:
        out.append(
            {
                "code": c["direction"],
                "weeks": c["streak"],
                "gap_pct": c["points"][-1]["gap_pct"],
            }
        )
        if c["streak"] >= PERSIST:
            out.append({"code": "persistent", "weeks": c["streak"]})
    if len(c["points"]) < CUTS:
        out.append({"code": "few_weeks", "n": len(c["points"]), "of": CUTS})
    return out


def cutoffs(last_day: date, cuts: int = CUTS, horizon: int = HORIZON) -> list[date]:
    """Los últimos `cuts` cortes semanales que ya tienen `horizon` días reales por delante (cronológicos)."""
    first = last_day - timedelta(days=horizon)
    return sorted(first - timedelta(days=7 * k) for k in range(cuts))


def channel_report(
    rows: list[HistoryRow], ads: list[AdsRow], channel: str, today: date, n_sims: int
) -> dict[str, Any]:
    mine = [r for r in rows if r.channel == channel]
    last_day = max(r.day for r in mine)
    stale_days = (today - last_day).days
    points = []
    for cut in cutoffs(last_day):
        rec = evaluate_cutoff(rows, ads, channel, cut, HORIZON, n_sims)
        if rec is not None:
            points.append(classify(rec))
    out = {
        "channel": channel,
        "last_day": last_day.isoformat(),
        "stale_days": stale_days,
        "points": points,
        "latest": points[-1] if points else None,
        **channel_status(points, stale_days),
    }
    out["findings"] = findings_for(out)
    return out


def compute(
    rows: list[HistoryRow], ads: list[AdsRow], today: date, n_sims: int = N_SIMS
) -> dict[str, Any]:
    """Informe de desvío de todos los canales con ventas (síncrono y puro: no toca la base)."""
    channels = sorted({r.channel for r in rows})
    reports = [channel_report(rows, ads, c, today, n_sims) for c in channels]
    reports.sort(
        key=lambda c: (
            {"warning": 0, "info": 1}.get(c["severity"] or "", 2),
            c["channel"],
        )
    )
    counts = {
        s: sum(1 for c in reports if c["status"] == s)
        for s in ("above", "below", "within", "quiet", "stale", "no_base")
    }
    return {
        "today": today.isoformat(),
        "horizon": HORIZON,
        "weeks": CUTS,
        "limits": {
            "min_gap_units": MIN_GAP_UNITS,
            "min_gap_pct": MIN_GAP_PCT,
            "persist": PERSIST,
            "stale_days": STALE_DAYS,
        },
        "summary": {
            "channels": len(reports),
            "off_track": counts["above"] + counts["below"],
            **counts,
        },
        "channels": reports,
    }


async def deviation_report(
    session: AsyncSession, today: date | None = None, *, fresh: bool = False
) -> dict[str, Any]:
    """Informe del día; se reutiliza `CACHE_SECONDS` segundos (`fresh` lo recalcula). Las simulaciones corren fuera del loop."""
    today = today or datetime.now(UTC).date()
    async with _lock:
        hit = _cache.get(today)
        if hit and not fresh and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        rows, ads = await load_history(session)
        report = await asyncio.to_thread(compute, rows, ads, today)
        _cache.clear()
        _cache[today] = (time.monotonic(), report)
        return report


def alerts_from(
    report: dict[str, Any], lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Una alerta de categoría `inventory` por canal que se salió del rango (nada si todo va bien o los datos están atrasados)."""
    out: list[dict[str, Any]] = []
    for c in report["channels"]:
        if c["severity"] is None or c["latest"] is None:
            continue
        last = c["latest"]
        name = CHANNEL_NAMES.get(c["channel"], c["channel"])
        above = c["status"] == "above"
        title = (
            tr(lang, "{channel} vende más de lo pronosticado", channel=name)
            if above
            else tr(lang, "{channel} vende menos de lo pronosticado", channel=name)
        )
        advice = (
            tr(
                lang,
                "Revisa el inventario: puede alcanzar menos días de los previstos.",
            )
            if above
            else tr(lang, "Revisa precio, anuncios e inventario de ese canal.")
        )
        detail = tr(
            lang,
            "La última semana vendió {real} unidades contra {pred} pronosticadas ({gap}) y quedó fuera del rango de 10 % a 90 %; {weeks} semana(s) seguidas en ese sentido. {advice}",
            real=f"{last['real']:.0f}",
            pred=f"{last['predicted']:.0f}",
            gap=f"{(last['gap_pct'] or 0) * 100:+.0f} %",
            weeks=c["streak"],
            advice=advice,
        )
        out.append(
            {
                "id": f"deviation:{c['channel']}",
                "severity": c["severity"],
                "category": CATEGORY,
                "title": title,
                "detail": detail,
                "channel": c["channel"],
                "sku": None,
            }
        )
    return out


async def deviation_alerts(
    session: AsyncSession, lang: Lang = DEFAULT_LANG
) -> list[dict[str, Any]]:
    """Alertas de desvío por canal para `build_alerts`."""
    return alerts_from(await deviation_report(session), lang)
