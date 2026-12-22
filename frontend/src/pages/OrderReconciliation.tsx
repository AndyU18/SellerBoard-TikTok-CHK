import { useState } from 'react'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { orderReconciliation, type ReconFinding, type ReconType } from '@/lib/orderReconciliation'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const GRACE_OPTIONS = [14, 21, 30, 45, 60]

const typeLabel = (type: ReconType) =>
  ({
    unpaid: t('Entregada y sin liquidar'),
    stalled: t('Atascada sin entregar'),
    fee_rate: t('Comisión de más'),
    gross_mismatch: t('Venta bruta distinta'),
    discount_mismatch: t('Descuento distinto'),
    refund_no_case: t('Reembolso sin caso'),
    adjustment: t('Ajuste de TikTok'),
    statement_gap: t('Estado de cuenta que no cuadra'),
  })[type]

const typeHelp = (type: ReconType) =>
  ({
    unpaid: t('La orden se entregó o completó y TikTok no la ha liquidado. Se muestra lo que debería llegar (neto de comisión).'),
    stalled: t('Sigue en tránsito o sin recolectar pasado el plazo: mientras no se entregue, TikTok no la paga.'),
    fee_rate: t('TikTok cobró más del 6 % de comisión de referido sobre la venta neta de descuento.'),
    gross_mismatch: t('La venta bruta liquidada no coincide con el valor de lista de la orden.'),
    discount_mismatch: t('El descuento del vendedor liquidado no coincide con el de la orden.'),
    refund_no_case: t('TikTok descontó un reembolso y no hay devolución ni cancelación registrada para esa orden.'),
    adjustment: t('Cargos o abonos manuales de la plataforma que no pertenecen a una orden. Los negativos son dinero que salió.'),
    statement_gap: t('El neto del estado de cuenta no cuadra con bruto − tarifas − envío + ajustes.'),
  })[type]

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

function detail(f: ReconFinding) {
  if (f.type === 'unpaid' || f.type === 'stalled') return t('{{days}} días desde la orden', { days: f.age_days ?? 0 })
  if (f.type === 'fee_rate') return t('Cobró {{actual}} ({{rate}} %) en vez de {{expected}}', { actual: money(f.actual), rate: ((f.rate ?? 0) * 100).toFixed(1), expected: money(f.expected) })
  if (f.type === 'refund_no_case') return t('Reembolsó {{actual}} sin caso de devolución', { actual: money(f.actual) })
  return t('Liquidó {{actual}}, la orden dice {{expected}}', { actual: money(f.actual), expected: money(f.expected) })
}

export function OrderReconciliation() {
  const { range, account } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''
  const [grace, setGrace] = useState(21)
  const [filter, setFilter] = useState<ReconType | 'all'>('all')

  const report = useAsync(() => orderReconciliation.report({ start, end, account, grace_days: grace }), [start, end, account, grace])
  const d = report.data
  const sm = d?.summary
  const rows = (d?.findings ?? []).filter((f) => filter === 'all' || f.type === filter)
  const none = t('No hay diferencias en este periodo.')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Conciliación por orden')}</h1>
        <label className="text-muted-foreground flex items-center gap-2 text-sm">
          {t('Esperar antes de reclamar')}
          <select className="bg-background rounded-md border px-2 py-1 text-sm" value={grace} onChange={(e) => setGrace(Number(e.target.value))}>
            {GRACE_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {t('{{days}} días', { days: n })}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Hint>
        {t('Compara, orden por orden, lo que TikTok liquidó contra lo que vendimos: órdenes entregadas que nunca se pagaron, comisiones por encima del 6 %, reembolsos sin respaldo, ajustes manuales y estados de cuenta que no cuadran. "Reclamable" es lo que se puede pedir a TikTok; el resto es para revisar. Las muestras no cuentan.')}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Reclamable a TikTok')} value={sm ? money(sm.claimable) : '—'} tone={sm && sm.claimable > 0 ? 'bad' : 'good'} hint={t('no liquidado, comisión de más y reembolsos sin caso')} />
        <Kpi title={t('Total a revisar')} value={sm ? money(sm.at_stake) : '—'} hint={sm ? t('{{count}} hallazgos en {{orders}} órdenes', { count: count(sm.findings), orders: count(sm.orders) }) : undefined} />
        <Kpi title={t('Pendiente de pago')} value={sm ? money(sm.pending_net) : '—'} hint={sm ? t('{{count}} estados de cuenta en proceso', { count: sm.pending_settlements }) : undefined} />
        <Kpi title={t('Ajustes netos de TikTok')} value={sm ? money(sm.adjustments_total) : '—'} tone={sm && sm.adjustments_total < 0 ? 'bad' : 'plain'} hint={t('cargos y abonos sin orden')} />
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Resumen por revisión')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Revisión')}</TableHead>
                <TableHead>{t('Qué significa')}</TableHead>
                <TableHead className="text-right">{t('Casos')}</TableHead>
                <TableHead className="text-right">{t('Importe')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_type ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {(d?.by_type ?? []).map((g) => (
                <TableRow key={g.type}>
                  <TableCell className="font-medium whitespace-nowrap">
                    {typeLabel(g.type)}
                    {g.claimable && <span className="ml-1.5 rounded-full bg-red-100 dark:bg-red-950 px-1.5 text-[10px] font-medium text-red-800 dark:text-red-300">{t('Reclamable')}</span>}
                  </TableCell>
                  <TableCell className="text-muted-foreground max-w-xl text-xs">{typeHelp(g.type)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.count)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(g.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">{t('Órdenes con diferencias')}</h2>
            <select className="bg-background rounded-md border px-2 py-1 text-sm" value={filter} onChange={(e) => setFilter(e.target.value as ReconType | 'all')}>
              <option value="all">{t('Todas las revisiones')}</option>
              {(d?.by_type ?? [])
                .filter((g) => g.type !== 'adjustment' && g.type !== 'statement_gap')
                .map((g) => (
                  <option key={g.type} value={g.type}>
                    {typeLabel(g.type)}
                  </option>
                ))}
            </select>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Orden')}</TableHead>
                <TableHead>{t('Fecha')}</TableHead>
                <TableHead>{t('Revisión')}</TableHead>
                <TableHead>{t('Estado de la orden')}</TableHead>
                <TableHead>{t('Detalle')}</TableHead>
                <TableHead className="text-right">{t('Importe')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.slice(0, 200).map((f) => (
                <TableRow key={`${f.type}:${f.order}`}>
                  <TableCell className="font-mono text-xs">{f.order}</TableCell>
                  <TableCell className="whitespace-nowrap">{f.date}</TableCell>
                  <TableCell className="whitespace-nowrap">{typeLabel(f.type)}</TableCell>
                  <TableCell className="text-muted-foreground text-xs">{f.status}</TableCell>
                  <TableCell className="text-muted-foreground text-xs">{detail(f)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(f.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {rows.length > 200 && <p className="text-muted-foreground mt-2 text-xs">{t('Se muestran las 200 de mayor importe.')}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardContent className="overflow-x-auto pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('Ajustes de TikTok sin orden')}</h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Estado de cuenta')}</TableHead>
                  <TableHead>{t('Fecha')}</TableHead>
                  <TableHead className="text-right">{t('Importe')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.adjustments ?? []).length === 0 && (
                  <TableRow>
                    <TableCell colSpan={3} className="text-muted-foreground py-8 text-center">
                      {report.loading ? t('Cargando…') : none}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.adjustments ?? []).slice(0, 50).map((a) => (
                  <TableRow key={a.settlement}>
                    <TableCell className="font-mono text-xs">{a.settlement}</TableCell>
                    <TableCell className="whitespace-nowrap">{a.date ?? '—'}</TableCell>
                    <TableCell className={`text-right whitespace-nowrap tabular-nums ${a.amount < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(a.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="overflow-x-auto pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('Estados de cuenta que no cuadran')}</h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Estado de cuenta')}</TableHead>
                  <TableHead className="text-right">{t('Esperado')}</TableHead>
                  <TableHead className="text-right">{t('Pagado')}</TableHead>
                  <TableHead className="text-right">{t('Diferencia')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.statement_gaps ?? []).length === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-muted-foreground py-8 text-center">
                      {report.loading ? t('Cargando…') : none}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.statement_gaps ?? []).map((g) => (
                  <TableRow key={g.settlement}>
                    <TableCell className="font-mono text-xs">{g.settlement}</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{money(g.expected)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{money(g.actual)}</TableCell>
                    <TableCell className={`text-right whitespace-nowrap tabular-nums ${g.diff < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(g.diff)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <Hint>{t('El plazo para reclamar cuenta desde la fecha de la orden. Las órdenes aún sin entregar no se reclaman: TikTok las paga al entregarlas. El cuadre de cada pago contra sus estados de cuenta está en Pagos.')}</Hint>
    </div>
  )
}
