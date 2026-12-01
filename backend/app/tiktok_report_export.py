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


def _readme_lines(report: dict[str, Any]) -> list[tuple[str, Any]]:
    m = report["meta"]
    return [
        ("Ventana del reporte", f"{m['window'][0]} a {m['window'][1]}"),
        ("Ventana de comparación", f"{m['previous_window'][0]} a {m['previous_window'][1]}"),
        ("Filtros activos", "; ".join(m.get("filters") or []) or "Ninguno (tienda completa)"),
        ("Familia", m.get("family") or "Todas (tienda completa)"),
        ("Canceladas", "Incluidas (definición de Seller Center)" if m.get("include_cancelled") else "Excluidas"),
        ("Generado", m.get("generated_at")),
        ("Órdenes en la base",
         f"{m.get('snapshot_orders')} (del {m.get('first_order_day')} al {m.get('last_order_day')})"),
        ("Último día en Analytics oficial", m.get("last_analytics_day")),
        ("Última liquidación (fee)", m.get("last_settlement_fee")),
        ("Zona horaria", "Fechas de órdenes en hora del Pacífico (como Seller Center)."),
    ]


# --------------------------------------------------------------------------------------- Excel
def _write_table(ws: Any, r: int, table: dict[str, Any]) -> int:
    ws.cell(r, 1, table["name"]).font = H2
    r += 1
    rows = table["rows"]
    if not rows:
        ws.cell(r, 1, "(sin filas en el periodo)").font = NOTE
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
            elif isinstance(v, str) and v.startswith("PENDIENTE"):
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


def to_xlsx(report: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    ws["A1"] = "TikTok Shop US — datos para la presentación mensual"
    ws["A1"].font, ws["A1"].fill = H1, H1_FILL
    r = 3
    for k, v in _readme_lines(report):
        ws.cell(r, 1, k).font = Font(bold=True)
        ws.cell(r, 2, _cell_value(v))
        r += 1
    r += 1
    ws.cell(r, 1, "Última sincronización exitosa por fuente").font = H2
    for f in report["meta"].get("freshness", []):
        r += 1
        ws.cell(r, 1, _cell_value(f.get("job_type")))
        ws.cell(r, 2, _cell_value(f.get("last_success")))
    r += 2
    ws.cell(r, 1, "Hojas incluidas").font = H2
    for s in report["sections"]:
        r += 1
        ws.cell(r, 1, s["sheet"])
        ws.cell(r, 2, f"[{s['label']}] {s['title']} — {len(s['tables'])} tabla(s)")
    r += 2
    ws.cell(r, 1, "PENDIENTE: datos que no exponen las APIs (llenar a mano)").font = H2
    r += 1
    for j, h in enumerate(("Diapositiva", "Fuente", "Qué falta"), 1):
        c = ws.cell(r, j, h)
        c.font, c.fill = HEAD, HEAD_FILL
    for row in MANUAL:
        r += 1
        for j, v in enumerate(row, 1):
            c = ws.cell(r, j, v)
            c.fill = PENDING
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 70
    ws.column_dimensions["C"].width = 90

    for s in report["sections"]:
        w = wb.create_sheet(s["sheet"][:31])
        w["A1"] = s["title"]
        w["A1"].font, w["A1"].fill = H1, H1_FILL
        w["A2"] = f"Etiqueta: {s['label']}"
        w["A2"].fill, w["A2"].font = LABEL_FILL, Font(bold=True)
        r = 3
        for n in s["notes"]:
            c = w.cell(r, 1, safe_text("• " + n))
            c.font = NOTE
            if "PENDIENTE" in n or "ERROR" in n:
                c.fill = PENDING
            r += 1
        r += 1
        first = r
        for t in s["tables"]:
            r = _write_table(w, r, t)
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


def to_csv_zip(report: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        lines = [f"{k}: {v}" for k, v in _readme_lines(report)]
        lines += ["", "Archivos (uno por tabla):"]
        for s in report["sections"]:
            lines.append(f"- {s['sheet']}: {s['title']} [{s['label']}]")
            lines += [f"    nota: {n}" for n in s["notes"]]
            for t in s["tables"]:
                name = f"{_slug(s['id'])}__{_slug(t['id'].split('.', 1)[-1])}.csv"
                lines.append(f"    {name}: {t['name']} ({len(t['rows'])} filas)")
                body = table_csv(t["rows"]) if t["rows"] else (BOM + "(sin filas)\r\n").encode("utf-8")
                z.writestr(name, body)
        lines += ["", "PENDIENTE: datos que no exponen las APIs (llenar a mano):"]
        lines += [f"- {a} | {b} | {c}" for a, b, c in MANUAL]
        z.writestr("README.txt", (BOM + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    return buf.getvalue()
