// Vista "Anomalías": días que se salen de lo normal (ventas, utilidad, razones de costo) por canal, y SKU cuyo costo cambió.
// Importado por App.tsx. API: GET /api/anomalies (ver lib/anomalies.ts).
import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { axisMoney, axisNumber, axisPct, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { anomaliesApi, type Anomaly, type AnomalyMetric } from '@/lib/anomalies'
import { CHANNEL_LABEL, type Channel } from '@/lib/api'
import { shortDate } from '@/lib/chartdata_dinero'
import { count, money } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Kind = 'amount' | 'count' | 'rate'

const METRICS: AnomalyMetric[] = [
  'sales',
  'profit',
  'margin',
  'orders',
  'units',
  'refund_rate',
  'fee_rate',
  'shipping_rate',
  'ad_rate',
  'cogs_rate',
]
const KIND: Record<AnomalyMetric, Kind> = {
  sales: 'amount',
  profit: 'amount',
  orders: 'count',
  units: 'count',
  margin: 'rate',
  refund_rate: 'rate',
  fee_rate: 'rate',
  shipping_rate: 'rate',
  ad_rate: 'rate',
  cogs_rate: 'rate',
}

/** Nombre de cada métrica; cada rama es un literal para que el chequeo de idiomas lo vea. */
function metricName(m: AnomalyMetric): string {
  switch (m) {
    case 'sales':
      return t('Ventas')
    case 'profit':
      return t('Utilidad')
    case 'margin':
      return t('Margen')
    case 'orders':
      return t('Órdenes')
    case 'units':
      return t('Unidades')
    case 'refund_rate':
      return t('Reembolsos / ventas')
    case 'fee_rate':
      return t('Comisiones / ventas')
    case 'shipping_rate':
      return t('Envío / ventas')
    case 'ad_rate':
      return t('Anuncios / ventas')
    case 'cogs_rate':
      return t('Costo del producto / ventas')
  }
}

const channelName = (c: string) => CHANNEL_LABEL[c as Channel] ?? c

function fmt(m: AnomalyMetric, v: number | null | undefined): string {
  if (v == null) return '—'
  const kind = KIND[m]
  if (kind === 'rate') return `${(v * 100).toFixed(1)} %`
  return kind === 'amount' ? money(v) : count(v)
}

const axisFor = (m: AnomalyMetric) => (KIND[m] === 'rate' ? axisPct : KIND[m] === 'amount' ? axisMoney : axisNumber)

const day = (iso: string) => shortDate(iso)

/** Frase de un desvío; se arma aquí (no en el servidor) para seguir el idioma de la pantalla. */
function anomalyText(a: Anomaly): string {
  const vars = { metric: metricName(a.metric), value: fmt(a.metric, a.value), expected: fmt(a.metric, a.expected) }
  return a.direction === 'up'
    ? t('{{metric}}: {{value}} contra {{expected}} esperado (por encima).', vars)
    : t('{{metric}}: {{value}} contra {{expected}} esperado (por debajo).', vars)
}

const DAY_OPTIONS = [
  { value: '21', label: t('21 días') },
  { value: '45', label: t('45 días') },
  { value: '90', label: t('90 días') },
]

export function Anomalies() {
  const [days, setDays] = useState('21')
  const data = useAsync(() => anomaliesApi.report(Number(days)), [days])
  const report = data.data
  const loading = data.loading && !report
  const [channel, setChannel] = useState<string | null>(null)
  const [metric, setMetric] = useState<AnomalyMetric>('sales')
  const [only, setOnly] = useState<'all' | 'bad'>('all')

  const selected = channel ?? report?.channels[0]?.channel ?? null
  const current = report?.channels.find((c) => c.channel === selected)
  const s = report?.summary
  const placeholder = loading ? t('Cargando…') : '—'

  const rows = useMemo(
    () => (report?.anomalies ?? []).filter((a) => only === 'all' || !a.good),
    [report, only],
  )

  const chartData = useMemo(
    () =>
      (current?.series[metric] ?? []).map((p) => ({
        day: p.day,
        value: p.value,
        expected: p.expected ?? null,
        low: p.low ?? null,
        high: p.high ?? null,
      })),
    [current, metric],
  )

  const series: ComboSeries[] = [
    { key: 'value', label: t('Real'), type: 'bar', color: COLOR.blue, format: (v) => fmt(metric, v) },
    { key: 'expected', label: t('Esperado'), type: 'line', color: COLOR.neutral, format: (v) => fmt(metric, v) },
    { key: 'high', label: t('Límite alto'), type: 'line', color: COLOR.amber, format: (v) => fmt(metric, v) },
    { key: 'low', label: t('Límite bajo'), type: 'line', color: COLOR.amber, format: (v) => fmt(metric, v) },
  ]

  const downloadCsv = () => {
    const out = rows.map((a) => ({
      dia: a.day,
      canal: a.channel,
      metrica: a.metric,
      real: a.value,
      esperado: a.expected,
      z: a.z,
      severidad: a.severity,
      favorable: a.good ? 'si' : 'no',
    }))
    if (!out.length) return
    const cols = Object.keys(out[0])
    const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
    const body = [cols, ...out.map((r) => cols.map((c) => (r as Record<string, unknown>)[c]))].map((l) => l.map(esc).join(',')).join('\n')
    const url = URL.createObjectURL(new Blob([`\ufeff${body}`], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'anomalias.csv'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Anomalías')}</h1>
        <Hint>
          {t('Compara cada día con el mismo día de la semana de las 6 semanas anteriores (un lunes contra lunes) y marca los que se alejan más de lo normal. Un pico de temporada, como Black Friday, aparece como desvío al alza aunque sea esperado. El día de hoy no se juzga porque aún está incompleto.')}
        </Hint>
      </header>

      <ErrorAlert message={data.error} />

      {s && s.stale_channels.length > 0 && (
        <Callout tone="danger">
          {t('Sin datos recientes en {{channels}}: las anomalías de ese canal pueden ser un hueco de sincronización y no un problema real.', {
            channels: s.stale_channels.map(channelName).join(', '),
          })}
        </Callout>
      )}

      <Segmented label={t('Ventana')} value={days} options={DAY_OPTIONS} onChange={setDays} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi title={t('Desvíos detectados')} value={s ? count(s.anomalies) : placeholder} hint={t('Métrica por día fuera de lo normal')} />
        <Kpi title={t('Críticos')} value={s ? count(s.critical) : placeholder} hint={t('Muy lejos de lo esperado')} className={s && s.critical > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Desfavorables')} value={s ? count(s.bad) : placeholder} hint={t('Menos ventas, más costos o más reembolsos')} className={s && s.bad > 0 ? 'text-amber-600 dark:text-amber-400' : ''} />
        <Kpi title={t('SKU con costo distinto')} value={s ? count(s.cost_drift) : placeholder} hint={t('Costo unitario de los últimos 14 días vs el anterior')} />
      </div>

      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="flex flex-wrap items-center gap-4">
            {report && report.channels.length > 1 && (
              <Segmented
                label={t('Canal')}
                value={selected ?? ''}
                options={report.channels.map((c) => ({ value: c.channel, label: channelName(c.channel) }))}
                onChange={setChannel}
              />
            )}
            <Segmented
              label={t('Métrica')}
              value={metric}
              options={METRICS.map((m) => ({ value: m, label: metricName(m) }))}
              onChange={setMetric}
            />
          </div>
          {current ? (
            <ChartCard
              title={t('{{metric}} por día', { metric: metricName(metric) })}
              subtitle={t('Real contra lo esperado y sus límites')}
              csv={chartData.map((r) => ({ dia: r.day, real: r.value, esperado: r.expected, limite_alto: r.high, limite_bajo: r.low }))}
              filename={`anomalias-${current.channel}-${metric}`}
            >
              <ComboChart data={chartData} xKey="day" series={series} xFormat={(v) => day(String(v))} leftFormat={axisFor(metric)} />
            </ChartCard>
          ) : (
            <EmptyChart />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Segmented
              label={t('Mostrar')}
              value={only}
              options={[
                { value: 'all', label: t('Todos') },
                { value: 'bad', label: t('Solo desfavorables') },
              ]}
              onChange={setOnly}
            />
            <Button variant="outline" size="sm" onClick={downloadCsv} disabled={!rows.length}>
              <Download className="mr-1 size-4" aria-hidden="true" />
              CSV
            </Button>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Día')}</TableHead>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Qué pasó')}</TableHead>
                <TableHead className="text-right">{t('Desvío (σ)')}</TableHead>
                <TableHead>{t('Nivel')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                    {loading ? t('Cargando…') : t('No hay desvíos en esta ventana.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((a) => (
                <TableRow key={`${a.channel}-${a.metric}-${a.day}`}>
                  <TableCell className="whitespace-nowrap">{day(a.day)}</TableCell>
                  <TableCell>{channelName(a.channel)}</TableCell>
                  <TableCell>{anomalyText(a)}</TableCell>
                  <TableCell className="text-right tabular-nums">{a.z.toFixed(1)}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      <Pill label={a.severity === 'critical' ? t('Crítico') : t('Aviso')} className={a.severity === 'critical' ? PILL.red : PILL.amber} />
                      <Pill label={a.good ? t('Favorable') : t('Desfavorable')} className={a.good ? PILL.green : PILL.orange} />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <h2 className="text-lg font-medium">{t('SKU cuyo costo unitario cambió')}</h2>
          <Hint>
            {t('Compara el costo por unidad de los últimos 14 días con los 60 anteriores. Un cambio grande puede ser un error de captura del costo o un proveedor que subió precios.')}
          </Hint>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>SKU</TableHead>
                <TableHead className="text-right">{t('Costo antes')}</TableHead>
                <TableHead className="text-right">{t('Costo ahora')}</TableHead>
                <TableHead className="text-right">{t('Cambio')}</TableHead>
                <TableHead className="text-right">{t('Unidades recientes')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(report?.cost_drift ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                    {loading ? t('Cargando…') : t('Ningún SKU cambió de costo de forma material.')}
                  </TableCell>
                </TableRow>
              )}
              {(report?.cost_drift ?? []).map((d) => (
                <TableRow key={d.sku}>
                  <TableCell className="font-medium">{d.sku}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(d.before)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(d.now)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${d.change > 0 ? 'text-red-600 dark:text-red-400' : 'text-green-700 dark:text-green-300'}`}>
                    {`${d.change > 0 ? '+' : ''}${(d.change * 100).toFixed(0)} %`}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{count(d.units)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
