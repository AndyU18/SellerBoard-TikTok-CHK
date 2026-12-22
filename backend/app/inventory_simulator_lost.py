"""Demanda perdida por quiebres de stock, reconstruida desde las ventas diarias.

No hay un historial de existencias (solo la foto de hoy), así que un quiebre se infiere: dentro de la temporada, una racha
de días seguidos con ventas muy por debajo de lo que la forma de temporada y el ritmo vecino predicen, con ventas antes y
después (si no hay ventas antes es un lanzamiento; si no hay después, el producto se retiró). Las unidades que faltaron
se suman a la demanda base, porque lo vendido subestima lo que el mercado habría comprado.

Es una inferencia, no un dato: el resultado dice cuántos días y unidades supone, y el simulador lo muestra como aviso.
Funciones puras: no tocan la base. Módulo hoja (no importa el motor del simulador).

    units    unidades vendidas por día relativo a Thanksgiving (los días sin fila son 0)
    shape    participación de cada día en la temporada (offset -> parte)
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from typing import Any

LOW_FRACTION = 0.15  # un día "caído" vende menos de esta parte de lo esperado
MIN_EXPECTED = 2.0  # días con menos de estas unidades esperadas no se pueden distinguir de un día lento
MIN_RUN = 3  # días seguidos mínimos para llamarlo quiebre
NEIGHBOR_DAYS = 14  # a cada lado de la racha, para estimar el ritmo que había
MIN_NEIGHBORS = 5  # días con venta necesarios en los vecinos; si no, se usa el ritmo de toda la temporada
MAX_LOST_SHARE = (
    0.5  # lo perdido no pasa de esta parte de la demanda total reconstruida
)
MIN_SHARE_TO_WARN = 0.05


def _runs(flagged: list[int]) -> list[list[int]]:
    """Agrupa offsets consecutivos y descarta las rachas más cortas que `MIN_RUN`."""
    out: list[list[int]] = []
    for k in flagged:
        if out and k == out[-1][-1] + 1:
            out[-1].append(k)
        else:
            out.append([k])
    return [r for r in out if len(r) >= MIN_RUN]


def estimate_lost(
    units: dict[int, float],
    shape: dict[int, float],
    last_offset: int,
    anchor: date,
    *,
    with_daily: bool = False,
) -> dict[str, Any]:
    """Rachas de quiebre y unidades perdidas de una temporada. `last_offset`: último día con datos (temporada abierta)."""
    ks = [k for k in sorted(shape) if k <= last_offset and shape[k] > 0]
    ratio = {k: units.get(k, 0.0) / shape[k] for k in ks}
    selling = [r for r in ratio.values() if r > 0]
    observed = sum(units.get(k, 0.0) for k in ks)
    empty: dict[str, Any] = {"units": 0.0, "days": 0, "share": 0.0, "runs": []}
    if len(selling) < MIN_NEIGHBORS or observed <= 0:
        return empty
    level = median(selling)
    flagged = [
        k
        for k in ks
        if level * shape[k] >= MIN_EXPECTED
        and units.get(k, 0.0) <= LOW_FRACTION * level * shape[k]
    ]
    flagged_set = set(flagged)
    runs: list[dict[str, Any]] = []
    for run in _runs(flagged):
        first, last = run[0], run[-1]
        before = any(
            units.get(k, 0.0) > 0 for k in ks if k < first and k not in flagged_set
        )
        after = any(
            units.get(k, 0.0) > 0 for k in ks if k > last and k not in flagged_set
        )
        if not (before and after):
            continue
        near = [
            ratio[k]
            for k in ks
            if (first - NEIGHBOR_DAYS <= k < first or last < k <= last + NEIGHBOR_DAYS)
            and k not in flagged_set
            and ratio[k] > 0
        ]
        local = median(near) if len(near) >= MIN_NEIGHBORS else level
        daily = {k: max(0.0, local * shape[k] - units.get(k, 0.0)) for k in run}
        lost = sum(daily.values())
        runs.append(
            {
                "start_offset": first,
                "end_offset": last,
                "start": (anchor + timedelta(days=first)).isoformat(),
                "end": (anchor + timedelta(days=last)).isoformat(),
                "days": len(run),
                "lost": lost,
                # con `with_daily`: unidades perdidas por día relativo (para recortar a un rango de fechas)
                **({"daily": daily} if with_daily else {}),
            }
        )
    total = sum(r["lost"] for r in runs)
    cap = (
        observed * MAX_LOST_SHARE / (1 - MAX_LOST_SHARE)
    )  # lo perdido <= MAX_LOST_SHARE del total reconstruido
    if total > cap:
        scale = cap / total
        for r in runs:
            r["lost"] *= scale
            if with_daily:
                r["daily"] = {k: v * scale for k, v in r["daily"].items()}
        total = cap
    return {
        "units": total,
        "days": sum(r["days"] for r in runs),
        "share": total / (observed + total) if observed + total > 0 else 0.0,
        "runs": runs,
    }
