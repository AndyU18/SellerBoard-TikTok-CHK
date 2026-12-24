import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { CashProjection } from '@/components/analytics/CashProjection'
import { PurchasesCash } from '@/components/analytics/PurchasesCash'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ErrorAlert } from '@/components/analytics/ui'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ChannelOnlyNotice } from '@/components/ScopeBar'
import { api, type Filters } from '@/lib/api'
import { useScope } from '@/lib/scope'
import { bucketStart, type AggregateSpec } from '@/lib/timeSeries'
import { count, money, tone } from '@/lib/format'
import { ProductFilterNotice } from '@/components/scope/ProductFilterNotice'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS: Record<string, { label: string; badge: string }> = {
  paid: { label: t('Cobrado'), badge: 'bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-300' },
  processing: { label: t('Por cobrar'), badge: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300' },
  failed: { label: t('Fallido'), badge: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300' },
}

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

/** Un día de liquidaciones (por fecha de pago, o de cierre si aún no hay pago): entradas, salidas y neto depositado. */
type FlowDay = { day: string; inflow: number; outflow: number; net: number; statements: number }
const FLOW_SPEC: AggregateSpec<FlowDay> = { dateKey: 'day', sum: ['inflow', 'outflow', 'net', 'statements'] }

/** Un día de lo cobrado y lo por cobrar (los pagos fallidos no cuentan). */
type CashDay = { day: string; received: number; pending: number }
const CASH_SPEC: AggregateSpec<CashDay> = { dateKey: 'day', sum: ['received', 'pending'] }

export function Cashflow() {
  const scope = useScope()
  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const data = useAsync(() => api.cashflow(filters), [filters])
  const [pick, setPick] = useState<string | null>(null)

  const summary = data.data?.summary
  const allRows = useMemo(() => data.data?.rows ?? [], [data.data])

  // Se arma por día y cada gráfica reagrupa en el navegador (día · semana · mes · trimestre · año) dentro de su rango.
  const flowDays = useMemo<FlowDay[]>(() => {
    const m = new Map<string, FlowDay>()
    for (const r of allRows) {
      const day = (r.payout_date ?? r.statement_date)?.slice(0, 10)
      if (!day) continue
      const w = m.get(day) ?? { day, inflow: 0, outflow: 0, net: 0, statements: 0 }
      w.inflow += r.gross_amount + Math.max(0, r.adjustment_amount)
      w.outflow -= r.fees_amount + r.shipping_amount + Math.max(0, -r.adjustment_amount)
      w.net += r.net_payout
      w.statements += 1
      m.set(day, w)
    }
    return [...m.values()]
  }, [allRows])

  const cashDays = useMemo<CashDay[]>(() => {
    const m = new Map<string, CashDay>()
    for (const r of allRows) {
      const paid = r.status === 'paid'
      const day = (paid && r.payout_date ? r.payout_date : r.statement_date)?.slice(0, 10)
      if (!day || r.status === 'failed') continue
      const c = m.get(day) ?? { day, received: 0, pending: 0 }
      c[paid ? 'received' : 'pending'] += r.net_payout
      m.set(day, c)
    }
    return [...m.values()]
  }, [allRows])

  const flow = usePeriodSeries(flowDays, FLOW_SPEC)
  const cash = usePeriodSeries(cashDays, CASH_SPEC)
  const weekly = flow.data

  // Período elegido con un clic: la tabla muestra solo los estados de cuenta de ese cubo de la agrupación vigente.
  const active = pick && weekly.some((w) => w.day === pick) ? pick : null
  const rows = active
    ? allRows.filter((r) => {
        const d = r.payout_date ?? r.statement_date
        return d ? bucketStart(d, flow.grain) === active : false
      })
    : allRows

  const nextPayout = useMemo(() => {
    const today = new Date().toISOString().slice(0, 10)
    return allRows
      .filter((r) => r.status === 'processing' && r.payout_date && r.payout_date >= today)
      .map((r) => r.payout_date as string)
      .sort()[0]
  }, [allRows])

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Flujo de caja y liquidaciones')}</h1>
      <ProductFilterNotice why={t('El flujo de caja son pagos y liquidaciones de la plataforma (dinero), que no se reparten por producto; se muestra todo lo de la tienda y el período.')} />

      <ChannelOnlyNotice channels={['tiktok_shop']} what={t('Las liquidaciones')} />

      <ErrorAlert message={data.error} />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Cobrado')} value={money(summary?.received ?? 0)} hint={t('ya depositado en tu banco')} className="text-green-700 dark:text-green-300" />
        <Kpi title={t('Por cobrar')} value={money(summary?.pending ?? 0)} hint={t('liquidado, pago en proceso')} />
        <Kpi
          title={t('Pagos fallidos')}
          value={money(summary?.failed ?? 0)}
          hint={t('revisa la cuenta bancaria en la plataforma')}
          className={(summary?.failed ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi title={t('Estados de cuenta')} value={count(summary?.statements ?? 0)} hint={t('en el periodo')} />
      </div>

      <CashProjection payoutDate={nextPayout} />

      <PurchasesCash />

      <ChartCard
        title={t('Entradas y salidas en el tiempo')}
        subtitle={t('Por fecha de pago. Entradas = ventas liquidadas; salidas = comisiones, envío y ajustes negativos; línea = neto depositado. Clic en un período para filtrar la tabla.')}
        csv={weekly.map((w) => ({ periodo: flow.titleFormat(w.day), entradas: w.inflow, salidas: w.outflow, neto: w.net, estados_de_cuenta: w.statements }))}
        filename="flujo-de-caja-semanal"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {active && (
              <button type="button" onClick={() => setPick(null)} className="rounded border px-2 py-0.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800">{t('Período: {{p}} · quitar', { p: flow.xFormat(active) })}</button>
            )}
            {flow.controls}
          </div>
        }
      >
        {weekly.length === 0 ? (
          <EmptyChart>{data.loading ? t('Cargando…') : t('Sin liquidaciones. Sincroniza TikTok Shop desde Importar.')}</EmptyChart>
        ) : (
          <ComboChart
            data={weekly}
            xKey="day"
            xFormat={flow.xFormat}
            titleFormat={flow.titleFormat}
            onPointClick={(r) => setPick(String(r.day))}
            series={[
              { key: 'inflow', label: t('Entradas (ventas liquidadas)'), type: 'bar', color: '#10b981', stack: 'f' },
              { key: 'outflow', label: t('Salidas (comisiones, envío, ajustes)'), type: 'bar', color: '#ef4444', stack: 'f' },
              { key: 'net', label: t('Neto depositado'), type: 'line', color: '#3b82f6' },
            ]}
          />
        )}
      </ChartCard>

      <ChartCard
        title={t('Cobrado y por cobrar en el tiempo')}
        csv={cash.data.map((m) => ({ periodo: cash.titleFormat(m.day), cobrado: m.received, por_cobrar: m.pending }))}
        filename="cobrado-en-el-tiempo"
        actions={cash.controls}
      >
        {cash.data.length === 0 ? (
          <EmptyChart>{data.loading ? t('Cargando…') : t('Sin liquidaciones. Sincroniza TikTok Shop desde Importar.')}</EmptyChart>
        ) : (
          <ComboChart
            data={cash.data}
            xKey="day"
            xFormat={cash.xFormat}
            titleFormat={cash.titleFormat}
            height={280}
            series={[
              { key: 'received', label: t('Cobrado'), type: 'bar', color: '#16a34a', stack: 'c' },
              { key: 'pending', label: t('Por cobrar'), type: 'bar', color: '#f59e0b', stack: 'c' },
            ]}
          />
        )}
      </ChartCard>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Cierre')}</TableHead>
                <TableHead>{t('Pago')}</TableHead>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead className="text-right">{t('Ingresos')}</TableHead>
                <TableHead className="text-right">{t('Comisiones')}</TableHead>
                <TableHead className="text-right">{t('Envío')}</TableHead>
                <TableHead className="text-right">{t('Ajustes')}</TableHead>
                <TableHead className="text-right">{t('Neto a depositar')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Sin liquidaciones en este periodo.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => {
                const st = STATUS[r.status ?? ''] ?? { label: r.status ?? '—', badge: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200' }
                return (
                  <TableRow key={`${r.channel}-${r.external_id}`}>
                    <TableCell>{r.statement_date ?? '—'}</TableCell>
                    <TableCell>{r.payout_date ?? '—'}</TableCell>
                    <TableCell>
                      <ChannelBadge channel={r.channel} />
                    </TableCell>
                    <TableCell>
                      <span className={`rounded px-2 py-0.5 text-xs ${st.badge}`}>{t(st.label)}</span>
                    </TableCell>
                    <TableCell className="text-right">{money(r.gross_amount)}</TableCell>
                    <TableCell className="text-right">{money(r.fees_amount)}</TableCell>
                    <TableCell className="text-right">{money(r.shipping_amount)}</TableCell>
                    <TableCell className={`text-right ${tone(r.adjustment_amount)}`}>{money(r.adjustment_amount)}</TableCell>
                    <TableCell className="text-right font-medium">{money(r.net_payout)}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <p className="text-muted-foreground max-w-3xl text-xs">
        {t('Por ahora solo TikTok Shop informa sus estados de cuenta. Amazon, Walmart y Shopify aparecerán aquí cuando tengan conector de liquidaciones. Los gastos de Redo (etiquetas) se pagan por separado y no están incluidos.')}
      </p>
    </div>
  )
}
