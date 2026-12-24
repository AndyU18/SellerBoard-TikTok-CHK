import { ErrorAlert, Hint, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut } from '@/components/charts/Donut'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cancellations, type CancelCause, type CancelDay } from '@/lib/cancellations'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { type AggregateSpec } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { useMemo } from 'react'
import { t } from '@/i18n'

const CAUSE_COLOR: Record<CancelCause, string> = {
  stock: COLOR.bad,
  fulfillment: COLOR.amber,
  payment: COLOR.blue,
  buyer: COLOR.neutral,
  other: '#cbd5e1',
}

const causeLabel = (c: CancelCause) =>
  ({
    stock: t('Sin inventario'),
    fulfillment: t('No se pudo surtir o enviar'),
    payment: t('Pago'),
    buyer: t('El comprador cambió de opinión'),
    other: t('Otros'),
  })[c]

function Kpi({ title, value, tone = 'plain', hint }: { title: string; value: string; tone?: 'good' | 'bad' | 'plain'; hint?: string }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

/** Un día con sus cancelaciones por causa y la tasa en % (se recalcula al agrupar: cancelaciones / órdenes del cubo). */
type DayPoint = Omit<CancelDay, 'avoidable_amount'> & { rate: number | null }
const DAY_SPEC: AggregateSpec<DayPoint> = {
  dateKey: 'day',
  sum: ['orders', 'cancelled', 'amount', 'stock', 'fulfillment', 'payment', 'buyer', 'other'],
  derive: (b) => ({ rate: b.orders ? (b.cancelled / b.orders) * 100 : null }),
}

export function Cancellations() {
  const description = useScopeDescription()
  const { range, account } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''

  const report = useAsync(() => cancellations.report({ start, end, account }), [start, end, account])
  const pk = useAsync(() => cancellations.packages({ start, end }), [start, end])
  const ps = pk.data?.summary
  const d = report.data
  const sm = d?.summary
  const none = t('No hay cancelaciones en este periodo.')

  const dayPoints = useMemo<DayPoint[]>(
    () => (d?.by_day ?? []).map((x) => ({ ...x, rate: x.orders ? (x.cancelled / x.orders) * 100 : null })),
    [d],
  )
  const timeline = usePeriodSeries(dayPoints, DAY_SPEC)
  const monthData = timeline.data
  const slices = (d?.by_cause ?? []).map((c) => ({ id: c.cause, label: causeLabel(c.cause), value: c.amount }))
  const restock = (d?.by_sku ?? []).filter((s) => s.restock)

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Cancelaciones')}</h1>
      <Hint>
        {t('Cancelaciones completadas de TikTok Shop con el motivo que da la plataforma. "Evitable" suma las que dependen de nosotros: sin inventario y órdenes que no se pudieron surtir o enviar a tiempo. La tasa es sobre las órdenes del mes (sin muestras).')}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Tasa de cancelación')} value={sm ? pct1(sm.rate) : '—'} hint={sm ? t('{{a}} de {{b}} órdenes', { a: count(sm.cancelled), b: count(sm.orders) }) : undefined} />
        <Kpi title={t('Ventas perdidas')} value={sm ? money(sm.amount) : '—'} tone={sm && sm.amount > 0 ? 'bad' : 'plain'} hint={t('valor de los productos cancelados')} />
        <Kpi title={t('Evitable')} value={sm ? money(sm.avoidable_amount) : '—'} tone={sm && sm.avoidable_amount > 0 ? 'bad' : 'plain'} hint={sm ? t('{{pct}} de lo perdido', { pct: pct1(sm.avoidable_share) }) : undefined} />
        <Kpi title={t('Por falta de inventario')} value={sm ? money(sm.stock_amount) : '—'} tone={sm && sm.stock_amount > 0 ? 'bad' : 'plain'} hint={restock.length ? t('{{count}} SKU siguen sin existencias', { count: restock.length }) : undefined} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Cancelaciones en el tiempo — {{description}}', { description })}
          subtitle={t('Órdenes canceladas por causa (barras) y tasa sobre las órdenes del período (línea).')}
          filename="cancelaciones-en-el-tiempo"
          csv={monthData.map((m) => ({ Período: timeline.titleFormat(m.day), Órdenes: m.orders, Canceladas: m.cancelled, 'Tasa %': m.rate }))}
          actions={timeline.controls}
        >
          {monthData.length === 0 ? (
            <EmptyChart>{report.loading ? t('Cargando…') : none}</EmptyChart>
          ) : (
            <ComboChart
              data={monthData}
              xKey="day"
              xFormat={timeline.xFormat}
              titleFormat={timeline.titleFormat}
              height={260}
              leftFormat={(v) => String(v)}
              rightFormat={(v) => `${v.toFixed(0)}%`}
              series={[
                ...(['stock', 'fulfillment', 'payment', 'buyer', 'other'] as CancelCause[]).map((c) => ({
                  key: c,
                  label: causeLabel(c),
                  type: 'bar' as const,
                  color: CAUSE_COLOR[c],
                  stack: 'a',
                  format: count,
                })),
                { key: 'rate', label: t('Tasa'), type: 'line' as const, axis: 'right' as const, color: '#0f172a', format: (v: number) => `${v.toFixed(1)}%` },
              ]}
            />
          )}
        </ChartCard>
        <ChartCard
          title={t('Ventas perdidas por causa — {{description}}', { description })}
          subtitle={t('Valor de lo cancelado según el motivo de la plataforma.')}
          filename="cancelaciones-por-causa"
          csv={(d?.by_cause ?? []).map((c) => ({ Causa: causeLabel(c.cause), Órdenes: c.orders, Monto: c.amount }))}
        >
          {slices.length === 0 ? <EmptyChart>{report.loading ? t('Cargando…') : none}</EmptyChart> : <Donut slices={slices} format={money} centerLabel={t('perdido')} />}
        </ChartCard>
      </div>

      <Card>
        <CardContent className="space-y-4 overflow-x-auto pt-4">
          <div>
            <h2 className="text-sm font-semibold">{t('Cancelaciones y paquetes')}</h2>
            <p className="text-muted-foreground text-xs">
              {t('Hasta dónde llegó cada orden antes de cancelarse. Si el paquete ya salió, el producto y el flete se pierden salvo que vuelva.')}
            </p>
          </div>
          <ErrorAlert message={pk.error} />
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Antes de armar el envío')} value={ps ? count(ps.no_package) : '—'} tone="good" hint={ps ? t('{{pct}} de las canceladas', { pct: pct1(ps.before_shipping_share) }) : undefined} />
            <Kpi title={t('Paquete cancelado')} value={ps ? count(ps.package_cancelled) : '—'} hint={t('se armó y TikTok lo canceló')} />
            <Kpi title={t('Se puede detener')} value={ps ? count(ps.in_progress) : '—'} tone={ps && ps.in_progress > 0 ? 'bad' : 'plain'} hint={ps ? t('{{money}} en juego', { money: money(ps.stoppable_amount) }) : undefined} />
            <Kpi title={t('Salió igual')} value={ps ? count(ps.delivered) : '—'} tone={ps && ps.delivered > 0 ? 'bad' : 'plain'} hint={t('entregado pese a la cancelación')} />
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Causa')}</TableHead>
                <TableHead className="text-right">{t('Canceladas')}</TableHead>
                <TableHead className="text-right">{t('Antes de armar el envío')}</TableHead>
                <TableHead className="text-right">{t('Paquete cancelado')}</TableHead>
                <TableHead className="text-right">{t('Salió igual')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(pk.data?.by_cause ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-6 text-center">
                    {pk.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {(pk.data?.by_cause ?? []).map((c) => (
                <TableRow key={c.cause}>
                  <TableCell>{causeLabel(c.cause)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.total)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.no_package)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.package_cancelled)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.shipped_anyway)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {(pk.data?.shipped_anyway ?? []).length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">{t('Órdenes canceladas con paquete que no se canceló')}</h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Orden')}</TableHead>
                    <TableHead>{t('Paquete')}</TableHead>
                    <TableHead>{t('Estado del paquete')}</TableHead>
                    <TableHead>{t('Motivo de la plataforma')}</TableHead>
                    <TableHead className="text-right">{t('Importe')}</TableHead>
                    <TableHead>{t('Qué hacer')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(pk.data?.shipped_anyway ?? []).map((r) => (
                    <TableRow key={`${r.order_id}:${r.package_id}`}>
                      <TableCell className="font-mono text-xs">{r.order_id}</TableCell>
                      <TableCell className="font-mono text-xs">{r.tracking_number ?? r.package_id}</TableCell>
                      <TableCell>{r.package_status ?? '—'}</TableCell>
                      <TableCell>{r.reason || '—'}</TableCell>
                      <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.amount)}</TableCell>
                      <TableCell>
                        {r.action === 'stop' ? (
                          <span className="rounded-full bg-amber-100 px-1.5 text-[10px] font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300">{t('Detenerlo antes de que salga')}</span>
                        ) : (
                          <span className="rounded-full bg-red-100 px-1.5 text-[10px] font-medium text-red-800 dark:bg-red-950 dark:text-red-300">{t('Recuperarlo o reclamar')}</span>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          {ps && ps.rebuilt_packages > 0 && (
            <p className="text-muted-foreground text-xs">
              {t('Además hay {{count}} paquetes cancelados cuya orden siguió adelante: son envíos rehechos, no ventas perdidas.', { count: count(ps.rebuilt_packages) })}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Motivos')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Motivo de la plataforma')}</TableHead>
                <TableHead>{t('Causa')}</TableHead>
                <TableHead>{t('Lo inició')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Ventas perdidas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_reason ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {(d?.by_reason ?? []).map((r) => (
                <TableRow key={`${r.cause}:${r.reason}:${r.by}`}>
                  <TableCell>{r.reason || '—'}</TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="size-2 rounded-full" style={{ background: CAUSE_COLOR[r.cause] }} />
                      {causeLabel(r.cause)}
                      {r.avoidable && <span className="rounded-full bg-red-100 dark:bg-red-950 px-1.5 text-[10px] font-medium text-red-800 dark:text-red-300">{t('Evitable')}</span>}
                    </span>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{r.by ?? '—'}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.orders)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Productos más afectados')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>SKU</TableHead>
                <TableHead className="text-right">{t('Canceladas')}</TableHead>
                <TableHead className="text-right">{t('Tasa')}</TableHead>
                <TableHead className="text-right">{t('Sin inventario')}</TableHead>
                <TableHead className="text-right">{t('No se pudo surtir o enviar')}</TableHead>
                <TableHead className="text-right">{t('Ventas perdidas')}</TableHead>
                <TableHead className="text-right">{t('Existencias hoy')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_sku ?? []).slice(0, 50).map((s) => (
                <TableRow key={s.sku}>
                  <TableCell className="font-mono text-xs">{s.sku}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(s.units)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct1(s.rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(s.stock_units)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(s.fulfillment_units)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(s.amount)}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {s.stock_now == null ? '—' : count(s.stock_now)}
                    {s.restock && <span className="ml-1.5 rounded-full bg-red-100 dark:bg-red-950 px-1.5 text-[10px] font-medium text-red-800 dark:text-red-300">{t('Reponer')}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Hint>{t('Las existencias de hoy salen del inventario publicado en TikTok Shop (el mismo que usa Distribución de inventario). "Reponer" marca los SKU que ya se cancelaron por falta de inventario y hoy siguen en cero. La fecha es la de la orden.')}</Hint>
    </div>
  )
}
