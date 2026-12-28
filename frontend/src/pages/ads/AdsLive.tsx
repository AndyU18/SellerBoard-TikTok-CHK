import { useCallback, useEffect, useState } from "react";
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
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { TD, TH, formatInt, formatMoney } from "@/lib/adsFormat";
import {
  tiktokAds,
  type AdsContext,
  type CampaignLiveResponse,
  type LiveCampaign,
  type LiveStats,
} from "@/lib/tiktokAds";
import { t } from "@/i18n";

const REFRESH_MS = 60_000;

const roas = (v: number | null) => (v == null ? "—" : `${v.toFixed(2)}x`);
const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

const SCOPE_LABEL: Record<string, string> = {
  CUSTOMIZED_PRODUCTS: t("Productos elegidos"),
  ALL_PRODUCTS: t("Todos los productos"),
  AUTO_SELECTION: t("Selección automática"),
};

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-muted-foreground text-xs">{label}</div>
      <div className="text-base font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function StatsRow({ s, live }: { s: LiveStats; live: boolean }) {
  return (
    <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
      <Stat label={t("Gasto")} value={formatMoney(s.spend)} />
      <Stat label={t("Pedidos")} value={formatInt(s.orders)} />
      <Stat label={t("Ingresos")} value={formatMoney(s.revenue)} />
      <Stat label="ROAS" value={roas(s.roas)} />
      <Stat label={t("Costo por pedido")} value={formatMoney(s.cpa)} />
      {live ? (
        <Stat
          label={t("Vistas del live")}
          value={`${formatInt(s.live_views)} · +${formatInt(s.live_follows)}`}
        />
      ) : (
        <Stat label={t("Costo neto")} value={formatMoney(s.net_cost)} />
      )}
    </div>
  );
}

function settingText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? t("Sí") : t("No");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function Pacing({ c }: { c: LiveCampaign }) {
  if (c.budget_used == null) return null;
  const used = Math.min(c.budget_used, 1);
  return (
    <div className="space-y-1">
      <div className="text-muted-foreground flex justify-between text-xs">
        <span>{t("Presupuesto de hoy usado")}</span>
        <span className="tabular-nums">
          {formatMoney(c.today.spend)} / {formatMoney(c.budget)} ·{" "}
          {pct(c.budget_used)}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
        <div
          className={`h-full ${c.budget_used >= 1 ? "bg-rose-500" : "bg-emerald-500"}`}
          style={{ width: `${used * 100}%` }}
        />
      </div>
    </div>
  );
}

function SpendChart({
  data,
  xKey,
}: {
  data: { spend: number; revenue: number }[];
  xKey: string;
}) {
  return (
    <div className="h-48">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey={xKey} fontSize={11} />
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
  );
}

function CampaignCard({ c }: { c: LiveCampaign }) {
  const hours = c.hourly.map(([h, spend, , revenue]) => ({
    hour: h.slice(11),
    spend,
    revenue,
  }));
  const days = c.recent.map(([d, spend, , revenue]) => ({
    day: d.slice(5),
    spend,
    revenue,
  }));
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <span>{c.name}</span>
          <Pill
            label={c.running ? t("Encendida") : t("Apagada (gastó hoy)")}
            className={c.running ? PILL.green : PILL.slate}
          />
          {c.kind === "live" && <Pill label="LIVE" className={PILL.slate} />}
          <span className="text-muted-foreground text-xs font-normal">
            {t("ROAS objetivo")} {roas(c.roas_target)} ·{" "}
            {SCOPE_LABEL[c.product_scope ?? ""] ?? c.product_scope ?? "—"}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div>
          <div className="mb-1 text-sm font-medium">{t("Hoy")}</div>
          <StatsRow s={c.today} live={c.kind === "live"} />
        </div>
        <Pacing c={c} />
        <div className="grid gap-4 lg:grid-cols-2">
          <div>
            <div className="mb-1 text-sm font-medium">
              {t("Gasto por hora (hoy)")}
            </div>
            <SpendChart data={hours} xKey="hour" />
          </div>
          <div>
            <div className="mb-1 text-sm font-medium">
              {t("Últimos 7 días")}
            </div>
            <SpendChart data={days} xKey="day" />
          </div>
        </div>
        <div>
          <div className="mb-1 text-sm font-medium">{t("Toda su vida")}</div>
          <StatsRow s={c.life} live={c.kind === "live"} />
        </div>
        <div>
          <div className="mb-1 text-sm font-medium">{t("Productos")}</div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b">
                  <th className={TH}>{t("Producto")}</th>
                  <th className={`${TH} text-right`}>{t("Gasto hoy")}</th>
                  <th className={`${TH} text-right`}>{t("Pedidos hoy")}</th>
                  <th className={`${TH} text-right`}>{t("Ingresos hoy")}</th>
                  <th className={`${TH} text-right`}>{t("Gasto total")}</th>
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
                      {formatMoney(p.today.spend)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatInt(p.today.orders)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatMoney(p.today.revenue)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatMoney(p.life.spend)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatInt(p.life.orders)}
                    </td>
                    <td className={`${TD} text-right`}>
                      {formatMoney(p.life.revenue)}
                    </td>
                    <td className={`${TD} text-right`}>{roas(p.life.roas)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">
            {t("Configuración completa (datos de TikTok)")}
          </summary>
          <dl className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
            <div className="flex gap-2">
              <dt className="text-muted-foreground">{t("Creada")}</dt>
              <dd>{c.created ?? "—"}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="text-muted-foreground">
                {t("Última modificación")}
              </dt>
              <dd>{c.modified ?? "—"}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="text-muted-foreground">{t("Estado")}</dt>
              <dd>{c.secondary_status ?? c.status ?? "—"}</dd>
            </div>
            {Object.entries(c.settings).map(([k, v]) => (
              <div key={k} className="flex gap-2">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="break-all">{settingText(v)}</dd>
              </div>
            ))}
          </dl>
        </details>
      </CardContent>
    </Card>
  );
}

/**
 * Campañas GMV Max encendidas (y las que gastaron hoy) casi en tiempo real: cifras de hoy, gasto por hora, últimos
 * 7 días, toda su vida, productos y su configuración completa. Se refresca sola cada minuto (se puede apagar).
 * TikTok publica este reporte por hora, con algo de retraso: no es instantáneo.
 */
export function AdsLive({ ctx }: { ctx: AdsContext }) {
  const [data, setData] = useState<CampaignLiveResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [auto, setAuto] = useState(true);
  const [onlyOn, setOnlyOn] = useState(true);
  const advertiserId = ctx.advertiserId;

  const load = useCallback(
    async (refresh: boolean) => {
      setLoading(true);
      try {
        setData(await tiktokAds.campaignLive(advertiserId, refresh));
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e)); // se conserva lo último que se leyó
      } finally {
        setLoading(false);
      }
    },
    [advertiserId],
  );

  useEffect(() => {
    void load(false);
  }, [load]);

  useEffect(() => {
    if (!auto) return;
    const id = setInterval(() => void load(true), REFRESH_MS);
    return () => clearInterval(id);
  }, [auto, load]);

  const rows = (data?.campaigns ?? []).filter((c) => !onlyOn || c.running);
  const tot = data?.totals;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void load(true)}
          disabled={loading}
        >
          {loading ? t("Actualizando…") : t("Actualizar ahora")}
        </Button>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={auto}
            onChange={(e) => setAuto(e.target.checked)}
          />
          {t("Actualizar cada minuto")}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={onlyOn}
            onChange={(e) => setOnlyOn(e.target.checked)}
          />
          {t("Solo las encendidas")}
        </label>
        {data && (
          <span className="text-muted-foreground text-xs">
            {t("Leído a las {{time}} · día {{day}} ({{tz}})", {
              time: new Date(
                `${data.as_of.replace(" ", "T")}Z`,
              ).toLocaleTimeString(),
              day: data.day,
              tz: data.timezone,
            })}
          </span>
        )}
      </div>
      <ErrorAlert message={error} />
      <Problems list={data?.problems} />

      {tot && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <Kpi
            title={t("Encendidas")}
            value={formatInt(tot.running)}
            hint={t("{{n}} con gasto hoy", { n: tot.spent_today })}
          />
          <Kpi title={t("Gasto hoy")} value={formatMoney(tot.spend)} />
          <Kpi title={t("Pedidos hoy")} value={formatInt(tot.orders)} />
          <Kpi title={t("Ingresos hoy")} value={formatMoney(tot.revenue)} />
          <Kpi title={t("ROAS de hoy")} value={roas(tot.roas)} />
          <Kpi
            title={t("Presupuesto de hoy usado")}
            value={pct(tot.budget_used)}
            hint={t("de {{budget}} entre las encendidas", {
              budget: formatMoney(tot.budget),
            })}
          />
        </div>
      )}
      <Callout tone="info">
        {t(
          "TikTok publica el reporte de GMV Max por hora y con algo de retraso, así que estas cifras pueden ir unos minutos detrás de TikTok Ads Manager. El día se corta en la zona horaria de la cuenta publicitaria.",
        )}
      </Callout>
      {loading && !data && (
        <p className="text-muted-foreground text-sm">
          {t("Leyendo las campañas de TikTok… puede tardar unos segundos.")}
        </p>
      )}
      {data && rows.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {t("No hay campañas encendidas ahora.")}
        </p>
      )}
      {rows.map((c) => (
        <CampaignCard key={c.campaign_id} c={c} />
      ))}
    </div>
  );
}
