"""Simulador de inventario por canal y en conjunto (Amazon, TikTok Shop, Walmart).

Cada canal vende distinto: Amazon fecha las ventas por liquidación (ruido y desfases), TikTok por pedido y empezó el
19 de octubre de 2026, Walmart es chico. Mezclarlos en una sola serie contamina la forma de la temporada, el precio, las
comisiones y los anuncios. Tres vistas del mismo modelo:

  * `channel=None`  mezcla (la de siempre, ver inventory_simulator.py): todo el historial en una sola serie.
  * `channel="amazon"` etc.  un canal solo, calibrado con su propio historial.
  * `channel="ALL"`  suma de canales: cada uno se calibra y se simula aparte y el inventario es UNO solo, que se agota
    con la demanda de todos. Cada canal tiene su precio, anuncios, comisiones, devoluciones y crecimiento.

Un canal con historia corta (menos de dos temporadas con ventas: TikTok, Walmart) no tiene forma de temporada propia:
toma la de la marca completa, y solo su nivel, crecimiento y economía salen de su historial. Se avisa en `warnings`.

Choque de temporada: los canales comparten una parte (`channel_corr`, 0.5 por defecto) porque la demanda de Navidad
sube o baja para todos a la vez; el resto es propio de cada canal. Con 0 serían independientes (el total sería menos
incierto de lo que es); con 1 se mueven juntos. Solo lectura.
"""

from __future__ import annotations

import asyncio
import math
import random
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.inventory_simulator import (
    ALL,
    DEFAULT_GROWTH_DAMPING,
    AdsRow,
    HistoryRow,
    SimParams,
    _season_units,
    _share,
    _window_total,
    build_calibration,
    build_shape,
    default_params,
    expected_daily,
    horizon_days,
    load_history,
    params_to_sim,
    poisson,
    quantile,
    run_simulation,
    simulation_report,
    simulator_defaults,
    sku_list,
    warnings_for,
)

MIN_OWN_SHAPE_YEARS = (
    2  # temporadas con ventas que hacen falta para fiarse de la forma propia del canal
)
SHARED_KEYS = (
    "start",
    "deadline",
    "organic_share",
    "sigma",
    "leftover_recovery",
    "n_sims",
    "seed",
    "dispersion",
    # costos de llegada a bodega: el lote es uno solo, así que son de conjunto
    "freight_per_unit",
    "duty_rate",
    "lot_fixed_cost",
    "storage_per_unit_month",
)
CHANNEL_KEYS = (
    "price",
    "ads_budget",
    "fee_rate",
    "refund_rate",
    "growth",
    "price_elasticity",
)
# lo que el usuario fija para todos los canales a la vez; si no, cada canal usa lo medido con su propio historial
EXPLICIT_KEYS = ("price_elasticity", "ads_beta", "ads_curvature")
CURVE_SAMPLE = (
    300  # simulaciones con curva diaria por canal (alcanzan para una mediana estable)
)


# ------------------------------------------------------------------------------------------ calibración
def _seasons_with_sales(rows: list[HistoryRow]) -> int:
    return sum(
        1
        for y in {r.day.year for r in rows}
        if _window_total(_season_units(rows, y)) > 0
    )


def channel_list(rows: list[HistoryRow]) -> list[dict[str, Any]]:
    """Canales con ventas en la temporada base, de mayor a menor, con su peso y de dónde sale su forma de temporada."""
    if not rows:
        return []
    base_year = build_shape(rows).get("base_year")
    if base_year is None:
        return []
    out = []
    for ch in sorted({r.channel for r in rows}):
        crows = [r for r in rows if r.channel == ch]
        units = _window_total(_season_units(crows, base_year))
        if units > 0:
            out.append(
                {
                    "channel": ch,
                    "season_units": round(units),
                    "shape_source": "own"
                    if _seasons_with_sales(crows) >= MIN_OWN_SHAPE_YEARS
                    else "brand",
                }
            )
    total = sum(c["season_units"] for c in out) or 1
    for c in out:
        c["share"] = c["season_units"] / total
    return sorted(out, key=lambda c: (-c["season_units"], c["channel"]))


def build_channel_calibration(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    channel: str,
    *,
    sku: str = ALL,
    today: date,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Calibración de un solo canal (con la forma de la marca si el canal tiene historia corta)."""
    crows = [r for r in rows if r.channel == channel]
    if not crows:
        return {"error": "unknown_channel"}
    own = _seasons_with_sales(crows) >= MIN_OWN_SHAPE_YEARS
    cal = build_calibration(
        crows,
        [a for a in ads if a.channel == channel],
        sku=sku,
        today=today,
        growth_damping=growth_damping,
        shape_rows=None if own else rows,
    )
    if "error" in cal:
        return cal
    cal["channel"] = channel
    cal["shape_source"] = "own" if own else "brand"
    return cal


def build_multichannel_calibration(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    *,
    sku: str = ALL,
    today: date,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Calibración de cada canal con ventas + los valores de conjunto (la mezcla) para el formulario y los avisos."""
    pooled = build_calibration(
        rows, ads, sku=sku, today=today, growth_damping=growth_damping
    )
    if "error" in pooled:
        return pooled
    channels: dict[str, dict[str, Any]] = {}
    for item in channel_list(rows):
        cal = build_channel_calibration(
            rows,
            ads,
            item["channel"],
            sku=sku,
            today=today,
            growth_damping=growth_damping,
        )
        if "error" not in cal and cal["base_units"] > 0:
            channels[item["channel"]] = cal
    if not channels:
        return {"error": "no_history"}
    base = sum(c["base_units"] for c in channels.values())
    expected = sum(
        c["base_units"] * (1 + c["growth"]["applied"]) for c in channels.values()
    )
    # los quiebres son de cada canal: en la suma se juntan los de todos
    lost_units = sum(c["lost_demand"]["units"] for c in channels.values())
    observed = sum(c["base_units_observed"] for c in channels.values())
    lost = {
        "units": lost_units,
        "days": sum(c["lost_demand"]["days"] for c in channels.values()),
        "share": lost_units / (observed + lost_units)
        if observed + lost_units > 0
        else 0.0,
        "runs": [
            {**r, "channel": ch}
            for ch, c in channels.items()
            for r in c["lost_demand"]["runs"]
        ],
    }
    return {
        **pooled,
        "channel": ALL,
        "channels": channels,
        "lost_demand": lost,
        "base_units": base,
        "growth": {**pooled["growth"], "applied": expected / base - 1},
    }


def public_calibration(cal: dict[str, Any]) -> dict[str, Any]:
    """La calibración sin la forma diaria (pesada) y, en la suma de canales, con un resumen por canal."""
    out = {k: v for k, v in cal.items() if k not in ("shape", "channels")}
    if "channels" in cal:
        out["by_channel"] = {
            c: {k: v for k, v in sub.items() if k != "shape"}
            for c, sub in cal["channels"].items()
        }
    return out


def channel_defaults(mcal: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Lo que el formulario propone para cada canal (precio, anuncios, comisiones, devoluciones, crecimiento)."""
    out = {}
    for c, cal in mcal["channels"].items():
        d = default_params(cal)
        out[c] = {
            "units": d["units"],
            "price": d["price"],
            "ads_budget": d["ads_budget"],
            "fee_rate": d["fee_rate"],
            "refund_rate": d["refund_rate"],
            "growth": d["growth"],
            "price_elasticity": d["price_elasticity"],
            "elasticity_source": cal["elasticity"]["source"],
            "shape_source": cal["shape_source"],
        }
    return out


# ------------------------------------------------------------------------------------------ parámetros
def params_to_multi(
    mcal: dict[str, Any],
    raw: dict[str, Any],
    channel_inputs: dict[str, dict[str, Any]],
    channel_corr: float,
) -> SimParams:
    """SimParams de conjunto + un SimParams por canal. Lo no capturado sale calibrado de cada canal."""
    # lo de conjunto (lote, fecha de inicio, costo, incertidumbre…); precio y anuncios son por canal
    top_raw = {
        k: v
        for k, v in raw.items()
        if k not in (*CHANNEL_KEYS, "season_demand", "price_plan")
    }
    top = params_to_sim(mcal, top_raw)
    expected = {
        c: cal["base_units"] * (1 + cal["growth"]["applied"])
        for c, cal in mcal["channels"].items()
    }
    total = sum(expected.values()) or 1.0
    shared = {k: getattr(top, k) for k in SHARED_KEYS}
    explicit = {k: raw[k] for k in EXPLICIT_KEYS if raw.get(k) is not None}
    plan_raw = raw.get("price_plan") or []

    by_channel: dict[str, SimParams] = {}
    for c, cal in mcal["channels"].items():
        given = {
            k: v
            for k, v in (channel_inputs.get(c) or {}).items()
            if k in CHANNEL_KEYS and v is not None
        }
        pc_raw: dict[str, Any] = {**shared, **explicit, **given}
        if (
            raw.get("season_demand") is not None
        ):  # producto nuevo: la demanda manual se reparte por peso del canal
            pc_raw["season_demand"] = raw["season_demand"] * expected[c] / total
        pc = params_to_sim(cal, pc_raw)
        pc.unit_cost = top.unit_cost
        pc.units = top.units
        pc.events = top.events  # los eventos valen para todos los canales
        by_channel[c] = pc

    blended = sum(by_channel[c].price * expected[c] for c in by_channel) / total
    if plan_raw and blended > 0:
        # precios por temporada: se dan sobre el precio de conjunto y se aplican en la misma proporción a cada canal
        for pc in by_channel.values():
            ratio = pc.price / blended
            pc.price_plan = [
                (
                    x["from"]
                    if isinstance(x["from"], date)
                    else date.fromisoformat(x["from"]),
                    float(x["price"]) * ratio,
                )
                for x in plan_raw
            ]
    top.price = blended
    top.ads_budget = sum(pc.ads_budget for pc in by_channel.values())
    top.fee_rate = sum(by_channel[c].fee_rate * expected[c] for c in by_channel) / total
    top.refund_rate = (
        sum(by_channel[c].refund_rate * expected[c] for c in by_channel) / total
    )
    top.growth = sum(by_channel[c].growth * expected[c] for c in by_channel) / total
    top.price_elasticity = (
        sum(by_channel[c].price_elasticity * expected[c] for c in by_channel) / total
    )
    top.price_plan = []
    top.by_channel = by_channel
    top.channel_corr = min(max(channel_corr, 0.0), 1.0)
    return top


# ------------------------------------------------------------------------------------------ simulación
def _scenario_growth(
    cal: dict[str, Any], scenario: str | None, fallback: float
) -> float:
    if scenario == "none":
        return 0.0
    if scenario == "damped":
        return cal["growth"]["applied"]
    if scenario == "observed":
        return max(cal["growth"]["observed"], 0.0)
    return fallback


def simulate_paths_multi(
    mus: list[list[float]], net_prices: list[list[float]], p: SimParams
) -> tuple[
    list[list[float]], list[list[float]], list[list[float]], list[list[list[float]]]
]:
    """(demanda acumulada, valor neto acumulado) del conjunto por simulación, y por canal la demanda final de cada
    simulación y las curvas diarias de una muestra."""
    rng = random.Random(p.seed)
    r = max(p.dispersion, 0.5)
    a, b = math.sqrt(p.channel_corr), math.sqrt(1 - p.channel_corr)
    k_n, n_days = len(mus), len(mus[0])
    cums, vals = [], []
    # por canal: la demanda total de cada simulación y, para una muestra, su curva diaria (el desglose del gráfico)
    finals: list[list[float]] = [[] for _ in range(k_n)]
    curves: list[list[list[float]]] = [[] for _ in range(k_n)]
    for s in range(p.n_sims):
        z0 = rng.gauss(0, 1)
        shocks = [
            math.exp(p.sigma * (a * z0 + b * rng.gauss(0, 1)) - p.sigma**2 / 2)
            for _ in range(k_n)
        ]
        cum, val = [0.0], [0.0]
        c = v = 0.0
        keep = p.detail and s < CURVE_SAMPLE
        ch_cum = [[0.0] for _ in range(k_n)] if keep else []
        ch_run = [0.0] * k_n
        for i in range(n_days):
            for k in range(k_n):
                m = mus[k][i]
                d = (
                    poisson(rng, m * shocks[k] * rng.gammavariate(r, 1 / r))
                    if m > 0
                    else 0
                )
                ch_run[k] += d
                if keep:
                    ch_cum[k].append(ch_run[k])
                c += d
                v += d * net_prices[k][i]
            cum.append(c)
            val.append(v)
        cums.append(cum)
        vals.append(val)
        for k in range(k_n):
            finals[k].append(ch_run[k])
            if keep:
                curves[k].append(ch_cum[k])
    return cums, vals, finals, curves


def run_multi(cal: dict[str, Any], p: SimParams, price_ref: float) -> dict[str, Any]:
    """Trayectorias de la suma de canales, con la misma forma que devuelve `_run` del motor (más `net`, `extra`)."""
    days = horizon_days(p)
    names = list(p.by_channel)
    mus, prices, net_prices, qs = [], [], [], []
    no_ads = 0.0
    for c in names:
        sub = cal["channels"][c]
        pc = p.by_channel[c]
        q = replace(
            pc,
            price_factor=p.price_factor,
            ads_factor=p.ads_factor,
            growth=_scenario_growth(sub, p.growth_scenario, pc.growth),
        )
        mu, pr = expected_daily(sub, q, days, sub["price_ref"])
        net = (1 - q.refund_rate) * (1 - q.fee_rate)
        mus.append(mu)
        prices.append(pr)
        net_prices.append([x * net for x in pr])
        no_ads += sum(
            expected_daily(sub, replace(q, ads_budget=0.0), days, sub["price_ref"])[0]
        )
        qs.append(q)

    cums, vals, finals_by_channel, curves_by_channel = simulate_paths_multi(
        mus, net_prices, p
    )
    mu_total = [sum(m[i] for m in mus) for i in range(len(days))]

    def blend(series: list[list[float]]) -> list[float]:
        out = []
        for i, tot in enumerate(mu_total):
            if tot > 0:
                out.append(
                    sum(m[i] * s[i] for m, s in zip(mus, series, strict=True)) / tot
                )
            else:
                out.append(sum(s[i] for s in series) / len(series))
        return out

    run: dict[str, Any] = {
        "days": days,
        "mu": mu_total,
        "prices": blend(
            net_prices
        ),  # precio neto por unidad: `evaluate` no vuelve a descontar comisiones
        "display_prices": blend(prices),
        "net": 1.0,
        "cums": cums,
        "vals": vals,
        "share": _share(mu_total),
        "demand_no_ads": no_ads,
    }
    total_expected = sum(mu_total) or 1.0
    by_channel = []
    for k, c in enumerate(names):
        finals = finals_by_channel[k]
        by_channel.append(
            {
                "channel": c,
                "shape_source": cal["channels"][c]["shape_source"],
                "base_units": cal["channels"][c]["base_units"],
                "expected_demand": sum(mus[k]),
                "share": sum(mus[k]) / total_expected,
                "demand_p10": quantile(finals, 0.10),
                "demand_p50": quantile(finals, 0.50),
                "demand_p90": quantile(finals, 0.90),
                "price": p.by_channel[c].price * p.price_factor,
                "ads_budget": p.by_channel[c].ads_budget * p.ads_factor,
                "fee_rate": qs[k].fee_rate,
                "refund_rate": qs[k].refund_rate,
                "growth": qs[k].growth,
            }
        )
    extra: dict[str, Any] = {"by_channel": by_channel}
    if p.detail:
        extra["curve_by_channel"] = [
            {
                "date": d.isoformat(),
                "values": {
                    c: quantile([cum[i + 1] for cum in curves_by_channel[k]], 0.50)
                    for k, c in enumerate(names)
                },
            }
            for i, d in enumerate(days)
        ]
    run["extra"] = extra
    return run


# ------------------------------------------------------------------------------------------ entradas
def _scope(rows: list[HistoryRow], channel: str | None) -> list[HistoryRow]:
    return rows if channel in (None, ALL) else [r for r in rows if r.channel == channel]


def _calibrate(
    rows: list[HistoryRow],
    ads: list[AdsRow],
    sku: str,
    channel: str | None,
    today: date,
    damping: float,
) -> dict[str, Any]:
    """Calibración según la vista; los errores salen como {"error": código}."""
    catalog = channel_list(rows)
    if channel not in (None, ALL) and channel not in {c["channel"] for c in catalog}:
        return {"error": "unknown_channel", "channels": catalog}
    scope = _scope(rows, channel)
    if sku != ALL and not any(r.sku == sku for r in scope):
        known = any(r.sku == sku for r in rows)
        return {"error": "no_sales_in_channel" if known else "unknown_sku"}
    if channel is None:
        return build_calibration(
            rows, ads, sku=sku, today=today, growth_damping=damping
        )
    if channel == ALL:
        return build_multichannel_calibration(
            rows, ads, sku=sku, today=today, growth_damping=damping
        )
    return build_channel_calibration(
        rows, ads, channel, sku=sku, today=today, growth_damping=damping
    )


def warnings_multi(cal: dict[str, Any], p: SimParams) -> list[dict[str, Any]]:
    out = warnings_for(cal, p)
    for c, sub in cal.get("channels", {}).items():
        if sub["shape_source"] == "brand":
            out.append({"code": "channel_shape_borrowed", "channel": c})
    return out


async def defaults_for(
    session: AsyncSession,
    *,
    sku: str = ALL,
    channel: str | None = None,
    today: date | None = None,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
) -> dict[str, Any]:
    """Calibración y valores iniciales del formulario para la vista elegida (mezcla, un canal o la suma)."""
    if channel is None:  # camino de siempre
        out = await simulator_defaults(
            session, sku=sku, today=today, growth_damping=growth_damping
        )
        if "error" not in out:
            rows, _ = await load_history(session)
            out["channels"] = channel_list(rows)
            out["channel"] = None
        return out
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    cal = _calibrate(rows, ads, sku, channel, today, growth_damping)
    if "error" in cal:
        return {**cal, "skus": sku_list(rows)}
    out = {
        "calibration": public_calibration(cal),
        "defaults": default_params(cal),
        "skus": sku_list(_scope(rows, channel)),
        "today": today.isoformat(),
        "channels": channel_list(rows),
        "channel": channel,
    }
    if channel == ALL:
        out["channel_defaults"] = channel_defaults(cal)
    return out


async def report_for(
    session: AsyncSession,
    *,
    sku: str,
    channel: str | None,
    params: dict[str, Any],
    channel_inputs: dict[str, dict[str, Any]] | None = None,
    channel_corr: float = 0.5,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    today: date | None = None,
) -> dict[str, Any]:
    """Simula el lote en la vista elegida. `params` y `channel_inputs` ya vienen validados por la API."""
    if channel is None:  # camino de siempre
        report = await simulation_report(
            session,
            sku=sku,
            params=params,
            growth_damping=growth_damping,
            today=today,
        )
        if "error" not in report:
            rows, _ = await load_history(session)
            report["channels"] = channel_list(rows)
            report["channel"] = None
        return report
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    cal = _calibrate(rows, ads, sku, channel, today, growth_damping)
    if "error" in cal:
        return cal
    if channel == ALL:
        p = params_to_multi(cal, params, channel_inputs or {}, channel_corr)
        report = await asyncio.to_thread(run_simulation, cal, p, run_multi)
        report["warnings"] = warnings_multi(cal, p)
    else:
        p = params_to_sim(cal, params)
        report = await asyncio.to_thread(run_simulation, cal, p)
        report["warnings"] = warnings_for(cal, p)
        if cal["shape_source"] == "brand":
            report["warnings"].append(
                {"code": "channel_shape_borrowed", "channel": channel}
            )
    report["calibration"] = public_calibration(cal)
    report["shape"] = cal["shape"]
    report["scope"] = sku
    report["channel"] = channel
    report["channels"] = channel_list(rows)
    return report


async def prepare_run(
    session: AsyncSession,
    *,
    sku: str,
    channel: str | None,
    params: dict[str, Any],
    channel_inputs: dict[str, dict[str, Any]] | None = None,
    channel_corr: float = 0.5,
    growth_damping: float = DEFAULT_GROWTH_DAMPING,
    today: date | None = None,
) -> tuple[dict[str, Any], SimParams | None]:
    """Calibración y parámetros listos para simular en la vista elegida (los usan el optimizador y las pruebas de
    estrés). Si algo falla devuelve ({"error": código}, None)."""
    today = today or datetime.now(UTC).date()
    rows, ads = await load_history(session)
    cal = _calibrate(rows, ads, sku, channel, today, growth_damping)
    if "error" in cal:
        return cal, None
    if channel == ALL:
        return cal, params_to_multi(cal, params, channel_inputs or {}, channel_corr)
    return cal, params_to_sim(cal, params)
