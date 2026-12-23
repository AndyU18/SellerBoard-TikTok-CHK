"""Escenarios guardados del simulador de inventario y su comparación lado a lado.

Un escenario es el plan que armó el usuario (`body`, el mismo JSON de POST /run: se vuelve a cargar tal cual) más un
resumen de lo que dio al guardarlo (`summary`). Al guardar se corre la simulación y se toma la foto; así dos escenarios
guardados en días distintos se comparan con los números de cuando se armaron (el resumen lleva el corte de datos).

`summarize` y `compare_table` son puras. Las funciones con base no hacen commit: lo agrupa el llamador (como el plan de
distribución). Tabla `ops.simulator_scenario`, ver 20261222000100_simulator_scenarios.sql.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SimulatorScenario

MAX_PER_SKU = 30  # escenarios guardados por producto
MIN_COMPARE, MAX_COMPARE = 2, 6
NAME_MAX = 80

# (clave del resumen, True = más es mejor, False = menos es mejor, None = solo informa)
METRICS: tuple[tuple[str, bool | None], ...] = (
    ("units", None),
    ("price", None),
    ("ads_budget", None),
    ("landed_unit_cost", None),
    ("profit_mean", True),
    ("profit_p10", True),
    ("profit_p90", True),
    ("p_loss", False),
    ("p_sold_deadline", True),
    ("sellout_p50", None),
    ("units_sold_mean", True),
    ("leftover_mean", False),
    ("lost_mean", False),
    ("ads_spent_mean", None),
    ("capital", False),
)


def _is_original():
    """Los escenarios de este simulador no traen `tool` en su plan; los de las herramientas con metas sí (ver
    inventory_simulator_goals.py) y no se mezclan aquí."""
    return SimulatorScenario.body["tool"].as_string().is_(None)


class ScenarioError(ValueError):
    """Un escenario que no se puede guardar o comparar. El mensaje es un código; el API lo traduce."""


def summarize(report: dict[str, Any]) -> dict[str, Any]:
    """Foto de los números que se comparan, sacada del reporte de /run."""
    r, p, cal = report["result"], report["params"], report["calibration"]
    return {
        "units": p["units"],
        "start": p["start"],
        "price": p["price"],
        "ads_budget": p["ads_budget"],
        "unit_cost": p["unit_cost"],
        "landed_unit_cost": p.get("landed_unit_cost", p["unit_cost"]),
        "profit_mean": r["profit"]["mean"],
        "profit_p10": r["profit"]["p10"],
        "profit_p90": r["profit"]["p90"],
        "p_loss": r["p_loss"],
        "p_sold_deadline": r["p_sold_deadline"],
        "sellout_p50": r["sellout"]["p50"],
        "units_sold_mean": r["units_sold"]["mean"],
        "leftover_mean": r["leftover"]["mean"],
        "lost_mean": r["lost_demand"]["mean"],
        "ads_spent_mean": r["ads_spent"]["mean"],
        "capital": r["capital"],
        "expected_demand": report["expected_demand"],
        "cutoff": cal["cutoff"],
        "n_sims": p["n_sims"],
    }


def scenario_row(s: SimulatorScenario, *, with_body: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": s.id,
        "name": s.name,
        "sku": s.sku,
        "channel": s.channel,
        "summary": s.summary,
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }
    if with_body:
        out["body"] = s.body
    return out


def compare_table(scenarios: list[SimulatorScenario]) -> dict[str, Any]:
    """Una fila por métrica con el valor de cada escenario y cuál es el mejor (solo donde hay un sentido claro)."""
    rows = []
    for key, higher_better in METRICS:
        values = [s.summary.get(key) for s in scenarios]
        best = None
        numeric = [(i, v) for i, v in enumerate(values) if isinstance(v, (int, float))]
        if higher_better is not None and len(numeric) >= 2:
            pick = max if higher_better else min
            top = pick(v for _, v in numeric)
            winners = [i for i, v in numeric if v == top]
            best = winners[0] if len(winners) == 1 else None  # empate: nadie se marca
        rows.append({"key": key, "values": values, "best": best})
    return {
        "scenarios": [scenario_row(s) for s in scenarios],
        "metrics": rows,
        "cutoffs": sorted({str(s.summary.get("cutoff")) for s in scenarios}),
    }


async def save_scenario(
    session: AsyncSession,
    *,
    name: str,
    sku: str,
    channel: str | None,
    body: dict[str, Any],
    report: dict[str, Any],
    created_by: str | None,
) -> SimulatorScenario:
    """Guarda el plan y su foto. No hace commit."""
    name = name.strip()
    if not name or len(name) > NAME_MAX:
        raise ScenarioError("name")
    taken = await session.scalar(
        select(func.count())
        .select_from(SimulatorScenario)
        .where(SimulatorScenario.sku == sku, _is_original())
    )
    if (taken or 0) >= MAX_PER_SKU:
        raise ScenarioError("limit")
    row = SimulatorScenario(
        name=name,
        sku=sku,
        channel=channel,
        body=body,
        summary=summarize(report),
        created_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row


async def list_scenarios(
    session: AsyncSession, sku: str | None
) -> list[SimulatorScenario]:
    q = select(SimulatorScenario).order_by(
        SimulatorScenario.created_at.desc(), SimulatorScenario.id.desc()
    )
    q = q.where(_is_original())
    if sku:
        q = q.where(SimulatorScenario.sku == sku)
    return list((await session.scalars(q.limit(200))).all())


async def get_scenarios(
    session: AsyncSession, ids: list[int]
) -> list[SimulatorScenario]:
    """Los escenarios pedidos, en el orden pedido. Falla si falta alguno o si son pocos o demasiados para comparar."""
    ids = list(dict.fromkeys(ids))
    if not MIN_COMPARE <= len(ids) <= MAX_COMPARE:
        raise ScenarioError("count")
    found = {
        s.id: s
        for s in (
            await session.scalars(
                select(SimulatorScenario).where(SimulatorScenario.id.in_(ids))
            )
        ).all()
    }
    if any(i not in found for i in ids):
        raise ScenarioError("missing")
    return [found[i] for i in ids]


async def get_scenario(
    session: AsyncSession, scenario_id: int
) -> SimulatorScenario | None:
    return await session.get(SimulatorScenario, scenario_id)


async def delete_scenario(session: AsyncSession, scenario_id: int) -> bool:
    """Borra un escenario; False si no existía. No hace commit."""
    result = await session.execute(
        delete(SimulatorScenario).where(SimulatorScenario.id == scenario_id)
    )
    return bool(result.rowcount)
