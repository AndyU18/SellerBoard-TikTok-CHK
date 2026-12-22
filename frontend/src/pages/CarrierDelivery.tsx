import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { carrierDelivery, type CarrierFlag } from '@/lib/carrierDelivery'
import { count, percent } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const flagLabel = (f: CarrierFlag) => ({ slow: t('Lento'), stalled: t('Paquetes demorados') })[f]

const days = (v: number | null | undefined) => (v == null ? '—' : t('{{n}} d', { n: v.toFixed(1) }))

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-slate-100">{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function CarrierDelivery() {
  const { range, account } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''

  const report = useAsync(() => carrierDelivery.report({ start, end, account }), [start, end, account])
  const d = report.data
  const sm = d?.summary
  const carriers = d?.carriers ?? []
  const states = d?.states ?? []
  const maxP90 = Math.max(1, ...carriers.map((c) => c.p90_days ?? 0))
  const none = t('No hay paquetes en este periodo.')

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Entrega por transportista')}</h1>
      <Hint>
        {t('Cuántos días tarda cada transportista desde que se crea el paquete hasta que se entrega. A tiempo = {{ok}} días o menos; tardío = más de {{late}}. Un paquete sin entregar tras {{open}} días se marca como demorado. Solo se alerta a transportistas con {{min}} entregas o más; "Lento" es una mediana {{factor}} veces mayor que la global.', {
          ok: sm?.on_time_days ?? 7,
          late: sm?.late_days ?? 14,
          open: sm?.open_late_days ?? 10,
          min: sm?.min_delivered ?? 30,
          factor: sm?.slow_factor ?? 1.25,
        })}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Mediana de entrega')} value={days(sm?.median_days)} hint={sm ? t('p90 {{p90}} · {{count}} entregas', { p90: days(sm.p90_days), count: count(sm.delivered) }) : undefined} />
        <Kpi title={t('Entregas a tiempo')} value={sm ? percent(sm.on_time_rate) : '—'} hint={sm ? t('en {{n}} días o menos', { n: sm.on_time_days }) : undefined} />
        <Kpi title={t('Paquetes demorados')} value={sm ? count(sm.open_late) : '—'} hint={sm ? t('de {{count}} sin entregar', { count: count(sm.open) }) : undefined} />
        <Kpi title={t('Más rápido / más lento')} value={sm?.fastest ? `${sm.fastest} / ${sm.slowest}` : '—'} hint={sm ? t('{{count}} transportistas con alerta', { count: sm.flagged }) : undefined} />
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Por transportista')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Transportista')}</TableHead>
                <TableHead className="text-right">{t('Paquetes')}</TableHead>
                <TableHead className="text-right">{t('Entregados')}</TableHead>
                <TableHead className="min-w-40">{t('Mediana · p90')}</TableHead>
                <TableHead className="text-right">{t('A tiempo')}</TableHead>
                <TableHead className="text-right">{t('Tardíos')}</TableHead>
                <TableHead className="text-right">{t('Sin entregar')}</TableHead>
                <TableHead className="text-right">{t('% de devolución')}</TableHead>
                <TableHead>{t('Alertas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {carriers.length === 0 && (
                <TableRow>
                  <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {carriers.map((c) => (
                <TableRow key={c.carrier} className={c.enough_data ? undefined : 'text-muted-foreground'}>
                  <TableCell className="font-medium whitespace-nowrap">{c.carrier}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.packages)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.delivered)}</TableCell>
                  <TableCell>
                    <div className="relative h-2 w-full rounded bg-slate-100 dark:bg-slate-800" title={`${days(c.median_days)} · p90 ${days(c.p90_days)}`}>
                      <div className="absolute h-2 rounded bg-slate-300 dark:bg-slate-600" style={{ width: `${((c.p90_days ?? 0) / maxP90) * 100}%` }} />
                      <div className="absolute h-2 rounded bg-blue-500" style={{ width: `${((c.median_days ?? 0) / maxP90) * 100}%` }} />
                    </div>
                    <div className="mt-0.5 text-xs tabular-nums">{`${days(c.median_days)} · ${days(c.p90_days)}`}</div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{percent(c.on_time_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(c.late_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{c.open ? `${count(c.open)} (${count(c.open_late)} ${t('demorados')})` : '—'}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(c.return_rate)}</TableCell>
                  <TableCell className="space-x-1 whitespace-nowrap">
                    {c.flags.map((f) => (
                      <span key={f} className="rounded-full bg-red-100 dark:bg-red-950 px-1.5 text-[10px] font-medium text-red-800 dark:text-red-300">
                        {flagLabel(f)}
                      </span>
                    ))}
                    {!c.enough_data && <span className="text-[10px]">{t('pocos datos')}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">{t('Los paquetes cancelados no cuentan. "Sin transportista" son paquetes cuya orden no trae el dato. La devolución cuenta solo las ya cerradas con reembolso o cambio.')}</p>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Estados más lentos')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead className="text-right">{t('Entregados')}</TableHead>
                <TableHead className="text-right">{t('Mediana')}</TableHead>
                <TableHead className="text-right">{t('Promedio')}</TableHead>
                <TableHead className="text-right">{'p90'}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {states.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {states.slice(0, 15).map((s) => (
                <TableRow key={s.state}>
                  <TableCell className="font-medium whitespace-nowrap">{s.state}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(s.delivered)}</TableCell>
                  <TableCell className="text-right tabular-nums">{days(s.median_days)}</TableCell>
                  <TableCell className="text-right tabular-nums">{days(s.avg_days)}</TableCell>
                  <TableCell className="text-right tabular-nums">{days(s.p90_days)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">{t('Se muestran los 15 estados más lentos con 10 entregas o más.')}</p>
        </CardContent>
      </Card>
    </div>
  )
}
