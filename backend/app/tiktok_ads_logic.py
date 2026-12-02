"""Lógica pura del apartado TikTok Ads: catálogo de métricas, agregación, fatiga creativa y reglas.

Sin red ni base de datos: recibe filas ya leídas (las de `app.connectors.tiktok_ads_hub`) y devuelve filas y
propuestas. Así se prueba entera con datos sintéticos.

Convenciones:
- Las métricas aditivas (gasto, impresiones, clics...) se suman al agrupar; las razones (CTR, CPC, CPM, CPA,
  tasa de conversión) se RECALCULAN desde las sumas, nunca se promedian. `frequency` y `average_video_play` no
  se pueden recalcular: se promedian ponderadas por impresiones.
- CTR y tasa de conversión van en porcentaje (1.2 = 1.2 %), como las entrega TikTok.
- Una métrica que TikTok no entrega es `None`, no cero: cero significaría "no pasó nada".
"""

from __future__ import annotations

import io
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

Row = dict[str, Any]

# id -> (etiqueta, tipo de formato, mejor si es mayor, aditiva)
METRICS: dict[str, tuple[str, str, bool | None, bool]] = {
    "spend": ("Gasto", "money", None, True),
    "impressions": ("Impresiones", "int", True, True),
    "reach": ("Alcance", "int", True, True),
    "clicks": ("Clics", "int", True, True),
    "ctr": ("CTR (%)", "pct", True, False),
    "cpc": ("CPC", "money", False, False),
    "cpm": ("CPM", "money", False, False),
    "conversion": ("Conversiones", "int", True, True),
    "cost_per_conversion": ("Costo por conversión", "money", False, False),
    "conversion_rate": ("Tasa de conversión (%)", "pct", True, False),
    "frequency": ("Frecuencia", "num", None, False),
    "video_play_actions": ("Reproducciones de video", "int", True, True),
    "video_watched_2s": ("Vistas de 2 s", "int", True, True),
    "video_watched_6s": ("Vistas de 6 s", "int", True, True),
    "average_video_play": ("Segundos promedio vistos", "num", True, False),
    "likes": ("Me gusta", "int", True, True),
    "comments": ("Comentarios", "int", True, True),
    "shares": ("Compartidos", "int", True, True),
    "follows": ("Seguidores nuevos", "int", True, True),
}
ADDITIVE = tuple(m for m, spec in METRICS.items() if spec[3])
WEIGHTED = ("frequency", "average_video_play")  # promedio ponderado por impresiones
DEFAULT_METRICS = ("spend", "impressions", "clicks", "ctr", "cpc", "cpm", "conversion", "cost_per_conversion")
LEVELS = ("campaign", "adgroup", "ad")
OPERATORS: dict[str, Callable[[float, float], bool]] = {
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b, "==": lambda a, b: a == b,
}


def metric_catalog() -> list[dict[str, Any]]:
    return [{"id": k, "label": v[0], "kind": v[1], "higher_is_better": v[2], "additive": v[3]} for k, v in METRICS.items()]


def pick(raw: Row, *keys: str, default: Any = None) -> Any:
    """Primer valor presente entre varias claves posibles (TikTok cambia nombres entre versiones)."""
    for key in keys:
        if raw.get(key) not in (None, ""):
            return raw[key]
    return default


def num(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def ratio(a: float | None, b: float | None, scale: float = 1.0) -> float | None:
    if a is None or not b:
        return None
    return round(a / b * scale, 4)


# --- agregación -------------------------------------------------------------------------------------------


def aggregate(rows: list[Row], keys: tuple[str, ...], metrics: tuple[str, ...] | list[str]) -> list[Row]:
    """Agrupa por `keys` sumando lo aditivo y recalculando las razones desde las sumas."""
    groups: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        g = groups.setdefault(tuple(r.get(k) for k in keys), {"sums": defaultdict(float), "seen": set(),
                                                              "w": defaultdict(float), "wsum": defaultdict(float)})
        for m in ADDITIVE:
            v = num(r.get(m))
            if v is not None:
                g["sums"][m] += v
                g["seen"].add(m)
        imp = num(r.get("impressions")) or 0.0
        for m in WEIGHTED:
            v = num(r.get(m))
            if v is not None and imp > 0:
                g["w"][m] += v * imp
                g["wsum"][m] += imp
    out: list[Row] = []
    for key, g in groups.items():
        s = {m: (g["sums"][m] if m in g["seen"] else None) for m in ADDITIVE}
        row: Row = dict(zip(keys, key, strict=True))
        derived = {
            **s,
            "ctr": ratio(s["clicks"], s["impressions"], 100),
            "cpc": ratio(s["spend"], s["clicks"]),
            "cpm": ratio(s["spend"], s["impressions"], 1000),
            "cost_per_conversion": ratio(s["spend"], s["conversion"]),
            "conversion_rate": ratio(s["conversion"], s["clicks"], 100),
            "frequency": ratio(g["w"]["frequency"], g["wsum"]["frequency"]),
            "average_video_play": ratio(g["w"]["average_video_play"], g["wsum"]["average_video_play"]),
        }
        for m in metrics:
            row[m] = round(derived[m], 4) if isinstance(derived.get(m), float) else derived.get(m)
        out.append(row)
    return out


def totals(rows: list[Row], metrics: list[str]) -> Row:
    """Fila de totales del reporte (recalcula las razones sobre todo el conjunto)."""
    agg = aggregate([{**r, "_all": "total"} for r in rows], ("_all",), metrics)
    return {m: agg[0].get(m) for m in metrics} if agg else dict.fromkeys(metrics)


# --- estructura (campañas, grupos y anuncios) ------------------------------------------------------------


def normalize_entity(level: str, raw: Row) -> Row:
    """Campos comunes de una campaña, grupo de anuncios o anuncio, sea cual sea el nombre que use TikTok."""
    id_key, name_key = {"campaign": ("campaign_id", "campaign_name"), "adgroup": ("adgroup_id", "adgroup_name"),
                        "ad": ("ad_id", "ad_name")}[level]
    return {
        "level": level,
        "id": str(raw.get(id_key, "")),
        "name": raw.get(name_key),
        "status": pick(raw, "operation_status", "opt_status"),
        "secondary_status": raw.get("secondary_status"),
        "objective": raw.get("objective_type"),
        "budget": num(raw.get("budget")),
        "budget_mode": raw.get("budget_mode"),
        "campaign_id": str(raw["campaign_id"]) if raw.get("campaign_id") else None,
        "adgroup_id": str(raw["adgroup_id"]) if raw.get("adgroup_id") else None,
        "optimization_goal": raw.get("optimization_goal"),
        "created_at": pick(raw, "create_time", "created_time"),
        "modified_at": pick(raw, "modify_time", "modified_time"),
        "video_id": raw.get("video_id") if level == "ad" else None,
    }


def merge_metrics(entities: list[Row], report_rows: list[Row], level: str, metrics: list[str]) -> list[Row]:
    """Pega a cada entidad sus métricas del periodo (None si TikTok no devolvió fila: nunca tuvo entrega)."""
    id_dim = {"campaign": "campaign_id", "adgroup": "adgroup_id", "ad": "ad_id"}[level]
    by_id = {str(r.get(id_dim)): r for r in aggregate(report_rows, (id_dim,), metrics)}
    return [{**e, "metrics": {m: by_id.get(e["id"], {}).get(m) for m in metrics}} for e in entities]


# --- audiencias, píxeles, creativos y leads (normalizadores) ---------------------------------------------


def normalize_custom_audience(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "custom_audience_id", "audience_id", default="")),
        "name": raw.get("name"),
        "type": pick(raw, "audience_type", "audience_sub_type"),
        "size": num(pick(raw, "cover_num", "audience_size")),
        "valid": raw.get("is_valid"),
        "expiring": raw.get("is_expiring"),
        "expires_at": pick(raw, "expired_time", "expire_time"),
        "shared": raw.get("shared"),
        "created_at": pick(raw, "create_time", "created_time"),
    }


def normalize_saved_audience(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "saved_audience_id", "audience_id", default="")),
        "name": raw.get("name"),
        "created_at": pick(raw, "create_time", "created_time"),
        "targeting": sorted(k for k, v in (raw.get("targeting") or {}).items() if v not in (None, [], "", {})),
    }


def normalize_pixel(raw: Row) -> Row:
    events = raw.get("events") or []
    return {
        "id": str(pick(raw, "pixel_id", default="")),
        "code": raw.get("pixel_code"),
        "name": raw.get("pixel_name"),
        "status": pick(raw, "status", "pixel_status"),
        "category": raw.get("pixel_category"),
        "mode": raw.get("pixel_setup_mode"),
        "created_at": pick(raw, "create_time", "created_time"),
        "events": [str(pick(e, "event_type", "event_name", default="")) for e in events if isinstance(e, dict)],
    }


def normalize_video(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "video_id", "material_id", default="")),
        "name": pick(raw, "file_name", "display_name"),
        "duration": num(raw.get("duration")),
        "size": num(raw.get("size")),
        "width": num(raw.get("width")),
        "height": num(raw.get("height")),
        "preview_url": pick(raw, "preview_url", "video_cover_url", "url"),
        "cover_url": pick(raw, "video_cover_url", "cover_url"),
        "format": raw.get("format"),
        "created_at": pick(raw, "create_time", "created_time"),
    }


def normalize_image(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "image_id", "material_id", default="")),
        "name": pick(raw, "file_name", "display_name"),
        "width": num(raw.get("width")),
        "height": num(raw.get("height")),
        "size": num(raw.get("size")),
        "url": pick(raw, "image_url", "url"),
        "created_at": pick(raw, "create_time", "created_time"),
    }


def normalize_portfolio(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "creative_portfolio_id", "portfolio_id", default="")),
        "name": pick(raw, "creative_portfolio_name", "portfolio_name", "name"),
        "type": pick(raw, "creative_portfolio_type", "portfolio_type"),
        "created_at": pick(raw, "create_time", "created_time"),
    }


def normalize_page(raw: Row) -> Row:
    return {
        "id": str(pick(raw, "page_id", default="")),
        "name": pick(raw, "title", "page_name", "name"),
        "status": raw.get("status"),
        "type": pick(raw, "page_type", "type"),
        "created_at": pick(raw, "create_time", "created_time"),
    }


# --- fatiga creativa --------------------------------------------------------------------------------------

FATIGUE_MIN_IMPRESSIONS = 1000  # por mitad del periodo: con menos, el CTR es ruido
FATIGUE_DROP = 0.25  # caída de CTR que se llama "fatiga"
RISK_DROP = 0.12  # caída que se marca "en riesgo"
FATIGUE_MIN_DAYS = 6
FATIGUE_ORDER = {"fatigado": 0, "en_riesgo": 1, "estable": 2, "sin_datos": 3}


def _sum(rows: list[Row], metric: str) -> float:
    return sum(num(r.get(metric)) or 0 for r in rows)


def _window(rows: list[Row], first: str | None, before: str | None) -> Row:
    """Impresiones, clics, CTR y CPM de los días en [first, before) (sin límite si es None)."""
    sel = [r for r in rows if (first is None or r["stat_time_day"] >= first) and (before is None or r["stat_time_day"] < before)]
    imp, clk, spend = _sum(sel, "impressions"), _sum(sel, "clicks"), _sum(sel, "spend")
    return {"impressions": imp, "clicks": clk, "ctr": ratio(clk, imp, 100), "cpm": ratio(spend, imp, 1000)}


def fatigue(daily: list[Row], id_key: str = "ad_id") -> list[Row]:
    """Compara la primera mitad con la segunda del periodo, por anuncio, con el CTR y el CPM.

    daily = filas por anuncio y día (`stat_time_day`, impressions, clicks, spend). Estados: fatigado
    (CTR cae >= 25 %), en riesgo (>= 12 %), estable, o sin datos suficientes."""
    by_ad: dict[str, list[Row]] = defaultdict(list)
    for r in daily:
        by_ad[str(r.get(id_key))].append(r)
    out: list[Row] = []
    for ad_id, rows in by_ad.items():
        rows = sorted((r for r in rows if r.get("stat_time_day") and (num(r.get("impressions")) or 0) > 0),
                      key=lambda r: r["stat_time_day"])
        days = sorted({r["stat_time_day"] for r in rows})
        base = {"ad_id": ad_id, "days": len(days), "impressions": _sum(rows, "impressions")}
        if len(days) < FATIGUE_MIN_DAYS:
            out.append({**base, "status": "sin_datos", "ctr_drop": None, "ctr_early": None, "ctr_recent": None,
                        "cpm_change": None})
            continue
        cut = days[len(days) // 2]
        early, recent = _window(rows, None, cut), _window(rows, cut, None)
        drop = round(1 - recent["ctr"] / early["ctr"], 4) if early["ctr"] and recent["ctr"] is not None else None
        enough = early["impressions"] >= FATIGUE_MIN_IMPRESSIONS and recent["impressions"] >= FATIGUE_MIN_IMPRESSIONS
        if drop is None or not enough:
            status = "sin_datos"
        elif drop >= FATIGUE_DROP:
            status = "fatigado"
        elif drop >= RISK_DROP:
            status = "en_riesgo"
        else:
            status = "estable"
        cpm_change = None
        if early["cpm"] and recent["cpm"] is not None:
            cpm_change = ratio(recent["cpm"] - early["cpm"], early["cpm"])
        out.append({**base, "status": status, "ctr_drop": drop, "ctr_early": early["ctr"],
                    "ctr_recent": recent["ctr"], "cpm_change": cpm_change})
    return sorted(out, key=lambda r: (FATIGUE_ORDER[r["status"]], -(r["ctr_drop"] or 0)))


# --- reglas de automatización ----------------------------------------------------------------------------

ACTIONS = ("pause", "enable", "budget_pct", "notify")
MAX_BUDGET_STEP_PCT = 50.0  # una regla no mueve el presupuesto más de 50 % por corrida
MIN_BUDGET = 1.0


@dataclass(frozen=True)
class Rule:
    id: int
    name: str
    level: str
    lookback_days: int
    min_spend: float
    conditions: tuple[dict[str, Any], ...]
    action: str
    action_value: float | None = None
    max_budget: float | None = None


def condition_met(metrics: Row, cond: dict[str, Any]) -> bool:
    """False si la métrica no existe (no se actúa sobre datos que TikTok no entregó)."""
    value = num(metrics.get(cond["metric"]))
    return value is not None and OPERATORS[cond["op"]](value, float(cond["value"]))


def next_budget(current: float, pct: float, rule_max: float | None, cap: float) -> float | None:
    """Presupuesto tras aplicar `pct` % con todos los topes; None si el resultado no es válido."""
    step = max(-MAX_BUDGET_STEP_PCT, min(MAX_BUDGET_STEP_PCT, pct))
    target = round(current * (1 + step / 100), 2)
    if step > 0:
        target = min(target, *(x for x in (rule_max, cap) if x is not None))
    return target if target >= MIN_BUDGET else None


def evaluate_rule(rule: Rule, entities: list[Row], budget_cap: float) -> list[Row]:
    """Propuestas de una regla sobre entidades con `metrics` ya calculadas para su ventana. No escribe nada.

    - Una entidad con gasto menor a `min_spend` no se juzga (evita pausar lo que apenas empezó).
    - pause solo propone sobre lo encendido; enable solo sobre lo apagado.
    - budget_pct cambia el presupuesto actual en `action_value` % (tope: 50 % por corrida, `max_budget` de la
      regla y el tope global); no propone nada si el presupuesto resultante no cambia."""
    proposals: list[Row] = []
    for e in entities:
        m = e.get("metrics") or {}
        if (num(m.get("spend")) or 0) < rule.min_spend:
            continue
        if not all(condition_met(m, c) for c in rule.conditions):
            continue
        reason = " y ".join(f"{METRICS.get(c['metric'], (c['metric'],))[0]} {c['op']} {c['value']}" for c in rule.conditions)
        base = {"rule_id": rule.id, "rule_name": rule.name, "level": e["level"], "entity_id": e["id"],
                "entity_name": e.get("name"), "reason": f"{reason} en {rule.lookback_days} día(s)", "metrics": m}
        status = e.get("status")
        if rule.action == "pause" and status == "ENABLE":
            proposals.append({**base, "action": "pause", "from": "ENABLE", "to": "DISABLE"})
        elif rule.action == "enable" and status == "DISABLE":
            proposals.append({**base, "action": "enable", "from": "DISABLE", "to": "ENABLE"})
        elif rule.action == "notify":
            proposals.append({**base, "action": "notify", "from": None, "to": None})
        elif rule.action == "budget_pct" and rule.action_value and e.get("budget") and e["level"] in ("campaign", "adgroup"):
            new = next_budget(e["budget"], rule.action_value, rule.max_budget, budget_cap)
            if new is not None and new != e["budget"]:
                proposals.append({**base, "action": "budget_pct", "from": e["budget"], "to": new})
    return proposals


# --- exportación ------------------------------------------------------------------------------------------


def rows_to_xlsx(sheet: str, columns: list[tuple[str, str]], rows: list[Row], notes: list[str]) -> bytes:
    """Excel de una sola hoja: notas arriba, encabezados y filas. Texto con = + - @ se neutraliza."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from app.exports import FORMULA_STARTS

    def safe(v: Any) -> Any:
        return "'" + v if isinstance(v, str) and v.startswith(FORMULA_STARTS) else v

    wb = Workbook()
    ws = wb.active
    ws.title = sheet[:31]
    r = 1
    for note in notes:
        ws.cell(r, 1, safe(note)).font = Font(italic=True, size=9)
        r += 1
    r += 1
    for j, (_, label) in enumerate(columns, 1):
        c = ws.cell(r, j, safe(label))
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2563EB")
    for row in rows:
        r += 1
        for j, (key, _) in enumerate(columns, 1):
            ws.cell(r, j, safe(row.get(key)))
    for j in range(1, len(columns) + 1):
        ws.column_dimensions[get_column_letter(j)].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def days_between(start: date, end: date) -> int:
    return (end - start).days + 1
