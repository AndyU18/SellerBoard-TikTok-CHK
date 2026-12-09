"""Control del inventario: reemplaza la hoja «Control» del tracker con revisiones automáticas.

Cada hallazgo trae un `code` estable y sus `data` (números y nombres), nunca una frase: el frontend lo redacta en el
idioma elegido. Gravedad: high (el plan no es confiable o se pierde venta), medium (revisar), low (informativo).
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from app.planner import PlannerData

STALE_DAYS = 7  # una foto de bodega o de órdenes más vieja que esto se avisa
OVERDUE_GRACE_DAYS = 3  # días de holgura antes de dar una llegada por atrasada
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _issue(code: str, severity: str, sku: str | None = None, **data: Any) -> dict[str, Any]:
    return {"code": code, "severity": severity, "sku": sku, "data": data}


def run_control(data: PlannerData) -> dict[str, Any]:
    today: date = data.today
    issues: list[dict[str, Any]] = []

    # 1) Fotos que faltan o están viejas
    for kind in ("warehouse", "production", "transit"):
        snap = data.snapshots.get(kind)
        if snap is None:
            issues.append(_issue("missing_snapshot", "high" if kind == "warehouse" else "medium", kind=kind))
        else:
            age = (today - snap["imported_at"].date()).days
            if age > STALE_DAYS:
                issues.append(_issue("stale_snapshot", "medium", kind=kind, days=age))

    # 2) Líneas de tránsito / producción repetidas (misma orden, SKU, cantidad y fecha)
    keys = Counter(
        (s.kind, s.reference, s.container, s.sku.upper(), s.qty, s.eta_warehouse, s.eta_fba) for s in data.supply_rows
    )
    for (kind, reference, _, sku, qty, _, _), times in keys.items():
        if times > 1:
            issues.append(_issue("duplicate_supply", "high", sku, kind=kind, reference=reference, qty=qty, times=times))

    # 3) Llegadas atrasadas
    for s in data.supply_rows:
        eta = s.eta_fba or s.eta_warehouse
        if eta is not None and eta < today - timedelta(days=OVERDUE_GRACE_DAYS):
            issues.append(
                _issue(
                    "overdue_supply", "medium", s.sku,
                    kind=s.kind, reference=s.reference, qty=s.qty, eta=eta.isoformat(), days=(today - eta).days,
                )
            )

    # 4) SKU que no existen como producto
    for u in data.unmatched:
        issues.append(_issue("unmatched_sku", "medium", u["sku"], where=u["where"], qty=u["qty"]))

    # 5) Bodega con más comprometido que existencias
    for w in data.wh_rows:
        if w.committed > w.on_hand > 0:
            issues.append(_issue("committed_over_on_hand", "low", w.sku, on_hand=float(w.on_hand), committed=float(w.committed)))

    # 6) Por SKU: vende sin tener nada, o tiene stock sin costo
    for sku, inp in data.inputs.items():
        sold = sum(inp.units30.values())
        on_hand = sum(inp.stock.values()) + inp.wh
        if sold > 0 and on_hand + inp.transit + inp.production == 0:
            issues.append(_issue("sales_without_stock", "high", sku, units=sold))
        if on_hand > 0 and inp.unit_cost <= 0:
            issues.append(_issue("stock_without_cost", "low", sku, units=on_hand))

    issues.sort(key=lambda i: (SEVERITY_ORDER[i["severity"]], i["code"], i["sku"] or ""))
    return {
        "summary": {
            "total": len(issues),
            **{s: sum(1 for i in issues if i["severity"] == s) for s in SEVERITY_ORDER},
        },
        "issues": issues,
    }
