"""Un Excel de TikTok Shop por año, desde el primer dato hasta hoy (solo lectura sobre la base).

Uso (desde backend/):  .venv/Scripts/python.exe scripts/tiktok_year_workbook.py [carpeta_de_salida]

Para cada año con datos escribe TikTok_Shop_Datos_<año>.xlsx con:
  * el reporte completo del año (mismo generador que /api/reports/tiktok-monthly/export: todas sus secciones y tablas),
    sobre la ventana [max(1-ene, primer dato), min(31-dic, hoy)] comparada con la ventana anterior de igual duración;
  * las hojas "<aa-mm> <hoja>": el reporte completo de cada mes del año, para ver el detalle mes por mes.
No escribe en la base de datos ni imprime credenciales.
"""

from __future__ import annotations

import asyncio
import calendar
import io
import sys
from datetime import date
from pathlib import Path

import openpyxl
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.tiktok_monthly_report import build_report  # noqa: E402
from app.tiktok_report_export import to_xlsx  # noqa: E402
from app.tiktok_report_schemas import ReportRequest  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "Presentaciones" / "Datos"
EARLIEST_SQL = (
    "select min(d) from ("
    " select min(l.order_date) d from sales.order_line l join sales.account a on a.id = l.account_id where a.channel_code = 'tiktok_shop'"
    " union all select min(order_date) from sales.order_snapshot"
    " union all select min(case_date) from sales.return_case) t"
)


def _copy_sheets(src: openpyxl.Workbook, dst: openpyxl.Workbook, prefix: str) -> None:
    """Copia las hojas de `src` a `dst` con valores y anchos de columna, nombre `<prefix> <hoja>` (máx. 31 letras)."""
    for ws in src.worksheets:
        title = f"{prefix} {ws.title}"[:31]
        new = dst.create_sheet(title)
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    new.cell(row=c.row, column=c.column, value=c.value)
        for letter, dim in ws.column_dimensions.items():
            new.column_dimensions[letter].width = dim.width


async def main(out_dir: Path) -> None:
    today = date.today()
    async with SessionLocal() as session:
        first = (await session.execute(text(EARLIEST_SQL))).scalar_one()
        for year in range(first.year, today.year + 1):
            start = max(date(year, 1, 1), first)
            end = min(date(year, 12, 31), today)
            report = await build_report(session, ReportRequest(start=start, end=end).to_params(), "es")
            wb = openpyxl.load_workbook(io.BytesIO(to_xlsx(report, "es")))
            sheets = len(wb.sheetnames)
            month = date(start.year, start.month, 1)
            while month <= end:
                m_start = max(month, start)
                m_end = min(date(month.year, month.month, calendar.monthrange(month.year, month.month)[1]), end)
                m_report = await build_report(session, ReportRequest(start=m_start, end=m_end).to_params(), "es")
                m_wb = openpyxl.load_workbook(io.BytesIO(to_xlsx(m_report, "es")))
                _copy_sheets(m_wb, wb, f"{month:%y-%m}")
                month = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
            out = out_dir / f"TikTok_Shop_Datos_{year}.xlsx"
            out_dir.mkdir(parents=True, exist_ok=True)
            wb.save(out)
            print(f"{out.name} · {start} a {end} · {sheets} hojas del año + {len(wb.sheetnames) - sheets} mensuales")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT))
