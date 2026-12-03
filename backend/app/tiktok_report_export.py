"""Convierte el reporte mensual de TikTok (app.tiktok_monthly_report) en Excel o en un ZIP de CSV.

- Excel: hoja README (ventana, filtros, frescura de datos, pendientes en rojo) + una hoja por sección,
  con sus notas arriba y una tabla tras otra.
- CSV: un archivo por tabla (UTF-8 con BOM, como el resto de exportaciones) + README.txt, en un ZIP.
- Protección contra inyección de fórmulas: un texto que empiece con = + - @ (o tab / retorno) se
  prefija con comilla simple, así ni Excel ni openpyxl lo tratan como fórmula.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.exports import BOM, FORMULA_STARTS
from app.lang import DEFAULT_LANG, Lang, tr
from app.tiktok_monthly_report import MANUAL

H1 = Font(bold=True, size=14, color="FFFFFF")
H1_FILL = PatternFill("solid", fgColor="1F2937")
H2 = Font(bold=True, size=11, color="111827")
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="2563EB")
LABEL_FILL = PatternFill("solid", fgColor="FEF3C7")
NOTE = Font(italic=True, size=9, color="4B5563")
PENDING = PatternFill("solid", fgColor="FDE2E2")
PCT_HINTS = ("share", "_pct_of", "hit_rate", "ratio")
# Marcas que pintan una nota o celda de rojo, en español e inglés (las notas se arman ya en el idioma pedido).
PENDING_MARKS = ("PENDIENTE", "PENDING", "ERROR")


def safe_text(value: str) -> str:
    return "'" + value if value.startswith(FORMULA_STARTS) else value


def _cell_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str):
        return safe_text(value)
    return value


def _columns(rows: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []
    for row in rows:
        for k in row:
            if k not in cols:
                cols.append(k)
    return cols


def _readme_lines(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> list[tuple[str, Any]]:
    m = report["meta"]
    return [
        (tr(lang, "Ventana del reporte"), tr(lang, "{start} a {end}", start=m["window"][0], end=m["window"][1])),
        (
            tr(lang, "Ventana de comparación"),
            tr(lang, "{start} a {end}", start=m["previous_window"][0], end=m["previous_window"][1]),
        ),
        (
            tr(lang, "Filtros activos"),
            "; ".join(m.get("filters") or []) or tr(lang, "Ninguno (tienda completa)"),
        ),
        (tr(lang, "Familia"), m.get("family") or tr(lang, "Todas (tienda completa)")),
        (
            tr(lang, "Canceladas"),
            tr(lang, "Incluidas (definición de Seller Center)") if m.get("include_cancelled") else tr(lang, "Excluidas"),
        ),
        (tr(lang, "Generado"), m.get("generated_at")),
        (
            tr(lang, "Órdenes en la base"),
            tr(
                lang,
                "{count} (del {first} al {last})",
                count=m.get("snapshot_orders"),
                first=m.get("first_order_day"),
                last=m.get("last_order_day"),
            ),
        ),
        (tr(lang, "Último día en Analytics oficial"), m.get("last_analytics_day")),
        (tr(lang, "Última liquidación (fee)"), m.get("last_settlement_fee")),
        (tr(lang, "Zona horaria"), tr(lang, "Fechas de órdenes en hora del Pacífico (como Seller Center).")),
    ]


# --------------------------------------------------------------------------------------- Excel
def _write_table(ws: Any, r: int, table: dict[str, Any], lang: Lang = DEFAULT_LANG) -> int:
    ws.cell(r, 1, tr(lang, table["name"])).font = H2
    r += 1
    rows = table["rows"]
    if not rows:
        ws.cell(r, 1, tr(lang, "(sin filas en el periodo)")).font = NOTE
        return r + 2
    cols = _columns(rows)
    for j, k in enumerate(cols, 1):
        c = ws.cell(r, j, safe_text(str(k)))
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for row in rows:
        r += 1
        for j, k in enumerate(cols, 1):
            v = _cell_value(row.get(k))
            c = ws.cell(r, j, v)
            if isinstance(v, float):
                pct = any(h in str(k).lower() for h in PCT_HINTS) and abs(v) <= 1.5
                c.number_format = "0.0%" if pct else "#,##0.00"
            elif isinstance(v, str) and v.startswith(PENDING_MARKS[:2]):
                c.fill = PENDING
    return r + 3


def _autosize(ws: Any, first_row: int) -> None:
    widths: dict[int, int] = {}
    for row in ws.iter_rows(min_row=first_row):
        for c in row:
            if c.value is not None:
                widths[c.column] = max(widths.get(c.column, 0), min(len(str(c.value)), 60))
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(10, min(w + 2, 62))


def to_xlsx(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    ws["A1"] = tr(lang, "TikTok Shop US — datos para la presentación mensual")
    ws["A1"].font, ws["A1"].fill = H1, H1_FILL
    r = 3
    for k, v in _readme_lines(report, lang):
        ws.cell(r, 1, k).font = Font(bold=True)
        ws.cell(r, 2, _cell_value(v))
        r += 1
    r += 1
    ws.cell(r, 1, tr(lang, "Última sincronización exitosa por fuente")).font = H2
    for f in report["meta"].get("freshness", []):
        r += 1
        ws.cell(r, 1, _cell_value(f.get("job_type")))
        ws.cell(r, 2, _cell_value(f.get("last_success")))
    r += 2
    ws.cell(r, 1, tr(lang, "Hojas incluidas")).font = H2
    for s in report["sections"]:
        r += 1
        ws.cell(r, 1, tr(lang, s["sheet"]))
        ws.cell(
            r,
            2,
            tr(lang, "[{label}] {title} — {count} tabla(s)", label=s["label"], title=s["title"], count=len(s["tables"])),
        )
    r += 2
    ws.cell(r, 1, tr(lang, "PENDIENTE: datos que no exponen las APIs (llenar a mano)")).font = H2
    r += 1
    for j, h in enumerate((tr(lang, "Diapositiva"), tr(lang, "Fuente"), tr(lang, "Qué falta")), 1):
        c = ws.cell(r, j, h)
        c.font, c.fill = HEAD, HEAD_FILL
    for row in MANUAL:
        r += 1
        for j, v in enumerate(row, 1):
            c = ws.cell(r, j, tr(lang, v))
            c.fill = PENDING
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 90

    for s in report["sections"]:
        w = wb.create_sheet(tr(lang, s["sheet"])[:31])
        w["A1"] = s["title"]
        w["A1"].font, w["A1"].fill = H1, H1_FILL
        w["A2"] = tr(lang, "Etiqueta: {label}", label=s["label"])
        w["A2"].fill, w["A2"].font = LABEL_FILL, Font(bold=True)
        r = 3
        for n in s["notes"]:
            c = w.cell(r, 1, safe_text("• " + tr(lang, n)))
            c.font = NOTE
            if any(mark in n for mark in PENDING_MARKS):  # vale para el texto original y para el ya traducido
                c.fill = PENDING
            r += 1
        r += 1
        first = r
        for t in s["tables"]:
            r = _write_table(w, r, t, lang)
        _autosize(w, first)
        w.column_dimensions["A"].width = max(w.column_dimensions["A"].width or 0, 30)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------------------- CSV
def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    v = _cell_value(value)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:.4f}".rstrip("0").rstrip(".")
    return v


def table_csv(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    cols = _columns(rows)
    writer.writerow([safe_text(str(c)) for c in cols])
    for row in rows:
        writer.writerow([_csv_cell(row.get(c)) for c in cols])
    return (BOM + buf.getvalue()).encode("utf-8")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:60] or "tabla"


def to_csv_zip(report: dict[str, Any], lang: Lang = DEFAULT_LANG) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        lines = [f"{k}: {v}" for k, v in _readme_lines(report, lang)]
        lines += ["", tr(lang, "Archivos (uno por tabla):")]
        for s in report["sections"]:
            lines.append(f"- {tr(lang, s['sheet'])}: {s['title']} [{s['label']}]")
            lines += [tr(lang, "    nota: {note}", note=tr(lang, n)) for n in s["notes"]]
            for t in s["tables"]:
                name = f"{_slug(s['id'])}__{_slug(t['id'].split('.', 1)[-1])}.csv"
                lines.append(
                    f"    {name}: " + tr(lang, "{name} ({count} filas)", name=tr(lang, t["name"]), count=len(t["rows"]))
                )
                body = (
                    table_csv(t["rows"])
                    if t["rows"]
                    else (BOM + tr(lang, "(sin filas)") + "\r\n").encode("utf-8")
                )
                z.writestr(name, body)
        lines += ["", tr(lang, "PENDIENTE: datos que no exponen las APIs (llenar a mano):")]
        lines += [f"- {tr(lang, a)} | {tr(lang, b)} | {tr(lang, c)}" for a, b, c in MANUAL]
        z.writestr("README.txt", (BOM + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    return buf.getvalue()
