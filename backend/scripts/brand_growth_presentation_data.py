"""Hojas de presentación (y JSON para la presentación) del informe de crecimiento de Tinsel and Elves.

Uso (desde backend/), después de brand_growth_workbook.py:
    .venv/Scripts/python.exe scripts/brand_growth_presentation_data.py

Lee Presentaciones/Datos/Tinsel_and_Elves_Crecimiento_Datos.xlsx y escribe
Presentaciones/Datos/Tinsel_and_Elves_Presentacion_Datos.xlsx (una hoja por diapositiva, columnas en inglés) y
Presentaciones/Datos/Graficos/brand_growth.json (la fuente de las cifras de la presentación). Solo lee archivos.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "Presentaciones" / "Datos"
SRC = DATA / "Tinsel_and_Elves_Crecimiento_Datos.xlsx"
OUT = DATA / "Tinsel_and_Elves_Presentacion_Datos.xlsx"
JSON_OUT = DATA / "Graficos" / "brand_growth.json"

CATEGORIES = [("Inflatable", "Inflatables"), ("Plush|Burrito|Donkey", "Plush & music"), ("Ornament|Nativity", "Ornaments"), ("Nutcracker", "Nutcrackers")]
THEMES = [
    ("Puerto Rican|Puerto Rico|Boricua", "Puerto Rican"), ("Cuban|Cubano", "Cuban"), ("Mexican|Mariachi", "Mexican"),
    ("Colombian", "Colombian"), ("Abuela", "Abuela"), ("Venezuelan", "Venezuelan"), ("Argentin", "Argentinian"), ("Dominican", "Dominican"),
]


def norm_sku(s: str) -> str:
    s = re.sub(r"-\d+PK$", "", str(s).upper())
    return re.sub(r"^XMAS(\d)", r"XMAS-\1", s)


def label(desc: str, rules: list[tuple[str, str]], default: str) -> str:
    for pat, name in rules:
        if re.search(pat, str(desc), re.I):
            return name
    return default


def pct(a: float, b: float) -> float | None:
    return None if not b else (a - b) / b


def main() -> None:
    def rd(name: str) -> pd.DataFrame:
        return pd.read_excel(SRC, name)

    amz, sku, cogs, nsm = rd("Amazon mensual"), rd("Amazon SKU por año"), rd("COGS estimado"), rd("NetSuite 2025 mensual")
    wm, ttm, tts = rd("Walmart 2026"), rd("TikTok 2026 mensual"), rd("TikTok 2026 por SKU")
    amz["year"] = amz["mes"].str[:4].astype(int)

    # ---------- mensual por canal (2024-01 .. 2026-12)
    months = pd.period_range("2024-01", "2026-12", freq="M").astype(str)
    monthly = pd.DataFrame({"month": months}).set_index("month")
    monthly["Amazon"] = amz.set_index("mes")["ventas_producto"]
    monthly["Amazon units"] = amz.set_index("mes")["unidades"]
    for cust, col in [("WALMART", "Walmart (NetSuite)"), ("Wix.com", "Wix.com (NetSuite)")]:
        monthly[col] = nsm[nsm["cliente"] == cust].set_index("mes")["ventas"]
    monthly["TikTok Shop"] = ttm.set_index("mes")["gmv"]
    monthly["TikTok units"] = ttm.set_index("mes")["units"]
    monthly["Walmart (system)"] = wm.groupby("mes")["ventas"].sum()
    monthly = monthly.fillna(0).round(2)
    channels = ["Amazon", "Walmart (NetSuite)", "Wix.com (NetSuite)", "TikTok Shop", "Walmart (system)"]
    monthly["Total"] = monthly[channels].sum(axis=1)
    monthly = monthly.reset_index()
    monthly["year"] = monthly["month"].str[:4].astype(int)

    # ---------- anual por canal
    yearly = monthly.groupby("year")[channels + ["Total"]].sum().round(0).reset_index()
    yoy = {
        "amazon_sales": pct(yearly.loc[1, "Amazon"], yearly.loc[0, "Amazon"]),
        "total_2024_2025": pct(yearly.loc[1, "Total"], yearly.loc[0, "Total"]),
    }
    a24, a25 = amz[amz.year == 2024], amz[amz.year == 2025]
    kpis = pd.DataFrame(
        [
            ("Amazon product sales", a24.ventas_producto.sum(), a25.ventas_producto.sum()),
            ("Amazon units", a24.unidades.sum(), a25.unidades.sum()),
            ("Amazon net after fees", a24.neto_amazon.sum(), a25.neto_amazon.sum()),
            ("Brand sales, all channels (excl. TikTok)", yearly.loc[0, "Total"], yearly.loc[1, "Total"]),
        ],
        columns=["metric", "2024", "2025"],
    )
    kpis["change_pct"] = [pct(b, a) for a, b in zip(kpis["2024"], kpis["2025"], strict=True)]

    # ---------- Q4 y estacionalidad
    q4 = monthly[monthly["month"].str[5:].isin(["10", "11", "12"])].groupby("year")[channels + ["Total"]].sum().round(0).reset_index()
    season = []
    for y in (2024, 2025):
        a = amz[amz.year == y].set_index("mes")["ventas_producto"]
        tot = a.sum()
        season.append(
            {
                "year": y,
                "q4_share_amazon": a[[m for m in a.index if m[5:] in ("10", "11", "12")]].sum() / tot,
                "nov_dec_share_amazon": a[[m for m in a.index if m[5:] in ("11", "12")]].sum() / tot,
            }
        )
    season = pd.DataFrame(season)

    # ---------- categorías, temas, movers (Amazon por SKU)
    sku["sku_base"] = sku["sku_base"].map(norm_sku)
    sku["category"] = sku["producto"].map(lambda d: label(d, CATEGORIES, "Santa figurines"))
    sku["theme"] = sku["producto"].map(lambda d: label(d, THEMES, "Other"))
    sku = sku.groupby(["year", "sku_base"], as_index=False).agg(
        unidades=("unidades", "sum"), ventas=("ventas", "sum"), producto=("producto", "first"), category=("category", "first"), theme=("theme", "first")
    )

    def pivot(by: str) -> pd.DataFrame:
        p = sku.pivot_table(index=by, columns="year", values=["ventas", "unidades"], aggfunc="sum", fill_value=0)
        p.columns = [f"{'sales' if a == 'ventas' else 'units'}_{b}" for a, b in p.columns]
        p = p.reset_index().sort_values("sales_2025", ascending=False)
        p["sales_change"] = p["sales_2025"] - p["sales_2024"]
        p["sales_change_pct"] = [pct(b, a) for a, b in zip(p["sales_2024"], p["sales_2025"], strict=True)]
        return p.round(2)

    by_cat, by_theme = pivot("category"), pivot("theme")
    movers = pivot("sku_base")
    names = sku.groupby("sku_base")["producto"].first()
    movers["product"] = movers["sku_base"].map(names).str[:70]
    movers["status"] = movers.apply(
        lambda r: "New in 2025" if r.sales_2024 == 0 else "None in 2025" if r.sales_2025 == 0 else "Growing" if r.sales_change > 0 else "Declining", axis=1
    )

    # ---------- top sellers
    top_amz = {y: movers.sort_values(f"sales_{y}", ascending=False).head(10)[["sku_base", "product", f"units_{y}", f"sales_{y}"]] for y in (2024, 2025)}
    tts["sku_n"] = tts["sku"].map(norm_sku)
    top_tt = (
        tts.groupby("sku_n").agg(units=("units", "sum"), gmv=("gmv", "sum"), product=("product", "first")).reset_index().sort_values("gmv", ascending=False).head(10)
    )
    top_tt["product"] = top_tt["product"].str[:70]
    top_tt["category"] = top_tt["product"].map(lambda d: label(d, CATEGORIES, "Santa figurines"))

    # ---------- unit economics Amazon (COGS estimado)
    ue = []
    for y, a in ((2024, a24), (2025, a25)):
        s = a.ventas_producto.sum()
        c = cogs[cogs["year"] == y]["cogs"].sum()
        ue.append(
            {
                "year": y, "sales": s, "units": a.unidades.sum(), "avg_price_per_unit": s / a.unidades.sum(),
                "refunds_pct": -a.reembolsos.sum() / s, "selling_fees_pct": -a.comisiones_venta.sum() / s, "fba_fees_pct": -a.fees_fba.sum() / s,
                "net_after_fees_pct": a.neto_amazon.sum() / s, "cogs_est_pct": c / s, "contribution_est_pct": (a.neto_amazon.sum() - c) / s,
                "contribution_est": a.neto_amazon.sum() - c,
            }
        )
    ue = pd.DataFrame(ue)

    # ---------- TikTok 2026
    tt = ttm[["mes", "ventana", "orders", "units", "gmv", "cancelled_gmv", "net_gmv", "avg_price_paid_per_unit", "discount_pct_of_list"]].rename(
        columns={"mes": "month", "ventana": "window", "gmv": "GMV", "cancelled_gmv": "cancelled_GMV", "net_gmv": "net_GMV"}
    )
    mix = monthly.groupby("year")[channels].sum()
    mix = mix.div(mix.sum(axis=1), axis=0).round(4).reset_index()

    pending = pd.DataFrame(
        [
            ("Amazon 2026", "No Amazon export for 2026 and no Amazon connection in the system. 2026 totals exclude Amazon.", "2026 Unified Transaction export"),
            ("Amazon Ads / TikTok Ads", "Ad spend is not included; the TikTok API does not return GMV Max spend.", "Ads Manager exports"),
            ("Prior-year COGS", "Estimated: units x current landed cost per SKU; SKUs without cost use the average COGS %.", "Confirm with Finance"),
            ("Brand definition", "Tinsel and Elves = all XMAS SKUs. Nativo, Havana Games and Cook Prep Eat are excluded.", "Confirm no brand SKU outside XMAS"),
            ("Channel definitions", "Amazon = product sales; TikTok = GMV (after discounts, incl. cancelled); Walmart/Wix 2025 = NetSuite invoices.", "Stated on slides"),
            ("Dec 2026", "December 2026 is partial: TikTok to Dec 17, Walmart to last sync.", "Refresh before sending"),
        ],
        columns=["topic", "detail", "owner / next step"],
    )
    readme = pd.DataFrame(
        {
            "sheet": ["P01 KPIs", "P02 Yearly by channel", "P03 Monthly trend", "P04 Q4 by channel", "P05 Seasonality", "P06 Growth by category", "P07 Growth by theme", "P08 SKU movers", "P09 Top sellers", "P10 Unit economics", "P11 TikTok 2026", "P12 Channel mix", "P13 Pending"],
            "feeds_slide": ["2", "3", "4-5", "6", "6", "7", "8", "9", "10-11", "12", "13", "14", "15"],
        }
    )

    sheets = {
        "README": readme, "P01 KPIs": kpis, "P02 Yearly by channel": yearly, "P03 Monthly trend": monthly, "P04 Q4 by channel": q4,
        "P05 Seasonality": season, "P06 Growth by category": by_cat, "P07 Growth by theme": by_theme, "P08 SKU movers": movers,
        "P09 Top sellers 2024": top_amz[2024], "P09 Top sellers 2025": top_amz[2025], "P09 Top sellers TikTok 26": top_tt,
        "P10 Unit economics": ue, "P11 TikTok 2026": tt, "P12 Channel mix": mix, "P13 Pending": pending,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        for n, f in sheets.items():
            f.to_excel(xw, sheet_name=n[:31], index=False)
            ws = xw.sheets[n[:31]]
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(60, max(12, max(len(str(c.value or "")) for c in col[:40]) + 2))
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: json.loads(v.to_json(orient="records")) for k, v in sheets.items()} | {"yoy": yoy}
    JSON_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(OUT, JSON_OUT, sep="\n")
    for t in (kpis, by_cat[["category", "sales_2024", "sales_2025", "sales_change_pct"]], by_theme[["theme", "sales_2024", "sales_2025", "sales_change_pct"]], ue, season, yearly):
        print(t.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
