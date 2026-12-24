import { useMemo } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut } from '@/components/charts/Donut'
import { axisPct, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { rangeDays } from '@/lib/periodDays'
import { useScope } from '@/lib/scope'
import { type AggregateSpec } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { type PaymentsFigures, type PaymentsResponse, walmartPayments } from '@/lib/walmartPayments'

import { CsvButton, PageTitle } from './walmartUi'
import { dl, t } from '@/i18n'

const num = 'text-right whitespace-nowrap tabular-nums'
const NO_SALES = t('No hay ventas de Walmart en este período.')

type MonthFigures = PaymentsFigures & { month: string }

/** Un día de ventas y comisión; el % efectivo se recalcula al agrupar (comisión total / ventas del cubo). */
type DayFigures = { [K in keyof PaymentsFigures]: PaymentsFigures[K] } & { day: string; pct: number | null }
const DAY_SPEC: AggregateSpec<DayFigures> = {
  dateKey: 'day',
  sum: ['orders', 'sales', 'fees_actual', 'fees_estimated', 'fees', 'estimated_orders', 'estimated_sales', 'refunds', 'shipping_labels', 'net_expected'],
  derive: (b) => ({ pct: b.sales > 0 ? b.fees / b.sales : null }),
}

/** "2026-11" -> "nov 2026". */
function monthLabel(month: string): string {
  const [year, mm] = month.split('-').map(Number)
  return new Date(year, mm - 1, 1).toLocaleDateString(dl('es'), { month: 'short', year: 'numeric' })
}

const csvRow = (m: MonthFigures) => ({
  Mes: m.month,
  Órdenes: m.orders,
  Ventas: m.sales.toFixed(2),
  'Comisión real': m.fees_actual.toFixed(2),
  'Comisión estimada': m.fees_estimated.toFixed(2),
  'Comisión total': m.fees.toFixed(2),
  '% efectivo': m.effective_pct == null ? '' : (m.effective_pct * 100).toFixed(2),
  'Órdenes con comisión estimada': m.estimated_orders,
  Reembolsos: m.refunds.toFixed(2),
  'Etiquetas Walmart': m.shipping_labels.toFixed(2),
  'Neto esperado': m.net_expected.toFixed(2),
})

function EstimateNotice({ data }: { data: PaymentsResponse }) {
  const k = data.kpis
  if (!k.estimated_orders) return null
  return (
    <Callout tone="warning">
      {t('{{pct}} de las comisiones ({{money}}) sigue siendo estimada: {{n}} de {{total}} órdenes aún no aparecen en un reporte de conciliación de Walmart y se calcularon con {{rate}} de la venta. Se reemplazan por la comisión real cuando Walmart las incluye en su reporte.', { pct: pct1(k.estimated_fees_pct), money: money(k.fees_estimated), n: count(k.estimated_orders), total: count(k.orders), rate: pct1(data.assumed_commission_rate) })}
    </Callout>
  )
}

function MonthTable({ months }: { months: MonthFigures[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Mes')}</TableHead>
          <TableHead className="text-right">{t('Órdenes')}</TableHead>
          <TableHead className="text-right">{t('Ventas')}</TableHead>
          <TableHead className="text-right">{t('Comisión real')}</TableHead>
          <TableHead className="text-right">{t('Comisión estimada')}</TableHead>
          <TableHead className="text-right">{t('% efectivo')}</TableHead>
          <TableHead className="text-right">{t('Sin conciliar')}</TableHead>
          <TableHead className="text-right">{t('Reembolsos')}</TableHead>
          <TableHead className="text-right">{t('Etiquetas')}</TableHead>
          <TableHead className="text-right">{t('Neto esperado')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {months.map((m) => (
          <TableRow key={m.month}>
            <TableCell className="whitespace-nowrap">{monthLabel(m.month)}</TableCell>
            <TableCell className="text-right tabular-nums">{count(m.orders)}</TableCell>
            <TableCell className={num}>{money(m.sales)}</TableCell>
            <TableCell className={num}>{money(m.fees_actual)}</TableCell>
            <TableCell className={num}>{money(m.fees_estimated)}</TableCell>
            <TableCell className="text-right tabular-nums">{pct1(m.effective_pct)}</TableCell>
            <TableCell className="text-right tabular-nums">{count(m.estimated_orders)}</TableCell>
            <TableCell className={num}>{money(m.refunds)}</TableCell>
            <TableCell className={num}>{money(m.shipping_labels)}</TableCell>
            <TableCell className={`${num} font-semibold`}>{money(m.net_expected)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function WalmartPayments() {
  const { range } = useScope()
  const description = useScopeDescription()
  const days = rangeDays(range)
  const report = useAsync(() => walmartPayments.report(days), [days])
  const data = report.data
  const k = data?.kpis

  const monthRows = data?.by_month ?? []
  const dayRows = useMemo<DayFigures[]>(() => (data?.by_day ?? []).map((x) => ({ ...x, pct: x.effective_pct })), [data?.by_day])
  const salesLine = usePeriodSeries(dayRows, DAY_SPEC)
  const realLine = usePeriodSeries(dayRows, DAY_SPEC)
  const chartMonths = salesLine.data
  const chartReal = realLine.data
  const slices = (data?.by_adjustment ?? []).map((a) => ({ id: a.key, label: a.label, value: a.amount }))
  const empty = (msg: string) => <EmptyChart>{report.loading ? t('Cargando…') : msg}</EmptyChart>

  return (
    <div className="space-y-6">
      <PageTitle title={t('Pagos y comisiones')} scope={description} />
      <ErrorAlert message={report.error} />
      {data && <EstimateNotice data={data} />}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Comisión total')} value={k ? money(k.fees) : '—'} hint={k ? t('sobre {{money}} de ventas', { money: money(k.sales) }) : undefined} />
        <Kpi title={t('% efectivo de comisión')} value={k ? pct1(k.effective_pct) : '—'} hint={t('comisión total / ventas')} />
        <Kpi
          title={t('Comisión estimada (sin conciliar)')}
          value={k ? money(k.fees_estimated) : '—'}
          hint={k ? t('{{count}} órdenes · {{pct1}} de la comisión', { count: count(k.estimated_orders), pct1: pct1(k.estimated_fees_pct) }) : undefined}
          className={k && k.estimated_orders ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Ajustes')}
          value={k ? money(k.adjustments) : '—'}
          hint={k ? `Reembolsos ${money(k.refunds)} · Etiquetas ${money(k.shipping_labels)}` : undefined}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Ventas y comisión en el tiempo — {{description}}', { description })}
          subtitle={t('Barras: ventas y comisión total. Línea (eje derecho): % efectivo de comisión.')}
          filename="walmart-ventas-comision"
          csv={chartMonths.map((m) => ({ Período: salesLine.titleFormat(m.day), Órdenes: m.orders, Ventas: m.sales.toFixed(2), Comisión: m.fees.toFixed(2), '% efectivo': m.pct == null ? '' : (m.pct * 100).toFixed(2) }))}
          actions={salesLine.controls}
        >
          {chartMonths.length === 0 ? (
            empty(NO_SALES)
          ) : (
            <ComboChart
              data={chartMonths}
              xKey="day"
              xFormat={salesLine.xFormat}
              titleFormat={salesLine.titleFormat}
              height={260}
              rightFormat={axisPct}
              series={[
                { key: 'sales', label: t('Ventas'), type: 'bar', color: COLOR.blue, format: money },
                { key: 'fees', label: t('Comisión'), type: 'bar', color: COLOR.amber, format: money },
                { key: 'pct', label: t('% efectivo'), type: 'line', axis: 'right', color: COLOR.bad, format: pct1 },
              ]}
            />
          )}
        </ChartCard>
        <ChartCard
          title={t('Comisión real vs estimada en el tiempo — {{description}}', { description })}
          subtitle={t('La estimada aún no está en un reporte de conciliación de Walmart (se infiere por el 15 % exacto).')}
          filename="walmart-comision-real-estimada"
          csv={chartReal.map((m) => ({ Período: realLine.titleFormat(m.day), Real: m.fees_actual, Estimada: m.fees_estimated }))}
          actions={realLine.controls}
        >
          {chartReal.length === 0 ? (
            empty(NO_SALES)
          ) : (
            <ComboChart
              data={chartReal}
              xKey="day"
              xFormat={realLine.xFormat}
              titleFormat={realLine.titleFormat}
              height={260}
              series={[
                { key: 'fees_actual', label: t('Real'), type: 'bar', color: COLOR.good, stack: 'f', format: money },
                { key: 'fees_estimated', label: t('Estimada'), type: 'bar', color: COLOR.amber, stack: 'f', format: money },
              ]}
            />
          )}
        </ChartCard>
        <ChartCard
          title={t('Ajustes por tipo — {{description}}', { description })}
          subtitle={t('Reembolsos y cargos de etiqueta de Walmart. Otros ajustes del reporte no se guardan.')}
          filename="walmart-ajustes"
          csv={(data?.by_adjustment ?? []).map((a) => ({ Tipo: a.label, Monto: a.amount }))}
        >
          {slices.length === 0 ? empty(t('No hay ajustes en este período.')) : <Donut slices={slices} format={money} centerLabel={t('ajustes')} />}
        </ChartCard>
        <Card>
          <CardContent className="space-y-2 pt-4 text-sm">
            <div className="font-medium">{t('Neto esperado a cobrar')}</div>
            <div className="text-2xl font-semibold tabular-nums">{k ? money(k.net_expected) : '—'}</div>
            <Hint>{t('Ventas − comisiones − reembolsos − etiquetas de Walmart. Es lo esperado, no un pago confirmado.')}</Hint>
            {data && (
              <div>
                <div className="mt-3 font-medium">{t('Qué falta para cuadrar con Walmart')}</div>
                <ul className="text-muted-foreground list-disc space-y-1 pl-5 text-xs">
                  {data.missing.map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">{t('Detalle por mes')}</span>
            <CsvButton filename="walmart-pagos-comisiones.csv" rows={monthRows.map(csvRow)} />
          </div>
          {monthRows.length > 0 ? (
            <MonthTable months={monthRows} />
          ) : (
            <p className="text-muted-foreground py-6 text-center text-sm">{report.loading ? t('Cargando…') : NO_SALES}</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
