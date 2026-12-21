"""Genera la migración `ops.sales_history_daily` y `ops.ads_campaign_history` desde la base unificada de Mateo.

Uso (desde backend/):  .venv/Scripts/python.exe scripts/sim_history_seed.py

Lee `Documentación-Datos/Mateo/Base_Unificada_TinselElves.xlsx` (hojas Ventas, Advertised_product_2026Amazon y
Gastos_Cuenta). No toca la base: solo escribe el .sql en supabase/migrations, que el usuario aplica a mano en el SQL
Editor de Supabase.

Alimenta el simulador de inventario (app/inventory_simulator.py). Marca Tinsel and Elves, tres canales:

  sales_history_daily   una fila por (día, canal, SKU base). `units` y `sales` salen de las filas de venta; `refunds`,
                        `fees` y `cogs` suman todas las filas (venta + reembolso), así que ya son netos de devoluciones.
                        Fecha de Amazon = fecha de registro de la transacción (puede ir unos días tras la orden);
                        fecha de TikTok = fecha de la orden.
  ads_campaign_history  una fila por campaña y producto de Amazon Ads 2026 (período del reporte) y una por día de
                        gasto de TikTok Ads / GMV Max (sin SKU: gasto de cuenta).

Signos del origen: costos negativos; se guardan positivos (`fees`, `cogs`, `refunds`, `spend`).
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Documentación-Datos" / "Mateo" / "Base_Unificada_TinselElves.xlsx"
OUT = ROOT / "supabase" / "migrations" / "20261221000100_sales_history_daily.sql"
BRAND = "Tinsel and Elves"
CHANNELS = {"Amazon": "amazon", "TikTok": "tiktok_shop", "Walmart": "walmart"}
BATCH = 400

HEADER = """-- Historial diario de ventas (Amazon, TikTok Shop y Walmart, Tinsel and Elves, 2024 a dic-2026) y de Amazon Ads /
--  TikTok Ads 2026. Alimenta el simulador de inventario: forma diaria de la temporada (Black Friday, Cyber Monday),
--  precio efectivo, comisiones y costo por unidad, y la respuesta de las ventas al gasto en anuncios.
--  Las ventas mensuales por SKU de 2024-2025 siguen en ops.sales_history (pronóstico de temporada); esta tabla agrega
--  el detalle diario y 2026. Solo lectura desde la app: los datos se cargan aquí, una vez.
--  Generado por backend/scripts/sim_history_seed.py desde Documentación-Datos/Mateo/Base_Unificada_TinselElves.xlsx.
--  Sin trigger de auditoría: es una carga de una sola vez y llenaría la bitácora con filas de siembra.

create table ops.sales_history_daily (
  id       bigint generated always as identity primary key,
  day      date not null,
  channel  text not null,
  sku      text not null,
  units    integer not null,
  sales    numeric(14,2) not null default 0,
  refunds  numeric(14,2) not null default 0,
  fees     numeric(14,2) not null default 0,
  cogs     numeric(14,2) not null default 0,
  unique (day, channel, sku)
);
create index sales_history_daily_sku_idx on ops.sales_history_daily (sku);

create table ops.ads_campaign_history (
  id            bigint generated always as identity primary key,
  period_start  date not null,
  period_end    date not null,
  channel       text not null,
  campaign      text not null,
  sku           text not null,
  impressions   integer not null default 0,
  clicks        integer not null default 0,
  spend         numeric(14,2) not null default 0,
  orders        integer not null default 0,
  units         integer not null default 0,
  sales         numeric(14,2) not null default 0,
  unique (period_start, period_end, channel, campaign, sku)
);

alter table ops.sales_history_daily enable row level security;
alter table ops.ads_campaign_history enable row level security;
create policy read_ops_sales_history_daily on ops.sales_history_daily
  for select to authenticated using ((select private.has_permission('profit.view')));
create policy read_ops_ads_campaign_history on ops.ads_campaign_history
  for select to authenticated using ((select private.has_permission('profit.view')));
grant select on ops.sales_history_daily, ops.ads_campaign_history to authenticated;

"""


def q(text: object) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def num(x: float) -> str:
    return f"{float(x):.2f}"


def norm_sku(sku: object) -> str:
    s = re.sub(
        r"-(FBM|FBA|OLD|NPK)$", "", str(sku).upper().strip(), flags=re.IGNORECASE
    )
    return re.sub(r"^XMAS(\d)", r"XMAS-\1", s)


def inserts(table: str, cols: list[str], rows: list[str]) -> str:
    out = []
    for i in range(0, len(rows), BATCH):
        chunk = ",\n  ".join(rows[i : i + BATCH])
        out.append(
            f"insert into {table} ({', '.join(cols)}) values\n  {chunk}\n  on conflict do nothing;\n"
        )
    return "\n".join(out)


def daily_sales() -> tuple[list[str], dict[str, float]]:
    v = pd.read_excel(SOURCE, sheet_name="Ventas")
    v = v[v["Fecha"].notna() & (v["Marca"] == BRAND)].copy()
    v["Fecha"] = pd.to_datetime(v["Fecha"]).dt.date
    v["sku"] = v["SKU_base"].map(norm_sku)
    v["channel"] = v["Canal"].map(CHANNELS)
    for c in [
        "Unidades",
        "Venta_neta",
        "Reembolsos",
        "Comisiones",
        "Fulfillment_fees",
        "Afiliados_campanas",
        "Otros_fees",
        "COGS_total",
    ]:
        v[c] = pd.to_numeric(v[c], errors="coerce").fillna(0.0)
    is_sale = v["Tipo"] == "Venta"
    v["units"] = v["Unidades"].where(is_sale, 0.0)
    v["sales"] = v["Venta_neta"].where(is_sale, 0.0)
    v["refunds"] = -(v["Reembolsos"])
    v["fees"] = -(
        v["Comisiones"]
        + v["Fulfillment_fees"]
        + v["Afiliados_campanas"]
        + v["Otros_fees"]
    )
    v["cogs"] = -(v["COGS_total"])
    g = v.groupby(["Fecha", "channel", "sku"], as_index=False)[
        ["units", "sales", "refunds", "fees", "cogs"]
    ].sum()
    g = g[(g["units"] > 0) | (g["sales"] != 0)]
    rows = [
        f"({q(r.Fecha.isoformat())}, {q(r.channel)}, {q(r.sku)}, {round(r.units)}, {num(r.sales)}, "
        f"{num(r.refunds)}, {num(r.fees)}, {num(r.cogs)})"
        for r in g.itertuples()
    ]
    stats = {
        "rows": len(rows),
        "units": float(g["units"].sum()),
        "sales": float(g["sales"].sum()),
    }
    return rows, stats


def parse_range(text: str) -> tuple[str, str]:
    a, b = (
        datetime.strptime(p.strip(), "%b %d, %Y").date() for p in str(text).split(" - ")
    )
    return a.isoformat(), b.isoformat()


def ads_rows() -> list[str]:
    a = pd.read_excel(SOURCE, sheet_name="Advertised_product_2026Amazon")
    a = a[
        a["Advertised product brand"]
        .astype(str)
        .str.upper()
        .str.contains("TINSEL", na=False)
    ].copy()
    a["start"], a["end"] = zip(*a["Date range"].map(parse_range), strict=True)
    a["sku"] = a["Advertised product SKU"].map(norm_sku)
    cols = ["Impressions", "Clicks", "Total cost", "Purchases", "Units sold", "Sales"]
    grouped = a.groupby(["start", "end", "Campaign name", "sku"], as_index=False)[
        cols
    ].sum()
    rows = [
        f"({q(r['start'])}, {q(r['end'])}, 'amazon', {q(r['Campaign name'])}, {q(r['sku'])}, {int(r['Impressions'])}, "
        f"{int(r['Clicks'])}, {num(r['Total cost'])}, {int(r['Purchases'])}, {int(r['Units sold'])}, {num(r['Sales'])})"
        for r in grouped.to_dict("records")
    ]
    g = pd.read_excel(SOURCE, sheet_name="Gastos_Cuenta")
    g = g[
        g["Fecha"].notna()
        & g["Categoria"].astype(str).str.contains("TikTok Ads", na=False)
    ]
    for day, amount in (
        g.groupby(pd.to_datetime(g["Fecha"]).dt.date)["Monto"].sum().items()
    ):
        if amount < 0:
            rows.append(
                f"({q(day.isoformat())}, {q(day.isoformat())}, 'tiktok_shop', 'GMV Max', 'ALL', 0, 0, "
                f"{num(-amount)}, 0, 0, 0.00)"
            )
    return rows


def main() -> None:
    sales, stats = daily_sales()
    ads = ads_rows()
    sql = HEADER
    sql += inserts(
        "ops.sales_history_daily",
        ["day", "channel", "sku", "units", "sales", "refunds", "fees", "cogs"],
        sales,
    )
    sql += "\n" + inserts(
        "ops.ads_campaign_history",
        [
            "period_start",
            "period_end",
            "channel",
            "campaign",
            "sku",
            "impressions",
            "clicks",
            "spend",
            "orders",
            "units",
            "sales",
        ],
        ads,
    )
    OUT.write_text(sql, encoding="utf-8")
    print(
        f"{OUT.name}: {stats['rows']} filas diarias ({stats['units']:.0f} unidades, ${stats['sales']:,.0f}), {len(ads)} filas de ads"
    )


if __name__ == "__main__":
    main()
