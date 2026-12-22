import { useMemo, useState } from 'react'
import { UsTileMap } from '@/components/charts/UsTileMap'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, percent } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { stateDemand, type StateFlag, type StateRow } from '@/lib/stateDemand'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Metric = 'sales' | 'orders' | 'ticket' | 'cancel_rate' | 'return_rate'

const metricLabel = (m: Metric) =>
  ({
    sales: t('Ventas'),
    orders: t('Órdenes'),
    ticket: t('Ticket promedio'),
    cancel_rate: t('% de cancelación'),
    return_rate: t('% de devolución'),
  })[m]

const metricFormat = (m: Metric) => (v: number) => (m === 'sales' || m === 'ticket' ? money(v) : m === 'orders' ? count(v) : percent(v))

const flagLabel = (f: StateFlag) => ({ high_cancel: t('Cancela mucho'), high_return: t('Devuelve mucho') })[f]

const MIN_RATE_ORDERS = 20 // mismo piso del backend: bajo este volumen una tasa no dice nada

function metricValue(r: StateRow, m: Metric): number | null {
  if ((m === 'cancel_rate' || m === 'return_rate') && r.orders < MIN_RATE_ORDERS) return null
  return r[m]
}

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-slate-100">{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function StateDemand() {
  const { range, account } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''
  const [metric, setMetric] = useState<Metric>('sales')
  const [selected, setSelected] = useState<string | null>(null)

  const report = useAsync(() => stateDemand.report({ start, end, account }), [start, end, account])
  const d = report.data
  const sm = d?.summary
  const rows = d?.states ?? []
  const mapData = useMemo(
    () =>
      rows
        .map((r) => ({ state: r.state, value: metricValue(r, metric) }))
        .filter((x): x is { state: string; value: number } => x.value != null),
    [rows, metric],
  )
  const picked = rows.find((r) => r.state === selected)
  const none = t('No hay órdenes en este periodo.')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Mapa por estado')}</h1>
        <label className="text-muted-foreground flex items-center gap-2 text-sm">
          {t('Colorear por')}
          <select className="bg-background rounded-md border px-2 py-1 text-sm" value={metric} onChange={(e) => setMetric(e.target.value as Metric)}>
            {(['sales', 'orders', 'ticket', 'cancel_rate', 'return_rate'] as Metric[]).map((m) => (
              <option key={m} value={m}>
                {metricLabel(m)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Hint>
        {t('Dónde se vende, a qué ticket y dónde se cancela o devuelve más. La venta es el total de la orden sin impuesto, sin canceladas ni muestras. Las tasas solo se pintan en estados con {{min}} órdenes o más, y se alertan cuando superan {{factor}} veces la tasa nacional.', { min: sm?.min_orders ?? 20, factor: sm?.alert_factor ?? 1.5 })}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Ventas')} value={sm ? money(sm.sales) : '—'} hint={sm ? t('{{count}} estados', { count: sm.states }) : undefined} />
        <Kpi title={t('Ticket promedio')} value={sm ? money(sm.ticket) : '—'} hint={sm ? t('{{count}} órdenes', { count: count(sm.orders) }) : undefined} />
        <Kpi title={t('Concentración')} value={sm ? percent(sm.top3_share) : '—'} hint={t('de la venta en los 3 estados principales')} />
        <Kpi title={t('Cancelación / devolución')} value={sm ? `${percent(sm.cancel_rate)} / ${percent(sm.return_rate)}` : '—'} hint={sm ? t('{{count}} estados con alerta', { count: sm.flagged }) : undefined} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardContent className="pt-4">
            <h2 className="mb-2 text-sm font-semibold">{metricLabel(metric)}</h2>
            {report.loading && rows.length === 0 ? (
              <p className="text-muted-foreground py-10 text-center text-sm">{t('Cargando…')}</p>
            ) : (
              <UsTileMap
                data={mapData}
                format={metricFormat(metric)}
                selected={selected}
                onStateClick={(name) => setSelected(name === selected ? null : name)}
                describe={(state) => {
                  const r = rows.find((x) => x.state === state)
                  if (!r) return t('{{state}}: sin órdenes', { state })
                  return t('{{state}}: {{sales}} en {{orders}} órdenes · ticket {{ticket}} · cancela {{cancel}} · devuelve {{ret}}', {
                    state,
                    sales: money(r.sales),
                    orders: count(r.orders),
                    ticket: money(r.ticket),
                    cancel: percent(r.cancel_rate),
                    ret: percent(r.return_rate),
                  })
                }}
              />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <h2 className="mb-2 text-sm font-semibold">{picked ? picked.state : t('Estado seleccionado')}</h2>
            {picked ? (
              <dl className="grid grid-cols-2 gap-y-1.5 text-sm">
                <dt className="text-muted-foreground">{t('Ventas')}</dt>
                <dd className="text-right tabular-nums">{money(picked.sales)}</dd>
                <dt className="text-muted-foreground">{t('Parte de la venta')}</dt>
                <dd className="text-right tabular-nums">{percent(picked.share)}</dd>
                <dt className="text-muted-foreground">{t('Órdenes')}</dt>
                <dd className="text-right tabular-nums">{count(picked.orders)}</dd>
                <dt className="text-muted-foreground">{t('Ticket promedio')}</dt>
                <dd className="text-right tabular-nums">{money(picked.ticket)}</dd>
                <dt className="text-muted-foreground">{t('Canceladas')}</dt>
                <dd className="text-right tabular-nums">{`${count(picked.cancelled)} (${percent(picked.cancel_rate)})`}</dd>
                <dt className="text-muted-foreground">{t('Devueltas')}</dt>
                <dd className="text-right tabular-nums">{`${count(picked.returned)} (${percent(picked.return_rate)})`}</dd>
                <dt className="text-muted-foreground">{t('Muestras enviadas')}</dt>
                <dd className="text-right tabular-nums">{count(picked.samples)}</dd>
              </dl>
            ) : (
              <p className="text-muted-foreground text-sm">{t('Haz clic en un estado del mapa para ver su detalle.')}</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Detalle por estado')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead className="text-right">{t('Ventas')}</TableHead>
                <TableHead className="text-right">{t('Parte')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Ticket promedio')}</TableHead>
                <TableHead className="text-right">{t('% de cancelación')}</TableHead>
                <TableHead className="text-right">{t('% de devolución')}</TableHead>
                <TableHead className="text-right">{t('Muestras')}</TableHead>
                <TableHead>{t('Alertas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.state} className={r.state === selected ? 'bg-slate-50 dark:bg-slate-800' : undefined} onClick={() => setSelected(r.state === selected ? null : r.state)}>
                  <TableCell className="font-medium whitespace-nowrap">{r.state}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.sales)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.share)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.orders)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.ticket)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.cancel_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.return_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.samples)}</TableCell>
                  <TableCell className="space-x-1 whitespace-nowrap">
                    {r.flags.map((f) => (
                      <span key={f} className="rounded-full bg-red-100 dark:bg-red-950 px-1.5 text-[10px] font-medium text-red-800 dark:text-red-300">
                        {flagLabel(f)}
                      </span>
                    ))}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">{t('El costo del envío por estado se ve en el análisis de envío. Las devoluciones cuentan solo las ya cerradas con reembolso o cambio.')}</p>
        </CardContent>
      </Card>
    </div>
  )
}
