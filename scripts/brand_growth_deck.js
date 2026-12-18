// Presentación ejecutiva (inglés) del crecimiento de Tinsel and Elves 2024-2026.
// Uso: NODE_PATH=<carpeta con node_modules de pptxgenjs> APPLY_THEME=<ruta de apply_theme.js> node scripts/brand_growth_deck.js
// Lee Presentaciones/Datos/Graficos/brand_growth.json (lo escribe backend/scripts/brand_growth_presentation_data.py)
// y escribe Presentaciones/Tinsel_and_Elves_Brand_Growth_2024-2026.pptx. No toca la base de datos.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.APPLY_THEME || "./apply_theme.js");

const ROOT = path.resolve(__dirname, "..");
const D = JSON.parse(fs.readFileSync(path.join(ROOT, "Presentaciones/Datos/Graficos/brand_growth.json"), "utf8"));
const OUT = path.join(ROOT, "Presentaciones/Tinsel_and_Elves_Brand_Growth_2024-2026.pptx");

const THEME = {
  name: "Tinsel and Elves",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: { dk1: "1F2A24", lt1: "FFFFFF", dk2: "0F3D2E", lt2: "FAF6EC", accent1: "0F3D2E", accent2: "B3261E", accent3: "C9962B", accent4: "5B8A72", accent5: "8C8C8C", accent6: "D9C9A3", hlink: "0F3D2E", folHlink: "6B6B6B" },
};
const GREEN = "0F3D2E", RED = "B3261E", GOLD = "C9962B", SAGE = "5B8A72", GREY = "8C8C8C", INK = "1F2A24", SAND = "D9C9A3";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Tinsel and Elves: brand growth 2024-2026";
pres.author = "Creative Home and Kitchen";

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: "FFFFFF" },
  objects: [
    { rect: { x: 0, y: 0, w: 13.33, h: 0.12, fill: { color: GREEN } } },
    { text: { text: "Tinsel and Elves | Brand growth 2024-2026", options: { x: 0.6, y: 7.05, w: 7, h: 0.3, fontSize: 9, color: GREY, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.05, w: 0.6, h: 0.3, fontSize: 9, color: GREY },
});
pres.defineSlideMaster({ title: "DARK", background: { color: GREEN } });

const k = (n, d = 1) => (Math.abs(n) >= 1000 ? `$${(n / 1000).toFixed(d)}K` : `$${Math.round(n)}`);
const usd = (n) => `$${Math.round(n).toLocaleString("en-US")}`;
const num = (n) => Math.round(n).toLocaleString("en-US");
const pc = (x, d = 0) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;
const share = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
const short = (s, n = 44) => {
  const t = s.replace(/^Christmas Decor /i, "");
  return t.length > n ? t.slice(0, n - 1).trim() + "…" : t;
};
const sgn = (n) => `${n < 0 ? "-" : ""}$${Math.abs(Math.round(n)).toLocaleString("en-US")}`;

function slide(title, source) {
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText(title, { x: 0.6, y: 0.35, w: 12.1, h: 0.95, fontFace: "Cambria", fontSize: 26, bold: true, color: GREEN, valign: "top", margin: 0, isTextBox: true });
  if (source) s.addText(`Source: ${source}`, { x: 0.6, y: 6.65, w: 12, h: 0.35, fontSize: 9, italic: true, color: GREY, margin: 0, isTextBox: true });
  return s;
}
function stat(s, x, y, w, big, label, color = GREEN) {
  s.addText(big, { x, y, w, h: 0.9, fontFace: "Cambria", fontSize: 38, bold: true, color, margin: 0, isTextBox: true });
  s.addText(label, { x, y: y + 0.9, w, h: 0.8, fontSize: 13, color: INK, valign: "top", margin: 0, isTextBox: true });
}
function bullets(s, items, opt) {
  s.addText(
    items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 8 } })),
    { fontSize: 14, color: INK, valign: "top", margin: 0, isTextBox: true, ...opt }
  );
}
const chartBase = {
  catAxisLabelColor: INK, valAxisLabelColor: GREY, catAxisLabelFontSize: 10, valAxisLabelFontSize: 10,
  valGridLine: { color: "E5E0D2", size: 0.5 }, catGridLine: { style: "none" }, showLegend: true, legendPos: "b", legendFontSize: 10, legendColor: INK,
  dataLabelFontSize: 9, dataLabelColor: INK,
};
const tbl = { color: INK, border: { type: "solid", color: "E5E0D2", pt: 0.5 } };
const hdr = (arr) => arr.map((t) => ({ text: t, options: { bold: true, fill: { color: "F1ECDD" } } }));

const K = D["P01 KPIs"], Y = D["P02 Yearly by channel"], M = D["P03 Monthly trend"], Q4 = D["P04 Q4 by channel"], SE = D["P05 Seasonality"];
const CAT = D["P06 Growth by category"], TH = D["P07 Growth by theme"], MV = D["P08 SKU movers"], UE = D["P10 Unit economics"], TT = D["P11 TikTok 2026"], MIX = D["P12 Channel mix"];
const T24 = D["P09 Top sellers 2024"], T25 = D["P09 Top sellers 2025"], TTS = D["P09 Top sellers TikTok 26"];
const y = (yr, key) => Y.find((r) => r.year === yr)[key];
const walmart26 = y(2026, "Walmart (system)"), tiktok26 = y(2026, "TikTok Shop");
const ue = (yr) => UE.find((r) => r.year === yr);
const tt = (m) => TT.find((r) => r.month === m);
const amz = (m) => M.find((r) => r.month === m).Amazon;

// 1 - Title
{
  const s = pres.addSlide({ masterName: "DARK" });
  s.addText("Tinsel and Elves", { x: 0.8, y: 2.2, w: 11.5, h: 1.1, fontFace: "Cambria", fontSize: 54, bold: true, color: "FFFFFF", margin: 0, isTextBox: true });
  s.addText("Brand growth report, 2024 to 2026", { x: 0.8, y: 3.35, w: 11.5, h: 0.6, fontFace: "Cambria", fontSize: 26, color: SAND, margin: 0, isTextBox: true });
  s.addText("What grew, by how much, top sellers and trends | Prepared for Bibi | December 2026", { x: 0.8, y: 4.3, w: 11.5, h: 0.4, fontSize: 14, color: "FFFFFF", margin: 0, isTextBox: true });
  s.addText("Creative Home and Kitchen LLC | Brand = all XMAS SKUs | 2026 excludes Amazon (export pending); December is partial", { x: 0.8, y: 6.6, w: 11.8, h: 0.4, fontSize: 11, color: SAND, margin: 0, isTextBox: true });
}

// 2 - Executive summary
{
  const s = slide(`Amazon sales grew ${pc(K[0].change_pct)} in 2025, and TikTok Shop and Walmart already reach ${k(walmart26 + tiktok26, 0)} in 2026`, "Amazon Unified Transaction 2024-2025 (XMAS SKUs), NetSuite 2025, TikTok Shop and Walmart via the CHK system");
  stat(s, 0.6, 1.6, 2.9, pc(K[0].change_pct, 1), `Amazon product sales, ${k(K[0]["2024"])} to ${k(K[0]["2025"])}`);
  stat(s, 3.7, 1.6, 2.9, pc(K[1].change_pct, 1), `Amazon units, ${num(K[1]["2024"])} to ${num(K[1]["2025"])}`, RED);
  stat(s, 6.8, 1.6, 2.9, k(walmart26 + tiktok26, 0), "TikTok Shop + Walmart sales in 2026 so far (Amazon 2026 not included)", GOLD);
  stat(s, 9.9, 1.6, 2.9, share(SE[1].q4_share_amazon), "of 2025 Amazon sales came in Oct to Dec", SAGE);
  const newSales = MV.filter((m) => m.status === "New in 2025").reduce((a, m) => a + m.sales_2025, 0);
  bullets(s, [
    `The 2025 volume gain came with a lower price: average price per unit fell from ${usd(ue(2024).avg_price_per_unit)} to ${usd(ue(2025).avg_price_per_unit)} (${pc(ue(2025).avg_price_per_unit / ue(2024).avg_price_per_unit - 1)}).`,
    `Santa figurines drove growth (${pc(CAT.find((c) => c.category === "Santa figurines").sales_change_pct)}); new items (Abuela Santa, Burrito Sabanero plush) added ${k(newSales)}; inflatables fell ${share(-CAT.find((c) => c.category === "Inflatables").sales_change_pct)}.`,
    `TikTok Shop opened a second front: ${k(tt("2026-11").GMV)} GMV in November 2026 with ${num(tt("2026-11").orders)} orders.`,
    "It is a Q4 business: Jan to Sep is about 10 to 15% of Amazon sales.",
  ], { x: 0.6, y: 3.9, w: 12.1, h: 2.6 });
}

// 3 - Revenue by year and channel
{
  const s = slide("Brand sales across channels: Amazon is the base, TikTok Shop is the 2026 addition", "Amazon = product sales; Walmart/Wix 2025 = NetSuite invoices; TikTok = GMV (after discounts, incl. cancelled); Walmart 2026 from the CHK system. Definitions differ by channel");
  const labels = ["2024", "2025", "2026*"];
  const series = [
    { name: "Amazon", values: [y(2024, "Amazon"), y(2025, "Amazon"), 0] },
    { name: "Walmart", values: [0, y(2025, "Walmart (NetSuite)"), walmart26] },
    { name: "Wix.com", values: [0, y(2025, "Wix.com (NetSuite)"), 0] },
    { name: "TikTok Shop", values: [0, 0, tiktok26] },
  ].map((o) => ({ name: o.name, labels, values: o.values }));
  s.addChart(pres.charts.BAR, series, { x: 0.6, y: 1.5, w: 7.6, h: 5.0, barDir: "col", barGrouping: "stacked", chartColors: [GREEN, GOLD, SAND, RED], ...chartBase, valAxisLabelFormatCode: "$#,##0" });
  stat(s, 8.7, 1.6, 4.0, k(y(2024, "Total")), "2024 total (Amazon only)");
  stat(s, 8.7, 3.0, 4.0, `${k(y(2025, "Total"))}  ${pc(D.yoy.total_2024_2025)}`, "2025 total across Amazon, Walmart and Wix", RED);
  stat(s, 8.7, 4.4, 4.0, k(y(2026, "Total")), "2026* so far: TikTok Shop + Walmart only; Amazon 2026 export pending", GOLD);
}

// 4 - Amazon monthly 2024 vs 2025
{
  const s = slide("On Amazon, the 2025 gain was concentrated in October and November", "Amazon Unified Transaction exports 2024 and 2025, XMAS SKUs (product sales)");
  const mm = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"];
  const lab = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const ser = (yr) => ({ name: String(yr), labels: lab, values: mm.map((m) => amz(`${yr}-${m}`)) });
  s.addChart(pres.charts.BAR, [ser(2024), ser(2025)], { x: 0.6, y: 1.5, w: 8.2, h: 5.0, barDir: "col", barGrouping: "clustered", chartColors: [SAND, GREEN], ...chartBase, valAxisLabelFormatCode: "$#,##0" });
  const g = (m) => `${k(amz(`2024-${m}`))} to ${k(amz(`2025-${m}`))} (${pc(amz(`2025-${m}`) / amz(`2024-${m}`) - 1)})`;
  bullets(s, [
    `October: ${g("10")}. The season started earlier.`,
    `November: ${g("11")}.`,
    `December: ${g("12")}. Units were still higher, at lower prices.`,
    "January carries a small tail of holiday orders each year; Feb to Sep is close to zero.",
  ], { x: 9.1, y: 1.7, w: 3.7, h: 4.6, fontSize: 13 });
}

// 5 - Full monthly trend
{
  const s = slide("Three seasons in view: 2024 and 2025 on Amazon, and 2026 with TikTok Shop and Walmart", "Amazon exports, NetSuite 2025, CHK system (TikTok Shop, Walmart 2026). Amazon 2026 not available; December 2026 partial");
  const labels = M.map((r) => r.month);
  const ser = [
    { name: "Amazon", labels, values: M.map((r) => r.Amazon) },
    { name: "Walmart", labels, values: M.map((r) => r["Walmart (NetSuite)"] + r["Walmart (system)"]) },
    { name: "Wix.com", labels, values: M.map((r) => r["Wix.com (NetSuite)"]) },
    { name: "TikTok Shop", labels, values: M.map((r) => r["TikTok Shop"]) },
  ];
  s.addChart(pres.charts.BAR, ser, { x: 0.6, y: 1.5, w: 12.1, h: 5.0, barDir: "col", barGrouping: "stacked", chartColors: [GREEN, GOLD, SAND, RED], ...chartBase, catAxisLabelFontSize: 8, catAxisLabelRotate: 270, valAxisLabelFormatCode: "$#,##0" });
}

// 6 - Seasonality and Q4
{
  const s = slide(`Q4 is ${share(SE[0].q4_share_amazon)} to ${share(SE[1].q4_share_amazon)} of the year on Amazon, so inventory timing matters most`, "Amazon Unified Transaction 2024-2025 (XMAS SKUs); NetSuite 2025 for Walmart and Wix");
  const labs = ["Oct", "Nov", "Dec"];
  const q = (yr) => ({ name: String(yr), labels: labs, values: ["10", "11", "12"].map((m) => amz(`${yr}-${m}`)) });
  s.addChart(pres.charts.BAR, [q(2024), q(2025)], { x: 0.6, y: 1.5, w: 6.8, h: 5.0, barDir: "col", barGrouping: "clustered", chartColors: [SAND, GREEN], ...chartBase, showValue: true, dataLabelFormatCode: "$#,##0", valAxisLabelFormatCode: "$#,##0" });
  const q424 = Q4.find((r) => r.year === 2024), q425 = Q4.find((r) => r.year === 2025), q426 = Q4.find((r) => r.year === 2026);
  stat(s, 7.9, 1.6, 4.8, `${share(SE[0].q4_share_amazon)} / ${share(SE[1].q4_share_amazon)}`, "Share of annual Amazon sales in Oct to Dec, 2024 / 2025");
  stat(s, 7.9, 3.1, 4.8, `${k(q424.Total)} to ${k(q425.Total)}`, `Q4 brand sales, 2024 to 2025 (${pc(q425.Total / q424.Total - 1)}), all channels`, RED);
  stat(s, 7.9, 4.6, 4.8, k(q426.Total), "Q4 2026 so far (TikTok Shop + Walmart, to Dec 17). Amazon 2026 not included", GOLD);
}

// 7 - Growth by category
{
  const s = slide("Santa figurines carried the growth; inflatables and ornaments declined on Amazon", "Amazon Unified Transaction 2024-2025, XMAS SKUs grouped by product description");
  const labels = CAT.map((c) => c.category);
  s.addChart(pres.charts.BAR, [{ name: "2024", labels, values: CAT.map((c) => c.sales_2024) }, { name: "2025", labels, values: CAT.map((c) => c.sales_2025) }], { x: 0.6, y: 1.5, w: 7.4, h: 5.0, barDir: "col", barGrouping: "clustered", chartColors: [SAND, GREEN], ...chartBase, showValue: true, dataLabelFormatCode: "$#,##0", valAxisLabelFormatCode: "$#,##0" });
  const rows = [hdr(["Category", "2024", "2025", "Change"])].concat(CAT.map((c) => [c.category, usd(c.sales_2024), usd(c.sales_2025), c.sales_change_pct == null ? "New" : pc(c.sales_change_pct)]));
  s.addTable(rows, { x: 8.3, y: 1.7, w: 4.4, colW: [1.5, 0.9, 0.9, 1.1], fontSize: 12, ...tbl });
  bullets(s, ["Inflatables: one SKU (Cuban Santa 6FT) drove the drop, from 138 to 63 units.", "Plush & music is new in 2025: the Burrito Sabanero."], { x: 8.3, y: 4.5, w: 4.4, h: 2.0, fontSize: 12 });
}

// 8 - Growth by theme
{
  const s = slide("The Puerto Rican, Mexican and Argentinian Santas grew; the Cuban line shrank", "Amazon Unified Transaction 2024-2025, XMAS SKUs grouped by the culture named in the product title");
  const th = TH.filter((t) => t.theme !== "Other");
  const labels = th.map((t) => t.theme);
  s.addChart(pres.charts.BAR, [{ name: "2024", labels, values: th.map((t) => t.sales_2024) }, { name: "2025", labels, values: th.map((t) => t.sales_2025) }], { x: 0.6, y: 1.5, w: 8.0, h: 5.0, barDir: "bar", barGrouping: "clustered", chartColors: [SAND, GREEN], ...chartBase, valAxisLabelFormatCode: "$#,##0" });
  const get = (n) => TH.find((t) => t.theme === n);
  bullets(s, [
    `Cuban: ${k(get("Cuban").sales_2024)} to ${k(get("Cuban").sales_2025)} (${pc(get("Cuban").sales_change_pct)}), led by the inflatable (-$7.1K), the 18 inch Santa (-$2.4K) and the ornament set (-$1.9K).`,
    `Puerto Rican: ${k(get("Puerto Rican").sales_2024)} to ${k(get("Puerto Rican").sales_2025)} (${pc(get("Puerto Rican").sales_change_pct)}), the top SKU in both years.`,
    `Abuela Santa launched in 2025: ${k(get("Abuela").sales_2025)}.`,
    `Mexican (Mariachi) more than doubled: ${k(get("Mexican").sales_2024)} to ${k(get("Mexican").sales_2025)}.`,
  ], { x: 8.9, y: 1.7, w: 3.9, h: 4.6, fontSize: 13 });
}

// 9 - SKU movers
{
  const sorted = [...MV].sort((a, b) => b.sales_change - a.sales_change);
  const gain = sorted.filter((m) => m.sales_change > 0).reduce((a, m) => a + m.sales_change, 0);
  const loss = sorted.filter((m) => m.sales_change < 0).reduce((a, m) => a + m.sales_change, 0);
  const s = slide(`Where the growth came from, SKU by SKU: gains of ${k(gain)} outweighed declines of ${k(-loss)}`, "Amazon Unified Transaction 2024-2025, XMAS SKUs (FBA, FBM and pack variants merged by SKU)");
  const rows = (list, head) => [[{ text: head, options: { bold: true, colspan: 4, fill: { color: "F1ECDD" } } }]].concat(list.map((m) => [m.sku_base, short(m.product, 40), sgn(m.sales_change), m.status === "New in 2025" ? "New" : m.sales_change_pct == null ? "" : pc(m.sales_change_pct)]));
  const opts = { fontSize: 11, ...tbl, colW: [1.05, 3.2, 0.85, 0.7] };
  s.addTable(rows(sorted.filter((m) => m.sales_change > 0).slice(0, 7), "Biggest gains in sales (2025 vs 2024)"), { x: 0.6, y: 1.6, w: 5.8, ...opts });
  s.addTable(rows(sorted.filter((m) => m.sales_change < 0).slice(-7).reverse(), "Biggest declines in sales (2025 vs 2024)"), { x: 6.8, y: 1.6, w: 5.8, ...opts });
  s.addText(`Gross gains ${sgn(gain)}, gross declines ${sgn(loss)}; net ${sgn(gain + loss)}. Two new SKUs (Abuela Santa and the Burrito) add ${k(MV.filter((m) => m.status === "New in 2025").slice(0, 2).reduce((a, m) => a + m.sales_2025, 0))}.`, { x: 0.6, y: 4.9, w: 12, h: 0.5, fontSize: 14, bold: true, color: GREEN, margin: 0, isTextBox: true });
}

// 10 - Top sellers on Amazon
{
  const s = slide("Top sellers on Amazon: the Puerto Rican and Cuban Santas lead both years", "Amazon Unified Transaction 2024-2025, XMAS SKUs, ranked by product sales");
  const mk = (list, yr) => [hdr(["#", "SKU", "Product", "Units", "Sales"])].concat(list.slice(0, 8).map((r, i) => [String(i + 1), r.sku_base, short(r.product, 36),num(r[`units_${yr}`]), usd(r[`sales_${yr}`])]));
  const o = { fontSize: 10.5, ...tbl, colW: [0.35, 1.0, 2.55, 0.6, 0.85] };
  const t25 = MV.reduce((a, m) => a + m.sales_2025, 0), t3 = T25.slice(0, 3).reduce((a, r) => a + r.sales_2025, 0);
  s.addText(`The top 3 SKUs were ${share(t3 / t25)} of 2025 Amazon sales; the Puerto Rican 18 inch Santa (XMAS-7702) ranks first in both years.`, { x: 0.6, y: 5.0, w: 12, h: 0.5, fontSize: 14, bold: true, color: GREEN, margin: 0, isTextBox: true });
  s.addText("2024", { x: 0.6, y: 1.45, w: 5, h: 0.35, fontFace: "Cambria", fontSize: 16, bold: true, color: GREEN, margin: 0, isTextBox: true });
  s.addTable(mk(T24, 2024), { x: 0.6, y: 1.85, w: 5.35, ...o });
  s.addText("2025", { x: 6.9, y: 1.45, w: 5, h: 0.35, fontFace: "Cambria", fontSize: 16, bold: true, color: GREEN, margin: 0, isTextBox: true });
  s.addTable(mk(T25, 2025), { x: 6.9, y: 1.85, w: 5.35, ...o });
}

// 11 - TikTok top sellers
{
  const s = slide("On TikTok Shop, the Puerto Rican Santa, the Burrito plush and the inflatable lead sales", "TikTok Shop API orders, XMAS family, Oct 1 to Dec 17 2026 (pack variants merged)");
  const top = TTS.slice(0, 8).reverse();
  s.addChart(pres.charts.BAR, [{ name: "GMV", labels: top.map((r) => `${r.sku_n} ${short(r.product, 22)}`), values: top.map((r) => r.gmv) }], { x: 0.6, y: 1.5, w: 8.3, h: 5.0, barDir: "bar", chartColors: [GREEN], ...chartBase, showLegend: false, showValue: true, dataLabelFormatCode: "$#,##0", valAxisLabelFormatCode: "$#,##0", catAxisLabelFontSize: 9 });
  const tot = TTS.reduce((a, r) => a + r.gmv, 0), top3 = TTS.slice(0, 3).reduce((a, r) => a + r.gmv, 0);
  stat(s, 9.3, 1.7, 3.5, share(top3 / tot), "of the top-10 GMV comes from the top 3 SKUs", GOLD);
  bullets(s, ["The inflatable Santa (XMAS-8895) is a TikTok item that was not in the Amazon 2024-2025 data.", "The 32 inch Puerto Rican Santa (XMAS-9072) is the next product to watch."], { x: 9.3, y: 3.5, w: 3.5, h: 3.0, fontSize: 12 });
}

// 12 - Unit economics
{
  const a = ue(2024), b = ue(2025);
  const s = slide(`Amazon margin held: about ${share(b.contribution_est_pct)} of sales stayed after fees and estimated product cost in 2025`, "Amazon Unified Transaction (selling and FBA fees, refunds); COGS = units x current landed cost per SKU (estimate for 2024 and 2025); SKUs without cost at the average COGS %");
  const f = (v) => share(v, 1);
  const rows = [hdr(["", "2024", "2025", "Change"])].concat([
    ["Product sales", usd(a.sales), usd(b.sales), pc(b.sales / a.sales - 1, 1)],
    ["Units", num(a.units), num(b.units), pc(b.units / a.units - 1, 1)],
    ["Average price per unit", usd(a.avg_price_per_unit), usd(b.avg_price_per_unit), pc(b.avg_price_per_unit / a.avg_price_per_unit - 1, 1)],
    ["Refunds, % of sales", f(a.refunds_pct), f(b.refunds_pct), ""],
    ["Selling fees, % of sales", f(a.selling_fees_pct), f(b.selling_fees_pct), ""],
    ["FBA fees, % of sales", f(a.fba_fees_pct), f(b.fba_fees_pct), ""],
    ["Net after Amazon fees", f(a.net_after_fees_pct), f(b.net_after_fees_pct), ""],
    ["Estimated COGS, % of sales", f(a.cogs_est_pct), f(b.cogs_est_pct), ""],
    ["Estimated contribution", `${usd(a.contribution_est)} (${f(a.contribution_est_pct)})`, `${usd(b.contribution_est)} (${f(b.contribution_est_pct)})`, pc(b.contribution_est / a.contribution_est - 1, 1)],
  ]);
  s.addTable(rows, { x: 0.6, y: 1.6, w: 8.0, colW: [3.0, 1.8, 1.8, 1.4], fontSize: 12.5, ...tbl });
  bullets(s, [
    `Contribution grew ${share(b.contribution_est / a.contribution_est - 1)} to ${k(b.contribution_est)}; the margin slipped ${((a.contribution_est_pct - b.contribution_est_pct) * 100).toFixed(1)} points.`,
    `FBA fees rose from ${f(a.fba_fees_pct)} to ${f(b.fba_fees_pct)} of sales as the average price fell.`,
    "Refunds improved. COGS is an estimate; ad spend is not included.",
  ], { x: 9.0, y: 1.7, w: 3.8, h: 4.6, fontSize: 13 });
}

// 13 - TikTok 2026 monthly
{
  const s = slide(`TikTok Shop went from ${k(tt("2026-10").GMV)} in October to ${k(tt("2026-11").GMV)} in November 2026`, "TikTok Shop API orders (Pacific time), XMAS family; GMV = list price minus seller and TikTok discounts, includes cancelled. December 2026 is Dec 1 to 17");
  const labels = ["Oct", "Nov", "Dec 1-17"], ms = ["2026-10", "2026-11", "2026-12"];
  s.addChart(pres.charts.BAR, [{ name: "Net of cancellations", labels, values: ms.map((m) => tt(m).net_GMV) }, { name: "Cancelled GMV", labels, values: ms.map((m) => tt(m).cancelled_GMV) }], { x: 0.6, y: 1.5, w: 6.6, h: 5.0, barDir: "col", barGrouping: "stacked", chartColors: [GREEN, RED], ...chartBase, valAxisLabelFormatCode: "$#,##0" });
  const rows = [hdr(["", "Oct", "Nov", "Dec 1-17"])].concat([
    ["GMV", ...ms.map((m) => usd(tt(m).GMV))],
    ["Orders", ...ms.map((m) => num(tt(m).orders))],
    ["Units", ...ms.map((m) => num(tt(m).units))],
    ["Avg price / unit", ...ms.map((m) => usd(tt(m).avg_price_paid_per_unit))],
    ["Discount vs list", ...ms.map((m) => share(tt(m).discount_pct_of_list))],
    ["Cancelled share", ...ms.map((m) => share(tt(m).cancelled_GMV / tt(m).GMV, 1))],
  ]);
  s.addTable(rows, { x: 7.5, y: 1.7, w: 5.2, colW: [1.7, 1.15, 1.2, 1.15], fontSize: 12, ...tbl });
  bullets(s, ["Orders are priced 37% to 45% below list on TikTok, funded mostly by the seller.", "Cancellations fell from 19.9% of GMV in October to 6.7% in December.", "December covers 17 days; its daily pace is below November's peak."], { x: 7.5, y: 4.7, w: 5.2, h: 1.8, fontSize: 12 });
}

// 14 - Channel mix
{
  const s = slide("Channel mix: Amazon was the whole business in 2024; TikTok Shop is the new second channel in 2026 (Amazon 2026 pending)", "Amazon exports, NetSuite 2025, CHK system. 2026 excludes Amazon, so its shares are not comparable with 2024 and 2025");
  const labels = ["2024", "2025", "2026*"];
  const g = (yr, c) => MIX.find((r) => r.year === yr)[c];
  const ser = [
    { name: "Amazon", values: [g(2024, "Amazon"), g(2025, "Amazon"), g(2026, "Amazon")] },
    { name: "Walmart", values: [0, g(2025, "Walmart (NetSuite)"), g(2026, "Walmart (system)")] },
    { name: "Wix.com", values: [0, g(2025, "Wix.com (NetSuite)"), 0] },
    { name: "TikTok Shop", values: [0, 0, g(2026, "TikTok Shop")] },
  ].map((o) => ({ ...o, labels }));
  s.addChart(pres.charts.BAR, ser, { x: 0.6, y: 1.5, w: 7.6, h: 5.0, barDir: "col", barGrouping: "percentStacked", chartColors: [GREEN, GOLD, SAND, RED], ...chartBase, valAxisLabelFormatCode: "0%" });
  bullets(s, ["Once the Amazon 2026 export arrives, this slide becomes the true mix.", "Walmart in 2025 was small (NetSuite invoices); the 2026 Walmart figure comes from the CHK system.", "Wix.com sold one SKU in 2025, the Burrito Sabanero."], { x: 8.6, y: 1.7, w: 4.2, h: 4.6, fontSize: 13 });
}

// 15 - Gaps and next steps
{
  const s = slide("What is still missing to close the full 2024 to 2026 picture", "Pending items from the data review");
  const rows = [hdr(["Item", "Detail", "Next step"])].concat(D["P13 Pending"].map((r) => [r.topic, r.detail, r["owner / next step"]]));
  s.addTable(rows, { x: 0.6, y: 1.5, w: 12.1, colW: [2.2, 6.6, 3.3], fontSize: 11.5, valign: "top", ...tbl });
}

// 16 - Appendix: method
{
  const s = slide("Appendix: how the numbers were built", "CHK data team");
  bullets(s, [
    "Brand scope: every SKU containing XMAS (XMAS-*, FBA-XMAS-*, XMAS-*-FBM, FBM-XMAS-*). Nativo, Havana Games and Cook Prep Eat sold in the same Amazon store are excluded.",
    "Amazon 2024 and 2025: Unified Transaction exports. Sales = Order rows (product sales); net = sum of the total column for XMAS SKUs (after promotions, refunds, selling and FBA fees). The 2025 export is indexed by posted date and ends on Dec 30.",
    "NetSuite 2025: invoices for Walmart and Wix.com (XMAS items). TikTok Shop and Walmart 2026: CHK system; TikTok GMV follows the Seller Center definition, in Pacific time.",
    "COGS for 2024 and 2025: units times current landed cost per SKU. 17 of 33 SKUs have no cost on file and use the average COGS % of the SKUs that do.",
    "Not included: advertising spend (Amazon Ads, TikTok Ads), Amazon 2026, and Walmart 2024.",
  ], { x: 0.6, y: 1.6, w: 12.1, h: 5.0, fontSize: 14 });
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log(OUT);
})();
