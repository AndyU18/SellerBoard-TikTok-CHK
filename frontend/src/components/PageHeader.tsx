import { ChevronDown, ChevronUp } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { TrustBadge } from '@/components/DataTrustBadge'
import { api, CHANNEL_LABEL, type Filters } from '@/lib/api'
import { dataTrust, type TrustKpi } from '@/lib/dataTrust'
import { change, count, money, percent, PRESETS, previousRange } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Tone = 'good' | 'bad' | 'plain'

function Card({
  title,
  value,
  tone = 'plain',
  hint,
  delta,
  goodWhenUp = true,
  badge,
}: {
  title: string
  value: string
  tone?: Tone
  hint?: string
  delta?: number | null
  goodWhenUp?: boolean
  badge?: ReactNode
}) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  const up = (delta ?? 0) >= 0
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] font-semibold tracking-wide uppercase">
        {title}
        {badge}
      </div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      <div className="text-muted-foreground mt-0.5 flex flex-wrap items-center gap-x-2 text-[11px]">
        {hint && <span>{hint}</span>}
        {delta != null && (
          <span className={up === goodWhenUp ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'} title={t('Contra el período anterior')}>
            {up ? '▲' : '▼'} {Math.abs(delta * 100).toFixed(1)}%
          </span>
        )}
      </div>
    </div>
  )
}

/** Texto de lo que se está viendo: "TikTok Shop · tiktok_shop_us · Últimos 90 días". */
export function useScopeDescription(): string {
  const scope = useScope()
  const channel = scope.channel === 'all' ? t('Todos los canales') : CHANNEL_LABEL[scope.channel]
  const store = scope.account ? scope.account : scope.channel === 'all' ? '' : t('todas las tiendas')
  const period =
    scope.preset === 'custom' && scope.start && scope.end ? t('{{start}} a {{end}}', { start: scope.start, end: scope.end }) : t(PRESETS.find((p) => p.value === scope.preset)?.label ?? '')
  const family = scope.family === 'victoria' ? 'Victoria' : scope.family === 'navidad' ? t('Navidad') : ''
  const skus = scope.skus.length ? t('{{n}} producto(s)', { n: scope.skus.length }) : ''
  return [channel, store, period, family, skus].filter(Boolean).join(' · ')
}

/**
 * Encabezado de cada pantalla: título descriptivo según lo seleccionado y franja de indicadores clave
 * calculados con el mismo canal, tienda y período que los filtros de arriba.
 */
export function PageHeader({ title, showKpis = true }: { title: string; showKpis?: boolean }) {
  const scope = useScope()
  const description = useScopeDescription()
  const [open, setOpen] = useState(true)
  const filters: Filters = { ...scope.range, channel: scope.channelParam, account: scope.account, skus: scope.filters.skus, family: scope.filters.family }
  const prev = previousRange(scope.preset)

  const cur = useAsync(() => (showKpis ? api.profit('channel', filters) : Promise.resolve(null)), [
    showKpis,
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
    scope.filters.skus,
    scope.filters.family,
  ])
  const before = useAsync(
    () => (showKpis && prev ? api.profit('channel', { ...filters, start: prev.start, end: prev.end }) : Promise.resolve(null)),
    [showKpis, prev?.start, prev?.end, scope.channelParam, scope.account, scope.filters.skus, scope.filters.family],
  )
  const pending = useAsync(() => (showKpis ? api.cashflow(filters) : Promise.resolve(null)), [
    showKpis,
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
  ])

  const trust = useAsync(() => (showKpis ? dataTrust.report(filters) : Promise.resolve(null)), [
    showKpis,
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
    scope.filters.skus,
    scope.filters.family,
  ])
  /** Insignia de confianza de un KPI; si el servicio falla no se muestra nada (los KPI siguen funcionando). */
  const badge = (kpi: TrustKpi) => {
    const r = trust.data
    if (!r) return null
    const hit = r.kpis[kpi]
    return <TrustBadge level={hit.level} issues={r.issues.filter((i) => hit.issues.includes(i.code))} />
  }

  const now = cur.data?.totals
  const p = before.data?.totals
  const net = now ? now.gross_sales - now.promo : 0
  const d = (key: 'gross_sales' | 'units' | 'refund_amount' | 'ad_spend' | 'net_profit' | 'shipping_cost' | 'platform_fees' | 'cogs') =>
    now && p ? change(now[key], p[key]) : null
  const contribution = now ? net - now.platform_fees - now.shipping_cost - now.refund_amount - now.cogs : 0

  return (
    <section data-tour="kpis" aria-label={t('Resumen de la vista')} className="space-y-3 border-b bg-slate-50 px-6 py-4 dark:bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">
          {title} <span className="text-muted-foreground font-normal">— {description}</span>
        </h2>
        {showKpis && (
          <button type="button" onClick={() => setOpen(!open)} className="text-muted-foreground flex items-center gap-1 text-xs hover:underline">
            {open ? <ChevronUp className="size-4" /> : <ChevronDown className="size-4" />}
            {open ? t('Ocultar indicadores') : t('Mostrar indicadores')}
          </button>
        )}
      </div>
      {showKpis && open && (
        <>
          {cur.error && <div className="text-xs text-red-700 dark:text-red-300">{t('No se pudieron cargar los indicadores:')} {cur.error}</div>}
          {cur.loading && !now && <div className="text-muted-foreground text-xs">{t('Calculando indicadores…')}</div>}
          {now && (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
              <Card title={t('Ventas netas')} badge={badge('net_sales')} value={money(net)} delta={now && p ? change(net, p.gross_sales - p.promo) : null} hint={t('Bruto {{money}} · Promo {{money2}}', { money: money(now.gross_sales), money2: money(now.promo) })} />
              <Card title={t('Unidades')} badge={badge('units')} value={`${count(now.units)} u.`} delta={d('units')} hint={t('Ticket prom. {{v}} / u.', { v: now.units ? money(net / now.units) : '—' })} />
              <Card title={t('Reembolsos')} badge={badge('refunds')} value={money(-now.refund_amount)} tone="bad" delta={d('refund_amount')} goodWhenUp={false} hint={t('{{v}} de las ventas', { v: now.gross_sales ? percent(now.refund_amount / now.gross_sales) : '—' })} />
              <Card title={t('Publicidad')} badge={badge('ads')} value={money(-now.ad_spend)} tone="bad" delta={d('ad_spend')} goodWhenUp={false} hint={t('TACOS {{v}}', { v: now.tacos == null ? '—' : percent(now.tacos) })} />
              <Card title={t('Ganancia neta')} badge={badge('net_profit')} value={money(now.net_profit)} tone={now.net_profit >= 0 ? 'good' : 'bad'} delta={d('net_profit')} hint={t('Margen {{v}} · ROI {{v2}}', { v: now.margin == null ? '—' : percent(now.margin), v2: now.roi == null ? '—' : percent(now.roi) })} />
              <Card title={t('Costos de envío')} badge={badge('shipping')} value={money(-now.shipping_cost)} tone="bad" delta={d('shipping_cost')} goodWhenUp={false} hint={t('{{v}} por unidad', { v: now.units ? money(now.shipping_cost / now.units) : '—' })} />
              <Card title={t('Tarifas de la plataforma')} badge={badge('fees')} value={money(-now.platform_fees)} tone="bad" delta={d('platform_fees')} goodWhenUp={false} hint={net ? t('{{percent}} de las ventas netas', { percent: percent(now.platform_fees / net) }) : undefined} />
              <Card title={t('Costo de mercancía (COGS)')} badge={badge('cogs')} value={money(-now.cogs)} tone="bad" delta={d('cogs')} goodWhenUp={false} hint={t('Costo por SKU')} />
              <Card title={t('Margen de contribución')} badge={badge('contribution')} value={money(contribution)} tone={contribution >= 0 ? 'good' : 'bad'} hint={t('Margen bruto {{v}}', { v: net ? percent(contribution / net) : '—' })} />
              <Card title={t('Por liquidar')} value={pending.data ? money(pending.data.summary.pending) : '—'} hint={pending.data ? t('Cobrado {{v}}', { v: money(pending.data.summary.received) }) : t('Depósitos proyectados')} />
            </div>
          )}
        </>
      )}
    </section>
  )
}
