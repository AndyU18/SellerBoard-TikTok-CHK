import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, tone } from '@/lib/format'
import { redo } from '@/lib/redo'
import { type AggregateSpec } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const day = (s: string | null | undefined) => (s ? s.slice(0, 10) : '—')

/** Barra de progreso simple (el valor puede pasar de 100 y se recorta al dibujar). */
function Progress({ label, value, text, warn }: { label: string; value: number | null; text: string; warn?: boolean }) {
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-medium">
          {value != null ? `${value.toFixed(0)}% · ` : ''}
          {text}
        </span>
      </div>
      <div className="h-2.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" role="progressbar" aria-label={label} aria-valuenow={value == null ? undefined : Math.min(100, Math.round(value))} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full ${warn ? 'bg-amber-500' : 'bg-blue-600'}`} style={{ width: `${Math.max(0, Math.min(100, value ?? 0))}%` }} />
      </div>
    </div>
  )
}

function billStatus(status: string | null): { label: string; pill: string } {
  const s = (status ?? '').toUpperCase()
  if (s === 'PAID' || s === 'SUCCESS' || s === 'CLOSED') return { label: t('Pagada'), pill: PILL.green }
  if (s === 'OPEN' || s === 'PENDING') return { label: t('Abierta'), pill: PILL.amber }
  if (s === 'FAILED') return { label: t('Fallida'), pill: PILL.red }
  return { label: status ?? '—', pill: PILL.slate }
}

/** Un día de movimientos: cargos (costo), recargas (financiamiento) y la brecha entre ambos (se recalcula al agrupar). */
type MoveDay = { day: string; charges: number; topups: number; gap: number }
const MOVE_SPEC: AggregateSpec<MoveDay> = {
  dateKey: 'day',
  sum: ['charges', 'topups'],
  derive: (b) => ({ gap: Math.round((b.charges - b.topups) * 100) / 100 }),
}

/** Acumulado al cierre de cada día: se toma el último valor del cubo, no la suma. */
type CumDay = { day: string; charges: number; topups: number; balance: number }
const CUM_SPEC: AggregateSpec<CumDay> = { dateKey: 'day', last: ['charges', 'topups', 'balance'] }

export function RedoBilling() {
  const data = useAsync(() => redo.billing(), [])
  const d = data.data
  const tt = d?.topups
  const burn = d?.burn
  const [now] = useState(() => Date.now())
  const empty = (msg: string) => <EmptyChart>{data.loading ? t('Cargando…') : msg}</EmptyChart>
  const months = useMemo(() => (d?.by_month ?? []).map((m) => ({ month: m.month, charges: m.charges, topups: m.topups, gap: m.gap })), [d?.by_month])
  // Por día; cada gráfica reagrupa en el navegador. El acumulado se calcula sobre TODO el historial (el rango solo recorta lo que se ve).
  const moves = useMemo<MoveDay[]>(() => (d?.by_day ?? []).map((x) => ({ ...x, gap: Math.round((x.charges - x.topups) * 100) / 100 })), [d?.by_day])
  const cumulativeDays = useMemo<CumDay[]>(() => {
    const out: CumDay[] = []
    for (const m of [...(d?.by_day ?? [])].sort((a, b) => a.day.localeCompare(b.day))) {
      const prev = out[out.length - 1]
      const c = (prev?.charges ?? 0) + m.charges
      const tp = (prev?.topups ?? 0) + m.topups
      out.push({ day: m.day, charges: Math.round(c * 100) / 100, topups: Math.round(tp * 100) / 100, balance: Math.round((tp - c) * 100) / 100 })
    }
    return out
  }, [d?.by_day])
  const movesLine = usePeriodSeries(moves, MOVE_SPEC)
  const cumLine = usePeriodSeries(cumulativeDays, CUM_SPEC)
  const timeline = movesLine.data
  const cumulative = cumLine.data
  const recent = useMemo(
    () =>
      [...(tt?.recent ?? [])].reverse().map((r) => {
        const ok = (r.status ?? '').toUpperCase() === 'SUCCESS'
        return { date: day(r.created_at), status: r.status ?? '', amount: r.amount, ok: ok ? r.amount : null, failed: ok ? null : r.amount }
      }),
    [tt?.recent],
  )
  // Días transcurridos desde la última recarga frente a lo que dura una recarga promedio.
  const elapsedDays = tt?.last_at ? Math.max(0, (now - new Date(tt.last_at).getTime()) / 86_400_000) : null
  const elapsedPct = elapsedDays != null && burn?.days_per_topup ? (elapsedDays / burn.days_per_topup) * 100 : null
  const coverPct = burn?.days_per_topup != null && tt?.avg_days_between ? (burn.days_per_topup / tt.avg_days_between) * 100 : null

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Redo: facturación y saldo')}</h1>
      <ErrorAlert message={data.error} />
      {data.loading && !d && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      <Callout tone="info">
        {t('Las recargas de saldo')} <strong>{t('no son un costo')}</strong>{t(': es dinero que adelantas a Redo y que se va consumiendo con las etiquetas. El costo real son los cargos. Aquí puedes ver si el saldo alcanza y cada cuánto recargas.')}
      </Callout>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Kpi title={t('Total recargado')} value={money(tt?.total ?? 0)} hint={t('{{count}} recargas exitosas', { count: count(tt?.count ?? 0) })} />
        <Kpi title={t('Recarga promedio')} value={money(tt?.average)} hint={t('monto por recarga')} />
        <Kpi
          title={t('Cada cuántos días recargas')}
          value={tt?.avg_days_between != null ? `${tt.avg_days_between.toFixed(1)} d` : '—'}
          hint={t('promedio entre recargas')}
        />
        <Kpi
          title={t('Última recarga')}
          value={money(tt?.last_amount)}
          hint={tt?.last_at ? t('el {{v}}', { v: day(tt.last_at) }) : t('sin recargas')}
        />
        <Kpi
          title={t('Recargas fallidas')}
          value={count(tt?.failed ?? 0)}
          hint={t('intentos que no se cobraron')}
          className={(tt?.failed ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi title={t('Comisión de tarjeta acumulada')} value={money(tt?.card_fees ?? 0)} hint={t('lo que cobra la tarjeta por recargar')} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t('Ritmo de gasto')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <div className="text-muted-foreground text-xs">{t('Gasto en 30 días')}</div>
              <div className="text-2xl font-semibold">{money(burn?.spend_30d ?? 0)}</div>
            </div>
            <div>
              <div className="text-muted-foreground text-xs">{t('Gasto diario')}</div>
              <div className="text-2xl font-semibold">{money(burn?.daily ?? 0)}</div>
            </div>
            <div>
              <div className="text-muted-foreground text-xs">{t('Una recarga promedio dura')}</div>
              <div className="text-2xl font-semibold">
                {burn?.days_per_topup != null ? t('{{toFixed}} días', { toFixed: burn.days_per_topup.toFixed(1) }) : '—'}
              </div>
            </div>
          </div>
          <div className="space-y-3">
            <Progress
              label={t('Cuánto de la recarga promedio ya se gastó desde la última recarga')}
              value={elapsedPct}
              text={
                elapsedDays != null && burn?.days_per_topup != null
                  ? t('{{toFixed}} de {{toFixed2}} días', { toFixed: elapsedDays.toFixed(1), toFixed2: burn.days_per_topup.toFixed(1) })
                  : t('sin datos suficientes')
              }
              warn={elapsedPct != null && elapsedPct >= 80}
            />
            <Progress
              label={t('Duración de una recarga frente a cada cuánto recargas')}
              value={coverPct}
              text={
                burn?.days_per_topup != null && tt?.avg_days_between != null
                  ? `dura ${burn.days_per_topup.toFixed(1)} d · recargas cada ${tt.avg_days_between.toFixed(1)} d`
                  : t('sin datos suficientes')
              }
              warn={coverPct != null && coverPct < 100}
            />
          </div>
          <Hint>
            {t('Barra completa en la primera: la recarga promedio ya se debería haber agotado. En la segunda, menos de 100% significa que recargas antes de que se acabe el saldo estimado (con margen); más de 100%, que el saldo dura más que el intervalo entre recargas.')}
          </Hint>
        </CardContent>
      </Card>

      <ChartCard
        title={t('Cargos y recargas en el tiempo')}
        subtitle={t('Barras: cargos (costo) y recargas (financiamiento). Línea: brecha del período (cargos − recargas); sobre cero el saldo bajó.')}
        filename="redo-cargos-y-recargas"
        csv={timeline.map((m) => ({ Período: movesLine.titleFormat(m.day), Cargos: m.charges, Recargas: m.topups, Brecha: m.gap }))}
        actions={movesLine.controls}
      >
        {timeline.length === 0 ? (
          empty(t('Sin movimientos todavía.'))
        ) : (
          <ComboChart
            data={timeline}
            xKey="day"
            xFormat={movesLine.xFormat}
            titleFormat={movesLine.titleFormat}
            series={[
              { key: 'charges', label: t('Cargos (costo)'), type: 'bar', color: '#dc2626', format: money },
              { key: 'topups', label: t('Recargas (financiamiento)'), type: 'bar', color: '#2563eb', format: money },
              { key: 'gap', label: t('Brecha (cargos − recargas)'), type: 'line', color: '#0f172a', format: money },
            ]}
          />
        )}
      </ChartCard>

      <ChartCard
        title={t('Acumulado: cargos frente a recargas')}
        subtitle={t('Si la línea de recargas va por encima de la de cargos, el saldo por adelantado crece; la zona entre ambas es el saldo estimado.')}
        filename="redo-acumulado"
        actions={cumLine.controls}
        csv={cumulative.map((m) => ({ Período: cumLine.titleFormat(m.day), 'Cargos acumulados': m.charges, 'Recargas acumuladas': m.topups, 'Saldo estimado': m.balance }))}
      >
        {cumulative.length === 0 ? (
          empty(t('Sin movimientos todavía.'))
        ) : (
          <ComboChart
            data={cumulative}
            xKey="day"
            xFormat={cumLine.xFormat}
            titleFormat={cumLine.titleFormat}
            series={[
              { key: 'topups', label: t('Recargas acumuladas'), type: 'area', color: '#2563eb', format: money },
              { key: 'charges', label: t('Cargos acumulados'), type: 'line', color: '#dc2626', format: money },
              { key: 'balance', label: t('Saldo estimado (recargas − cargos)'), type: 'line', color: '#16a34a', format: money },
            ]}
          />
        )}
        {months.length > 0 && (
          <div className="mt-4 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Mes')}</TableHead>
                  <TableHead className="text-right">{t('Cargos')}</TableHead>
                  <TableHead className="text-right">{t('Recargas')}</TableHead>
                  <TableHead className="text-right">{t('Brecha (cargos − recargas)')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {months.map((m) => (
                  <TableRow key={m.month}>
                    <TableCell>{m.month}</TableCell>
                    <TableCell className="text-right">{money(m.charges)}</TableCell>
                    <TableCell className="text-right">{money(m.topups)}</TableCell>
                    <TableCell className={`text-right ${m.gap > 0 ? 'text-amber-600 dark:text-amber-400' : tone(m.gap)}`}>{money(m.gap)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        <div className="mt-3">
          <Hint>
            {t('Brecha positiva: ese mes se gastó más de lo que se recargó (el saldo bajó). Negativa: se recargó más de lo gastado (el saldo subió). El saldo estimado solo suma lo que ve la app; no incluye el saldo inicial previo.')}
          </Hint>
        </div>
      </ChartCard>

      <ChartCard
        title={t('Recargas recientes')}
        subtitle={t('Monto de cada recarga (las fallidas en rojo).')}
        filename="redo-recargas-recientes"
        csv={recent.map((r) => ({ Fecha: r.date, Estado: r.status, Monto: r.amount }))}
      >
        {recent.length === 0 ? (
          empty(t('Sin recargas.'))
        ) : (
          <ComboChart
            data={recent}
            xKey="date"
            height={240}
            xFormat={(v) => String(v).slice(5)}
            series={[
              { key: 'ok', label: t('Exitosas'), type: 'bar', color: '#2563eb', format: money },
              { key: 'failed', label: t('Fallidas'), type: 'bar', color: '#dc2626', format: money },
            ]}
          />
        )}
      </ChartCard>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t('Facturas')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Periodo')}</TableHead>
                  <TableHead>{t('Estado')}</TableHead>
                  <TableHead className="text-right">{t('Cargos')}</TableHead>
                  <TableHead className="text-right">{t('Saldo inicial')}</TableHead>
                  <TableHead className="text-right">{t('Saldo final')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.bills.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin facturas.')}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.bills ?? []).map((b) => {
                  const st = billStatus(b.status)
                  return (
                    <TableRow key={b.id}>
                      <TableCell className="whitespace-nowrap">
                        {t('{{day}} a {{day2}}', { day: day(b.period_start), day2: day(b.period_end) })}
                      </TableCell>
                      <TableCell>
                        <Pill label={st.label} className={st.pill} />
                      </TableCell>
                      <TableCell className="text-right">{money(b.charge_total)}</TableCell>
                      <TableCell className="text-right">{money(b.opening_balance)}</TableCell>
                      <TableCell className={`text-right ${tone(b.closing_balance)}`}>{money(b.closing_balance)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t('Últimas recargas')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Fecha')}</TableHead>
                  <TableHead>{t('Estado')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(tt?.recent.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={3} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin recargas.')}
                    </TableCell>
                  </TableRow>
                )}
                {(tt?.recent ?? []).map((r, i) => {
                  const ok = (r.status ?? '').toUpperCase() === 'SUCCESS'
                  return (
                    <TableRow key={`${r.created_at}-${i}`}>
                      <TableCell>{day(r.created_at)}</TableCell>
                      <TableCell>
                        <Pill label={ok ? t('Exitosa') : (r.status ?? '—')} className={ok ? PILL.green : PILL.red} />
                      </TableCell>
                      <TableCell className="text-right">{money(r.amount)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
