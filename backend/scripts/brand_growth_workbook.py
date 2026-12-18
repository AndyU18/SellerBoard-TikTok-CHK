"""Libro de datos para el informe de crecimiento de la marca Tinsel and Elves (2024, 2025, 2026).

Uso (desde backend/):  .venv/Scripts/python.exe scripts/brand_growth_workbook.py

Fuentes (Documentación-Datos/Nuevos): exports "Unified Transaction" de Amazon 2024 y 2025, ventas XMAS de NetSuite 2025
(Walmart y Wix) y los estados de resultados de Walmart y Wix. De la base (solo lectura): costo landed actual por SKU,
TikTok Shop 2026 (mismo generador del reporte mensual) y Walmart 2026. Escribe un xlsx; no modifica la base.

Marca = familia XMAS (SKU con "XMAS": XMAS-*, FBA-XMAS-*, XMAS-*-FBM, FBM-XMAS-*), la misma regla "Navidad (XMAS)" del
reporte de TikTok. Nativo, Havana Games y Cook Prep Eat son otras marcas de la tienda de Amazon y se excluyen.
COGS de 2024 y 2025 = unidades x costo landed vigente (estimación); SKU sin costo = precio medio x % de COGS medio.
"""

from __future__ import annotations

import asyncio
import calendar
import re
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.tiktok_monthly_report import build_report  # noqa: E402
from app.tiktok_report_schemas import ReportRequest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "Documentación-Datos" / "Nuevos"
OUT = ROOT / "Presentaciones" / "Datos" / "Tinsel_and_Elves_Crecimiento_Datos.xlsx"
AMAZON = {2024: "2024Jan1-2024Dec31CustomUnifiedTransaction.csv", 2025: "2025Jan1-2025Dec30CustomUnifiedTransaction.csv"}
TIKTOK_MONTHS = [(2026, m) for m in range(7, 13)]  # TikTok Shop empieza en julio de 2026
TODAY = date.today()


def base_sku(sku: str) -> str:
    s = re.sub(r"^(FBA|FBM)-", "", str(sku).upper().strip())
    return re.sub(r"-(FBM|FBA)$", "", s)


def is_xmas(sku: object) -> bool:
    return isinstance(sku, str) and "XMAS" in sku.upper()


def amazon_year(year: int) -> pd.DataFrame:
    path = SRC / AMAZON[year]
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    head = next(i for i, ln in enumerate(lines) if ln.startswith('"date/time"'))
    df = pd.read_csv(path, skiprows=head, encoding="utf-8-sig", thousands=",")
    stamp = df["date/time"].str.replace(r"\s+(PST|PDT)$", "", regex=True)
    df["fecha"] = pd.to_datetime(stamp, format="%b %d, %Y %I:%M:%S %p")
    df["mes"] = df["fecha"].dt.strftime("%Y-%m")
    df["sku_base"] = df["sku"].map(lambda v: base_sku(v) if isinstance(v, str) else None)
    df["year"] = year
    return df


def netsuite_sales() -> pd.DataFrame:
    ws = openpyxl.load_workbook(SRC / "2025 ECOMM XMAS SALES.xlsx", data_only=True).active
    rows = []
    for r in ws.iter_rows(values_only=True):
        vals = [c for c in r if c is not None]
        if len(vals) >= 9 and vals[0] in ("Invoice", "Credit Memo"):
            typ, _doc, _po, fecha, cliente, item, desc, qty, price = vals[:9]
            rows.append({"tipo": typ, "fecha": fecha, "cliente": cliente, "sku": item, "producto": desc, "unidades": qty, "precio": price})
    df = pd.DataFrame(rows)
    df["ventas"] = df["unidades"] * df["precio"]
    df["mes"] = pd.to_datetime(df["fecha"]).dt.strftime("%Y-%m")
    return df


def income_statements() -> pd.DataFrame:
    out = []
    for name in ("2025 IncomeStatement - WALMART.xlsx", "2025 IncomeStatement - Wix.com.xlsx"):
        ws = openpyxl.load_workbook(SRC / name, data_only=True).active
        canal = "Walmart" if "WALMART" in name else "Wix.com"
        for r in ws.iter_rows(min_row=6, values_only=True):
            if r[0] and r[1] is not None:
                out.append({"canal": canal, "concepto": r[0], "monto": r[1]})
    return pd.DataFrame(out)


async def from_db() -> tuple[dict[str, float], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    async with SessionLocal() as s:
        cost_rows = (
            await s.execute(
                text("select p.sku, c.cogs_unit from catalog.product_cost_current c join catalog.product p on p.id=c.product_id where upper(p.sku) like 'XMAS%'")
            )
        ).all()
        wm = (
            await s.execute(
                text(
                    "select to_char(l.order_date,'YYYY-MM') mes, p.sku, sum(l.units) unidades, sum(l.gross_sales) ventas, "
                    "sum(coalesce(l.refund_amount,0)) reembolsos from sales.order_line l "
                    "join sales.account a on a.id=l.account_id join catalog.product p on p.id=l.product_id "
                    "where a.channel_code='walmart' and upper(p.sku) like 'XMAS%' group by 1,2 order by 1,2"
                )
            )
        ).all()
        by_family, by_sku = [], []
        for y, m in TIKTOK_MONTHS:
            start = date(y, m, 1)
            if start > TODAY:
                continue
            end = min(TODAY, date(y, m, calendar.monthrange(y, m)[1]))
            rep = await build_report(s, ReportRequest(start=start, end=end, family="navidad").to_params(), "es")
            for sec in rep["sections"]:
                for t in sec["tables"]:
                    if t["id"] == "MIX.by_family":
                        by_family += [{"mes": f"{y}-{m:02d}", "ventana": f"{start} a {end}", **r} for r in t["rows"]]
                    if t["id"] == "MIX.by_sku":
                        by_sku += [{"mes": f"{y}-{m:02d}", **r} for r in t["rows"]]
    costs = {r[0].upper(): float(r[1]) for r in cost_rows if r[1] and float(r[1]) > 0}
    wm_df = pd.DataFrame(wm, columns=["mes", "sku", "unidades", "ventas", "reembolsos"]).astype(
        {"unidades": float, "ventas": float, "reembolsos": float}
    )
    return costs, wm_df, pd.DataFrame(by_family), pd.DataFrame(by_sku)


def cogs_estimate(df: pd.DataFrame, costs: dict[str, float], price_by_sku: dict[str, float]) -> pd.DataFrame:
    ratios = [costs[k] / price_by_sku[k] for k in costs if price_by_sku.get(k)]
    avg_ratio = sum(ratios) / len(ratios) if ratios else 0.35
    df = df.copy()
    df["cogs_unit"] = df["sku_base"].map(costs)
    df["fuente_cogs"] = df["cogs_unit"].map(lambda v: "costo landed" if pd.notna(v) else "estimado (% medio)")
    price = df["ventas"] / df["unidades"].where(df["unidades"] != 0)
    df["cogs_unit"] = df["cogs_unit"].fillna(price * avg_ratio)
    df["cogs"] = df["cogs_unit"] * df["unidades"]
    return df


def main() -> None:
    costs, wm, tt_month, tt_sku = asyncio.run(from_db())
    ax = {y: (lambda d: d[d["sku"].map(is_xmas)])(amazon_year(y)) for y in AMAZON}
    ns = netsuite_sales()
    inc = income_statements()

    monthly = []
    for y, d in ax.items():
        o, r = d[d["type"] == "Order"], d[d["type"] == "Refund"]
        for mes in sorted(d["mes"].unique()):
            om, rm, dm = o[o["mes"] == mes], r[r["mes"] == mes], d[d["mes"] == mes]
            monthly.append(
                {
                    "mes": mes,
                    "canal": "Amazon",
                    "unidades": om["quantity"].sum(),
                    "ventas_producto": om["product sales"].sum(),
                    "descuentos_promo": om["promotional rebates"].sum(),
                    "reembolsos": rm["product sales"].sum(),
                    "comisiones_venta": dm["selling fees"].sum(),
                    "fees_fba": dm["fba fees"].sum(),
                    "otros_fees": dm["other transaction fees"].sum() + dm["other"].sum(),
                    "neto_amazon": dm["total"].sum(),
                }
            )
    amz_month = pd.DataFrame(monthly)

    ordx = pd.concat(ax.values())
    ordx = ordx[ordx["type"] == "Order"]
    price_by_sku = (ordx.groupby("sku_base")["product sales"].sum() / ordx.groupby("sku_base")["quantity"].sum()).to_dict()
    sku_year = (
        ordx.groupby(["year", "sku_base"])
        .agg(unidades=("quantity", "sum"), ventas=("product sales", "sum"), producto=("description", "first"))
        .reset_index()
    )
    cogs_rows = cogs_estimate(sku_year, costs, price_by_sku)

    summary = []
    for y in AMAZON:
        a = amz_month[amz_month["mes"].str.startswith(str(y))]
        gross, net = a["ventas_producto"].sum(), a["neto_amazon"].sum()
        c = cogs_rows[cogs_rows["year"] == y]["cogs"].sum()
        summary.append(
            {
                "anio": y, "canal": "Amazon (XMAS)", "unidades": a["unidades"].sum(), "ventas": gross,
                "reembolsos": a["reembolsos"].sum(), "neto_tras_fees": net, "cogs_estimado": c, "contribucion_est": net - c,
                "nota": "Neto = suma de 'total' de Amazon (ventas - promos - reembolsos - comisiones - FBA). COGS estimado con costo landed vigente.",
            }
        )
    for cliente, g in ns.groupby("cliente"):
        summary.append({"anio": 2025, "canal": f"{cliente} (NetSuite XMAS)", "unidades": g["unidades"].sum(), "ventas": g["ventas"].sum(), "nota": "Ventas facturadas en NetSuite, ene-dic 2025"})
    if not wm.empty:
        summary.append({"anio": 2026, "canal": "Walmart (XMAS)", "unidades": wm["unidades"].sum(), "ventas": wm["ventas"].sum(), "reembolsos": -wm["reembolsos"].sum(), "nota": "Desde jul-2026 (inicio de la sincronización)"})
    if not tt_month.empty:
        summary.append({"anio": 2026, "canal": "TikTok Shop (XMAS)", "unidades": tt_month["units"].sum(), "ventas": tt_month["gmv"].sum(), "nota": "GMV de la API de TikTok, jul-dic 2026 (dic parcial)"})
    summary_df = pd.DataFrame(summary)

    piv = sku_year.pivot_table(index="sku_base", columns="year", values=["unidades", "ventas"], aggfunc="sum", fill_value=0)
    piv.columns = [f"{a}_{b}" for a, b in piv.columns]
    piv = piv.reset_index()
    piv["crecimiento_ventas_pct"] = (piv["ventas_2025"] - piv["ventas_2024"]) / piv["ventas_2024"].where(piv["ventas_2024"] != 0)
    piv = piv.sort_values("ventas_2025", ascending=False)

    pending = pd.DataFrame(
        [
            ("Amazon 2026", "No hay export de Amazon de 2026 ni conexión a Amazon en el sistema: sin él no se cierra el comparativo 2026."),
            ("TikTok 2026", "TikTok Shop empezó en julio de 2026; diciembre llega hasta la última sincronización."),
            ("Walmart 2024", "No hay datos de Walmart de 2024; en 2025 solo las ventas facturadas en NetSuite."),
            ("COGS 2024-2025", "Estimado con el costo landed vigente por SKU; los SKU sin costo usan el % de COGS medio de los que sí tienen."),
            ("Marca", "XMAS = Tinsel and Elves (regla del sistema). Confirmar que no hay SKU de la marca fuera de esa familia."),
            ("Anuncios", "No incluye gasto de Amazon Ads ni de TikTok Ads (la API no lo devuelve): falta el export de Ads Manager."),
        ],
        columns=["tema", "pendiente"],
    )
    readme = pd.DataFrame(
        {
            "dato": ["Marca", "Regla", "Fuentes", "Generado", "COGS"],
            "detalle": [
                "Tinsel and Elves",
                "SKU con XMAS (XMAS-*, FBA-XMAS-*, XMAS-*-FBM, FBM-XMAS-*)",
                "Amazon Unified Transaction 2024/2025, NetSuite 2025 (Walmart, Wix), base del sistema (TikTok y Walmart 2026)",
                str(TODAY),
                "Estimado: unidades x costo landed vigente; SKU sin costo al % medio",
            ],
        }
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        for name, frame in [
            ("README", readme), ("Resumen anual", summary_df), ("Amazon mensual", amz_month), ("Top SKUs 2024 vs 2025", piv),
            ("Amazon SKU por año", sku_year.sort_values(["year", "ventas"], ascending=[True, False])), ("COGS estimado", cogs_rows),
            ("NetSuite 2025 detalle", ns),
            ("NetSuite 2025 mensual", ns.groupby(["mes", "cliente"]).agg(unidades=("unidades", "sum"), ventas=("ventas", "sum")).reset_index()),
            ("Income Stmt 2025", inc), ("Walmart 2026", wm), ("TikTok 2026 mensual", tt_month), ("TikTok 2026 por SKU", tt_sku), ("Pendientes", pending),
        ]:
            frame.to_excel(xw, sheet_name=name, index=False)
    print(OUT)
    print(summary_df[["anio", "canal", "unidades", "ventas"]].round(0).to_string(index=False))


if __name__ == "__main__":
    main()
