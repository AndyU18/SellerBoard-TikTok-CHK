"""Resultados de las acciones: ¿lo que se marcó como hecho se resolvió de verdad? ¿cuánto dinero se está ignorando?

El Centro de acciones calcula las acciones en cada consulta y solo guarda el estado que les da el equipo
(`ops.action_status`). Este módulo cruza ese estado con lo que el sistema calcula HOY, sin guardar nada nuevo:

* hecha + ya no se calcula   -> `resolved`  (el problema desapareció)
* hecha + se sigue calculando -> `recurring` (se marcó, pero el problema sigue); si se marcó hace menos de
  `GRACE_DAYS` es `pending`: los datos aún pueden no haberse actualizado
* descartada + se sigue calculando -> `ignored` (dinero en juego que se decidió no atender)
* descartada + ya no se calcula    -> `gone`
* pospuesta: `snoozed` (con los días que faltan) o `back` si el plazo ya venció
* si el proveedor de esa acción falló o ya no existe -> `unknown` (no se puede afirmar nada)

Todo el cálculo es puro (`classify`, `summarize`, `findings_for`); el cargador solo lee. Los textos de las lecturas
clave se arman en el cliente con códigos y cifras.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.action_center import ActionItem, collect, effective_status, providers
from app.action_providers import load_providers
from app.models import ActionStatus

GRACE_DAYS: Final = 2  # una acción hecha hace menos días aún puede verse mientras se actualizan los datos
MIN_DONE_FOR_RATE: Final = (
    3  # con menos acciones hechas por tipo, la tasa de resolución no dice nada
)
LOW_RESOLUTION: Final = 0.5


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def classify(
    row: ActionStatus,
    current: dict[str, ActionItem],
    *,
    today: date,
    known_kinds: set[str],
    failed_kinds: set[str],
) -> dict[str, Any]:
    """Un renglón de resultado para una acción con estado guardado."""
    kind = row.item_key.split(":", 1)[0]
    item = current.get(row.item_key)
    status = effective_status(row, today)
    updated = _aware(row.updated_at)
    days_since = max((today - updated.date()).days, 0)
    if kind not in known_kinds or kind in failed_kinds:
        outcome = "unknown"
    elif status == "open":  # pospuesta cuyo plazo venció
        outcome = "back"
    elif status == "snoozed":
        outcome = "snoozed"
    elif status == "done":
        outcome = (
            ("pending" if days_since < GRACE_DAYS else "recurring")
            if item
            else "resolved"
        )
    else:  # dismissed
        outcome = "ignored" if item else "gone"
    return {
        "key": row.item_key,
        "kind": kind,
        "status": status,
        "outcome": outcome,
        "title": item.title if item else None,
        "target": item.target if item else None,
        "impact_usd": round(item.impact_usd, 2) if item else None,
        "note": row.note,
        "by": row.updated_by_email,
        "updated_at": updated,
        "days_since": days_since,
        "snoozed_until": row.snoozed_until if status == "snoozed" else None,
    }


def summarize(rows: list[dict[str, Any]], labels: dict[str, str]) -> dict[str, Any]:
    """Totales y desglose por tipo de acción."""
    by_kind: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "done": 0,
            "resolved": 0,
            "recurring": 0,
            "pending": 0,
            "ignored": 0,
            "ignored_usd": 0.0,
        }
    )
    for r in rows:
        d = by_kind[r["kind"]]
        if r["status"] == "done":
            d["done"] += 1
        if r["outcome"] in ("resolved", "recurring", "pending"):
            d[r["outcome"]] += 1
        if r["outcome"] == "ignored":
            d["ignored"] += 1
            d["ignored_usd"] += r["impact_usd"] or 0.0

    def rate(d: dict[str, Any]) -> float | None:
        judged = d["resolved"] + d["recurring"]
        return round(d["resolved"] / judged, 4) if judged >= MIN_DONE_FOR_RATE else None

    kinds = [
        {
            "kind": k,
            "label": labels.get(k, k),
            **d,
            "ignored_usd": round(d["ignored_usd"], 2),
            "resolution_rate": rate(d),
        }
        for k, d in by_kind.items()
    ]
    kinds.sort(key=lambda k: (-k["ignored_usd"], -k["done"], k["kind"]))
    total = {
        key: sum(r["outcome"] == key for r in rows)
        for key in (
            "resolved",
            "recurring",
            "pending",
            "ignored",
            "gone",
            "snoozed",
            "back",
            "unknown",
        )
    }
    judged = total["resolved"] + total["recurring"]
    return {
        "done": sum(r["status"] == "done" for r in rows),
        **total,
        "resolution_rate": round(total["resolved"] / judged, 4) if judged else None,
        "recurring_usd": round(
            sum(r["impact_usd"] or 0 for r in rows if r["outcome"] == "recurring"), 2
        ),
        "ignored_usd": round(
            sum(r["impact_usd"] or 0 for r in rows if r["outcome"] == "ignored"), 2
        ),
        "kinds": kinds,
    }


def findings_for(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Lecturas clave como código + cifras (el cliente arma el texto en su idioma)."""
    out: list[dict[str, Any]] = []
    if summary["recurring"]:
        out.append(
            {
                "code": "recurring",
                "count": summary["recurring"],
                "usd": summary["recurring_usd"],
            }
        )
    if summary["ignored"]:
        out.append(
            {
                "code": "ignored",
                "count": summary["ignored"],
                "usd": summary["ignored_usd"],
            }
        )
    for k in summary["kinds"]:
        if k["resolution_rate"] is not None and k["resolution_rate"] < LOW_RESOLUTION:
            out.append(
                {
                    "code": "low_resolution",
                    "kind": k["kind"],
                    "label": k["label"],
                    "rate": k["resolution_rate"],
                }
            )
    if (
        summary["resolved"]
        and summary["resolution_rate"] is not None
        and summary["resolution_rate"] >= 0.8
    ):
        out.append(
            {
                "code": "healthy",
                "rate": summary["resolution_rate"],
                "count": summary["resolved"],
            }
        )
    if summary["unknown"]:
        out.append({"code": "unknown", "count": summary["unknown"]})
    return out


async def action_outcomes_report(
    session: AsyncSession, *, today: date | None = None
) -> dict[str, Any]:
    """Resultados de todas las acciones con estado guardado (solo lectura)."""
    today = today or datetime.now(UTC).date()
    load_providers()
    items, errors = await collect(session)
    current = {i.key: i for i in items}
    specs = providers()
    labels = {k: s.label for k, s in specs.items()}
    stored = (await session.scalars(select(ActionStatus))).all()
    failed = {e["kind"] for e in errors}
    rows = [
        classify(r, current, today=today, known_kinds=set(specs), failed_kinds=failed)
        for r in stored
    ]
    for r in rows:
        r["kind_label"] = labels.get(r["kind"], r["kind"])
    rows.sort(key=lambda r: (-(r["impact_usd"] or 0), r["days_since"], r["key"]))
    summary = summarize(rows, labels)
    return {
        "today": today.isoformat(),
        "summary": summary,
        "findings": findings_for(summary),
        "items": rows,
        "errors": errors,
    }
