"""Excel del pronóstico de temporada (ver app.season_forecast) y de su seguimiento contra lo real (ver
app.season_tracking). Una hoja por tema, en el idioma pedido. Reutiliza los estilos y ayudantes del Excel del simulador,
así que los textos que empiezan con = + - @ también se prefijan con comilla.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook

from app.inventory_simulator_export import (
    INT,
    PCT,
    USD,
    WARN_FILL,
    Row,
    _header,
    _pairs,
    _table,
    _title,
    _widths,
)
from app.lang import DEFAULT_LANG, Lang, tr
from app.season_forecast import SCENARIOS

SCENARIO_NAMES = {"low": "Bajo", "base": "Base", "high": "Alto"}
MONTH_NAMES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}
STATUS_NAMES = {
    "below": "Por debajo del rango",
    "within": "Dentro del rango",
    "above": "Por encima del rango",
    "unforecast": "Sin pronóstico",
}
KIND_NAMES = {
    "above": "Vende más de lo pronosticado",
    "below": "Vende menos de lo pronosticado",
    "unforecast": "Vende sin tener pronóstico",
}
SEVERITY_NAMES = {"danger": "Crítica", "warning": "Atención"}
VERDICT_NAMES = {
    "accurate": "El pronóstico va acertado",
    "fair": "El pronóstico va aceptable",
    "off": "El pronóstico va desviado",
    "no_forecast": "Sin pronóstico para comparar",
}


def _month(month: int, lang: Lang) -> str:
    return tr(lang, MONTH_NAMES[month])


def _forecast_sheets(wb: Workbook, forecast: dict[str, Any], lang: Lang) -> None:
    a, dates = forecast["assumptions"], forecast["dates"]
    ws = wb.active
    ws.title = tr(lang, "Resumen")
    _title(
        ws, tr(lang, "Pronóstico de temporada {year}", year=forecast["target_year"]), 7
    )
    rows: list[Row] = [
        (tr(lang, "Inicio de la temporada"), dates["season_start"], None, False),
        (tr(lang, "Pedir a más tardar"), dates["order_by"], None, True),
        (tr(lang, "Pagar al proveedor"), dates["pay_fob"], None, False),
        (tr(lang, "Debe llegar el"), dates["arrive_by"], None, False),
        (
            tr(lang, "Pedido atrasado"),
            tr(lang, "Sí") if dates["late"] else tr(lang, "No"),
            None,
            dates["late"],
        ),
        (tr(lang, "Tiempo de entrega (días)"), a["lead_days"], INT, False),
        (tr(lang, "Margen de seguridad (días)"), a["safety_days"], INT, False),
        (tr(lang, "Crecimiento observado"), a["growth"]["observed"], PCT, False),
        (
            tr(lang, "Parte de las ventas del año que cae en la temporada"),
            a["season_share"],
            PCT,
            False,
        ),
        (
            tr(lang, "Años con historial"),
            ", ".join(str(y) for y in a["history_years"]),
            None,
            False,
        ),
    ]
    head = _pairs(ws, 3, rows) + 1
    _header(
        ws,
        head,
        [
            tr(lang, "Escenario"),
            tr(lang, "Demanda (unidades)"),
            tr(lang, "A comprar (unidades)"),
            tr(lang, "SKU por comprar"),
            tr(lang, "Efectivo FOB"),
            tr(lang, "Efectivo puesto en bodega"),
            tr(lang, "Efectivo total"),
        ],
    )
    _table(
        ws,
        head + 1,
        [
            [
                tr(lang, SCENARIO_NAMES[s]),
                forecast["summary"][s]["demand"],
                forecast["summary"][s]["buy"],
                forecast["summary"][s]["skus_to_buy"],
                forecast["summary"][s]["cash_fob"],
                forecast["summary"][s]["cash_landed"],
                forecast["summary"][s]["cash"],
            ]
            for s in SCENARIOS
        ],
        {2: INT, 3: INT, 4: INT, 5: USD, 6: USD, 7: USD},
        highlight={1},
    )
    _widths(ws, [52, 20, 20, 18, 18, 26, 18])

    ws = wb.create_sheet(tr(lang, "Por SKU"))
    _header(
        ws,
        1,
        [
            tr(lang, "Producto (SKU)"),
            tr(lang, "Nombre"),
            tr(lang, "Disponible"),
            tr(lang, "Demanda bajo"),
            tr(lang, "Demanda base"),
            tr(lang, "Demanda alto"),
            tr(lang, "Comprar bajo"),
            tr(lang, "Comprar base"),
            tr(lang, "Comprar alto"),
            tr(lang, "Costo por unidad"),
            tr(lang, "Efectivo base"),
            tr(lang, "Sin costo cargado"),
        ],
    )
    end = _table(
        ws,
        2,
        [
            [
                r["sku"],
                r["name"] or "",
                r["available"],
                *[r["demand"][s] for s in SCENARIOS],
                *[r["buy"][s] for s in SCENARIOS],
                r["unit_cost"],
                r["cash"]["base"],
                tr(lang, "Sí") if r["no_cost"] else "",
            ]
            for r in forecast["rows"]
        ],
        {3: INT, 4: INT, 5: INT, 6: INT, 7: INT, 8: INT, 9: INT, 10: USD, 11: USD},
    )
    for i, r in enumerate(forecast["rows"]):
        if r["no_cost"] and r["buy"]["base"] > 0:
            for c in range(1, 13):
                ws.cell(row=2 + i, column=c).fill = WARN_FILL
    _widths(ws, [20, 34, 12, 13, 13, 13, 13, 13, 13, 14, 15, 16])
    ws.freeze_panes = ws.cell(row=2, column=3)
    ws.auto_filter.ref = f"A1:L{max(end - 1, 1)}"

    ws = wb.create_sheet(tr(lang, "Curva mensual"))
    years = a["history_years"]
    _header(
        ws,
        1,
        [
            tr(lang, "Mes"),
            tr(lang, "Pronóstico bajo"),
            tr(lang, "Pronóstico base"),
            tr(lang, "Pronóstico alto"),
            *[tr(lang, "Real {year}", year=y) for y in years],
        ],
    )
    _table(
        ws,
        2,
        [
            [
                _month(p["month"], lang),
                *[p[s] for s in SCENARIOS],
                *[p["history"].get(str(y), 0) for y in years],
            ]
            for p in forecast["curve"]
        ],
        dict.fromkeys(range(2, 5 + len(years)), INT),
    )
    _widths(ws, [16, 16, 16, 16, *[14] * len(years)])

    ws = wb.create_sheet(tr(lang, "Efectivo por mes"))
    _header(ws, 1, [tr(lang, "Mes"), *[tr(lang, SCENARIO_NAMES[s]) for s in SCENARIOS]])
    cash = {
        (s, c["month"]): c["amount"]
        for s in SCENARIOS
        for c in forecast["summary"][s]["cash_by_month"]
    }
    months = sorted({month for _s, month in cash})
    _table(
        ws,
        2,
        [[m, *[cash.get((s, m), 0.0) for s in SCENARIOS]] for m in months],
        {2: USD, 3: USD, 4: USD},
    )
    _widths(ws, [14, 18, 18, 18])


def _tracking_sheets(wb: Workbook, tracking: dict[str, Any], lang: Lang) -> None:
    s, acc = tracking["summary"], tracking["accuracy"]
    no_data = tr(lang, "Sin datos")

    def opt(value: float | None) -> float | str:
        return no_data if value is None else value

    ws = wb.create_sheet(tr(lang, "Seguimiento"))
    _title(
        ws,
        tr(lang, "Seguimiento contra lo real {year}", year=tracking["target_year"]),
        5,
    )
    rows: list[Row] = [
        (tr(lang, "Con ventas al"), tracking["as_of"], None, False),
        (tr(lang, "Veredicto"), tr(lang, VERDICT_NAMES[s["verdict"]]), None, True),
        (tr(lang, "Unidades vendidas a la fecha"), s["actual"], INT, False),
        (
            tr(lang, "Unidades esperadas a la fecha"),
            s["expected"]["base"],
            INT,
            False,
        ),
        (tr(lang, "Ritmo contra lo esperado"), opt(s["pace"]), PCT, True),
        (
            tr(lang, "Total proyectado de la temporada"),
            opt(s["projected_total"]),
            INT,
            False,
        ),
        (
            tr(lang, "Pronóstico de la temporada (base)"),
            s["season_forecast"]["base"],
            INT,
            False,
        ),
        (tr(lang, "Error absoluto ponderado"), opt(acc["wape"]), PCT, False),
        (
            tr(lang, "Sesgo (positivo = se pronosticó de más)"),
            opt(acc["bias"]),
            PCT,
            False,
        ),
        (tr(lang, "SKU comparados"), acc["skus"], INT, False),
        (tr(lang, "Dentro del rango"), acc["within_band"], INT, False),
        (tr(lang, "Por encima del rango"), acc["above"], INT, False),
        (tr(lang, "Por debajo del rango"), acc["below"], INT, False),
        (tr(lang, "Sin pronóstico"), acc["unforecast"], INT, False),
    ]
    head = _pairs(ws, 3, rows) + 1
    _header(
        ws,
        head,
        [
            tr(lang, "Mes"),
            tr(lang, "Pronóstico del mes"),
            tr(lang, "Esperado a la fecha"),
            tr(lang, "Real"),
            tr(lang, "Mes transcurrido"),
        ],
    )
    _table(
        ws,
        head + 1,
        [
            [
                _month(m["month"], lang),
                m["forecast"]["base"],
                m["expected_to_date"],
                m["actual"],
                m["elapsed"],
            ]
            for m in tracking["monthly"]
        ],
        {2: INT, 3: INT, 4: INT, 5: PCT},
    )
    _widths(ws, [46, 20, 20, 14, 18])

    ws = wb.create_sheet(tr(lang, "Seguimiento por SKU"))
    _header(
        ws,
        1,
        [
            tr(lang, "Producto (SKU)"),
            tr(lang, "Nombre"),
            tr(lang, "Real"),
            tr(lang, "Esperado bajo"),
            tr(lang, "Esperado base"),
            tr(lang, "Esperado alto"),
            tr(lang, "Diferencia"),
            tr(lang, "Desvío"),
            tr(lang, "Demanda de la temporada (base)"),
            tr(lang, "Estado"),
        ],
    )
    end = _table(
        ws,
        2,
        [
            [
                r["sku"],
                r["name"] or "",
                r["actual"],
                *[r["expected"][k] for k in SCENARIOS],
                r["gap"],
                opt(r["deviation"]),
                r["season_demand"]["base"],
                tr(lang, STATUS_NAMES[r["status"]]),
            ]
            for r in tracking["rows"]
        ],
        {3: INT, 4: INT, 5: INT, 6: INT, 7: INT, 8: PCT, 9: INT},
    )
    _widths(ws, [20, 34, 12, 14, 14, 14, 14, 12, 22, 26])
    ws.freeze_panes = ws.cell(row=2, column=3)
    ws.auto_filter.ref = f"A1:J{max(end - 1, 1)}"

    ws = wb.create_sheet(tr(lang, "Alertas de desvío"))
    _header(
        ws,
        1,
        [
            tr(lang, "Gravedad"),
            tr(lang, "Alerta"),
            tr(lang, "Producto (SKU)"),
            tr(lang, "Nombre"),
            tr(lang, "Real"),
            tr(lang, "Esperado base"),
            tr(lang, "Diferencia"),
            tr(lang, "Desvío"),
        ],
    )
    _table(
        ws,
        2,
        [
            [
                tr(lang, SEVERITY_NAMES[a["severity"]]),
                tr(lang, KIND_NAMES[a["kind"]]),
                a["sku"],
                a["name"] or "",
                a["actual"],
                a["expected"],
                a["gap"],
                opt(a["deviation"]),
            ]
            for a in tracking["alerts"]
        ],
        {5: INT, 6: INT, 7: INT, 8: PCT},
    )
    for i, a in enumerate(tracking["alerts"]):
        if a["severity"] == "danger":
            for c in range(1, 9):
                ws.cell(row=2 + i, column=c).fill = WARN_FILL
    _widths(ws, [12, 34, 20, 34, 12, 14, 14, 12])


def forecast_xlsx(
    forecast: dict[str, Any],
    tracking: dict[str, Any] | None = None,
    lang: Lang = DEFAULT_LANG,
) -> bytes:
    """Excel del pronóstico; con `tracking` en estado `ok`, suma las hojas de seguimiento y de alertas."""
    wb = Workbook()
    _forecast_sheets(wb, forecast, lang)
    if tracking and tracking.get("status") == "ok":
        _tracking_sheets(wb, tracking, lang)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
