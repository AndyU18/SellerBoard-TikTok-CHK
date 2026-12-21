"""Excel de una simulación (ver app.inventory_simulator): resumen, probabilidades, curva, riesgo por lote, sensibilidad y
supuestos. Una hoja por tema, en el idioma pedido. Los textos que empiezan con = + - @ se prefijan con comilla (sin
inyección de fórmulas), igual que el resto de exportaciones.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.exports import FORMULA_STARTS
from app.lang import DEFAULT_LANG, Lang, tr

TITLE = Font(bold=True, size=14, color="FFFFFF")
TITLE_FILL = PatternFill("solid", fgColor="1F2937")
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="2563EB")
KEY_FILL = PatternFill("solid", fgColor="FEF3C7")
WARN_FILL = PatternFill("solid", fgColor="FDE2E2")
USD, INT, PCT, DEC = '"$"#,##0.00', "#,##0", "0.0%", "0.00"

CHECKPOINT_LABELS = {
    "oct_end": "Fin de octubre",
    "black_friday": "Black Friday",
    "cyber_monday": "Cyber Monday",
    "nov_end": "Fin de noviembre",
    "dec_15": "15 de diciembre",
    "dec_24": "24 de diciembre",
    "dec_31": "31 de diciembre",
    "horizon_end": "Fin del horizonte",
}
EVENT_LABELS = {
    "thanksgiving": "Thanksgiving",
    "black_friday": "Black Friday",
    "cyber_monday": "Cyber Monday",
    "peak": "Pico histórico",
}
SCENARIO_LABELS = {
    "none": "Sin crecimiento",
    "damped": "Crecimiento frenado (el de la simulación)",
    "observed": "Crecimiento observado completo",
}
WARNING_TEXT = {
    "partial_season": "La temporada {cutoff} aún no cierra: se completó con la forma de los años completos.",
    "few_years": "Solo hay {years} años de historia: el nivel y el crecimiento son lo más incierto.",
    "thin_history": "El producto vendió solo {units} unidades la última temporada: usa la demanda manual.",
    "family_economics": "Poco historial propio: precio, comisiones y costo salen de toda la marca.",
    "no_cost": "Sin costo por unidad: la utilidad está sobrestimada. Captúralo.",
    "cost_partial": "Parte de las ventas base no tiene costo cargado: el costo por unidad puede estar subestimado.",
    "no_ads_history": "Sin historial de anuncios del producto: el presupuesto no cambia la demanda.",
    "ads_prior": "La respuesta a anuncios no es estable en las campañas: se usa un valor típico ({beta}).",
    "elasticity_prior": "La elasticidad de precio ({value}) es la medida en TikTok, frágil: revisa el barrido de precios.",
    "lost_demand": "Se infirieron {days} días sin stock en la temporada base (~{units} unidades, {share} de la demanda): se sumaron a la demanda base.",
    "growth_high": "El crecimiento observado ({observed}) es muy alto: no se repite, por eso se frena.",
    "channel_shape_borrowed": "{channel} tiene poca historia: su forma de temporada sale de toda la marca.",
}
CHANNEL_NAMES = {"amazon": "Amazon", "tiktok_shop": "TikTok Shop", "walmart": "Walmart"}


def channel_name(code: str) -> str:
    return CHANNEL_NAMES.get(code, code)


Row = tuple[str, Any, str | None, bool]  # etiqueta, valor, formato, resaltada


def safe(value: Any) -> Any:
    return (
        "'" + value
        if isinstance(value, str) and value.startswith(FORMULA_STARTS)
        else value
    )


def _title(ws: Any, text: str, width: int) -> None:
    ws.cell(row=1, column=1, value=text).font = TITLE
    for c in range(1, width + 1):
        ws.cell(row=1, column=c).fill = TITLE_FILL


def _header(ws: Any, row_no: int, labels: list[str]) -> None:
    for c, label in enumerate(labels, 1):
        cell = ws.cell(row=row_no, column=c, value=label)
        cell.font, cell.fill = HEAD, HEAD_FILL
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )


def _widths(ws: Any, widths: list[int]) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _table(
    ws: Any,
    start: int,
    rows: list[list[Any]],
    fmts: dict[int, str],
    highlight: set[int] | None = None,
) -> int:
    """Escribe filas con formato por columna (1-based); `highlight` son índices de fila a resaltar."""
    for i, row in enumerate(rows):
        for c, value in enumerate(row, 1):
            cell = ws.cell(row=start + i, column=c, value=safe(value))
            if c in fmts and isinstance(value, (int, float)):
                cell.number_format = fmts[c]
            if highlight and i in highlight:
                cell.fill = KEY_FILL
    return start + len(rows)


def _pairs(ws: Any, start: int, rows: list[Row]) -> int:
    for i, (label, value, fmt, key) in enumerate(rows):
        a, b = (
            ws.cell(row=start + i, column=1, value=label),
            ws.cell(row=start + i, column=2, value=safe(value)),
        )
        a.font = Font(bold=True)
        if fmt and isinstance(value, (int, float)):
            b.number_format = fmt
        if key:
            a.fill = b.fill = KEY_FILL
    return start + len(rows)


def _warning(w: dict[str, Any], lang: Lang) -> str:
    values = {k: v for k, v in w.items() if k != "code"}
    if "channel" in values:
        values["channel"] = channel_name(values["channel"])
    for k in ("share", "observed"):
        if k in values:
            values[k] = f"{values[k] * 100:.0f} %"
    for k in ("beta", "value"):
        if k in values:
            values[k] = f"{values[k]:.2f}"
    return tr(lang, WARNING_TEXT[w["code"]], **values)


def _channel_scope(report: dict[str, Any], lang: Lang) -> str:
    channel = report.get("channel")
    if channel == "ALL":
        return tr(lang, "Todos los canales (suma)")
    return channel_name(channel) if channel else tr(lang, "Mezcla de canales")


def simulation_xlsx(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> bytes:
    p, r, cal = report["params"], report["result"], report["calibration"]
    wb = Workbook()
    no_sellout = tr(lang, "No se agota")
    sellout = r["sellout"]

    # ------------------------------------------------------------------ resumen
    ws = wb.active
    ws.title = tr(lang, "Resumen")
    _title(ws, tr(lang, "Simulador de inventario"), 2)
    scope = tr(lang, "Toda la marca") if report["scope"] == "ALL" else report["scope"]
    rows: list[Row] = [
        (tr(lang, "Producto (SKU)"), scope, None, False),
        (tr(lang, "Canal"), _channel_scope(report, lang), None, False),
        (tr(lang, "Unidades del lote"), p["units"], INT, False),
        (tr(lang, "Inicio de venta"), p["start"], None, False),
        (tr(lang, "Fin del horizonte"), p["horizon_end"], None, False),
        (tr(lang, "Precio por unidad"), p["price"], USD, False),
        (tr(lang, "Presupuesto de anuncios"), p["ads_budget"], USD, False),
        (tr(lang, "Costo por unidad"), p["unit_cost"], USD, False),
        (tr(lang, "Flete por unidad"), p["freight_per_unit"], USD, False),
        (tr(lang, "Arancel (% del costo)"), p["duty_rate"], PCT, False),
        (tr(lang, "Costo fijo del lote"), p["lot_fixed_cost"], USD, False),
        (
            tr(lang, "Almacenaje por unidad al mes"),
            p["storage_per_unit_month"],
            USD,
            False,
        ),
        (
            tr(lang, "Costo puesto en bodega por unidad"),
            p["landed_unit_cost"],
            USD,
            False,
        ),
        (tr(lang, "Comisiones (% de la venta)"), p["fee_rate"], PCT, False),
        (tr(lang, "Devoluciones (% de la venta)"), p["refund_rate"], PCT, False),
        (tr(lang, "Crecimiento aplicado"), p["growth"], PCT, False),
        (tr(lang, "Elasticidad de precio"), p["price_elasticity"], DEC, False),
        (tr(lang, "Simulaciones"), p["n_sims"], INT, False),
        ("", "", None, False),
        (
            tr(lang, "Probabilidad de agotarse antes de {date}", date=r["deadline"]),
            r["p_sold_deadline"],
            PCT,
            True,
        ),
        (
            tr(lang, "Probabilidad de agotarse en el horizonte"),
            r["p_sold_out"],
            PCT,
            False,
        ),
        (
            tr(lang, "Agotamiento rápido (10 % de los casos)"),
            sellout["p10"] or no_sellout,
            None,
            False,
        ),
        (
            tr(lang, "Agotamiento típico (50 % de los casos)"),
            sellout["p50"] or no_sellout,
            None,
            True,
        ),
        (
            tr(lang, "Agotamiento lento (90 % de los casos)"),
            sellout["p90"] or no_sellout,
            None,
            False,
        ),
        (tr(lang, "Unidades vendidas (promedio)"), r["units_sold"]["mean"], INT, False),
        (tr(lang, "Sobrante (promedio)"), r["leftover"]["mean"], INT, False),
        (
            tr(lang, "Demanda perdida por faltante (promedio)"),
            r["lost_demand"]["mean"],
            INT,
            False,
        ),
        (tr(lang, "Ingreso neto (promedio)"), r["revenue"]["mean"], USD, False),
        (tr(lang, "Gasto en anuncios (promedio)"), r["ads_spent"]["mean"], USD, False),
        (tr(lang, "Capital invertido en el lote"), r["capital"], USD, False),
        (
            tr(lang, "Utilidad de la temporada (promedio)"),
            r["profit"]["mean"],
            USD,
            True,
        ),
        (
            tr(lang, "Utilidad en el escenario malo (10 %)"),
            r["profit"]["p10"],
            USD,
            False,
        ),
        (
            tr(lang, "Utilidad en el escenario bueno (90 %)"),
            r["profit"]["p90"],
            USD,
            False,
        ),
        (tr(lang, "Probabilidad de pérdida"), r["p_loss"], PCT, False),
    ]
    end = _pairs(ws, 3, rows)
    ws.cell(row=end + 1, column=1, value=tr(lang, "Avisos")).font = Font(bold=True)
    for i, w in enumerate(report["warnings"]):
        ws.cell(row=end + 2 + i, column=1, value=_warning(w, lang)).fill = WARN_FILL
    _widths(ws, [60, 22])

    # ------------------------------------------------------------------ por canal
    if report.get("by_channel"):
        ws = wb.create_sheet(tr(lang, "Por canal"))
        _title(ws, tr(lang, "Demanda y supuestos por canal"), 11)
        _header(
            ws,
            3,
            [
                tr(lang, "Canal"),
                tr(lang, "Forma de temporada"),
                tr(lang, "Demanda esperada"),
                tr(lang, "Parte del total"),
                tr(lang, "Demanda lenta (10 %)"),
                tr(lang, "Demanda típica (50 %)"),
                tr(lang, "Demanda rápida (90 %)"),
                tr(lang, "Precio por unidad"),
                tr(lang, "Presupuesto de anuncios"),
                tr(lang, "Comisiones (% de la venta)"),
                tr(lang, "Crecimiento aplicado"),
            ],
        )
        _table(
            ws,
            4,
            [
                [
                    channel_name(x["channel"]),
                    tr(lang, "Propia")
                    if x["shape_source"] == "own"
                    else tr(lang, "De toda la marca"),
                    round(x["expected_demand"]),
                    x["share"],
                    x["demand_p10"],
                    x["demand_p50"],
                    x["demand_p90"],
                    x["price"],
                    x["ads_budget"],
                    x["fee_rate"],
                    x["growth"],
                ]
                for x in report["by_channel"]
            ],
            {3: INT, 4: PCT, 5: INT, 6: INT, 7: INT, 8: USD, 9: USD, 10: PCT, 11: PCT},
        )
        _widths(ws, [16, 18, 14, 12, 14, 14, 14, 14, 16, 14, 14])

    # ------------------------------------------------------------------ probabilidades
    ws = wb.create_sheet(tr(lang, "Probabilidades"))
    _title(ws, tr(lang, "Probabilidad de que el lote ya esté agotado"), 3)
    _header(
        ws, 3, [tr(lang, "Fecha clave"), tr(lang, "Fecha"), tr(lang, "Probabilidad")]
    )
    _table(
        ws,
        4,
        [
            [tr(lang, CHECKPOINT_LABELS[c["key"]]), c["date"], c["p"]]
            for c in report["checkpoints"]
        ],
        {3: PCT},
    )
    _widths(ws, [26, 14, 14])

    # ------------------------------------------------------------------ curva diaria
    ws = wb.create_sheet(tr(lang, "Curva diaria"))
    _title(ws, tr(lang, "Unidades vendidas acumuladas por día"), 7)
    _header(
        ws,
        3,
        [
            tr(lang, "Fecha"),
            tr(lang, "Evento"),
            tr(lang, "Vendidas acumuladas (escenario lento, 10 %)"),
            tr(lang, "Vendidas acumuladas (típico, 50 %)"),
            tr(lang, "Vendidas acumuladas (rápido, 90 %)"),
            tr(lang, "Demanda esperada del día"),
            tr(lang, "Precio"),
        ],
    )
    events = {e["date"]: e["key"] for e in report["events"]}
    _table(
        ws,
        4,
        [
            [
                c["date"],
                tr(lang, EVENT_LABELS[events[c["date"]]])
                if c["date"] in events
                else "",
                c["sold_p10"],
                c["sold_p50"],
                c["sold_p90"],
                c["demand"],
                c["price"],
            ]
            for c in report["curve"]
        ],
        {3: INT, 4: INT, 5: INT, 6: "0.0", 7: USD},
    )
    _widths(ws, [13, 18, 22, 22, 22, 18, 12])

    # ------------------------------------------------------------------ riesgo por lote
    ws = wb.create_sheet(tr(lang, "Riesgo por lote"))
    _title(ws, tr(lang, "¿Cuántas unidades traer? Riesgo por tamaño de lote"), 9)
    _header(
        ws,
        3,
        [
            tr(lang, "Unidades"),
            tr(lang, "Prob. de agotarse antes de la fecha límite"),
            tr(lang, "Fecha típica de agotamiento"),
            tr(lang, "Sobrante promedio"),
            tr(lang, "Demanda perdida promedio"),
            tr(lang, "Utilidad promedio"),
            tr(lang, "Utilidad en el escenario malo (10 %)"),
            tr(lang, "Probabilidad de pérdida"),
            tr(lang, "Capital invertido"),
        ],
    )
    risk = report["risk_by_units"]
    _table(
        ws,
        4,
        [
            [
                x["units"],
                x["p_sold_deadline"],
                x["sellout_p50"] or no_sellout,
                x["leftover_mean"],
                x["lost_mean"],
                x["profit_mean"],
                x["profit_p10"],
                x["p_loss"],
                x["capital"],
            ]
            for x in risk
        ],
        {1: INT, 2: PCT, 4: INT, 5: INT, 6: USD, 7: USD, 8: PCT, 9: USD},
        {i for i, x in enumerate(risk) if x["current"]},
    )
    _widths(ws, [12, 22, 20, 14, 16, 16, 20, 14, 16])

    # ------------------------------------------------------------------ sensibilidad
    ws = wb.create_sheet(tr(lang, "Sensibilidad"))
    _title(
        ws, tr(lang, "Qué pasa si cambio el precio, los anuncios o el crecimiento"), 6
    )
    heads = [
        tr(lang, "Prob. de agotarse antes de la fecha límite"),
        tr(lang, "Fecha típica de agotamiento"),
        tr(lang, "Utilidad promedio"),
        tr(lang, "Utilidad en el escenario malo (10 %)"),
        tr(lang, "Probabilidad de pérdida"),
    ]

    def tail(x: dict[str, Any]) -> list[Any]:
        return [
            x["p_sold_deadline"],
            x["sellout_p50"] or no_sellout,
            x["profit_mean"],
            x["profit_p10"],
            x["p_loss"],
        ]

    def block(
        row_no: int,
        title: str,
        first: str,
        body: list[list[Any]],
        first_fmt: str | None,
    ) -> int:
        ws.cell(row=row_no, column=1, value=title).font = Font(bold=True, size=12)
        _header(ws, row_no + 1, [first, *heads])
        fmts = {2: PCT, 4: USD, 5: USD, 6: PCT}
        if first_fmt:
            fmts[1] = first_fmt
        return _table(ws, row_no + 2, body, fmts) + 1

    n = block(
        3,
        tr(lang, "Precio"),
        tr(lang, "Precio por unidad"),
        [[x["price"], *tail(x)] for x in report["price_sweep"]],
        USD,
    )
    n = block(
        n,
        tr(lang, "Presupuesto de anuncios"),
        tr(lang, "Presupuesto de anuncios"),
        [[x["budget"], *tail(x)] for x in report["ads_sweep"]],
        USD,
    )
    block(
        n,
        tr(lang, "Crecimiento"),
        tr(lang, "Escenario de crecimiento"),
        [
            [tr(lang, SCENARIO_LABELS[x["scenario"]]), *tail(x)]
            for x in report["growth_sweep"]
        ],
        None,
    )
    _widths(ws, [42, 24, 22, 18, 24, 16])

    # ------------------------------------------------------------------ supuestos
    ws = wb.create_sheet(tr(lang, "Supuestos"))
    _title(ws, tr(lang, "Supuestos y calibración con el historial"), 2)
    ads, growth = cal["ads"], cal["growth"]
    _pairs(
        ws,
        3,
        [
            (tr(lang, "Año base de la temporada"), cal["base_year"], None, False),
            (
                tr(lang, "Unidades de la temporada base (estimadas)"),
                round(cal["base_units"]),
                INT,
                False,
            ),
            (
                tr(lang, "Unidades observadas hasta el corte"),
                round(cal["base_units_observed"]),
                INT,
                False,
            ),
            (tr(lang, "Corte de datos"), cal["cutoff"], None, False),
            (
                tr(lang, "Crecimiento observado entre años completos"),
                growth["observed"],
                PCT,
                False,
            ),
            (
                tr(lang, "Frenado aplicado (fracción del crecimiento observado)"),
                growth["damping"],
                DEC,
                False,
            ),
            (tr(lang, "Precio de referencia"), cal["price_ref"], USD, False),
            (
                tr(lang, "Intensidad de anuncios de referencia ($ por unidad)"),
                ads["rho_ref"],
                USD,
                False,
            ),
            (
                tr(lang, "Respuesta de las ventas a los anuncios (beta)"),
                ads["beta"],
                DEC,
                False,
            ),
            (
                tr(lang, "Saturación de anuncios (curvatura)"),
                p["ads_curvature"],
                "0.000",
                False,
            ),
            (
                tr(lang, "Elasticidad de precio calibrada"),
                cal["elasticity"]["value"],
                DEC,
                False,
            ),
            (
                tr(lang, "Demanda perdida inferida en la temporada base (unidades)"),
                cal["lost_demand"]["units"],
                INT,
                False,
            ),
            (
                tr(lang, "Días sin stock inferidos en la temporada base"),
                cal["lost_demand"]["days"],
                INT,
                False,
            ),
            (
                tr(lang, "Parte de la demanda que no depende de anuncios"),
                p["organic_share"],
                PCT,
                False,
            ),
            (
                tr(lang, "Incertidumbre del nivel de la temporada (sigma)"),
                p["sigma"],
                DEC,
                False,
            ),
            (
                tr(lang, "Valor recuperable del sobrante (% del costo)"),
                p["leftover_recovery"],
                PCT,
                False,
            ),
            (
                tr(lang, "Demanda esperada de la temporada (con anuncios)"),
                round(report["expected_demand"]),
                INT,
                False,
            ),
            (
                tr(lang, "Demanda esperada de la temporada (sin anuncios)"),
                round(report["expected_demand_without_ads"]),
                INT,
                False,
            ),
        ],
    )
    _widths(ws, [60, 20])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
