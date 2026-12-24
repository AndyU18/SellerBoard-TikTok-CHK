import { useMemo, useState } from 'react'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { BreakEvenBubble, type BreakEvenPoint } from '@/components/analytics/BreakEvenBubble'
import { ErrorAlert } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ChannelOnlyNotice } from '@/components/ScopeBar'
import { CreatorDecisions } from '@/components/analytics/CreatorDecisions'
import { api, type Filters } from '@/lib/api'
import { useScope } from '@/lib/scope'
import { bucketStart, type AggregateSpec } from '@/lib/timeSeries'
import { count, money, percent, tone } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS_LABEL: Record<string, string> = {
  COMPLETED: t('Completada'),
  OPS_COMPLETED: t('Completada'),
  SHIPPED: t('Enviada'),
  CONTENT_PENDING: t('Esperando contenido'),
  PENDING: t('Por aprobar'),
  REJECT_CANCELLED: t('Rechazada'),
  UNFULFILL_CANCELLED: t('No surtida'),
  UNFULFILLABLE_CANCELLED: t('No surtible'),
  WITHDRAW_CANCELLED: t('Retirada por el creador'),
  OVERDUE_CANCELLED: t('Vencida'),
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

/** Cohorte de un día: los creadores cuya primera muestra salió ese día, con lo que costaron y lo que vendieron. */
type CohortDay = { day: string; cost: number; gmv: number; profit: number; creators: number }
const COHORT_SPEC: AggregateSpec<CohortDay> = { dateKey: 'day', sum: ['cost', 'gmv', 'profit', 'creators'] }

export function Samples() {
  const [onlyNoSales, setOnlyNoSales] = useState(false)
  const [pick, setPick] = useState<string | null>(null)
  const [focus, setFocus] = useState<string | null>(null)
  const scope = useScope()
  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const data = useAsync(() => api.samples(filters), [filters])

  const sm = data.data?.summary
  const all = useMemo(() => data.data?.creators ?? [], [data.data])

  // Cohortes: un punto por día de la primera muestra de cada creador; el gráfico las reagrupa (día · semana · mes · trimestre · año).
  const cohortDays = useMemo<CohortDay[]>(() => {
    const m = new Map<string, CohortDay>()
    for (const c of all) {
      const k = (c.first_sample ?? '').slice(0, 10)
      if (!k) continue
      const r = m.get(k) ?? { day: k, cost: 0, gmv: 0, profit: 0, creators: 0 }
      r.cost += c.sample_cost
      r.gmv += c.affiliate_gmv
      r.profit += c.affiliate_profit
      r.creators += 1
      m.set(k, r)
    }
    return [...m.values()]
  }, [all])
  const timeline = usePeriodSeries(cohortDays, COHORT_SPEC)
  const cohorts = timeline.data
  const active = pick && cohorts.some((c) => c.day === pick) ? pick : null

  const rows = all
    .filter((c) => !onlyNoSales || c.affiliate_orders === 0)
    .filter((c) => !active || (c.first_sample ? bucketStart(c.first_sample, timeline.grain) === active : false))
    .filter((c) => !focus || c.creator === focus)

  const points = useMemo<BreakEvenPoint[]>(
    () =>
      all.map((c) => ({
        id: c.creator,
        label: `@${c.creator}`,
        x: c.sample_cost,
        y: Math.max(0, c.affiliate_profit),
        z: Math.max(1, c.affiliate_orders),
        group: c.affiliate_orders === 0 ? 'none' : c.net >= 0 ? 'paid' : 'partial',
        extra: [
          { label: t('Ventas (base)'), value: money(c.affiliate_gmv) },
          { label: t('Neto'), value: money(c.net) },
        ],
      })),
    [all],
  )

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Muestras a creadores (ROI de gifting)')}</h1>

      <ChannelOnlyNotice channels={['tiktok_shop']} what={t('Las muestras a creadores')} />

      <ErrorAlert message={data.error} />

      {sm && sm.cost_not_in_profit > 0 && (
        <div role="status" className="rounded-md border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60 p-3 text-sm text-amber-900 dark:text-amber-300">
          <strong>{t('{{money}} de muestras no están en tu utilidad.', { money: money(sm.cost_not_in_profit) })}</strong>{' '}
          {t('Las órdenes de muestra valen $0 y TikTok no las liquida, así que su costo (producto y etiqueta) no entra al estado de resultados.')}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Costo de las muestras')}
          value={money(sm?.sample_cost ?? 0)}
          hint={t('{{count}} envíos · {{count2}} unidades', { count: count(sm?.sample_orders ?? 0), count2: count(sm?.sample_units ?? 0) })}
        />
        <Kpi
          title={t('Utilidad de sus ventas')}
          value={money(sm?.affiliate_profit ?? 0)}
          hint={t('órdenes de afiliado desde su primera muestra')}
          className={tone(sm?.affiliate_profit)}
        />
        <Kpi
          title={t('Resultado neto')}
          value={money(sm?.net ?? 0)}
          hint={t('ROI {{percent}}', { percent: percent(sm?.roi) })}
          className={tone(sm?.net)}
        />
        <Kpi
          title={t('Creadores sin ventas')}
          value={t('{{a}} de {{b}}', { a: count(sm?.creators_without_sales ?? 0), b: count(sm?.creators ?? 0) })}
          hint={t('recibieron muestra y no han vendido')}
          className={(sm?.creators_without_sales ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Costo de muestras vs ventas generadas')}
          subtitle={t('Por fecha de la primera muestra de cada creador: barras = costo enviado, línea = ventas (base de comisión) que esos creadores han generado. Clic en un período para filtrar la tabla.')}
          csv={cohorts.map((c) => ({ periodo: timeline.titleFormat(c.day), creadores: c.creators, costo_muestras: c.cost, ventas: c.gmv, utilidad: c.profit }))}
          filename="muestras-costo-vs-ventas"
          actions={
            <div className="flex flex-wrap items-center gap-2">
              {active && (
                <button type="button" onClick={() => setPick(null)} className="rounded border px-2 py-0.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800">
                  {t('Período: {{p}} · quitar', { p: timeline.xFormat(active) })}
                </button>
              )}
              {timeline.controls}
            </div>
          }
        >
          {cohorts.length === 0 ? (
            <EmptyChart>{data.loading ? t('Cargando…') : t('Sin muestras en este período.')}</EmptyChart>
          ) : (
            <ComboChart
              data={cohorts}
              xKey="day"
              xFormat={timeline.xFormat}
              titleFormat={timeline.titleFormat}
              onPointClick={(r) => setPick(String(r.day))}
              series={[
                { key: 'cost', label: t('Costo de muestras'), type: 'bar', color: '#ef4444' },
                { key: 'gmv', label: t('Ventas generadas'), type: 'line', color: '#10b981' },
              ]}
            />
          )}
        </ChartCard>

        <ChartCard
          title={t('Costo de muestras vs utilidad por creador')}
          subtitle={t('Tamaño = órdenes. Sobre la diagonal el creador ya cubrió su muestra. Clic en una burbuja para ver su fila.')}
          csv={all.map((c) => ({ creador: c.creator, costo_muestras: c.sample_cost, ordenes: c.affiliate_orders, ventas: c.affiliate_gmv, utilidad: c.affiliate_profit, neto: c.net }))}
          filename="muestras-por-creador"
          actions={
            focus ? (
              <button type="button" onClick={() => setFocus(null)} className="rounded border px-2 py-0.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800">{t('@{{focus}} · quitar', { focus })}</button>
            ) : null
          }
        >
          {all.length === 0 ? (
            <EmptyChart>{data.loading ? t('Cargando…') : t('Sin muestras en este período.')}</EmptyChart>
          ) : (
            <BreakEvenBubble
              points={points}
              groups={{
                paid: { label: t('Ya cubrió su muestra'), color: '#10b981' },
                partial: { label: t('Vende pero no cubre'), color: '#f59e0b' },
                none: { label: t('Sin ventas'), color: '#ef4444' },
              }}
              xLabel={t('Costo de muestras')}
              yLabel={t('Utilidad generada')}
              zLabel={t('Órdenes')}
              format={money}
              onPointClick={(p) => setFocus(p.id)}
            />
          )}
        </ChartCard>
      </div>

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={onlyNoSales} onChange={(e) => setOnlyNoSales(e.target.checked)} />
        {t('Solo creadores sin ventas')}
      </label>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Creador')}</TableHead>
                <TableHead className="text-right">{t('Muestras')}</TableHead>
                <TableHead className="text-right">{t('Costo')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Ventas (base)')}</TableHead>
                <TableHead className="text-right">{t('Comisión')}</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Neto')}</TableHead>
                <TableHead className="text-right">ROI</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Sin muestras en este periodo. Sincroniza TikTok Shop desde Importar.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((c) => (
                <TableRow key={c.creator}>
                  <TableCell>
                    <div className="flex flex-col">
                      <span className="font-medium">@{c.creator}</span>
                      <span className="text-muted-foreground text-xs">{t('desde {{v}}', { v: c.first_sample ?? '—' })}</span>
                    </div>
                  </TableCell>
                  <TableCell className="text-right">{count(c.sample_orders)}</TableCell>
                  <TableCell className="text-right">{money(c.sample_cost)}</TableCell>
                  <TableCell className="text-right">
                    {count(c.affiliate_orders)}
                    {c.orders_pending > 0 && (
                      <span className="text-muted-foreground text-xs" title={t('Órdenes aún sin liquidar: su utilidad no se puede calcular')}>
                        {' '}
                        (+{c.orders_pending})
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right">{money(c.affiliate_gmv)}</TableCell>
                  <TableCell className="text-right">{money(c.commission)}</TableCell>
                  <TableCell className={`text-right ${tone(c.affiliate_profit)}`}>{money(c.affiliate_profit)}</TableCell>
                  <TableCell className={`text-right font-medium ${tone(c.net)}`}>{money(c.net)}</TableCell>
                  <TableCell className={`text-right ${tone(c.roi)}`}>{percent(c.roi)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t('Embudo de solicitudes de muestra')}</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="divide-y text-sm">
            {(data.data?.applications_by_status ?? []).map((s) => (
              <li key={s.status} className="flex items-center justify-between py-1.5">
                <span>{STATUS_LABEL[s.status] ?? s.status}</span>
                <span className="font-medium">{count(s.applications)}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <CreatorDecisions />

      <p className="text-muted-foreground max-w-3xl text-xs">
        {t('Costo de la muestra = costo del producto + etiqueta de envío. Utilidad del creador = utilidad neta de sus órdenes de afiliado desde su primera muestra; la comisión ya está descontada en esa utilidad. Entre paréntesis, las órdenes que aún no se liquidan (se suman cuando TikTok las liquide). Los productos sin costo registrado cuentan como $0, así que el costo real de las muestras es mayor al mostrado.')}
      </p>
    </div>
  )
}
