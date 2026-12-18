"""Genera el Excel del reporte mensual de TikTok Shop para una ventana (solo lectura sobre la base).

Uso (desde backend/):  .venv/Scripts/python.exe scripts/tiktok_month_workbook.py 2026-12-01 2026-12-17 salida.xlsx

Usa el mismo generador que /api/reports/tiktok-monthly/export (app.tiktok_monthly_report.build_report +
app.tiktok_report_export.to_xlsx); la comparación por defecto es la ventana anterior de igual duración.
No escribe en la base de datos ni imprime credenciales.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.tiktok_monthly_report import build_report  # noqa: E402
from app.tiktok_report_export import to_xlsx  # noqa: E402
from app.tiktok_report_schemas import ReportRequest  # noqa: E402


async def main(start: date, end: date, out: Path) -> None:
    params = ReportRequest(start=start, end=end).to_params()
    async with SessionLocal() as session:
        report = await build_report(session, params, "es")
    out.write_bytes(to_xlsx(report, "es"))
    print(f"{out} · {len(report['sections'])} secciones")


if __name__ == "__main__":
    a, b, c = sys.argv[1:4]
    asyncio.run(main(date.fromisoformat(a), date.fromisoformat(b), Path(c)))
