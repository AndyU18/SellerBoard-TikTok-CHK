"""Elasticidad de precio de TikTok Shop: ¿cuánto suben las unidades por cada punto de descuento?

Complementa `promo_effect` (¿la promoción pagó?) y `promo_uplift` (días con y sin promoción) con un COEFICIENTE:
cuánto cambian las unidades por cada punto porcentual de descuento, con su error y una decisión de si conviene.

Fuente: `sales.order_snapshot.items` (una entrada por UNIDAD con `sale_price`, `original_price`, `seller_discount` y
`platform_discount`, importes absolutos). Sin canceladas, sin pagar, muestras ni unidades de $0, ni regalos (unidades
cuyo precio propio, lista menos descuento del vendedor, queda bajo `MIN_OWN_RATIO` de la lista).

Método (observacional, por semana completa lunes-domingo):

  y  = ln((unidades del SKU + 1) / (unidades del resto del catálogo + 1))   <- el resto del catálogo controla la
                                                                             temporada y el tráfico de la semana
  x1 = descuento del VENDEDOR en puntos (descuento / precio de lista x 100)   <- lo que tú decides
  x2 = descuento de la PLATAFORMA en puntos                                   <- subsidio: se controla, no se decide

  y = a + b1 x1 + b2 x2 + e   (mínimos cuadrados; error estándar clásico)

  * unidades por punto = exp(b1) - 1. Elasticidad implícita = -b1 x (100 - descuento medio del vendedor).
  * Por SKU hace falta `MIN_WEEKS` semanas, `MIN_UNITS` unidades y variación real del descuento (`MIN_STD` puntos).
  * Efecto fiable = |t| >= `T_RELIABLE`. Si no, "sin señal": no se inventa una pendiente.
  * Global: mismo modelo con efectos fijos por SKU (cada SKU contra su propio promedio), que usa a todos a la vez.
  * Equilibrio: cada punto de descuento quita `0.01 x lista x (1 - comisión)` al margen por unidad; las unidades
    deben subir al menos `quita / (margen - quita)` para compensar. El margen usa el costo del producto y una
    comisión SUPUESTA (`fee_rate`, editable): sin costo no se decide.

Límite: es observacional. Un descuento coincide con campañas, creadores o stock; por eso se reporta el error, se
marca "sin señal" y se descartan semanas sin ventas (su precio no existe). Úsalo para ordenar pruebas, no como prueba.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import load_cost_history
from app.models import Account, OrderSnapshot, Product

NOT_A_SALE = ("CANCELLED", "UNPAID")
MIN_WEEKS = 6
MIN_UNITS = 30
MIN_STD = 3.0  # puntos de descuento: sin variación no hay pendiente que medir
MIN_PLATFORM_STD = 1.0
T_RELIABLE = 2.0
MIN_OWN_RATIO = 0.05  # precio propio (lista - descuento del vendedor) bajo el 5 % de la lista = regalo, no un precio
DEFAULT_FEE_RATE = 0.15
# Tramos de descuento del vendedor (puntos) para la curva: [lo, hi)
DEPTH_BUCKETS: tuple[tuple[float, float | None], ...] = (
    (0, 5),
    (5, 15),
    (15, 25),
    (25, 35),
    (35, None),
)


@dataclass(frozen=True)
class SaleUnit:
    """Una unidad vendida."""

    day: date
    sku: str
    sale: float  # neto de todo descuento
    list_price: float
    seller: float
    platform: float


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _r(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


# ------------------------------------------------------------------------------------------- álgebra
def _invert(matrix: list[list[float]]) -> list[list[float]] | None:
    """Inversa por Gauss-Jordan con pivoteo; None si es singular."""
    n = len(matrix)
    aug = [
        row[:] + [1.0 if i == j else 0.0 for j in range(n)]
        for i, row in enumerate(matrix)
    ]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-9:
            return None
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col]
        aug[col] = [v / div for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col]:
                f = aug[r][col]
                aug[r] = [a - f * b for a, b in zip(aug[r], aug[col], strict=True)]
    return [row[n:] for row in aug]


def ols(
    rows: list[list[float]],
    y: list[float],
    *,
    intercept: bool = True,
    extra_dof: int = 0,
) -> dict[str, Any] | None:
    """Mínimos cuadrados. Devuelve coeficientes, errores estándar, t y R²; None si no se puede estimar.

    `rows` son los regresores (sin la constante). `extra_dof` resta grados de libertad de efectos ya absorbidos.
    """
    n = len(y)
    x = [([1.0] + r) if intercept else r[:] for r in rows]
    k = len(x[0]) if x else 0
    dof = n - k - extra_dof
    if k == 0 or dof <= 0:
        return None
    xtx = [[sum(row[i] * row[j] for row in x) for j in range(k)] for i in range(k)]
    inv = _invert(xtx)
    if inv is None:
        return None
    xty = [sum(row[i] * yi for row, yi in zip(x, y, strict=True)) for i in range(k)]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    fitted = [sum(b * v for b, v in zip(beta, row, strict=True)) for row in x]
    rss = sum((yi - fi) ** 2 for yi, fi in zip(y, fitted, strict=True))
    ybar = _mean(y)
    tss = sum((yi - ybar) ** 2 for yi in y) if intercept else sum(yi**2 for yi in y)
    sigma2 = rss / dof
    se = [math.sqrt(max(sigma2 * inv[i][i], 0.0)) for i in range(k)]
    t = [b / s if s > 0 else None for b, s in zip(beta, se, strict=True)]
    off = 1 if intercept else 0
    return {
        "beta": beta[off:],
        "se": se[off:],
        "t": t[off:],
        "r2": (1 - rss / tss) if tss > 0 else None,
        "n": n,
        "dof": dof,
    }


# ------------------------------------------------------------------------------------------ semanas
def complete_weeks(first: date, last: date) -> list[date]:
    """Lunes de las semanas lunes-domingo que caben enteras en [first, last]."""
    out = []
    monday = week_start(first)
    if monday < first:
        monday += timedelta(days=7)
    while monday + timedelta(days=6) <= last:
        out.append(monday)
        monday += timedelta(days=7)
    return out


def build_weekly(
    units: list[SaleUnit], first: date, last: date
) -> dict[str, list[dict[str, Any]]]:
    """SKU -> semanas con ventas: unidades, descuentos en puntos, precios medios y unidades del resto del catálogo."""
    weeks = set(complete_weeks(first, last))
    total: dict[date, int] = defaultdict(int)
    acc: dict[tuple[str, date], dict[str, float]] = defaultdict(
        lambda: {"u": 0, "list": 0.0, "seller": 0.0, "platform": 0.0, "sale": 0.0}
    )
    for u in units:
        wk = week_start(u.day)
        if (
            wk not in weeks
            or u.list_price <= 0
            or (u.sale + u.platform) < MIN_OWN_RATIO * u.list_price
        ):
            continue
        total[wk] += 1
        a = acc[(u.sku, wk)]
        a["u"] += 1
        a["list"] += u.list_price
        a["seller"] += u.seller
        a["platform"] += u.platform
        a["sale"] += u.sale
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (sku, wk), a in sorted(acc.items(), key=lambda kv: kv[0][1]):
        if a["list"] <= 0:
            continue
        others = total[wk] - a["u"]
        out[sku].append(
            {
                "week": wk,
                "units": int(a["u"]),
                "seller_pts": 100 * a["seller"] / a["list"],
                "platform_pts": 100 * a["platform"] / a["list"],
                "list_avg": a["list"] / a["u"],
                "own_avg": (a["sale"] + a["platform"])
                / a["u"],  # precio antes del subsidio de la plataforma
                "y": math.log((a["u"] + 1) / (others + 1)),
            }
        )
    return out


# ------------------------------------------------------------------------------------------- ajustes
def _breakeven(
    list_avg: float, own_avg: float, cost: float | None, fee_rate: float
) -> float | None:
    """Subida mínima de unidades por punto de descuento para que el punto no reste utilidad."""
    if cost is None or cost <= 0:
        return None
    lost = (
        0.01 * list_avg * (1 - fee_rate)
    )  # lo que cada punto quita al margen por unidad
    margin = own_avg * (1 - fee_rate) - cost
    return lost / (margin - lost) if margin > lost else None


def fit_sku(
    weeks: list[dict[str, Any]], cost: float | None, fee_rate: float
) -> dict[str, Any]:
    """Elasticidad de un SKU. Función pura."""
    units = sum(w["units"] for w in weeks)
    s_pts = [w["seller_pts"] for w in weeks]
    base: dict[str, Any] = {
        "weeks": len(weeks),
        "units": units,
        "seller_depth": _r(_mean(s_pts), 2) if s_pts else None,
        "platform_depth": _r(_mean([w["platform_pts"] for w in weeks]), 2)
        if weeks
        else None,
        "depth_std": _r(_std(s_pts), 2),
        "uplift_per_point": None,
        "t": None,
        "r2": None,
        "elasticity": None,
        "breakeven": None,
        "status": "ok",
        "reason": None,
        "effect": None,
        "decision": None,
    }
    if len(weeks) < MIN_WEEKS:
        return {**base, "status": "insufficient", "reason": "few_weeks"}
    if units < MIN_UNITS:
        return {**base, "status": "insufficient", "reason": "few_units"}
    if _std(s_pts) < MIN_STD:
        return {**base, "status": "insufficient", "reason": "no_variation"}
    p_pts = [w["platform_pts"] for w in weeks]
    use_platform = _std(p_pts) >= MIN_PLATFORM_STD
    rows = [
        [w["seller_pts"], w["platform_pts"]] if use_platform else [w["seller_pts"]]
        for w in weeks
    ]
    fit = ols(rows, [w["y"] for w in weeks])
    if fit is None:
        return {**base, "status": "insufficient", "reason": "singular"}
    b, t = fit["beta"][0], fit["t"][0]
    reliable = t is not None and abs(t) >= T_RELIABLE
    uplift = math.expm1(b)
    list_avg = _mean([w["list_avg"] for w in weeks])
    own_avg = _mean([w["own_avg"] for w in weeks])
    breakeven = _breakeven(list_avg, own_avg, cost, fee_rate)
    effect = (
        "no_response" if not reliable else ("responds" if uplift > 0 else "inverse")
    )
    decision = None
    if effect == "responds":
        if cost is None or cost <= 0:
            decision = "no_cost"
        else:
            decision = (
                "pays" if breakeven is not None and uplift >= breakeven else "loses"
            )
    return {
        **base,
        "uplift_per_point": _r(uplift),
        "t": _r(t, 2),
        "r2": _r(fit["r2"], 3),
        "elasticity": _r(-b * (100 - _mean(s_pts)), 2),
        "breakeven": _r(breakeven),
        "effect": effect,
        "decision": decision,
    }


def fit_pooled(by_sku: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Mismo modelo con efectos fijos por SKU (cada SKU contra su propio promedio) y la curva por tramos."""
    eligible = {
        s: w
        for s, w in by_sku.items()
        if len(w) >= MIN_WEEKS and sum(x["units"] for x in w) >= MIN_UNITS
    }
    ys: list[float] = []
    xs: list[list[float]] = []
    buckets: dict[int, list[float]] = defaultdict(list)
    depths: list[float] = []
    for w in eligible.values():
        my = _mean([x["y"] for x in w])
        ms = _mean([x["seller_pts"] for x in w])
        mp = _mean([x["platform_pts"] for x in w])
        for x in w:
            ys.append(x["y"] - my)
            xs.append([x["seller_pts"] - ms, x["platform_pts"] - mp])
            depths.append(x["seller_pts"])
            for i, (lo, hi) in enumerate(DEPTH_BUCKETS):
                if x["seller_pts"] >= lo and (hi is None or x["seller_pts"] < hi):
                    buckets[i].append(x["y"] - my)
                    break
    empty = {
        "skus": len(eligible),
        "observations": len(ys),
        "uplift_per_point": None,
        "t": None,
        "r2": None,
        "elasticity": None,
        "reliable": False,
        "seller_depth": _r(_mean(depths), 2) if depths else None,
    }
    curve = [
        {
            "lo": lo,
            "hi": hi,
            "weeks": len(buckets.get(i, [])),
            "index": _r(math.exp(_mean(buckets[i])), 3) if buckets.get(i) else None,
        }
        for i, (lo, hi) in enumerate(DEPTH_BUCKETS)
    ]
    if not xs or _std([x[0] for x in xs]) < 1e-6:
        return {**empty, "curve": curve}
    use_platform = _std([x[1] for x in xs]) >= 1e-6
    fit = ols(
        [r if use_platform else r[:1] for r in xs],
        ys,
        intercept=False,
        extra_dof=len(eligible),
    )
    if fit is None:
        return {**empty, "curve": curve}
    b, t = fit["beta"][0], fit["t"][0]
    return {
        **empty,
        "uplift_per_point": _r(math.expm1(b)),
        "t": _r(t, 2),
        "r2": _r(fit["r2"], 3),
        "elasticity": _r(-b * (100 - _mean(depths)), 2),
        "reliable": t is not None and abs(t) >= T_RELIABLE,
        "curve": curve,
    }


def build_price_elasticity(
    units: list[SaleUnit],
    names: dict[str, str | None],
    costs: dict[str, float | None],
    first: date,
    last: date,
    fee_rate: float = DEFAULT_FEE_RATE,
) -> dict[str, Any]:
    """Informe completo. Función pura."""
    by_sku = build_weekly(units, first, last)
    rows = []
    for sku, weeks in by_sku.items():
        fit = fit_sku(weeks, costs.get(sku), fee_rate)
        rows.append({"sku": sku, "name": names.get(sku), "cost": costs.get(sku), **fit})
    rank = {"responds": 0, "inverse": 1, "no_response": 2, None: 3}
    rows.sort(key=lambda r: (rank[r["effect"]], -abs(r["t"] or 0), -r["units"]))
    summary = {
        "skus": len(rows),
        "measured": sum(1 for r in rows if r["status"] == "ok"),
        "responds": sum(1 for r in rows if r["effect"] == "responds"),
        "no_response": sum(1 for r in rows if r["effect"] == "no_response"),
        "inverse": sum(1 for r in rows if r["effect"] == "inverse"),
        "pays": sum(1 for r in rows if r["decision"] == "pays"),
        "loses": sum(1 for r in rows if r["decision"] == "loses"),
        "weeks": len(complete_weeks(first, last)),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "fee_rate": fee_rate,
        "min_weeks": MIN_WEEKS,
        "min_units": MIN_UNITS,
        "min_std": MIN_STD,
        "t_reliable": T_RELIABLE,
    }
    return {"summary": summary, "pooled": fit_pooled(by_sku), "skus": rows}


# ------------------------------------------------------------------------------------------ lectura
async def price_elasticity_report(
    session: AsyncSession,
    *,
    start: date | None = None,
    end: date | None = None,
    account: str | None = None,
    fee_rate: float = DEFAULT_FEE_RATE,
) -> dict[str, Any]:
    """Carga las unidades de TikTok Shop del rango y arma el informe. Solo lectura."""
    acc = select(Account.id).where(Account.channel_code == "tiktok_shop")
    if account:
        acc = acc.where(Account.name == account)
    q = select(OrderSnapshot.order_date, OrderSnapshot.items).where(
        OrderSnapshot.account_id.in_(acc),
        OrderSnapshot.is_sample.is_(False),
        OrderSnapshot.status.not_in(NOT_A_SALE),
    )
    if start:
        q = q.where(OrderSnapshot.order_date >= start)
    if end:
        q = q.where(OrderSnapshot.order_date <= end)
    units: list[SaleUnit] = []
    names: dict[str, str | None] = {}
    days: list[date] = []
    for day, items in (await session.execute(q)).all():
        days.append(day)
        for it in items or []:
            sku, sale = it.get("seller_sku"), _num(it.get("sale_price"))
            if not sku or sale <= 0:
                continue
            names.setdefault(sku, it.get("product_name"))
            units.append(
                SaleUnit(
                    day,
                    sku,
                    sale,
                    _num(it.get("original_price")),
                    _num(it.get("seller_discount")),
                    _num(it.get("platform_discount")),
                )
            )
    if not days:
        today = date.today()
        return build_price_elasticity(
            [], {}, {}, start or today, end or today, fee_rate
        )
    first, last = start or min(days), end or max(days)

    hist = await load_cost_history(session)
    product_ids = dict((await session.execute(select(Product.sku, Product.id))).all())
    costs: dict[str, float | None] = {}
    for sku in names:
        pid = product_ids.get(sku)
        cost = float(hist.unit_cost(pid, last)) if pid is not None else 0.0
        costs[sku] = cost if cost > 0 else None
    return build_price_elasticity(units, names, costs, first, last, fee_rate)
