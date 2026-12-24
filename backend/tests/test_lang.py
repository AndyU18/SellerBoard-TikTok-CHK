"""Idioma de los textos del servidor: negociación, catálogo, CSV, PDF, explicación y asistente."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import app
from app import (
    assistant,
    digest,
    explain,
    exports,
    inventory_simulator_export,
    inventory_simulator_lab_export,
    pdf_reports,
    season_alerts,
    season_forecast_export,
)
from app.lang import DEFAULT_LANG, parse_lang, tr
from app.lang_en import EN
from app.platform_text import platform_error, publication_reasons, publication_status
from app.tiktok_ads_logic import METRICS
from app.tiktok_monthly_report import (
    CHANNELS,
    MANUAL,
    SECTIONS,
    ReportParams,
    scope_note,
)

APP_DIR = Path(app.__file__).parent
# Módulos que escriben texto para el usuario y lo pasan por `tr()` / `label()`.
TRANSLATED_MODULES = (
    "exports.py",
    "export_api.py",
    "pdf_reports.py",
    "assistant.py",
    "assistant_api.py",
    "explain.py",
    "tiktok_report_export.py",
    "tiktok_ads_api.py",
    "alerts.py",
    "planner_alerts.py",
    "token_alerts.py",
    "affiliate_alerts.py",
    "inventory_simulator_monitor.py",
    "inventory_simulator_deviation.py",
    "content_sales_api.py",
    "anomalies.py",
    "data_trust_api.py",
    "tiktok_monthly_report.py",
    "digest.py",
    "notify.py",
    "inventory_simulator_api.py",
    "inventory_simulator_export.py",
    "inventory_simulator_lab_export.py",
    "inventory_simulator_scenarios_api.py",
    "inventory_simulator_goals_api.py",
    "season_forecast_export.py",
    "season_alerts.py",
)
PLACEHOLDER = re.compile(r"{(\w+)}")


# ------------------------------------------------------------------------------ negociación


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, "es"),
        ("", "es"),
        ("es", "es"),
        ("en", "en"),
        ("en-US,en;q=0.9,es;q=0.8", "en"),
        ("es-MX,es;q=0.9,en;q=0.5", "es"),
        (
            "fr-FR,fr;q=0.9,en;q=0.8",
            "en",
        ),  # el primero que se soporta, no el primero de la lista
        ("fr", "es"),  # nada soportado -> por defecto
        ("en;q=0,es", "es"),  # q=0 = "no lo quiero"
        ("en;q=abc", "es"),  # peso inválido -> se ignora ese idioma
        ("EN", "en"),
    ],
)
def test_parse_lang(header, expected):
    assert parse_lang(header) == expected


def test_tr_translates_formats_and_falls_back():
    assert tr("es", "Ventas brutas") == "Ventas brutas"
    assert tr("en", "Ventas brutas") == "Gross sales"
    assert (
        tr("en", "texto que no está en el catálogo")
        == "texto que no está en el catálogo"
    )
    assert (
        tr("en", "Generado el {when}", when="2026-01-01") == "Generated on 2026-01-01"
    )
    assert tr("es", "Generado el {when}", when="2026-01-01") == "Generado el 2026-01-01"
    assert (
        tr("en", "{nb}") == "{nb}"
    )  # sin argumentos no se formatea: las llaves literales son seguras
    assert DEFAULT_LANG == "es"


# ------------------------------------------------------------------------------ catálogo


def _literal_calls(path: Path, names: set[str], index: int) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in names
            and len(node.args) > index
            and isinstance(node.args[index], ast.Constant)
            and isinstance(node.args[index].value, str)
        ):
            found.add(node.args[index].value)
    return found


def _column_labels(path: Path) -> set[str]:
    return _literal_calls(path, {"Column"}, 1)


def _required_keys() -> set[str]:
    keys: set[str] = set()
    for name in TRANSLATED_MODULES:
        path = APP_DIR / name
        keys |= (
            _literal_calls(path, {"tr"}, 1)
            | _literal_calls(path, {"label"}, 0)
            | _column_labels(path)
        )
    for export in exports.EXPORTS.values():
        keys |= {export.title, export.description}
    keys |= set(exports._PNL_LABELS.values())
    keys |= set(pdf_reports.SHORT_LABELS.values()) | set(
        pdf_reports.SEVERITY_NAMES.values()
    )
    for _key, _col, _sign, label, worse, better in explain.COMPONENTS:
        keys |= {label, worse, better}
    for row in MANUAL:
        keys |= set(row)
    for section in SECTIONS:
        keys |= {section.sheet, *section.notes, *(t.name for t in section.tables)}
    keys |= {spec[0] for spec in METRICS.values()}
    keys |= {"Nombre", "Día"}  # columnas fijas del reporte de TikTok Ads
    keys |= set(CHANNELS.values())  # canales de atribución del reporte mensual
    # Textos que pasan por `tr()` como variable (no como literal), así que el AST no los ve.
    keys |= {
        "producto",
        "canal",
        "subió",
        "bajó",
        "el volumen",
        "la utilidad por unidad",
        " o más",
        " como máximo",
    }
    keys |= {
        "Entrega a tiempo",
        "Envío a tiempo",
        "Guía de rastreo válida",
        "Cancelaciones por tu culpa",
    }
    keys.add(
        "La utilidad por producto de las demás pantallas no incluye gastos indirectos; este estado de resultados sí."
    )
    keys |= (
        set(digest.LABELS.values())
        | set(digest.SYNC_STATUS_TEXT.values())
        | {"sin ejecuciones"}
    )
    sim = inventory_simulator_export
    keys |= (
        set(sim.CHECKPOINT_LABELS.values())
        | set(sim.EVENT_LABELS.values())
        | set(sim.SCENARIO_LABELS.values())
    )
    keys |= set(sim.WARNING_TEXT.values())
    lab = inventory_simulator_lab_export
    keys |= (
        set(lab.PARAM_LABELS.values())
        | set(lab.KIND_LABELS.values())
        | set(lab.OBJECTIVE_LABELS.values())
    )
    keys |= {text for _, _, text in lab.OPTIMIZE_NOTES}
    keys |= set(season_alerts.KIND_TEXT.values())
    fx = season_forecast_export
    for names in (
        fx.SCENARIO_NAMES,
        fx.MONTH_NAMES,
        fx.STATUS_NAMES,
        fx.KIND_NAMES,
        fx.SEVERITY_NAMES,
        fx.VERDICT_NAMES,
    ):
        keys |= set(names.values())
    keys |= {
        "Mapa de utilidad",
        "Mejores combinaciones",
    }  # nombres de hoja pasados como variable
    return keys


def test_catalog_covers_every_translated_text():
    missing = sorted(_required_keys() - EN.keys())
    assert not missing, "Faltan en app/lang_en.py:\n" + "\n".join(
        repr(m) for m in missing
    )


def test_catalog_placeholders_match_the_source_text():
    bad = [
        (es, en)
        for es, en in EN.items()
        if set(PLACEHOLDER.findall(es)) != set(PLACEHOLDER.findall(en))
    ]
    assert not bad, f"Marcadores distintos entre español e inglés: {bad}"


def test_catalog_has_no_untranslated_copies():
    # Los nombres propios o siglas pueden quedar iguales; un texto con signos del español no.
    same = [es for es, en in EN.items() if es == en and re.search(r"[áéíóúñ¿¡]", es)]
    assert not same, f"Entradas iguales al español (¿falta traducir?): {same}"


# ------------------------------------------------------------------------------ CSV


def test_csv_headers_follow_the_language():
    columns = [
        exports.Column("sku", "SKU"),
        exports.Column("net_profit", "Utilidad neta", "money"),
        exports.Column("ok", "Estado", "bool"),
    ]
    rows = [
        {"sku": "A1", "net_profit": 12.5, "ok": True},
        {"sku": "=A2", "net_profit": 0, "ok": False},
    ]
    es = exports.to_csv(columns, rows).decode("utf-8-sig").splitlines()
    en = exports.to_csv(columns, rows, "en").decode("utf-8-sig").splitlines()
    assert (
        es[0] == "SKU,Utilidad neta,Estado"
        and es[1] == "A1,12.50,Sí"
        and es[2] == "'=A2,0.00,No"
    )
    assert (
        en[0] == "SKU,Net profit,Status"
        and en[1] == "A1,12.50,Yes"
        and en[2] == "'=A2,0.00,No"
    )


def test_every_export_column_has_an_english_label():
    # Los builders crean las columnas al ejecutarse; el AST de `exports.py` las cubre todas.
    labels = _column_labels(APP_DIR / "exports.py")
    assert labels and labels <= EN.keys()


# ------------------------------------------------------------------------------ explicación y asistente


def _change(delta: float) -> dict:
    return {
        "profit_current": 100.0 + delta,
        "profit_previous": 100.0,
        "profit_delta": delta,
    }


def test_headline_in_both_languages():
    cur = dict.fromkeys(
        ["units", *(c[1] for c in explain.COMPONENTS), "net_profit"], 0.0
    )
    prev = {**cur, "gross_sales": 500.0}
    comps_es = explain.component_effects(cur, prev, "es")
    comps_en = explain.component_effects(cur, prev, "en")
    es = explain.build_headline(7, _change(-50.0), comps_es, [], True, "es")
    en = explain.build_headline(7, _change(-50.0), comps_en, [], True, "en")
    assert es.startswith("La utilidad bajó") and "menores ventas" in es
    assert en.startswith("Profit fell") and "lower sales" in en
    assert explain.build_headline(7, _change(0.0), comps_en, [], True, "en").startswith(
        "Profit held steady"
    )
    assert (
        "no sales"
        in explain.build_headline(7, _change(0.0), comps_en, [], False, "en").lower()
    )


def test_assistant_prompt_language_rule():
    assert assistant.system_prompt("es") == assistant.SYSTEM_PROMPT
    en = assistant.system_prompt("en")
    assert "ENGLISH" in en and "Responde en español" not in en
    assert en.startswith(
        assistant.SYSTEM_PROMPT.split("5. ")[0]
    )  # las demás reglas no cambian


def test_deterministic_report_in_english():
    context = {
        "today": "2026-01-10",
        "explain": {
            "headline": "Profit fell $50.",
            "components": [{"label": "Gross sales", "effect": -50.0}],
            "products": [],
            "caveats": ["Data is stale."],
        },
        "alerts": {"counts": {"critical": 1, "warning": 2}},
        "restock": {"summary": {"late": 3, "order_now": 4}},
        "losing_money": {"count": 5},
        "cash": {"summary": {"pending_total": 1200.0}},
    }
    text = assistant.deterministic_report(context, "en")
    assert "**Weekly report** (as of 2026-01-10)" in text
    assert "- Alerts: 1 critical, 2 warnings." in text
    assert "- Reorder: 3 late and 4 to order now." in text
    assert "- Caution: Data is stale." in text
    assert "Informe" not in text and "Ojo" not in text
    assert "**Informe semanal**" in assistant.deterministic_report(
        context
    )  # por defecto, español


# ------------------------------------------------------------------------------ reporte mensual de TikTok


def test_monthly_report_filters_and_scope_notes_follow_the_language():
    from datetime import date

    p = ReportParams(
        start=date(2026, 11, 1),
        end=date(2026, 11, 30),
        prev_start=date(2026, 10, 1),
        prev_end=date(2026, 10, 31),
        skus=frozenset({"TOR-003"}),
        channels=frozenset({"target"}),
        include_cancelled=False,
    )
    assert p.filter_labels() == [
        "SKU TOR-003",
        "canal Target Collaboration (20%)",
        "sin canceladas",
    ]
    assert p.filter_labels("en") == [
        "SKU TOR-003",
        "channel Target Collaboration (20%)",
        "excluding cancelled",
    ]
    assert p.channel_filter_labels("en") == ["channel Target Collaboration (20%)"]
    es = scope_note("canal", "store", ["canal Target"])
    en = scope_note("canal", "store", ["channel Target"], "en")
    assert es.startswith("Filtro de canal") and en == (
        "Filter by channel (channel Target): does not apply (TikTok provides this data only at store level)."
    )
    assert scope_note("producto", "full", ["SKU X"], "en") is None


# ------------------------------------------------------------------------------ textos de plataformas


def test_publication_status_and_reasons_follow_the_language():
    assert publication_status("es", "PUBLISHED") == "Publicado"
    assert publication_status("en", "unpublished") == "Unpublished"
    assert (
        publication_status("en", "SOME_NEW_STATE") == "Some new state"
    )  # código desconocido: se humaniza
    assert (
        publication_status("es", "SOME_NEW_STATE") == "SOME_NEW_STATE"
    )  # y en español pasa igual
    assert (
        publication_status("en", None) is None
        and publication_status("en", "  ") is None
    )
    assert (
        publication_reasons("es", "Missing image; Algo raro")
        == "Falta la imagen; Algo raro"
    )
    assert (
        publication_reasons("en", "missing image; Algo raro")
        == "Missing image; Algo raro"
    )
    assert publication_reasons("en", None) is None


def test_platform_error_translates_known_text_and_passes_the_rest():
    raw = "no autorizado (revisa REDO_API_KEY y REDO_STORE_ID); Walmart 500: caído"
    assert platform_error("es", raw) == raw  # español: tal cual
    assert (
        platform_error("en", raw)
        == "unauthorized (check REDO_API_KEY and REDO_STORE_ID); Walmart 500: caído"
    )
    assert (
        platform_error("en", "falta el permiso user.info.basic")
        == "missing permission user.info.basic"
    )
    assert platform_error(
        "en", "TikTok Creator no respondió tras 3 intentos: ReadTimeout"
    ) == ("TikTok Creator did not respond after 3 attempts: ReadTimeout")
    assert platform_error("en", None) is None


# ------------------------------------------------------------------------------ resumen programado


def _digest(lang: str) -> dict:
    zero = {"gross_sales": 100.0, "net_profit": 20.0, "units": 5, "margin": 0.2}
    product = {
        "sku": "A1",
        "name": "Prod A",
        "units": 5,
        "gross_sales": 100.0,
        "net_profit": 20.0,
    }
    return {
        "period": "daily",
        "lang": lang,
        "label": tr(lang, "Resumen diario"),
        "timezone": "UTC",
        "range": {"start": "2026-11-01", "end": "2026-11-07"},
        "totals": zero,
        "change": {"gross_sales": 0.1, "net_profit": None, "units": 0.0},
        "channels": [
            {"name": "Walmart", "gross_sales": 100.0, "net_profit": 20.0, "units": 5}
        ],
        "best_products": [product],
        "worst_products": [],
        "alerts": {
            "counts": {"critical": 1, "warning": 2, "info": 3},
            "critical_titles": ["T"],
            "critical_more": 2,
        },
        "cash": {"horizon_days": 14, "expected": 50.0, "note": None},
        "sync": [{"label": "Walmart", "status": "failed", "overdue": True}],
    }


def test_digest_renders_in_both_languages():
    es_text = digest.render_text(_digest("es"))
    en_text = digest.render_text(_digest("en"))
    assert "Ventas brutas: $100.00 (+10.0% vs. periodo anterior)" in es_text
    assert "Gross sales: $100.00 (+10.0% vs. previous period)" in en_text
    assert "Net profit: $20.00 (no basis for comparison)" in en_text
    assert "Alerts: 1 critical, 2 warnings, 3 notices" in en_text
    assert "- and 2 more critical" in en_text and "Walmart: failed (overdue)" in en_text
    assert (
        "Cash expected in 14 days: $50.00" in en_text
        and "2026-11-01 to 2026-11-07" in en_text
    )
    assert (
        "Alertas: 1 críticas, 2 de atención, 3 avisos" in es_text
        and "Walmart: falló (atrasada)" in es_text
    )
    slack, html = digest.render_slack(_digest("en")), digest.render_html(_digest("en"))
    assert "*Top products*" in slack and "*Alerts:* 1 critical" in slack
    assert "<h3>By channel</h3>" in html and "<h3>Sync</h3>" in html
    assert "Ventas" not in html and "Ventas" not in slack
    assert "Resumen diario" in digest.render_text(
        {**_digest("es"), "lang": "es"}
    )  # y sin clave `lang`, español
    legacy = {k: v for k, v in _digest("es").items() if k != "lang"}
    assert digest.render_text(legacy) == es_text


# ------------------------------------------------------------------------------ PDF


def _pnl_report() -> dict:
    zero = dict.fromkeys(pdf_reports.MONEY_FIELDS, 0.0) | {"margin": None}
    return {
        "start": "2026-01-01",
        "end": "2026-01-31",
        "months": [
            {
                "month": "2026-01-01",
                "channels": [],
                "total": zero,
                "unallocated_expenses": 0.0,
            }
        ],
        "summary": zero,
        "note": "La utilidad por producto de las demás pantallas no incluye gastos indirectos; este estado de resultados sí.",
    }


def test_pnl_pdf_renders_in_both_languages():
    es = pdf_reports.pnl_pdf(_pnl_report())
    en = pdf_reports.pnl_pdf(_pnl_report(), lang="en")
    assert es.startswith(b"%PDF") and en.startswith(b"%PDF")
    assert es != en
