import { Fragment, useMemo, useState } from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Problems } from "@/components/ads/common";
import {
  Callout,
  ErrorAlert,
  Kpi,
  Pill,
  PILL,
} from "@/components/analytics/ui";
import { Button } from "@/components/ui/button";
import {
  ACTION_LABEL,
  CHIP,
  SELECT,
  TD,
  TH,
  formatInt,
  formatMoney,
} from "@/lib/adsFormat";
import {
  tiktokAds,
  type AdsContext,
  type CampaignEvent,
  type CampaignHistoryRow,
} from "@/lib/tiktokAds";
import { useAsync } from "@/lib/useAsync";
import { t } from "@/i18n";

const ACTIVE =
  "bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900";
const STATUS_FILTERS = ["all", "active", "paused"] as const;
type StatusFilter = (typeof STATUS_FILTERS)[number];
const STATUS_FILTER_LABEL: Record<StatusFilter, string> = {
  all: t("Todas"),
  active: t("Activas"),
  paused: t("Pausadas"),
};

const FIELD_LABEL: Record<string, string> = {
  name: t("Nombre"),
  status: t("Estado"),
  budget: t("Presupuesto diario"),
  roas_bid: t("ROAS objetivo"),
  bid_type: t("Tipo de oferta"),
  product_scope: t("Alcance de productos"),
  roi_protection: t("Protección de ROI"),
  auto_budget: t("Presupuesto automático"),
  promotion_days: t("Días de promoción"),
  schedule_end: t("Fecha de fin"),
};
const SCOPE_LABEL: Record<string, string> = {
  CUSTOMIZED_PRODUCTS: t("Productos elegidos"),
  ALL_PRODUCTS: t("Todos los productos"),
  AUTO_SELECTION: t("Selección automática"),
};

const roas = (v: number | null) => (v == null ? "—" : `${v.toFixed(2)}x`);
const statusLabel = (s: string | null | undefined) =>
  s === "ENABLE" ? t("Activa") : s === "DISABLE" ? t("Pausada") : (s ?? "—");
const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "—");

/** Valor de un campo vigilado listo para leer: dinero, sí/no, estado o texto. */
function fieldValue(
  field: string | undefined,
  value: CampaignEvent["old"],
): string {
  if (value === null || value === undefined) return "—";
  if (field === "budget") return formatMoney(Number(value));
  if (field === "roas_bid") return roas(Number(value));
  if (field === "status") return statusLabel(String(value));
  if (field === "product_scope")
    return SCOPE_LABEL[String(value)] ?? String(value);
  if (typeof value === "boolean") return value ? t("Sí") : t("No");
  return String(value);
}

function eventText(e: CampaignEvent, titleOf: (id: string) => string): string {
  switch (e.kind) {
    case "created":
      return t("Campaña creada");
    case "first_spend":
      return t("Primer día con gasto");
    case "last_spend":
      return t("Último día con gasto");
    case "modified":
      return t("Última modificación en TikTok (queda {{status}})", {
        status: statusLabel(e.status).toLowerCase(),
      });
    case "tracking_started":
      return t("La app empezó a registrar los cambios de esta campaña");
    case "change":
      if (e.field === "products") {
        const added = (e.added ?? []).map(titleOf).join(", ");
        const removed = (e.removed ?? []).map(titleOf).join(", ");
        return [
          added && t("Productos agregados: {{list}}", { list: added }),
          removed && t("Productos quitados: {{list}}", { list: removed }),
        ]
          .filter(Boolean)
          .join(" · ");
      }
      return t("{{field}}: {{old}} → {{new}}", {
        field: FIELD_LABEL[e.field ?? ""] ?? e.field ?? "",
        old: fieldValue(e.field, e.old),
        new: fieldValue(e.field, e.new),
      });
    case "app_action":
      return t("{{action}} desde la app{{who}}", {
        action: ACTION_LABEL[e.action ?? ""] ?? e.action ?? "",
        who: e.user ? ` (${e.user})` : "",
      });
  }
}

function Detail({ c }: { c: CampaignHistoryRow }) {
  const titles = useMemo(
    () =>
      new Map(c.products.map((p) => [p.product_id, p.title ?? p.product_id])),
    [c.products],
  );
  const titleOf = (id: string) => titles.get(id) ?? id;
  const chart = c.daily.map(([d, spend, , revenue]) => ({
    day: d,
    spend,
    revenue,
  }));
  return (
    <div className="grid gap-4 p-3 lg:grid-cols-2">
      <div className="space-y-3">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-muted-foreground text-xs">
              {t("Presupuesto diario")}
            </dt>
            <dd>{formatMoney(c.budget)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">
              {t("ROAS objetivo")}
            </dt>
            <dd>{roas(c.roas_target)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">
              {t("Alcance de productos")}
            </dt>
            <dd>
              {SCOPE_LABEL[c.product_scope ?? ""] ?? c.product_scope ?? "—"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">{t("Creada")}</dt>
            <dd>{day(c.created)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">{t("Calendario")}</dt>
            <dd>
              {day(c.schedule_start)} → {c.schedule_end ?? t("sin fin")}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground text-xs">
              {t("Costo por pedido")}
            </dt>
            <dd>{formatMoney(c.cpa)}</dd>
          </div>
        </dl>
        <div>
          <h4 className="mb-1 text-sm font-medium">{t("Productos")}</h4>
          {c.products.length === 0 && (
            <p className="text-muted-foreground text-sm">
              {t("TikTok no informa productos para esta campaña.")}
            </p>
          )}
          {c.products.length > 0 && (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b">
                  <th className={TH}>{t("Producto")}</th>
                  <th className={`${TH} text-right`}>{t("Gasto")}</th>
                  <th className={`${TH} text-right`}>{t("Pedidos")}</th>
                  <th className={`${TH} text-right`}>{t("Ingresos")}</th>
                  <th className={`${TH} text-right`}>ROAS</th>
                </tr>
              </thead>
              <tbody>
                {c.products.map((p) => (
                  <tr key={p.product_id} className="border-b last:border-0">
                    <td className="flex items-center gap-2 px-2 py-1">
                      {p.thumb && (
                        <img
                          src={p.thumb}
                          alt=""
                          className="h-8 w-8 rounded object-cover"
                          loading="lazy"
                        />
                      )}
                      <span className="line-clamp-2 max-w-xs">
                        {p.title ?? p.product_id}
                      </span>
                      {!p.selected && (
                        <Pill
                          label={t("ya no está elegido")}
                          className={PILL.slate}
                        />
                      )}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatMoney(p.spend)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatInt(p.orders)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatMoney(p.revenue)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {p.spend ? roas(p.revenue / p.spend) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div>
          <h4 className="mb-1 text-sm font-medium">{t("Qué se hizo")}</h4>
          <ol className="space-y-1 text-sm">
            {c.events.map((e, i) => (
              <li key={`${e.at}:${e.kind}:${i}`} className="flex gap-2">
                <span className="text-muted-foreground w-36 shrink-0 text-xs tabular-nums">
                  {e.at.slice(0, 16)}
                </span>
                <span>{eventText(e, titleOf)}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
      <div>
        <h4 className="mb-1 text-sm font-medium">
          {t("Gasto e ingresos por día")}
        </h4>
        {chart.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {t("Esta campaña no tuvo gasto.")}
          </p>
        ) : (
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chart}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis
                  dataKey="day"
                  tickFormatter={(v: string) => v.slice(5)}
                  fontSize={11}
                />
                <YAxis fontSize={11} tickFormatter={(v: number) => `$${v}`} />
                <Tooltip formatter={(v) => formatMoney(Number(v))} />
                <Legend />
                <Bar dataKey="spend" name={t("Gasto")} fill="#f43f5e" />
                <Line
                  dataKey="revenue"
                  name={t("Ingresos")}
                  stroke="#0ea5e9"
                  dot={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * Historial de campañas GMV Max: qué campañas se hicieron, de qué fecha a qué fecha, cómo rindieron en toda su vida,
 * para qué productos y qué se hizo en ellas. Lee la lista y el rendimiento directo de TikTok; los cambios de
 * configuración salen de las fotos que guarda el sync (ops.ads_campaign_snapshot).
 */
export function AdsHistory({ ctx }: { ctx: AdsContext }) {
  const [version, setVersion] = useState(0);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const data = useAsync(
    () => tiktokAds.campaignHistory(ctx.advertiserId, version > 0),
    [ctx.advertiserId, version],
  );
  const d = data.data;
  const rows = (d?.campaigns ?? []).filter((c) => {
    if (filter === "active" && c.status !== "ENABLE") return false;
    if (filter === "paused" && c.status === "ENABLE") return false;
    const q = text.trim().toLowerCase();
    return (
      !q ||
      (c.name ?? "").toLowerCase().includes(q) ||
      c.products.some((p) => (p.title ?? "").toLowerCase().includes(q))
    );
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {STATUS_FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            aria-pressed={filter === f}
            onClick={() => setFilter(f)}
            className={`${CHIP} ${filter === f ? ACTIVE : ""}`}
          >
            {STATUS_FILTER_LABEL[f]}
          </button>
        ))}
        <input
          type="search"
          className={`${SELECT} w-64`}
          placeholder={t("Buscar campaña o producto")}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setVersion((v) => v + 1)}
          disabled={data.loading}
        >
          {t("Actualizar")}
        </Button>
      </div>
      <ErrorAlert message={data.error} />
      {data.loading && (
        <p className="text-muted-foreground text-sm">
          {t("Leyendo las campañas de TikTok… puede tardar unos segundos.")}
        </p>
      )}
      <Problems list={d?.problems.filter((p) => p !== "snapshots_table")} />
      {d?.problems.includes("snapshots_table") && (
        <Callout tone="warning">
          {t(
            "Falta aplicar la migración ads_campaign_snapshot en Supabase: sin ella la app no puede registrar los cambios de configuración de las campañas.",
          )}
        </Callout>
      )}

      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Kpi
              title={t("Campañas")}
              value={formatInt(d.totals.campaigns)}
              hint={t("{{n}} activas", { n: d.totals.active })}
            />
            <Kpi
              title={t("Gasto total")}
              value={formatMoney(d.totals.spend)}
              hint={
                d.totals.first_day
                  ? t("desde {{day}}", { day: d.totals.first_day })
                  : undefined
              }
            />
            <Kpi title={t("Pedidos")} value={formatInt(d.totals.orders)} />
            <Kpi title={t("Ingresos")} value={formatMoney(d.totals.revenue)} />
            <Kpi title="ROAS" value={roas(d.totals.roas)} />
          </div>
          <Callout tone="info">
            {d.tracking_since
              ? t(
                  "Fechas, gasto, pedidos, ingresos y productos vienen de TikTok y cubren toda la vida de cada campaña. Los cambios de configuración (presupuesto, ROAS objetivo, productos, estado) se registran desde {{since}}; lo anterior solo muestra cuándo se creó y se modificó por última vez, porque TikTok no guarda ese historial.",
                  { since: d.tracking_since.slice(0, 16) },
                )
              : t(
                  "Fechas, gasto, pedidos, ingresos y productos vienen de TikTok y cubren toda la vida de cada campaña. TikTok no guarda el historial de cambios: la app empezará a registrarlos en el próximo sync.",
                )}
          </Callout>
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-muted/40 border-b">
                  <th className={TH}>{t("Campaña")}</th>
                  <th className={TH}>{t("Estado")}</th>
                  <th className={TH}>{t("Desde → hasta")}</th>
                  <th className={`${TH} text-right`}>{t("Días")}</th>
                  <th className={`${TH} text-right`}>{t("Gasto")}</th>
                  <th className={`${TH} text-right`}>{t("Pedidos")}</th>
                  <th className={`${TH} text-right`}>{t("Ingresos")}</th>
                  <th className={`${TH} text-right`}>ROAS</th>
                  <th className={`${TH} text-right`}>{t("Presup./día")}</th>
                  <th className={`${TH} text-right`}>{t("ROAS obj.")}</th>
                  <th className={TH}>{t("Producto")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => {
                  const isOpen = open === c.campaign_id;
                  const first = c.products[0];
                  return (
                    <Fragment key={c.campaign_id}>
                      <tr
                        className="hover:bg-muted/30 cursor-pointer border-b"
                        onClick={() => setOpen(isOpen ? null : c.campaign_id)}
                        aria-expanded={isOpen}
                      >
                        <td className="max-w-xs px-2 py-1">
                          <span className="mr-1">{isOpen ? "▾" : "▸"}</span>
                          <span className="font-medium">{c.name}</span>
                          {c.kind === "live" && (
                            <Pill
                              label="LIVE"
                              className={`${PILL.slate} ml-2`}
                            />
                          )}
                        </td>
                        <td className={TD}>
                          <Pill
                            label={statusLabel(c.status)}
                            className={
                              c.status === "ENABLE" ? PILL.green : PILL.slate
                            }
                          />
                        </td>
                        <td className={TD}>
                          {c.start
                            ? `${c.start} → ${c.end ?? t("en curso")}`
                            : t("sin gasto")}
                        </td>
                        <td className={`${TD} text-right`}>{c.active_days}</td>
                        <td className={`${TD} text-right`}>
                          {formatMoney(c.spend)}
                        </td>
                        <td className={`${TD} text-right`}>
                          {formatInt(c.orders)}
                        </td>
                        <td className={`${TD} text-right`}>
                          {formatMoney(c.revenue)}
                        </td>
                        <td className={`${TD} text-right`}>{roas(c.roas)}</td>
                        <td className={`${TD} text-right`}>
                          {formatMoney(c.budget)}
                        </td>
                        <td className={`${TD} text-right`}>
                          {roas(c.roas_target)}
                        </td>
                        <td className="max-w-xs truncate px-2 py-1">
                          {first ? (first.title ?? first.product_id) : "—"}
                          {c.products.length > 1 && (
                            <span className="text-muted-foreground">
                              {" "}
                              {t("+{{n}} más", { n: c.products.length - 1 })}
                            </span>
                          )}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="bg-muted/20 border-b">
                          <td colSpan={11}>
                            <Detail c={c} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && (
            <p className="text-muted-foreground text-sm">
              {t("Ninguna campaña coincide con el filtro.")}
            </p>
          )}
        </>
      )}
    </div>
  );
}
