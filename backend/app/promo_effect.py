"""Efecto de las promociones y cupones de TikTok Shop en unidades Y en utilidad.

`tiktok_extra_analytics.promotions()` ya mide cuántas unidades/día se venden durante una actividad contra los 14 días
previos. Eso no dice si la promoción dejó dinero: vender más con descuento puede dejar menos utilidad. Aquí se mide:

  - Ventana: los primeros `L = min(días corridos, 30)` días de la actividad contra los `L` días justo antes.
  - Utilidad = ventas netas de descuento - comisiones - envío - reembolsos - COGS (misma cuenta que `sku_profit`;
    la etiqueta de envío por orden no entra porque no se reparte por línea).
  - Control: lo que le pasó en esas mismas ventanas al RESTO del catálogo de TikTok (`baseline_lift`). Si toda la tienda
    crece por temporada, la promoción no se lleva ese crédito: `net_lift` = (1 + lift) / (1 + baseline_lift) - 1.
  - Utilidad incremental = utilidad durante - utilidad antes x (1 + baseline_lift): lo que dejó de más o de menos
    frente a lo que se esperaba sin promoción.

Veredicto: `paid_off` (dejó más de lo esperado y subió ventas), `gave_away` (dejó menos de lo esperado), `neutral`, o
`insufficient` con su motivo (aún no empieza, muy corta, sin historial previo, poco volumen).
Es una comparación observacional: no separa la promoción de la publicidad o los creadores de esos días.

Cupones: no hay ventas atribuibles a un cupón en la API, solo reclamos y canjes. Se estima el costo
(canjes x descuento fijo) y se marcan los que nadie reclama o casi nadie canjea.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import load_cost_history
from app.models import (
    Account,
    OrderLine,
    TikTokShopCoupon,
    TikTokShopPromotion,
    TikTokShopPromotionProduct,
)
from app.tiktok_extra_analytics import CHANNEL, build_crosswalk

MAX_WINDOW_DAYS = 30
MIN_WINDOW_DAYS = 3
MIN_UNITS = 10  # unidades mínimas (antes + durante) para emitir veredicto
LIFT_OK = (
    0.10  # +10 % de unidades sobre el control para decir que la promo movió ventas
)
LIFT_CLIP = (
    -0.9,
    3.0,
)  # el control se acota para que una semana rara no dispare el contrafactual
MIN_CLAIMS = 20  # reclamos mínimos para juzgar la tasa de canje de un cupón
LOW_REDEMPTION = 0.5
VERDICTS = ("paid_off", "gave_away", "neutral", "insufficient")
COUPON_FLAGS = ("unused", "low_redeem")


def _f(value: object) -> float:
    return float(value or 0)  # type: ignore[arg-type]


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _window(begin: date, end: date | None, today: date) -> tuple[int, date, date]:
    """(largo L, inicio de la ventana 'durante', inicio de la ventana 'antes'). L=0 si aún no empieza."""
    if begin > today:
        return 0, begin, begin
    last = min(end, today) if end else today
    running = max((last - begin).days + 1, 1)
    length = min(running, MAX_WINDOW_DAYS)
    return length, begin, begin - timedelta(days=length)


class _Daily:
    """Líneas de TikTok indexadas por día; suma unidades, utilidad y descuento de un conjunto de productos."""

    def __init__(self, lines: list[dict[str, Any]]) -> None:
        self.first_day = min((ln["day"] for ln in lines), default=None)
        self._by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
        for ln in lines:
            self._by_day[ln["day"]].append(ln)

    def total(
        self, start: date, length: int, pids: set[int] | None, *, exclude: bool = False
    ) -> dict[str, float]:
        """Suma en [start, start+length). `pids` None = toda la tienda; `exclude` = todo MENOS esos productos."""
        out = {"units": 0.0, "gross": 0.0, "promo": 0.0, "profit": 0.0}
        for i in range(length):
            for ln in self._by_day.get(start + timedelta(days=i), ()):
                if pids is not None and ((ln["pid"] in pids) == exclude):
                    continue
                out["units"] += ln["units"]
                out["gross"] += ln["gross"]
                out["promo"] += ln["promo"]
                out["profit"] += ln["gross"] - ln["promo"] - ln["cost"]
        return out


def _evaluate(promo: dict[str, Any], daily: _Daily, today: date) -> dict[str, Any]:
    begin, end = promo["begin"], promo["end"]
    row: dict[str, Any] = {
        "id": promo["id"],
        "title": promo["title"],
        "type": promo["type"],
        "status": promo["status"],
        "begin": begin.isoformat() if begin else None,
        "end": end.isoformat() if end else None,
        "scope": "shop" if promo["pids"] is None else "products",
        "products": promo["product_count"],
        "verdict": "insufficient",
        "reason": None,
    }
    if begin is None:
        return {**row, "reason": "no_dates"}
    length, d_start, b_start = _window(begin, end, today)
    if length == 0:
        return {**row, "reason": "not_started"}
    if length < MIN_WINDOW_DAYS:
        return {**row, "days": length, "reason": "too_short"}
    if daily.first_day is None or b_start < daily.first_day:
        return {**row, "days": length, "reason": "no_history"}

    pids = promo["pids"]
    during = daily.total(d_start, length, pids)
    before = daily.total(b_start, length, pids)
    row["days"] = length
    if during["units"] + before["units"] < MIN_UNITS:
        return {**row, "reason": "low_volume"}

    base_lift = None
    if pids is not None:
        base_d = daily.total(d_start, length, pids, exclude=True)
        base_b = daily.total(b_start, length, pids, exclude=True)
        base_lift = _ratio(base_d["units"] - base_b["units"], base_b["units"])
    lo, hi = LIFT_CLIP
    control = min(max(base_lift, lo), hi) if base_lift is not None else 0.0

    lift = _ratio(during["units"] - before["units"], before["units"])
    net_lift = (1 + lift) / (1 + control) - 1 if lift is not None else None
    expected = before["profit"] * (1 + control)
    incremental = during["profit"] - expected

    if incremental < 0:
        verdict = "gave_away"
    elif net_lift is None or net_lift >= LIFT_OK:
        verdict = "paid_off"
    else:
        verdict = "neutral"

    d_units, b_units = during["units"], before["units"]
    row.update(
        verdict=verdict,
        control_clipped=base_lift is not None and not lo <= base_lift <= hi,
        units_before=int(b_units),
        units_during=int(d_units),
        lift=_r(lift, 4) if lift is not None else None,
        baseline_lift=_r(base_lift, 4) if base_lift is not None else None,
        net_lift=_r(net_lift, 4) if net_lift is not None else None,
        profit_before=_r(before["profit"]),
        profit_during=_r(during["profit"]),
        profit_expected=_r(expected),
        incremental_profit=_r(incremental),
        discount_given=_r(during["promo"]),
        discount_rate=_r(during["promo"] / during["gross"], 4)
        if during["gross"]
        else None,
        unit_profit_before=_r(before["profit"] / b_units) if b_units else None,
        unit_profit_during=_r(during["profit"] / d_units) if d_units else None,
    )
    return row


def _overlaps(rows: list[dict[str, Any]], promos: dict[str, dict[str, Any]]) -> None:
    """Marca cuántas otras actividades corrían a la vez sobre los mismos productos: ahí el efecto se mezcla."""
    spans = [
        (r["id"], promos[r["id"]]["begin"], promos[r["id"]]["end"] or date.max)
        for r in rows
        if promos[r["id"]]["begin"]
    ]
    for r in rows:
        mine = promos[r["id"]]
        if not mine["begin"]:
            r["overlaps"] = 0
            continue
        end = mine["end"] or date.max
        n = 0
        for oid, b, e in spans:
            if oid == r["id"] or b > end or e < mine["begin"]:
                continue
            other = promos[oid]["pids"]
            if mine["pids"] is None or other is None or (mine["pids"] & other):
                n += 1
        r["overlaps"] = n


def _coupon_row(c: dict[str, Any]) -> dict[str, Any]:
    claimed, redeemed = c["claimed"], c["redeemed"]
    rate = _ratio(redeemed, claimed) if claimed else None
    flag = None
    if not claimed:
        flag = "unused"
    elif claimed >= MIN_CLAIMS and rate is not None and rate < LOW_REDEMPTION:
        flag = "low_redeem"
    fixed = c["discount_type"] == "AMOUNT_OFF" and c["amount"] is not None
    return {
        "id": c["id"],
        "title": c["title"],
        "status": c["status"],
        "discount_type": c["discount_type"],
        "percent": c["percent"],
        "amount": c["amount"],
        "min_spend": c["min_spend"],
        "scope": c["scope"],
        "segment": c["segment"],
        "claimed": claimed,
        "redeemed": redeemed,
        "redemption_rate": _r(rate, 4) if rate is not None else None,
        "est_cost": _r(redeemed * c["amount"]) if fixed else None,
        "flag": flag,
    }


def build_promo_effect(
    promos: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    coupons: list[dict[str, Any]],
    *,
    today: date,
) -> dict[str, Any]:
    """Veredicto por promoción, resumen por tipo, costo estimado de cupones y descuento mensual. Función pura.

    promos: {id, title, type, status, begin, end, pids (set de productos maestros | None = toda la tienda), product_count}
    lines:  {day, pid, units, gross, promo, cost}  (cost = comisiones + envío + reembolsos + COGS, sin descuento)
    coupons: {id, title, status, discount_type, percent, amount, min_spend, scope, segment, claimed, redeemed}
    """
    daily = _Daily(lines)
    by_id = {p["id"]: p for p in promos}
    rows = [_evaluate(p, daily, today) for p in promos]
    _overlaps(rows, by_id)
    # Fiable = sin otras promos sobre los mismos productos, control dentro de rango y base mínima de ventas.
    # Solo estas se suman: las encimadas se llevarían el mismo efecto varias veces.
    for r in rows:
        r["reliable"] = (
            r["verdict"] != "insufficient"
            and r["overlaps"] == 0
            and not r["control_clipped"]
            and r["units_before"] >= MIN_UNITS
        )
    rows.sort(
        key=lambda r: (
            r["verdict"] == "insufficient",
            -abs(r.get("incremental_profit") or 0),
        )
    )

    judged = [r for r in rows if r["verdict"] != "insufficient"]
    reliable = [r for r in rows if r["reliable"]]
    by_type: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = r["type"] or "—"
        g = by_type.setdefault(
            key,
            {
                "type": key,
                "promotions": 0,
                "judged": 0,
                "reliable": 0,
                "incremental_profit": 0.0,
                **{v: 0 for v in VERDICTS},
            },
        )
        g["promotions"] += 1
        g[r["verdict"]] += 1
        if r["verdict"] != "insufficient":
            g["judged"] += 1
        if r["reliable"]:
            g["reliable"] += 1
            g["incremental_profit"] = _r(
                g["incremental_profit"] + r["incremental_profit"]
            )

    coupon_rows = sorted(
        (_coupon_row(c) for c in coupons), key=lambda c: -(c["est_cost"] or 0)
    )
    months: dict[str, dict[str, float]] = defaultdict(
        lambda: {"gross": 0.0, "promo": 0.0, "units": 0.0}
    )
    for ln in lines:
        m = months[ln["day"].strftime("%Y-%m")]
        m["gross"] += ln["gross"]
        m["promo"] += ln["promo"]
        m["units"] += ln["units"]

    return {
        "summary": {
            "promotions": len(rows),
            "judged": len(judged),
            "paid_off": sum(1 for r in rows if r["verdict"] == "paid_off"),
            "gave_away": sum(1 for r in rows if r["verdict"] == "gave_away"),
            "reliable": len(reliable),
            "incremental_profit": _r(sum(r["incremental_profit"] for r in reliable)),
            "given_away_total": _r(
                sum(
                    -r["incremental_profit"]
                    for r in reliable
                    if r["verdict"] == "gave_away"
                )
            ),
            "coupons": len(coupon_rows),
            "coupon_flagged": sum(1 for c in coupon_rows if c["flag"]),
            "coupon_redeemed": sum(c["redeemed"] for c in coupon_rows),
            "coupon_est_cost": _r(sum(c["est_cost"] or 0 for c in coupon_rows)),
            "window_days": MAX_WINDOW_DAYS,
            "min_units": MIN_UNITS,
        },
        "by_type": sorted(by_type.values(), key=lambda g: g["incremental_profit"]),
        "promotions": rows,
        "coupons": coupon_rows,
        "by_month": [
            {
                "month": k,
                "gross": _r(v["gross"]),
                "discount": _r(v["promo"]),
                "rate": _r(v["promo"] / v["gross"], 4) if v["gross"] else None,
                "units": int(v["units"]),
            }
            for k, v in sorted(months.items())
        ],
    }


async def promo_effect_report(
    session: AsyncSession, *, today: date | None = None
) -> dict[str, Any]:
    """Carga promociones, cupones y líneas de orden de TikTok y arma el informe. Solo lectura."""
    today = today or datetime.now(UTC).date()

    acts = list((await session.scalars(select(TikTokShopPromotion))).all())
    links: dict[str, set[str]] = defaultdict(set)
    for link in await session.scalars(select(TikTokShopPromotionProduct)):
        links[link.activity_id].add(link.product_id)
    cross = await build_crosswalk(session, today, today)

    promos = []
    for a in acts:
        begin, end = _aware(a.begin_at), _aware(a.end_at)
        products = links.get(a.activity_id, set())
        masters = {
            cross.sku_to_master[s]
            for pid in products
            for s in cross.skus_by_product.get(pid, [])
            if s in cross.sku_to_master
        }
        promos.append(
            {
                "id": a.activity_id,
                "title": a.title,
                "type": a.activity_type,
                "status": a.status,
                "begin": begin.date() if begin else None,
                "end": end.date() if end else None,
                # Sin productos = actividad de toda la tienda. Con productos sin enlazar al catálogo: conjunto vacío
                # (no hay ventas que medir, saldrá `low_volume`).
                "pids": masters if products else None,
                "product_count": a.product_count,
            }
        )

    costs = await load_cost_history(session)
    q = (
        select(
            OrderLine.order_date,
            OrderLine.product_id,
            OrderLine.units,
            OrderLine.gross_sales,
            OrderLine.promo,
            OrderLine.platform_fees,
            OrderLine.shipping_cost,
            OrderLine.refund_amount,
        )
        .join(Account, Account.id == OrderLine.account_id)
        .where(Account.channel_code == CHANNEL)
    )
    lines = [
        {
            "day": day,
            "pid": pid,
            "units": units,
            "gross": _f(gross),
            "promo": _f(promo),
            "cost": _f(fees)
            + _f(ship)
            + _f(refund)
            + units * float(costs.unit_cost(pid, day)),
        }
        for day, pid, units, gross, promo, fees, ship, refund in (
            await session.execute(q)
        ).all()
    ]

    coupons = [
        {
            "id": c.coupon_id,
            "title": c.title,
            "status": c.status,
            "discount_type": c.discount_type,
            "percent": _f(c.discount_percent)
            if c.discount_percent is not None
            else None,
            "amount": _f(c.discount_amount) if c.discount_amount is not None else None,
            "min_spend": _f(c.min_spend) if c.min_spend is not None else None,
            "scope": c.product_scope,
            "segment": c.target_segment,
            "claimed": c.claimed_count or 0,
            "redeemed": c.redeemed_count or 0,
        }
        for c in await session.scalars(select(TikTokShopCoupon))
    ]
    return build_promo_effect(promos, lines, coupons, today=today)
