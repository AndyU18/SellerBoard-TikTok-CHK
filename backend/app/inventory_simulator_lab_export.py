"""Excel del laboratorio del simulador (ver app.inventory_simulator_lab): punto óptimo y casos extremos.

Una hoja por tema, en el idioma pedido, con los mismos ayudantes de formato que el Excel de la simulación.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font

from app.inventory_simulator_export import (
    DEC,
    INT,
    PCT,
    USD,
    Row,
    _header,
    _pairs,
    _table,
    _title,
    _widths,
    channel_name,
)
from app.lang import DEFAULT_LANG, Lang, tr

PARAM_LABELS = {
    "level": "Nivel de demanda",
    "elasticity": "Elasticidad de precio",
    "ads_beta": "Respuesta a anuncios",
    "organic_share": "Demanda sin anuncios",
    "sigma": "Incertidumbre",
    "dispersion": "Ruido diario",
    "price": "Precio real de venta",
    "ads": "Gasto real en anuncios",
    "refunds": "Devoluciones",
    "cost": "Costo por unidad",
    "corr": "Correlación entre canales",
}
PARAM_FORMATS = {
    "level": PCT,
    "organic_share": PCT,
    "sigma": PCT,
    "corr": PCT,
    "ads_beta": DEC,
    "dispersion": "0.0",
}
KIND_LABELS = {
    "baseline": "Base (sin cambios)",
    "collapse": "Tormenta: todo en contra",
    "boom": "Tormenta: todo a favor",
    "mixed": "Combinación aleatoria",
}
OBJECTIVE_LABELS = {
    "mean": "Máxima utilidad promedio",
    "p10": "Máxima utilidad en el escenario malo (10 %)",
}
OPTIMIZE_NOTES = (
    (
        "any_feasible",
        False,
        "Ninguna combinación cumple los topes: se muestra la mejor sin cumplirlos.",
    ),
    (
        "price_at_edge",
        True,
        "El mejor precio está en el borde de lo probado: es una extrapolación; valida con un piloto antes de moverlo tanto.",
    ),
    (
        "ads_at_edge",
        True,
        "El mejor presupuesto de anuncios está en el borde de lo probado: la respuesta a anuncios se conoce poco a ese nivel.",
    ),
    (
        "lot_at_edge",
        True,
        "El lote óptimo está en el borde de los tamaños probados: cambia las unidades del plan y vuelve a buscar.",
    ),
)


def _case_label(c: dict[str, Any], lang: Lang) -> str:
    if c["kind"] == "single" and c.get("param"):
        side = tr(lang, "mínimo") if c["side"] == "low" else tr(lang, "máximo")
        return f"{tr(lang, PARAM_LABELS[c['param']])}: {side}"
    return tr(lang, KIND_LABELS[c["kind"]])


def _scope(report: dict[str, Any], lang: Lang) -> str:
    channel = report.get("channel")
    if channel == "ALL":
        return tr(lang, "Todos los canales (suma)")
    return channel_name(channel) if channel else tr(lang, "Mezcla de canales")


def _sku(report: dict[str, Any], lang: Lang) -> str:
    return tr(lang, "Toda la marca") if report["scope"] == "ALL" else report["scope"]


def _finish(wb: Workbook) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def optimization_xlsx(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> bytes:
    best, cur = report["best"], report["current"]
    wb = Workbook()

    ws = wb.active
    ws.title = tr(lang, "Resumen")
    _title(ws, tr(lang, "Punto óptimo de precio, anuncios y lote"), 2)
    rows: list[Row] = [
        (tr(lang, "Producto (SKU)"), _sku(report, lang), None, False),
        (tr(lang, "Canal"), _scope(report, lang), None, False),
        (
            tr(lang, "Objetivo"),
            tr(lang, OBJECTIVE_LABELS[report["objective"]]),
            None,
            False,
        ),
        (
            tr(lang, "Prob. de pérdida máxima (%)"),
            report["constraints"]["max_p_loss"],
            PCT,
            False,
        ),
        (
            tr(lang, "Prob. mínima de agotarse a tiempo (%)"),
            report["constraints"]["min_p_deadline"],
            PCT,
            False,
        ),
        ("", "", None, False),
        (tr(lang, "Lote óptimo"), best["units"], INT, True),
        (tr(lang, "Precio por unidad"), best["price"], USD, True),
        (tr(lang, "Presupuesto de anuncios"), best["ads_budget"], USD, True),
        (
            tr(lang, "Utilidad de la temporada (promedio)"),
            best["profit_mean"],
            USD,
            True,
        ),
        (
            tr(lang, "Utilidad en el escenario malo (10 %)"),
            best["profit_p10"],
            USD,
            False,
        ),
        (tr(lang, "Probabilidad de pérdida"), best["p_loss"], PCT, False),
        (
            tr(lang, "Probabilidad de agotarse a tiempo"),
            best["p_sold_deadline"],
            PCT,
            False,
        ),
        ("", "", None, False),
        (tr(lang, "Plan actual: lote"), cur["units"], INT, False),
        (tr(lang, "Plan actual: utilidad (promedio)"), cur["profit_mean"], USD, False),
        (tr(lang, "Mejora de utilidad promedio"), report["gain_mean"], USD, True),
        (tr(lang, "Mejora en el escenario malo"), report["gain_p10"], USD, False),
        (tr(lang, "Simulaciones por punto"), report["n_sims"], INT, False),
    ]
    end = _pairs(ws, 3, rows)
    ws.cell(row=end + 1, column=1, value=tr(lang, "Avisos")).font = Font(bold=True)
    notes = [
        text
        for key, warn_when, text in OPTIMIZE_NOTES
        if bool(report[key]) is warn_when
    ]
    for i, text in enumerate(notes):
        ws.cell(row=end + 2 + i, column=1, value=tr(lang, text))
    _widths(ws, [60, 22])

    heads = [
        tr(lang, "Precio por unidad"),
        tr(lang, "Multiplicador de precio"),
        tr(lang, "Presupuesto de anuncios"),
        tr(lang, "Multiplicador de anuncios"),
        tr(lang, "Lote"),
        tr(lang, "Utilidad promedio"),
        tr(lang, "Utilidad en el escenario malo (10 %)"),
        tr(lang, "Probabilidad de pérdida"),
        tr(lang, "Probabilidad de agotarse a tiempo"),
        tr(lang, "Cumple los topes"),
    ]
    fmts = {1: USD, 2: DEC, 3: USD, 4: DEC, 5: INT, 6: USD, 7: USD, 8: PCT, 9: PCT}

    def point_row(g: dict[str, Any]) -> list[Any]:
        return [
            g["price"],
            g["price_factor"],
            g["ads_budget"],
            g["ads_factor"],
            g["units"],
            g["profit_mean"],
            g["profit_p10"],
            g["p_loss"],
            g["p_sold_deadline"],
            tr(lang, "Sí") if g["feasible"] else tr(lang, "No"),
        ]

    for title, points in (
        ("Mapa de utilidad", report["grid"] + report["refined"]),
        ("Mejores combinaciones", report["top"]),
    ):
        ws = wb.create_sheet(tr(lang, title)[:31])
        _title(ws, tr(lang, title), len(heads))
        _header(ws, 3, heads)
        _table(ws, 4, [point_row(g) for g in points], fmts)
        _widths(ws, [16, 14, 18, 14, 10, 16, 20, 14, 18, 12])

    if best["by_channel"]:
        ws = wb.create_sheet(tr(lang, "Por canal"))
        _title(ws, tr(lang, "El óptimo por canal"), 3)
        _header(
            ws,
            3,
            [
                tr(lang, "Canal"),
                tr(lang, "Precio por unidad"),
                tr(lang, "Presupuesto de anuncios"),
            ],
        )
        _table(
            ws,
            4,
            [
                [channel_name(c["channel"]), c["price"], c["ads_budget"]]
                for c in best["by_channel"]
            ],
            {2: USD, 3: USD},
        )
        _widths(ws, [18, 18, 22])

    ws = wb.create_sheet(tr(lang, "Elasticidades"))
    _title(ws, tr(lang, "Elasticidades"), 7)
    curves = report["curves"]
    ws.cell(row=3, column=1, value=tr(lang, "Precio")).font = Font(bold=True, size=12)
    _header(
        ws,
        4,
        [
            tr(lang, "Precio por unidad"),
            tr(lang, "Multiplicador de precio"),
            tr(lang, "Demanda"),
            tr(lang, "Elasticidad"),
            tr(lang, "Margen − anuncios"),
        ],
    )
    n = _table(
        ws,
        5,
        [
            [r["price"], r["factor"], r["demand"], r["elasticity"], r["profit"]]
            for r in curves["price"]
        ],
        {1: USD, 2: DEC, 3: INT, 4: DEC, 5: USD},
    )
    ws.cell(row=n + 1, column=1, value=tr(lang, "Anuncios")).font = Font(
        bold=True, size=12
    )
    _header(
        ws,
        n + 2,
        [
            tr(lang, "Presupuesto de anuncios"),
            tr(lang, "Multiplicador de anuncios"),
            tr(lang, "Demanda"),
            tr(lang, "Unidades extra por $"),
            tr(lang, "Retorno marginal"),
            tr(lang, "Elasticidad"),
            tr(lang, "Margen − anuncios"),
        ],
    )
    _table(
        ws,
        n + 3,
        [
            [
                r["budget"],
                r["factor"],
                r["demand"],
                r["extra_units_per_dollar"],
                r["marginal_return"],
                r["elasticity"],
                r["profit"],
            ]
            for r in curves["ads"]
        ],
        {1: USD, 2: DEC, 3: INT, 4: "0.000", 5: DEC, 6: DEC, 7: USD},
    )
    _widths(ws, [20, 16, 14, 16, 16, 14, 18])
    return _finish(wb)


def stress_xlsx(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> bytes:
    s, profit = report["summary"], report["summary"]["profit"]
    wb = Workbook()

    ws = wb.active
    ws.title = tr(lang, "Resumen")
    _title(ws, tr(lang, "Prueba de estrés: casos extremos"), 2)
    rows: list[Row] = [
        (tr(lang, "Producto (SKU)"), _sku(report, lang), None, False),
        (tr(lang, "Canal"), _scope(report, lang), None, False),
        (tr(lang, "Unidades del lote"), report["units"], INT, False),
        (tr(lang, "Número de casos"), report["n_cases"], INT, False),
        (tr(lang, "Simulaciones por caso"), report["n_sims"], INT, False),
        ("", "", None, False),
        (tr(lang, "Peor caso"), profit["worst"], USD, True),
        (tr(lang, "Utilidad en el 5 % peor de los casos"), profit["p5"], USD, False),
        (tr(lang, "Utilidad en el 25 % peor de los casos"), profit["p25"], USD, False),
        (tr(lang, "Utilidad mediana"), profit["p50"], USD, True),
        (tr(lang, "Utilidad en el 25 % mejor de los casos"), profit["p75"], USD, False),
        (tr(lang, "Utilidad en el 5 % mejor de los casos"), profit["p95"], USD, False),
        (tr(lang, "Mejor caso"), profit["best"], USD, False),
        (tr(lang, "Casos con pérdida"), s["share_losing"], PCT, True),
        (
            tr(lang, "Casos donde se agota a tiempo"),
            s["share_sold_by_deadline"],
            PCT,
            False,
        ),
        ("", "", None, False),
        (
            tr(lang, "Lote de mayor utilidad promedio"),
            report["robust"]["max_mean_units"],
            INT,
            False,
        ),
        (
            tr(lang, "Lote que más aguanta"),
            report["robust"]["max_p10_units"],
            INT,
            True,
        ),
        (
            tr(lang, "Lote con menos casos en pérdida"),
            report["robust"]["min_losing_units"],
            INT,
            False,
        ),
    ]
    _pairs(ws, 3, rows)
    _widths(ws, [60, 22])

    keys = list(report["ranges"])
    ws = wb.create_sheet(tr(lang, "Casos"))
    _title(ws, tr(lang, "Todos los casos"), 6 + len(keys))
    _header(
        ws,
        3,
        [
            tr(lang, "Caso"),
            tr(lang, "Descripción"),
            *[tr(lang, PARAM_LABELS[k]) for k in keys],
            tr(lang, "Demanda"),
            tr(lang, "Utilidad"),
            tr(lang, "Probabilidad de pérdida"),
            tr(lang, "Probabilidad de agotarse a tiempo"),
        ],
    )
    base = 3 + len(keys)
    fmts = {base: INT, base + 1: USD, base + 2: PCT, base + 3: PCT}
    fmts.update({3 + j: PARAM_FORMATS.get(k, DEC) for j, k in enumerate(keys)})
    _table(
        ws,
        4,
        [
            [
                c["id"],
                _case_label(c, lang),
                *[c["values"][k] for k in keys],
                c["demand"],
                c["metrics"]["profit_mean"],
                c["metrics"]["p_loss"],
                c["metrics"]["p_sold_deadline"],
            ]
            for c in report["cases"]
        ],
        fmts,
    )
    _widths(ws, [8, 36, *[16] * len(keys), 12, 16, 14, 18])

    ws = wb.create_sheet(tr(lang, "Qué parámetros mandan"))
    _title(ws, tr(lang, "Qué parámetros mandan"), 2)
    _header(ws, 3, [tr(lang, "Parámetro"), tr(lang, "Correlación con la utilidad")])
    _table(
        ws,
        4,
        [[tr(lang, PARAM_LABELS[d["param"]]), d["corr"]] for d in report["drivers"]],
        {2: DEC},
    )
    _widths(ws, [34, 26])

    ws = wb.create_sheet(tr(lang, "Por lote"))
    _title(ws, tr(lang, "¿Qué lote aguanta mejor?"), 6)
    _header(
        ws,
        3,
        [
            tr(lang, "Unidades"),
            tr(lang, "Utilidad promedio"),
            tr(lang, "10 % peor de los casos"),
            tr(lang, "Peor caso"),
            tr(lang, "Casos con pérdida"),
            tr(lang, "Probabilidad de agotarse a tiempo"),
        ],
    )
    _table(
        ws,
        4,
        [
            [
                x["units"],
                x["profit_mean"],
                x["profit_p10"],
                x["profit_worst"],
                x["share_losing"],
                x["p_sold_deadline"],
            ]
            for x in report["by_size"]
        ],
        {1: INT, 2: USD, 3: USD, 4: USD, 5: PCT, 6: PCT},
        {i for i, x in enumerate(report["by_size"]) if x["current"]},
    )
    _widths(ws, [12, 18, 22, 16, 18, 22])
    return _finish(wb)
