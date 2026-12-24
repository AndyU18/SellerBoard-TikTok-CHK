import { useMemo, useState, type ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { ErrorAlert } from '@/components/analytics/ui'
import { ChannelBadge } from '@/components/ChannelBadge'
import { useScopeDescription } from '@/components/PageHeader'
import { ChartCard, EmptyChart, type CsvRow } from '@/components/charts/kit'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { HeatTable, type HeatRow } from '@/components/charts/HeatTable'
import { IncomeStatement } from '@/components/dashboard/IncomeStatement'
import { EvolutionCard } from '@/components/scope/EvolutionCard'
import { KpiScorecards } from '@/components/scope/KpiScorecards'
import { ProductsExplorer } from '@/components/dashboard/ProductsExplorer'
import { Waterfall, type WaterfallStep } from '@/components/charts/Waterfall'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { api, CHANNEL_COLOR, CHANNEL_LABEL, CHANNELS, type Channel, type Filters, type ProfitRow } from '@/lib/api'
import { chartdata } from '@/lib/chartdata'
import { count, money, neg, percent, tone } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { bucketStart, type AggregateSpec, type Grain } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

function Stat({ label, value, className = '' }: { label: string; value: string; className?: string }) {
  return (
    <div>
      <div className="text-muted-foreground text-xs">{label}</div>
      <div className={`text-sm font-medium ${className}`}>{value}</div>
    </div>
  )
}

function ProductList({ title, rows, empty }: { title: string; rows: ProfitRow[]; empty: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-muted-foreground text-sm">{empty}</p>
        ) : (
          <ul className="divide-y text-sm">
            {rows.map((r) => (
              <li key={r.sku} className="flex items-center justify-between gap-3 py-1.5">
                <span className="min-w-0 truncate" title={r.product_name ?? r.sku}>
                  <span className="font-medium">{r.sku}</span>
                  <span className="text-muted-foreground ml-2 text-xs">{t('{{n}} unid.', { n: count(r.units) })}</span>
                </span>
                <span className={`shrink-0 font-medium ${tone(r.net_profit)}`}>{money(r.net_profit)}</span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function SummaryCard({ title, row }: { title: ReactNode; row: ProfitRow }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className={`text-2xl font-semibold ${tone(row.net_profit)}`}>{money(row.net_profit)}</div>
        <div className="grid grid-cols-3 gap-2">
          <Stat label={t('Unidades')} value={count(row.units)} />
          <Stat label={t('Utilidad / unid.')} value={money(row.unit_profit)} className={tone(row.unit_profit)} />
          <Stat label={t('Margen')} value={percent(row.margin)} className={tone(row.margin)} />
        </div>
      </CardContent>
    </Card>
  )
}

type MoneyKey = 'gross_sales' | 'promo' | 'platform_fees' | 'shipping_cost' | 'refund_amount' | 'ad_spend' | 'cogs' | 'allocated_expenses' | 'net_profit'

/** Conceptos de la cascada: cómo se llaman y de qué columna salen. */
const CONCEPTS: { key: MoneyKey; label: string; cost: boolean }[] = [
  { key: 'gross_sales', label: t('Ventas'), cost: false },
  { key: 'promo', label: t('Promociones'), cost: true },
  { key: 'platform_fees', label: t('Comisiones'), cost: true },
  { key: 'shipping_cost', label: t('Envío'), cost: true },
  { key: 'refund_amount', label: t('Reembolsos'), cost: true },
  { key: 'ad_spend', label: t('Publicidad'), cost: true },
  { key: 'cogs', label: t('Costo del producto'), cost: true },
  { key: 'allocated_expenses', label: t('Gastos asignados'), cost: true },
  { key: 'net_profit', label: t('Utilidad neta'), cost: false },
]

function sum(rows: ProfitRow[], key: MoneyKey | 'units'): number {
  return rows.reduce((s, r) => s + (r[key] ?? 0), 0)
}

const HEAT_METRICS = [
  { key: 'gross_sales', label: t('Ventas'), fmt: money },
  { key: 'units', label: t('Unidades'), fmt: count },
  { key: 'ad_spend', label: t('Publicidad'), fmt: money },
  { key: 'refund_amount', label: t('Reembolsos'), fmt: money },
  { key: 'net_profit', label: t('Utilidad'), fmt: money },
] as const
type HeatKey = (typeof HEAT_METRICS)[number]['key']

const COMBO: ComboSeries[] = [
  { key: 'net_profit', label: t('Utilidad neta'), type: 'bar', color: '#10b981', format: money },
  { key: 'ad_spend', label: t('Publicidad'), type: 'bar', color: '#f59e0b', format: money },
  { key: 'refund_amount', label: t('Reembolsos'), type: 'bar', color: '#ef4444', format: money },
  { key: 'gross_sales', label: t('Ventas'), type: 'line', color: '#3b82f6', format: money },
  { key: 'units', label: t('Unidades (eje derecho)'), type: 'line', axis: 'right', color: '#8b5cf6', format: count },
]

/** Un día con todos los canales sumados (lo que grafica el combo de evolución). */
type DayRow = { period: string; units: number; gross_sales: number; ad_spend: number; refund_amount: number; net_profit: number }
const DAY_SPEC: AggregateSpec<DayRow> = { dateKey: 'period', sum: ['units', 'gross_sales', 'ad_spend', 'refund_amount', 'net_profit'] }

/** Un día con la utilidad neta de cada canal (lo que grafica la barra apilada por canal). */
type ChannelDay = { period: string } & { [C in Channel]?: number }
const CHANNEL_SPEC: AggregateSpec<ChannelDay> = { dateKey: 'period', sum: CHANNELS }

const SUM_KEYS = [...CONCEPTS.map((c) => c.key), 'units'] as const

/** Adjetivo del título según la agrupación elegida en la gráfica (cada frase es literal para que se traduzca). */
function grainAdjective(grain: Grain): string {
  switch (grain) {
    case 'day':
      return t('diaria')
    case 'week':
      return t('semanal')
    case 'month':
      return t('mensual')
    case 'quarter':
      return t('trimestral')
    default:
      return t('anual')
  }
}

export function Dashboard() {
  const scope = useScope()
  const description = useScopeDescription()
  const { range } = scope
  const [pick, setPick] = useState<string | null>(null)
  const [concept, setConcept] = useState<MoneyKey | null>(null)
  const [heat, setHeat] = useState<HeatKey>('gross_sales')

  const filters = useMemo<Filters>(
    () => ({ ...range, channel: scope.channelParam, account: scope.account, skus: scope.filters.skus, family: scope.filters.family }),
    [range, scope.channelParam, scope.account, scope.filters.skus, scope.filters.family],
  )

  const byChannel = useAsync(() => api.profit('channel', filters), [filters])
  const series = useAsync(() => api.timeseries('day', filters), [filters])
  const byProduct = useAsync(() => api.profit('product', filters), [filters])
  const monthly = useAsync(() => chartdata.productMonthly(filters), [filters])

  const productRows = byProduct.data?.rows ?? []
  const topProducts = [...productRows].sort((a, b) => b.net_profit - a.net_profit).slice(0, 5)
  const lossProducts = productRows.filter((r) => r.net_profit < 0).sort((a, b) => a.net_profit - b.net_profit).slice(0, 5)
  const noCost = productRows.filter((r) => r.cogs === 0 && r.units > 0)
  const noCostSales = noCost.reduce((s, r) => s + r.gross_sales, 0)
  const rows = useMemo(() => byChannel.data?.rows ?? [], [byChannel.data])
  const totals = byChannel.data?.totals ?? null

  const seriesRows = useMemo(() => series.data?.rows ?? [], [series.data])

  // Se pide siempre por día; cada gráfica reagrupa en el navegador (día · semana · mes · trimestre · año) y recorta su rango.
  const dailyAll = useMemo<DayRow[]>(() => {
    const by = new Map<string, DayRow>()
    for (const r of seriesRows) {
      if (!r.period) continue
      const e = by.get(r.period) ?? { period: r.period, units: 0, gross_sales: 0, ad_spend: 0, refund_amount: 0, net_profit: 0 }
      for (const k of ['units', 'gross_sales', 'ad_spend', 'refund_amount', 'net_profit'] as const) e[k] += r[k]
      by.set(r.period, e)
    }
    return [...by.values()]
  }, [seriesRows])

  const dailyByChannel = useMemo<ChannelDay[]>(() => {
    const by = new Map<string, ChannelDay>()
    for (const r of seriesRows) {
      if (!r.period || !r.channel) continue
      const e = by.get(r.period) ?? { period: r.period }
      e[r.channel] = (e[r.channel] ?? 0) + r.net_profit
      by.set(r.period, e)
    }
    return [...by.values()]
  }, [seriesRows])

  const evolution = usePeriodSeries(dailyAll, DAY_SPEC)
  const channelEvolution = usePeriodSeries(dailyByChannel, CHANNEL_SPEC)
  const combo = evolution.data
  const channelChart = channelEvolution.data
  const fmtPeriod = evolution.xFormat

  // Período elegido con un clic en el combo: la cascada y el detalle pasan a ese período (un cubo de la agrupación vigente).
  const active = pick && combo.some((r) => r.period === pick) ? pick : null
  const scopedRows = useMemo(() => {
    if (!active) return rows
    const by = new Map<string, ProfitRow>()
    for (const r of seriesRows) {
      if (!r.period || bucketStart(r.period, evolution.grain) !== active) continue
      const e = by.get(r.channel ?? '')
      if (!e) {
        by.set(r.channel ?? '', { ...r, period: active })
        continue
      }
      for (const k of SUM_KEYS) e[k] = (e[k] ?? 0) + (r[k] ?? 0)
    }
    return [...by.values()]
  }, [active, seriesRows, rows, evolution.grain])
  const scopedTotals = useMemo(() => {
    if (!active) return totals
    if (!scopedRows.length) return null
    const tot = { ...scopedRows[0] } as ProfitRow
    for (const c of CONCEPTS) tot[c.key] = sum(scopedRows, c.key)
    tot.units = sum(scopedRows, 'units')
    return tot
  }, [active, scopedRows, totals])

  const steps = useMemo<WaterfallStep[]>(() => {
    if (!scopedTotals) return []
    return CONCEPTS.filter((c) => c.key !== 'allocated_expenses' || scopedTotals.allocated_expenses !== 0).map((c) => ({
      id: c.key,
      label: c.label,
      kind: c.cost ? 'delta' : 'total',
      value: c.cost ? neg(scopedTotals[c.key]) : scopedTotals[c.key],
    }))
  }, [scopedTotals])

  const conceptInfo = CONCEPTS.find((c) => c.key === concept)
  const sales = scopedTotals?.gross_sales ?? 0

  const heatRows = useMemo<HeatRow[]>(() => {
    const m = monthly.data
    if (!m) return []
    const by = new Map<string, HeatRow>()
    for (const r of m.rows) {
      const row = by.get(r.sku) ?? { id: r.sku, label: r.product_name ?? r.sku, sublabel: r.sku, values: m.months.map(() => 0) }
      row.values[m.months.indexOf(r.period)] = r[heat]
      by.set(r.sku, row)
    }
    return [...by.values()]
  }, [monthly.data, heat])
  const heatMonths = (monthly.data?.months ?? []).map((m) => m.slice(0, 7))
  const heatMetric = HEAT_METRICS.find((m) => m.key === heat)!

  const error = byChannel.error ?? series.error
  const comboCsv: CsvRow[] = combo.map((r) => ({ periodo: evolution.titleFormat(r.period), ...Object.fromEntries(COMBO.map((s) => [s.label, r[s.key as keyof DayRow]])) }))
  const channelCsv: CsvRow[] = scopedRows.map((r) => ({ canal: r.channel, periodo: r.period ?? 'total', ...Object.fromEntries(CONCEPTS.map((c) => [c.label, r[c.key]])) }))
  const heatCsv: CsvRow[] = heatRows.map((r) => ({ sku: r.id, producto: r.label, ...Object.fromEntries(heatMonths.map((m, i) => [m, r.values[i]])) }))

  return (
    <div className="space-y-6">
      <ErrorAlert message={error} />

      {noCost.length > 0 && (
        <div role="status" className="rounded-md border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60 p-3 text-sm text-amber-900 dark:text-amber-300">
          <strong>{t('La utilidad está inflada:')}</strong>{' '}
          {t('{{n}} productos vendidos no tienen costo (COGS), el {{pct}}% de las ventas del periodo. Complétalos en la sección Costos (COGS).', {
            n: noCost.length,
            pct: (totals?.gross_sales ?? 0) > 0 ? ((noCostSales / (totals?.gross_sales ?? 1)) * 100).toFixed(0) : 0,
          })}
        </div>
      )}

      <KpiScorecards />

      <EvolutionCard />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {totals && <SummaryCard title={t('Total')} row={totals} />}
        {CHANNELS.map((c) => {
          const row = rows.find((r) => r.channel === c)
          return row ? <SummaryCard key={c} title={<ChannelBadge channel={c} />} row={row} /> : null
        })}
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_26rem]">
        <ChartCard
          title={t('Evolución {{v}} — {{description}}', { v: grainAdjective(evolution.grain), description })}
        subtitle={t('Barras: utilidad, publicidad y reembolsos. Líneas: ventas y unidades (eje derecho). Toca un período para ver su cascada abajo; toca la leyenda para ocultar series.')}
        csv={comboCsv}
        filename="resumen-evolucion"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {active && (
              <button type="button" onClick={() => setPick(null)} className="rounded border px-2 py-1 text-xs hover:bg-slate-100 dark:hover:bg-slate-800">
                {t('Período: {{p}} · quitar', { p: fmtPeriod(active) })}
              </button>
            )}
            {evolution.controls}
          </div>
        }
      >
        {combo.length === 0 ? (
          <EmptyChart>{series.loading ? t('Cargando…') : t('Sin datos para este filtro.')}</EmptyChart>
        ) : (
          <ComboChart
            data={combo}
            xKey="period"
            series={COMBO}
            xFormat={evolution.xFormat}
            titleFormat={evolution.titleFormat}
            rightFormat={(v) => count(v)}
            onPointClick={(r) => {
              setPick(String(r.period))
              setConcept(null)
            }}
          />
        )}
        </ChartCard>
        <IncomeStatement />
      </div>

      <ProductsExplorer filters={filters} />

      <div className="grid gap-4 xl:grid-cols-[1fr_22rem]">
        <ChartCard
          title={t('De ventas a utilidad neta — {{description}}', { description })}
          subtitle={t('{{v}} · toca una barra para ver el detalle por canal', { v: active ? t('Período {{fmtPeriod}}', { fmtPeriod: fmtPeriod(active) }) : t('Todo el período') })}
          csv={steps.map((s) => ({ concepto: s.label, monto: s.value }))}
          filename="resumen-cascada"
        >
          {steps.length === 0 ? (
            <EmptyChart>{byChannel.loading ? t('Cargando…') : t('Sin datos para este filtro.')}</EmptyChart>
          ) : (
            <Waterfall steps={steps} onStepClick={(s) => setConcept(s.id as MoneyKey)} />
          )}
        </ChartCard>

        <ChartCard title={conceptInfo ? `Detalle: ${conceptInfo.label} — ${description}` : t('Detalle del concepto')} csv={concept ? channelCsv : undefined} filename="resumen-detalle-concepto">
          {!conceptInfo || !scopedTotals ? (
            <EmptyChart>{t('Toca una barra de la cascada.')}</EmptyChart>
          ) : (
            <div className="space-y-3 text-sm">
              <div>
                <div className="text-2xl font-semibold tabular-nums">{money(scopedTotals[conceptInfo.key])}</div>
                <div className="text-muted-foreground text-xs">
                  {sales > 0 ? t('{{percent}} de las ventas', { percent: percent(scopedTotals[conceptInfo.key] / sales) }) : t('Sin ventas en el período')}
                </div>
              </div>
              <ul className="divide-y">
                {scopedRows.map((r, i) => (
                  <li key={`${r.channel}${i}`} className="flex items-center justify-between gap-2 py-1.5">
                    {r.channel ? <ChannelBadge channel={r.channel} /> : <span>{t('Total')}</span>}
                    <span className="tabular-nums">
                      {money(r[conceptInfo.key])}
                      <span className="text-muted-foreground ml-2 text-xs">
                        {r.gross_sales > 0 ? percent(r[conceptInfo.key] / r.gross_sales) : '—'}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </ChartCard>
      </div>

      <ChartCard
        title={t('Producto × mes — {{description}}', { description })}
        subtitle={t('Mapa de calor por fila (rojo = mes más bajo del producto, verde = más alto) con la variación contra el mes anterior.')}
        csv={heatCsv}
        filename={`resumen-producto-mes-${heat}`}
        actions={
          <div className="flex flex-wrap gap-1" role="group" aria-label={t('Métrica')}>
            {HEAT_METRICS.map((m) => (
              <button
                key={m.key}
                type="button"
                aria-pressed={heat === m.key}
                onClick={() => setHeat(m.key)}
                className={`rounded border px-2 py-1 text-xs ${heat === m.key ? 'bg-slate-900 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
              >
                {t(m.label)}
              </button>
            ))}
          </div>
        }
      >
        <ErrorAlert message={monthly.error} />
        {monthly.loading && !monthly.data ? (
          <EmptyChart>{t('Cargando…')}</EmptyChart>
        ) : heatRows.length === 0 ? (
          !monthly.error && <EmptyChart />
        ) : (
          <HeatTable columns={heatMonths} rows={heatRows} format={heatMetric.fmt} />
        )}
      </ChartCard>

      <div className="grid gap-4 md:grid-cols-2">
        <ProductList title={t('Top 5 productos por utilidad')} rows={topProducts} empty={t('Sin ventas en este periodo.')} />
        <ProductList title={t('Productos con pérdida')} rows={lossProducts} empty={t('Ningún producto pierde dinero en este periodo.')} />
      </div>

      <ChartCard
        title={t('Utilidad neta por canal ({{v}}) — {{description}}', { v: grainAdjective(channelEvolution.grain), description })}
        csv={channelChart.map((r) => ({ ...r, period: channelEvolution.titleFormat(r.period) }) as CsvRow)}
        filename="resumen-utilidad-por-canal"
        actions={channelEvolution.controls}
      >
        {channelChart.length === 0 ? (
          <EmptyChart>{series.loading ? t('Cargando…') : t('Sin datos para este filtro.')}</EmptyChart>
        ) : (
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={channelChart}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="period" tickFormatter={channelEvolution.xFormat} tick={{ fontSize: 11 }} />
              <YAxis tickFormatter={(v: number) => `$${v.toLocaleString('en-US')}`} width={72} tick={{ fontSize: 11 }} />
              <Tooltip formatter={(v) => money(Number(v))} labelFormatter={(l) => channelEvolution.titleFormat(l as string)} />
              <Legend />
              <ReferenceLine y={0} stroke="#888" />
              {CHANNELS.map((c) => (
                <Bar key={c} dataKey={c} name={CHANNEL_LABEL[c]} stackId="profit" fill={CHANNEL_COLOR[c]} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        )}
      </ChartCard>
    </div>
  )
}
