import { useMemo, useState } from 'react'

import { ChannelOnlyNotice } from '@/components/ScopeBar'
import { ErrorAlert } from '@/components/analytics/ui'
import { ReturnsCost } from '@/components/analytics/ReturnsCost'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { HeatTable } from '@/components/charts/HeatTable'
import { axisNumber, ChartCard, COLOR } from '@/components/charts/kit'
import { AsyncBody, HBars, periodLabel } from '@/components/operacion/shared'
import { chartdata } from '@/lib/chartdataOperacion'
import { useScope } from '@/lib/scope'
import { bucketStart, type AggregateSpec } from '@/lib/timeSeries'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type Filters } from '@/lib/api'
import { count, money, percent } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS_LABEL: Record<string, string> = {
  RETURN_OR_REFUND_REQUEST_COMPLETE: t('Completada'),
  RETURN_OR_REFUND_REQUEST_PENDING: t('Pendiente'),
  RETURN_OR_REFUND_REQUEST_CANCEL: t('Retirada'),
  AWAITING_BUYER_SHIP: t('Esperando al comprador'),
  BUYER_SHIPPED_ITEM: t('En camino de vuelta'),
  REPLACEMENT_REQUEST_COMPLETE: t('Reemplazo completo'),
  complete: t('Completa'),
}
const INITIATOR: Record<string, string> = { buyer: t('Comprador'), seller: t('Vendedor'), system: t('Sistema'), operator: t('Plataforma') }

function Kpi({ title, value, hint, className = '' }: { title: string; value: string; hint?: string; className?: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className={`text-2xl font-semibold ${className}`}>{value}</div>
        {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
      </CardContent>
    </Card>
  )
}

/** Un día de devoluciones; la tasa se recalcula al agrupar (unidades devueltas / vendidas del cubo). */
type TrendDay = { period: string; returns: number; returned_units: number; units_sold: number; refund: number; return_rate: number | null }
const TREND_SPEC: AggregateSpec<TrendDay> = {
  dateKey: 'period',
  sum: ['returns', 'returned_units', 'units_sold', 'refund'],
  derive: (b) => ({ return_rate: b.units_sold > 0 ? b.returned_units / b.units_sold : null }),
}

export function Returns() {
  const scope = useScope()
  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const [period, setPeriod] = useState<string | null>(null)
  const data = useAsync(() => api.returns(filters), [filters])
  const trend = useAsync(() => chartdata.returnsTrend(filters), [filters])
  const matrix = useAsync(() => chartdata.returnsMatrix(filters), [filters])
  const dayRows = useMemo<TrendDay[]>(() => trend.data?.rows ?? [], [trend.data])
  const timeline = usePeriodSeries(dayRows, TREND_SPEC)
  const trendRows = timeline.data
  const activePeriod = period && trendRows.some((r) => r.period === period) ? period : null
  const inPeriod = (day: string) => !activePeriod || bucketStart(day, timeline.grain) === activePeriod
  const sm = data.data?.summary
  const reasons = data.data?.by_reason ?? []
  const returnReasons = reasons.filter((r) => r.kind === 'return')
  const cancelReasons = reasons.filter((r) => r.kind === 'cancellation')
  const products = data.data?.by_product ?? []
  const reasonBars = (rows: typeof reasons) =>
    rows.slice(0, 12).map((r) => ({ id: r.reason, label: r.reason, value: r.cases, extra: `${money(r.refund_total)} reembolsados` }))
  const recent = (data.data?.recent ?? []).filter((c) => inPeriod(c.case_date))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Devoluciones y cancelaciones (RMA)')}</h1>
      </div>
      <ChannelOnlyNotice channels={['tiktok_shop', 'walmart']} what={t('Devoluciones y cancelaciones')} />

      <ErrorAlert message={data.error} />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Tasa de devolución')}
          value={percent(sm?.return_rate)}
          hint={t('{{count}} de {{count2}} unidades vendidas', { count: count(sm?.returned_units ?? 0), count2: count(sm?.units_sold ?? 0) })}
        />
        <Kpi
          title={t('Devoluciones')}
          value={count(sm?.returns ?? 0)}
          hint={t('{{money}} reembolsados · {{count}} abiertas', { money: money(sm?.return_refund ?? 0), count: count(sm?.returns_open ?? 0) })}
        />
        <Kpi
          title={t('Cancelaciones')}
          value={count(sm?.cancellations ?? 0)}
          hint={t('{{money}} en ventas canceladas', { money: money(sm?.cancel_refund ?? 0) })}
        />
        <Kpi
          title={t('Cancelaciones por el vendedor')}
          value={count(sm?.seller_cancellations ?? 0)}
          hint={t('falta de stock o no se pudo surtir')}
          className={(sm?.seller_cancellations ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>

      <ChartCard
        title={t('Tendencia de devoluciones')}
        subtitle={t('Devoluciones en barras y tasa de devolución en línea (eje derecho). Clic en un punto para filtrar los casos recientes.')}
        csv={trendRows.map((r) => ({
          periodo: timeline.titleFormat(r.period),
          devoluciones: r.returns,
          unidades_devueltas: r.returned_units,
          unidades_vendidas: r.units_sold,
          tasa: r.return_rate,
          reembolsado: r.refund,
        }))}
        filename="tendencia-devoluciones"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {activePeriod && (
            <button type="button" onClick={() => setPeriod(null)} className="text-muted-foreground hover:text-foreground rounded px-2 text-xs hover:bg-slate-100 dark:hover:bg-slate-800">{t('Quitar filtro ({{periodLabel}})', { periodLabel: timeline.xFormat(activePeriod) })}</button>
            )}
            {timeline.controls}
          </div>
        }
      >
        <AsyncBody state={trend} empty={trendRows.length === 0}>
          <ComboChart
            data={trendRows}
            xKey="period"
            xFormat={timeline.xFormat}
            titleFormat={timeline.titleFormat}
            leftFormat={axisNumber}
            rightFormat={(v) => `${(v * 100).toFixed(1)}%`}
            series={[
              { key: 'returns', label: t('Devoluciones'), type: 'bar', color: COLOR.blue, format: count },
              { key: 'returned_units', label: t('Unidades devueltas'), type: 'bar', color: '#93c5fd', format: count },
              { key: 'return_rate', label: t('Tasa de devolución'), type: 'line', axis: 'right', color: COLOR.bad, format: (v) => percent(v) },
            ]}
            onPointClick={(row) => setPeriod((p) => (p === row.period ? null : String(row.period)))}
          />
        </AsyncBody>
      </ChartCard>

      <div className="grid gap-4 xl:grid-cols-2">
        {[
          { title: t('Motivos de devolución'), rows: returnReasons },
          { title: t('Motivos de cancelación'), rows: cancelReasons },
        ].map((block) => (
          <ChartCard
            key={block.title}
            title={block.title}
            subtitle={t('Casos por motivo; al pasar el cursor se ve lo reembolsado.')}
            csv={block.rows.map((r) => ({ motivo: r.reason, casos: r.cases, reembolsado: r.refund_total }))}
            filename={block.title}
          >
            <AsyncBody state={data} empty={block.rows.length === 0}>
              <HBars data={reasonBars(block.rows)} format={count} valueLabel={t('Casos')} />
            </AsyncBody>
          </ChartCard>
        ))}
      </div>

      <ChartCard
        title={t('Devoluciones por producto y período')}
        subtitle={t('Unidades devueltas de los productos con más devoluciones; el color va de rojo (poco) a verde (mucho) dentro de cada fila.')}
        csv={(matrix.data?.rows ?? []).map((r) => ({
          sku: r.sku,
          producto: r.product_name,
          total: r.total,
          ...Object.fromEntries((matrix.data?.periods ?? []).map((p, i) => [p, r.values[i]])),
        }))}
        filename="devoluciones-producto-periodo"
      >
        <AsyncBody state={matrix} empty={(matrix.data?.rows.length ?? 0) === 0}>
          <HeatTable
            columns={(matrix.data?.periods ?? []).map((p) => periodLabel(p, matrix.data?.granularity ?? 'month'))}
            rows={(matrix.data?.rows ?? []).map((r) => ({ id: r.sku, label: r.product_name ?? r.sku, sublabel: r.sku, values: r.values }))}
            format={count}
            showChange={false}
          />
        </AsyncBody>
      </ChartCard>

      <Card>
        <CardHeader>
          <CardTitle>{t('Productos con más devoluciones')}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Devueltas')}</TableHead>
                <TableHead className="text-right">{t('Vendidas')}</TableHead>
                <TableHead className="text-right">{t('Tasa')}</TableHead>
                <TableHead className="text-right">{t('Reembolsado')}</TableHead>
                <TableHead className="text-right">{t('Canceladas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {products.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-muted-foreground py-8 text-center">
                    {data.loading ? t('Cargando…') : t('Sin datos para este filtro.')}
                  </TableCell>
                </TableRow>
              )}
              {products.map((p) => (
                <TableRow key={p.sku}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{p.product_name ?? p.sku}</span>
                      <span className="text-muted-foreground text-xs">{p.sku}</span>
                    </div>
                  </TableCell>
                  <TableCell className="text-right">{count(p.returned_units)}</TableCell>
                  <TableCell className="text-right">{count(p.units_sold)}</TableCell>
                  <TableCell
                    className={`text-right ${(p.return_rate ?? 0) >= 0.1 ? 'font-semibold text-red-600 dark:text-red-400' : ''}`}
                  >
                    {percent(p.return_rate)}
                  </TableCell>
                  <TableCell className="text-right">{money(p.returned_refund)}</TableCell>
                  <TableCell className="text-right">{count(p.cancelled_units)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t('Casos recientes{{v}}', { v: activePeriod ? ` · ${timeline.titleFormat(activePeriod)}` : '' })}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Fecha')}</TableHead>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead>{t('Motivo')}</TableHead>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead>{t('Inició')}</TableHead>
                <TableHead>{t('Orden')}</TableHead>
                <TableHead className="text-right">{t('Reembolso')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {recent.map((c) => (
                <TableRow key={c.external_id}>
                  <TableCell>{c.case_date}</TableCell>
                  <TableCell>{c.kind === 'return' ? t('Devolución') : t('Cancelación')}</TableCell>
                  <TableCell>{c.reason ?? '—'}</TableCell>
                  <TableCell>{STATUS_LABEL[c.status ?? ''] ?? c.status ?? '—'}</TableCell>
                  <TableCell>{INITIATOR[c.initiated_by ?? ''] ?? '—'}</TableCell>
                  <TableCell className="text-muted-foreground text-xs">{c.external_order_id}</TableCell>
                  <TableCell className="text-right">{money(c.refund_total)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <ReturnsCost />

      <p className="text-muted-foreground max-w-3xl text-xs">
        {t('TikTok Shop informa devoluciones y cancelaciones; Walmart, solo devoluciones. Las solicitudes que el comprador retiró no cuentan. La tasa divide las unidades devueltas en el periodo entre las vendidas en el mismo periodo, así que puede variar un poco si la devolución llega después.')}
      </p>
    </div>
  )
}
