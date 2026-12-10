"""Compras en el flujo de caja: cuánto dinero SALE por las órdenes en producción, los embarques en tránsito y (opcional)
los pedidos que sugiere el Planificador, contra lo que se espera cobrar.

Fuentes (todas ya cargadas, no hay datos nuevos que capturar):
  * `ops.supply_line`      órdenes en producción y embarques en tránsito del Excel del tracker (cantidad y fechas).
  * `ops.inbound_receipt`  el costo más reciente por SKU, con su desglose FOB / arancel / flete (reporte de aterrizaje).
  * costo unitario vigente (historial de costos) cuando el SKU aún no tiene recepción.
  * `cash_projection`      lo que se espera cobrar de las liquidaciones.

Condiciones de pago (parámetros; el Excel no trae las fechas de pago de cada orden):
  * Producción: el FOB se paga `fob_days_before` días antes de la llegada a bodega; arancel y flete, al llegar.
  * Tránsito: el FOB se da por pagado (`transit_fob_paid`); arancel y flete, al llegar.
  * Pedidos sugeridos: FOB el día de pedir (`order_by`) y arancel y flete al llegar (`order_by` + tiempo de entrega).
  * SKU sin desglose (solo costo vigente): todo el importe se trata como FOB en producción y como costo de llegada en
    tránsito. Sin ningún costo: la línea no suma dinero y se cuenta en `without_cost`.
  * Una fecha ya vencida se paga «mañana»: es dinero que sigue debiéndose. Sin fecha de llegada, la línea no entra a la
    serie y se informa aparte (`undated`).

Solo lectura. Es una proyección con esos supuestos, no un calendario de pagos real.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cashflow_forecast import cash_projection
from app.models import InboundReceipt
from app.planner import Params, PlannerData, build_report, load_planner_data

DEFAULT_HORIZON_DAYS = 60
DEFAULT_FOB_DAYS_BEFORE = 30
MAX_EVENTS = 200
SOURCES = ("production", "transit", "suggested")


def latest_unit_costs(receipts: list[InboundReceipt]) -> dict[str, dict[str, float]]:
    """Desglose FOB y arancel+flete por unidad de la recepción más reciente de cada SKU (clave en mayúsculas)."""
    by_sku: dict[str, dict[date, list[InboundReceipt]]] = defaultdict(lambda: defaultdict(list))
    for r in receipts:
        by_sku[r.sku.strip().upper()][r.received_date].append(r)
    out: dict[str, dict[str, float]] = {}
    for sku, days in by_sku.items():
        rows = days[max(days)]
        qty = sum(r.qty for r in rows)
        if qty <= 0:
            continue
        out[sku] = {
            "fob": sum(r.qty * float(r.fob_unit) for r in rows) / qty,
            "landed": sum(r.qty * (float(r.duty_unit) + float(r.freight_unit)) for r in rows) / qty,
        }
    return out


def _split(sku: str, fallback_unit_cost: float, costs: dict[str, dict[str, float]], *, whole_as: str) -> tuple[float, float, str]:
    """(FOB por unidad, costo de llegada por unidad, base del dato). `whole_as` dice dónde cae un costo sin desglose."""
    c = costs.get(sku.upper())
    if c and (c["fob"] > 0 or c["landed"] > 0):
        return c["fob"], c["landed"], "receipt"
    if fallback_unit_cost > 0:
        return (fallback_unit_cost, 0.0, "cost") if whole_as == "fob" else (0.0, fallback_unit_cost, "cost")
    return 0.0, 0.0, "missing"


def _event(when: date, today: date, sku: str, kind: str, source: str, amount: float, reference: str, qty: int, basis: str) -> dict[str, Any]:
    due = max(when, today + timedelta(days=1))
    return {
        "date": due.isoformat(), "sku": sku, "kind": kind, "source": source, "amount": amount,
        "reference": reference, "qty": qty, "basis": basis, "overdue": when <= today,
    }


def build_events(
    data: PlannerData, report: dict[str, Any], costs: dict[str, dict[str, float]], today: date, *,
    fob_days_before: int, transit_fob_paid: bool, include_suggested: bool, lead_days: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pagos proyectados y lo que quedó fuera: líneas sin fecha y SKU sin costo."""
    unit_cost = {sku: inp.unit_cost for sku, inp in data.inputs.items()}
    master = {sku.upper(): sku for sku in data.inputs}
    events: list[dict[str, Any]] = []
    undated = {"lines": 0, "qty": 0}
    without_cost: set[str] = set()

    for s in data.supply_rows:
        sku = master.get(s.sku.strip().upper())
        if sku is None or s.qty <= 0:
            continue  # SKU desconocido: ya lo reporta el control del Planificador
        arrival = s.eta_warehouse or s.eta_fba
        if arrival is None:
            undated["lines"] += 1
            undated["qty"] += s.qty
            continue
        whole_as = "fob" if s.kind == "production" else "landed"
        fob_u, landed_u, basis = _split(sku, unit_cost.get(sku, 0.0), costs, whole_as=whole_as)
        if basis == "missing":
            without_cost.add(sku)
            continue
        ref = s.container or s.reference or s.vendor_po or ""
        if s.kind == "production" and fob_u:
            events.append(_event(arrival - timedelta(days=fob_days_before), today, sku, "fob", "production", fob_u * s.qty, ref, s.qty, basis))
        elif s.kind == "transit" and fob_u and not transit_fob_paid:
            events.append(_event(arrival, today, sku, "fob", "transit", fob_u * s.qty, ref, s.qty, basis))
        if landed_u:
            events.append(_event(arrival, today, sku, "landed", s.kind, landed_u * s.qty, ref, s.qty, basis))

    if include_suggested:
        for r in report["rows"]:
            if r["order_qty"] <= 0 or not r["order_by"]:
                continue
            fob_u, landed_u, basis = _split(r["sku"], r["unit_cost"], costs, whole_as="fob")
            if basis == "missing":
                without_cost.add(r["sku"])
                continue
            order_day = date.fromisoformat(r["order_by"])
            if fob_u:
                events.append(_event(order_day, today, r["sku"], "fob", "suggested", fob_u * r["order_qty"], "", r["order_qty"], basis))
            if landed_u:
                arrival = order_day + timedelta(days=lead_days)
                events.append(_event(arrival, today, r["sku"], "landed", "suggested", landed_u * r["order_qty"], "", r["order_qty"], basis))
    return events, {"undated": undated, "without_cost": sorted(without_cost)}


def combine(events: list[dict[str, Any]], inflow: dict[str, float], today: date, horizon_days: int) -> dict[str, Any]:
    """Serie diaria de salidas (compras), entradas (cobros esperados) y saldo acumulado neto."""
    end = today + timedelta(days=horizon_days)
    out_by_day: dict[str, dict[str, float]] = defaultdict(lambda: {"fob": 0.0, "landed": 0.0})
    beyond = 0.0
    for e in events:
        if date.fromisoformat(e["date"]) > end:
            beyond += e["amount"]
        else:
            out_by_day[e["date"]][e["kind"]] += e["amount"]
    series, cumulative = [], 0.0
    lowest: dict[str, Any] | None = None
    first_negative: str | None = None
    for offset in range(1, horizon_days + 1):
        day = (today + timedelta(days=offset)).isoformat()
        fob, landed = out_by_day[day]["fob"], out_by_day[day]["landed"]
        cash_in = inflow.get(day, 0.0)
        cumulative += cash_in - fob - landed
        series.append({"date": day, "fob": fob, "landed": landed, "outflow": fob + landed, "inflow": cash_in, "cumulative": cumulative})
        if lowest is None or cumulative < lowest["cumulative"]:
            lowest = {"date": day, "cumulative": cumulative}
        if first_negative is None and cumulative < 0:
            first_negative = day
    in_horizon = [e for e in events if date.fromisoformat(e["date"]) <= end]
    return {
        "series": series,
        "summary": {
            "outflow_total": sum(e["amount"] for e in in_horizon),
            "outflow_fob": sum(e["amount"] for e in in_horizon if e["kind"] == "fob"),
            "outflow_landed": sum(e["amount"] for e in in_horizon if e["kind"] == "landed"),
            "outflow_by_source": {s: sum(e["amount"] for e in in_horizon if e["source"] == s) for s in SOURCES},
            "outflow_beyond_horizon": beyond,
            "inflow_expected": sum(p["inflow"] for p in series),
            "net": cumulative,
            "lowest_point": lowest,
            "first_negative_date": first_negative,
        },
    }


async def purchases_cashflow_report(
    session: AsyncSession,
    *,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    fob_days_before: int = DEFAULT_FOB_DAYS_BEFORE,
    transit_fob_paid: bool = True,
    include_suggested: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    params = Params()
    data = await load_planner_data(session, today)
    report = build_report(data, params)
    costs = latest_unit_costs(list((await session.scalars(select(InboundReceipt))).all()))
    events, left_out = build_events(
        data, report, costs, today, fob_days_before=fob_days_before, transit_fob_paid=transit_fob_paid,
        include_suggested=include_suggested, lead_days=params.lead,
    )
    projection = await cash_projection(session, horizon_days=horizon_days, today=today)
    inflow = {p["date"]: p["known"] + p["projected"] for p in projection["series"]}
    out = combine(events, inflow, today, horizon_days)
    events.sort(key=lambda e: (e["date"], -e["amount"]))
    return {
        "params": {
            "horizon_days": horizon_days, "fob_days_before": fob_days_before,
            "transit_fob_paid": transit_fob_paid, "include_suggested": include_suggested,
        },
        "has_supply_data": any(k in report["snapshots"] for k in ("production", "transit")),
        "channels_covered": projection["channels_covered"],
        **out,
        **left_out,
        "events": events[:MAX_EVENTS],
    }
