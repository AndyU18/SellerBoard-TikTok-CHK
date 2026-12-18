"""Genera la migración `ops.sales_history` con las ventas XMAS de 2024 y 2025 (Amazon, Walmart y Wix).

Uso (desde backend/):  .venv/Scripts/python.exe scripts/sales_history_seed.py

Lee los mismos archivos que `brand_growth_workbook.py` (Documentación-Datos/Nuevos): los exports "Unified Transaction"
de Amazon y las ventas XMAS de NetSuite 2025. No toca la base: solo escribe el .sql en supabase/migrations, que el
usuario aplica a mano en el SQL Editor de Supabase.

Una fila por (año, mes, canal, SKU). Amazon = solo órdenes (los reembolsos no restan unidades de la demanda);
NetSuite = facturas menos notas de crédito. SKU normalizado: sin FBA-/FBM-, sin -NPK y XMAS8027 -> XMAS-8027.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand_growth_workbook import (
    AMAZON,
    ROOT,
    amazon_year,
    base_sku,
    is_xmas,
    netsuite_sales,
)

OUT = ROOT / "supabase" / "migrations" / "20261218000100_sales_history.sql"

HEADER = """-- Historial de ventas por año, mes, canal y SKU de las temporadas que el sistema no sincronizó (Amazon 2024-2025 y
--  las ventas facturadas en NetSuite de Walmart y Wix en 2025). Alimenta el pronóstico de Navidad; las ventas actuales
--  siguen saliendo de sales.order_line. Solo lectura desde la app: los datos se cargan aquí, una vez.
--  Generado por backend/scripts/sales_history_seed.py a partir de los exports de Documentación-Datos/Nuevos.
--  Sin trigger de auditoría: es una carga de una sola vez y llenaría la bitácora con filas de siembra.

create table ops.sales_history (
  id       bigint generated always as identity primary key,
  year     integer not null,
  month    integer not null check (month between 1 and 12),
  channel  text not null,
  sku      text not null,
  units    integer not null,
  sales    numeric(14,2) not null default 0,
  source   text,
  unique (year, month, channel, sku)
);
create index sales_history_sku_idx on ops.sales_history (sku);

alter table ops.sales_history enable row level security;
create policy read_ops_sales_history on ops.sales_history
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.sales_history to authenticated;

"""


def norm_sku(sku: str) -> str:
    s = base_sku(sku)
    s = re.sub(r"-NPK$", "", s)
    return re.sub(r"^XMAS(\d)", r"XMAS-\1", s)


def amazon_rows() -> pd.DataFrame:
    frames = []
    for year in AMAZON:
        d = amazon_year(year)
        d = d[d["sku"].map(is_xmas) & (d["type"] == "Order")].copy()
        d["sku"] = d["sku"].map(norm_sku)
        d["month"] = d["fecha"].dt.month
        g = (
            d.groupby(["year", "month", "sku"])
            .agg(units=("quantity", "sum"), sales=("product sales", "sum"))
            .reset_index()
        )
        g["channel"], g["source"] = "amazon", "Amazon Unified Transaction"
        frames.append(g)
    return pd.concat(frames)


def netsuite_rows() -> pd.DataFrame:
    d = netsuite_sales()
    d = d[d["sku"].map(is_xmas)].copy()
    sign = d["tipo"].map(lambda t: -1 if t == "Credit Memo" else 1)
    d["units"] = d["unidades"].abs() * sign
    d["sales"] = d["ventas"].abs() * sign
    d["sku"] = d["sku"].map(norm_sku)
    d["date"] = pd.to_datetime(d["fecha"])
    d["year"], d["month"] = d["date"].dt.year, d["date"].dt.month
    d["channel"] = d["cliente"].map(
        lambda c: (
            "walmart"
            if "walmart" in str(c).lower()
            else "wix"
            if "wix" in str(c).lower()
            else str(c).lower()
        )
    )
    g = (
        d.groupby(["year", "month", "channel", "sku"])
        .agg(units=("units", "sum"), sales=("sales", "sum"))
        .reset_index()
    )
    g["source"] = "NetSuite ECOMM XMAS SALES"
    return g


def main() -> None:
    df = pd.concat([amazon_rows(), netsuite_rows()])
    df = df[df["units"] != 0].sort_values(["year", "month", "channel", "sku"])
    values = ",\n".join(
        f"  ({int(r.year)}, {int(r.month)}, '{r.channel}', '{r.sku}', {int(r.units)}, {r.sales:.2f}, '{r.source}')"
        for r in df.itertuples()
    )
    sql = (
        HEADER
        + "insert into ops.sales_history (year, month, channel, sku, units, sales, source) values\n"
        + values
        + ";\n"
    )
    OUT.write_text(sql, encoding="utf-8")
    by = df.groupby(["year", "channel"]).agg(
        filas=("sku", "count"), unidades=("units", "sum"), ventas=("sales", "sum")
    )
    print(f"{len(df)} filas -> {OUT}")
    print(by.round(0).to_string())


if __name__ == "__main__":
    main()
