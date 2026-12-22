// Portada de Walmart: KPIs, calidad, desempeño, pedidos por vencer, cargas con fallos y WFS agotados.
import { useMemo, type ReactNode } from 'react'

import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut, type DonutSlice } from '@/components/charts/Donut'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { api, type AlertSeverity, type Filters } from '@/lib/api'
import { count, money, percent } from '@/lib/format'
import { rangeDays } from '@/lib/periodDays'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { walmartOrders, type OverviewPerformanceWindow, type WalmartOverviewResponse } from '@/lib/walmartOrders'
import { PageTitle } from '@/pages/walmart/walmartUi'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'

/** Ids de las pestañas del espacio Walmart a las que puede saltar la portada. */
type WalmartTab = 'orders' | 'openOrders' | 'inventory' | 'wfs' | 'performance' | 'quality' | 'feeds'
type Tone = 'plain' | 'good' | 'warn' | 'bad'

const PERFORMANCE_WINDOW_DAYS = 30
const LOW_QUALITY_SCORE = 80
const WALMART_CHANNEL = 'walmart'

const TONE_CLASS: Record<Tone, string> = {
  plain: '',
  good: 'text-emerald-600 dark:text-emerald-400',
  warn: 'text-amber-600 dark:text-amber-400',
  bad: 'text-red-600 dark:text-red-400',
}

const SEVERITY: Record<AlertSeverity, { label: string }> = {
  critical: { label: t('Críticas') },
  warning: { label: t('Advertencias') },
  info: { label: t('Informativas') },
}

const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(1)}%`)
/** Por semana o mes, ventas y utilidad se suman. */
type SalesDay = { date: string; ventas: number; utilidad: number }
const DAILY_SPEC: AggregateSpec<SalesDay> = { dateKey: 'date', sum: ['ventas', 'utilidad'] }

/** Tarjeta de la portada; si hay `tab` y `onOpenTab`, es un botón que abre esa pestaña. */
function StatCard({
  title,
  value,
  hint,
  tone = 'plain',
  tab,
  onOpenTab,
}: {
  title: string
  value: string
  hint?: string
  tone?: Tone
  tab?: WalmartTab
  onOpenTab?: (tab: string) => void
}) {
  const body = (
    <CardContent className="space-y-1 pt-4 text-left">
      <div className="text-muted-foreground text-xs font-medium">{title}</div>
      <div className={`text-2xl font-semibold tabular-nums ${TONE_CLASS[tone]}`}>{value}</div>
      {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
    </CardContent>
  )
  if (!tab || !onOpenTab) return <Card>{body}</Card>
  return (
    <button
      type="button"
      onClick={() => onOpenTab(tab)}
      aria-label={t('{{title}}: {{value}}. Abrir detalle', { title, value })}
      className="rounded-xl text-left transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none"
    >
      <Card className="h-full">{body}</Card>
    </button>
  )
}

interface Attention {
  id: string
  tone: 'bad' | 'warn'
  text: string
  tab: WalmartTab
  action: string
}

/** Lo más urgente, ordenado de mayor a menor gravedad. */
function attentionItems(d: WalmartOverviewResponse): Attention[] {
  const items: Attention[] = []
  const orders = d.open_orders
  if (orders?.available) {
    if (orders.overdue > 0)
      items.push({ id: 'overdue', tone: 'bad', tab: 'openOrders', action: t('Ver pedidos'), text: t('{{count}} pedido(s) con el plazo de envío vencido ({{money}} en ventas).', { count: count(orders.overdue), money: money(orders.sales_overdue) }) })
    if (orders.due_soon > 0)
      items.push({ id: 'soon', tone: 'warn', tab: 'openOrders', action: t('Ver pedidos'), text: t('{{count}} pedido(s) vencen en {{due_soon_window_hours}} h ({{money}} en ventas).', { count: count(orders.due_soon), due_soon_window_hours: orders.due_soon_window_hours, money: money(orders.sales_due_soon) }) })
  }
  if (d.feeds_with_failures > 0)
    items.push({ id: 'feeds', tone: 'bad', tab: 'feeds', action: t('Ver cargas'), text: t('{{count}} carga(s) con fallos en los últimos {{feed_failure_window_days}} días.', { count: count(d.feeds_with_failures), feed_failure_window_days: d.feed_failure_window_days }) })
  const score = d.listing_quality?.score
  if (score != null && score < LOW_QUALITY_SCORE)
    items.push({ id: 'quality', tone: 'warn', tab: 'quality', action: t('Ver calidad'), text: t('La calidad del listado es {{toFixed}}, por debajo de {{LOW_QUALITY_SCORE}}.', { toFixed: score.toFixed(1), LOW_QUALITY_SCORE }) })
  if (d.wfs_out_of_stock_skus > 0)
    items.push({ id: 'wfs', tone: 'warn', tab: 'wfs', action: t('Ver WFS'), text: t('{{count}} SKU de WFS sin existencias.', { count: count(d.wfs_out_of_stock_skus) }) })
  return items
}

function AttentionList({ items, onOpenTab }: { items: Attention[]; onOpenTab?: (tab: string) => void }) {
  return (
    <ChartCard title={t('Qué atender hoy')} subtitle={t('Lo más urgente de Walmart ahora mismo.')}>
      {items.length === 0 ? (
        <p className="text-muted-foreground py-6 text-center text-sm">{t('Todo en orden: no hay nada urgente.')}</p>
      ) : (
        <ul className="space-y-2">
          {items.map((i) => (
            <li
              key={i.id}
              className={`flex flex-wrap items-center justify-between gap-2 rounded-md border-l-4 bg-slate-50 p-2 text-sm dark:bg-slate-900 ${i.tone === 'bad' ? 'border-l-red-500' : 'border-l-amber-500'}`}
            >
              <span>{t(i.text)}</span>
              {onOpenTab && (
                <button type="button" onClick={() => onOpenTab(i.tab)} className="rounded border px-2 py-1 text-xs hover:bg-slate-100 dark:hover:bg-slate-800 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none">
                  {i.action}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </ChartCard>
  )
}

function performanceWindow(d: WalmartOverviewResponse): OverviewPerformanceWindow | undefined {
  const windows = d.seller_performance.windows
  return windows.find((w) => w.window_days === PERFORMANCE_WINDOW_DAYS) ?? windows[0]
}

function Section({ children }: { children: ReactNode }) {
  return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
}

export function WalmartOverview({ onOpenTab }: { onOpenTab?: (tab: string) => void }) {
  const scope = useScope()
  const description = useScopeDescription()
  const days = rangeDays(scope.range)
  const filters = useMemo<Filters>(
    () => ({ ...scope.range, channel: scope.channelParam, account: scope.account }),
    [scope.range, scope.channelParam, scope.account],
  )
  const overview = useAsync(() => walmartOrders.overview(days), [days])
  const series = useAsync(() => api.timeseries('day', filters), [filters])
  const alerts = useAsync(() => api.alerts(), [])

  const d = overview.data
  const perf = d ? performanceWindow(d) : undefined
  const orders = d?.open_orders
  const score = d?.listing_quality?.score ?? null

  const dailyRows = useMemo<SalesDay[]>(
    () => (series.data?.rows ?? []).map((r) => ({ date: r.period ?? '', ventas: r.gross_sales, utilidad: r.net_profit })),
    [series.data],
  )
  const period = usePeriodSeries(dailyRows, DAILY_SPEC)
  const daily = period.data

  const alertSlices = useMemo<DonutSlice[]>(() => {
    const walmart = (alerts.data?.alerts ?? []).filter((a) => a.channel === WALMART_CHANNEL)
    return (Object.keys(SEVERITY) as AlertSeverity[]).map((s) => ({
      id: s,
      label: SEVERITY[s].label,
      value: walmart.filter((a) => a.severity === s).length,
    }))
  }, [alerts.data])

  const qualityTone: Tone = score == null ? 'plain' : score < LOW_QUALITY_SCORE ? 'bad' : 'good'
  const overdue = orders?.available ? orders.overdue : 0
  const soon = orders?.available ? orders.due_soon : 0

  return (
    <div className="space-y-6">
      <PageTitle
        title={t('Walmart: resumen')}
        scope={description}
        note={t('Ventas y utilidad siguen el período elegido; pedidos, calidad y cargas muestran el estado actual.')}
      />
      <ErrorAlert message={overview.error} />
      {overview.loading && !d && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      {orders && !orders.available && (
        <Callout tone="warning">{t('Walmart no respondió, así que los pedidos por surtir no están disponibles ({{error}}). El resto de la portada sigue con los datos guardados.', { error: orders.error })}</Callout>
      )}

      {d && (
        <>
          <Section>
            <StatCard title={t('Ventas')} value={money(d.kpis.gross_sales)} hint={t('{{count}} unidades', { count: count(d.kpis.units) })} tab="orders" onOpenTab={onOpenTab} />
            <StatCard
              title={t('Utilidad neta')}
              value={money(d.kpis.net_profit)}
              tone={d.kpis.net_profit < 0 ? 'bad' : 'plain'}
              hint={t('Margen {{percent}}', { percent: percent(d.kpis.margin) })}
              tab="orders"
              onOpenTab={onOpenTab}
            />
            <StatCard title={t('Órdenes')} value={count(d.kpis.orders)} hint={t('Últimos {{days}} días', { days: d.days })} tab="orders" onOpenTab={onOpenTab} />
            <StatCard
              title={t('Calidad del listado')}
              value={score == null ? '—' : score.toFixed(1)}
              tone={qualityTone}
              hint={d.listing_quality ? t('Al {{v}}', { v: d.listing_quality.snapshot_date }) : t('Sin datos todavía')}
              tab="quality"
              onOpenTab={onOpenTab}
            />
          </Section>
          <Section>
            <StatCard
              title={t('Entregado a tiempo ({{v}} d)', { v: perf?.window_days ?? PERFORMANCE_WINDOW_DAYS })}
              value={pct1(perf?.otd)}
              hint={perf ? t('Enviado a tiempo {{pct1}} · Guía válida {{pct12}} · Cancelaciones {{pct13}}', { pct1: pct1(perf.ots), pct12: pct1(perf.vtr), pct13: pct1(perf.cancellation_seller_fault) }) : t('Sin datos todavía')}
              tab="performance"
              onOpenTab={onOpenTab}
            />
            <StatCard
              title={t('Pedidos vencidos o por vencer')}
              value={orders?.available ? count(overdue + soon) : '—'}
              tone={overdue > 0 ? 'bad' : soon > 0 ? 'warn' : 'plain'}
              hint={orders?.available ? t('{{count}} vencidos · {{count2}} por vencer en {{due_soon_window_hours}} h', { count: count(overdue), count2: count(soon), due_soon_window_hours: orders.due_soon_window_hours }) : t('Walmart no respondió')}
              tab="openOrders"
              onOpenTab={onOpenTab}
            />
            <StatCard
              title={t('Cargas con fallos')}
              value={count(d.feeds_with_failures)}
              tone={d.feeds_with_failures > 0 ? 'bad' : 'good'}
              hint={t('Últimos {{feed_failure_window_days}} días', { feed_failure_window_days: d.feed_failure_window_days })}
              tab="feeds"
              onOpenTab={onOpenTab}
            />
            <StatCard
              title={t('SKU de WFS agotados')}
              value={count(d.wfs_out_of_stock_skus)}
              tone={d.wfs_out_of_stock_skus > 0 ? 'warn' : 'good'}
              tab="wfs"
              onOpenTab={onOpenTab}
            />
          </Section>

          <ChartCard
            title={t('Ventas y utilidad')}
            actions={period.controls}
            subtitle={t('Walmart en el período elegido.')}
            csv={daily.map((r) => ({ Fecha: r.date, Ventas: r.ventas, Utilidad: r.utilidad }))}
            filename="walmart-ventas-utilidad-diaria"
          >
            {series.error ? (
              <ErrorAlert message={series.error} />
            ) : (
              <ComboChart
                data={daily}
                xKey="date"
                xFormat={period.xFormat}
                series={[
                  { key: 'ventas', label: t('Ventas'), type: 'bar', color: COLOR.blue, format: money },
                  { key: 'utilidad', label: t('Utilidad'), type: 'line', color: COLOR.good, format: money },
                ]}
              />
            )}
          </ChartCard>

          <div className="grid gap-4 lg:grid-cols-2">
            <AttentionList items={attentionItems(d)} onOpenTab={onOpenTab} />
            <ChartCard title={t('Alertas pendientes')} subtitle={t('Alertas activas de Walmart por gravedad.')}>
              {alerts.error ? (
                <EmptyChart>{t('No se pudieron cargar las alertas.')}</EmptyChart>
              ) : (
                <Donut slices={alertSlices} format={count} height={200} centerLabel={t('alertas')} />
              )}
            </ChartCard>
          </div>
        </>
      )}
    </div>
  )
}
