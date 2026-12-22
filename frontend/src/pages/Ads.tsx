import { RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { Callout, ErrorAlert, Hint, Kpi, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { Donut } from '@/components/charts/Donut'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { HeatGrid } from '@/components/charts/HeatGrid'
import { axisPct, ChartCard, COLOR, EmptyChart, TipBox } from '@/components/charts/kit'
import { Button } from '@/components/ui/button'
import { ads, type AdsDay } from '@/lib/ads'
import { count, money, tone } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'

const WEEKDAYS = [t('Lunes'), t('Martes'), t('Miércoles'), t('Jueves'), t('Viernes'), t('Sábado'), t('Domingo')]
/** Cómo se reagrupa la serie diaria al ver por semana o mes: el ROAS se recalcula, el TACOS se promedia. */
const DAILY_SPEC: AggregateSpec<AdsDay> = {
  dateKey: 'date',
  sum: ['spend', 'sales', 'orders'],
  mean: ['tacos'],
  derive: (b) => ({ roas: b.spend > 0 ? b.sales / b.spend : null }),
}
const ratio = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(2)}x`)
/** Referencia de TACOS: por encima de esto la publicidad se come demasiado de la venta. */
const TACOS_TARGET = 0.15

export function Ads() {
  const { preset } = useScope()
  const days = daysFromPreset(preset)
  const [tick, setTick] = useState(0)
  const [syncing, setSyncing] = useState(false)
  const [syncMsg, setSyncMsg] = useState<string | null>(null)
  const data = useAsync(() => ads.overview(days), [days, tick])
  const d = data.data
  const k = d?.kpis
  const period = usePeriodSeries(d?.daily ?? [], DAILY_SPEC)
  const daily = period.data
  const loading = data.loading && !d

  const sync = async () => {
    setSyncing(true)
    setSyncMsg(null)
    try {
      await ads.sync(days)
      setTick((tt) => tt + 1)
    } catch (e) {
      setSyncMsg(e instanceof Error ? e.message : String(e))
    } finally {
      setSyncing(false)
    }
  }

  const tacosSeries = daily.filter((r) => r.tacos != null).map((r) => ({ date: r.date, tacos: r.tacos as number }))
  const hasWeekday = (d?.by_weekday ?? []).some((v) => v > 0)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Publicidad (TikTok Ads)')}</h1>
          {d && (
            <p className="text-muted-foreground text-xs">{t('Del {{start}} al {{end}}{{v}}', { start: d.window.start, end: d.window.end, v: d.last_sync ? t(' · última sincronización: {{replace}}', { replace: d.last_sync.slice(0, 16).replace('T', ' ') }) : t('· sin sincronizaciones') })}
            </p>
          )}
        </div>
        <Button variant="outline" onClick={sync} disabled={syncing}>
          <RefreshCw className={`mr-2 size-4 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? t('Sincronizando…') : t('Sincronizar ahora')}
        </Button>
      </div>

      <Hint>{t('Usa el período global de la barra superior. ROAS = ventas ÷ gasto; TACOS = gasto ÷ ventas del canal.')}</Hint>
      <ErrorAlert message={data.error} />
      {syncMsg && <Callout tone="danger">{t('No se pudo sincronizar TikTok Ads: {{syncMsg}}', { syncMsg })}</Callout>}
      {loading && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      {d && !d.has_spend && (
        <Callout>
          {t('La cuenta conectada (Victoria Cookware) no tiene gasto en los últimos 90 días; si tu publicidad está en otro anunciante hay que autorizarlo de nuevo.')}
        </Callout>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Gasto en publicidad')} value={money(k?.spend ?? 0)} hint={t('{{count}} pedidos del canal', { count: count(k?.orders ?? 0) })} />
        <Kpi title={t('Ventas del canal')} value={money(k?.sales ?? 0)} hint={t('TikTok Shop, ventas brutas')} />
        <Kpi title="ROAS" value={ratio(k?.roas)} hint={t('ventas por cada $1 de publicidad')} />
        <Kpi
          title="TACOS"
          value={pct1(k?.tacos)}
          hint={t('referencia {{toFixed}}%', { toFixed: (TACOS_TARGET * 100).toFixed(0) })}
          className={(k?.tacos ?? 0) > TACOS_TARGET ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi title={t('Gasto por pedido')} value={money(k?.spend_per_order)} hint={t('gasto ÷ pedidos')} />
        <Kpi
          title={t('Utilidad antes de publicidad')}
          value={money(k?.profit_before_ads ?? 0)}
          hint={t('ventas − promos − comisiones − envío − devoluciones − costo')}
          className={tone(k?.profit_before_ads)}
        />
        <Kpi
          title={t('Utilidad después de publicidad')}
          value={money(k?.profit_after_ads ?? 0)}
          hint={t('lo anterior menos el gasto en anuncios')}
          className={tone(k?.profit_after_ads)}
        />
      </div>

      <ChartCard
        title={t('Gasto, ventas y ROAS')}
        actions={period.controls}
        subtitle={t('Barras: gasto. Líneas: ventas (eje izquierdo) y ROAS (eje derecho).')}
        filename="publicidad-diario"
        csv={daily.map((r) => ({ fecha: r.date, gasto: r.spend, ventas: r.sales, pedidos: r.orders, roas: r.roas }))}
      >
        {loading ? (
          <EmptyChart>{t('Cargando…')}</EmptyChart>
        ) : (
          <ComboChart
            data={daily}
            xKey="date"
            xFormat={period.xFormat}
            rightFormat={(v) => `${v.toFixed(1)}x`}
            series={[
              { key: 'spend', label: t('Gasto'), type: 'bar', color: COLOR.amber, format: money },
              { key: 'sales', label: t('Ventas'), type: 'line', color: COLOR.blue, format: money },
              { key: 'roas', label: t('ROAS'), type: 'line', axis: 'right', color: COLOR.good, format: ratio },
            ]}
          />
        )}
      </ChartCard>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartCard
          title={t('TACOS')}
          subtitle={t('La línea punteada marca la referencia de {{toFixed}}%.', { toFixed: (TACOS_TARGET * 100).toFixed(0) })}
          filename="publicidad-tacos"
          csv={tacosSeries.map((r) => ({ fecha: r.date, tacos: r.tacos }))}
        >
          {tacosSeries.length === 0 ? (
            <EmptyChart>{loading ? t('Cargando…') : t('Sin ventas en este período.')}</EmptyChart>
          ) : (
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={tacosSeries} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={period.xFormat} tick={{ fontSize: 11 }} />
                <YAxis tickFormatter={axisPct} tick={{ fontSize: 11 }} width={44} />
                <Tooltip
                  content={({ active, payload, label }) =>
                    active && payload?.length ? (
                      <TipBox title={period.titleFormat(label as string)} rows={[{ label: t('TACOS'), value: pct1(Number(payload[0].value)), color: COLOR.amber }]} />
                    ) : null
                  }
                />
                <ReferenceLine
                  y={TACOS_TARGET}
                  stroke={COLOR.bad}
                  strokeDasharray="5 4"
                  label={{ value: t('Referencia'), fontSize: 10, fill: COLOR.bad, position: 'insideTopRight' }}
                />
                <Line type="monotone" dataKey="tacos" stroke={COLOR.amber} strokeWidth={2} dot={{ r: 3, fill: '#fff', strokeWidth: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </ChartCard>

        <ChartCard
          title={t('Gasto por cuenta')}
          filename="publicidad-por-cuenta"
          csv={(d?.by_account ?? []).map((r) => ({ cuenta: r.account, gasto: r.spend }))}
        >
          <Donut
            slices={(d?.by_account ?? []).map((r) => ({ id: r.account, label: r.account, value: r.spend }))}
            format={money}
            centerLabel={t('gasto total')}
          />
        </ChartCard>
      </div>

      <ChartCard
        title={t('Gasto por día de la semana')}
        subtitle={t('Cuánto se gasta en cada día; más oscuro = más gasto.')}
        filename="publicidad-dia-semana"
        csv={(d?.by_weekday ?? []).map((v, i) => ({ dia: WEEKDAYS[i], gasto: v }))}
      >
        {hasWeekday ? (
          <HeatGrid rowLabels={[t('Gasto')]} colLabels={WEEKDAYS.map((w) => w.slice(0, 3))} values={[d?.by_weekday ?? []]} format={money} />
        ) : (
          <EmptyChart>{loading ? t('Cargando…') : t('Sin gasto en este período.')}</EmptyChart>
        )}
      </ChartCard>

      <ChartCard
        title={t('Gasto y ventas por mes')}
        filename="publicidad-mensual"
        csv={(d?.monthly ?? []).map((r) => ({ mes: r.month, gasto: r.spend, ventas: r.sales, pedidos: r.orders, roas: r.roas, tacos: r.tacos }))}
      >
        <ComboChart
          data={d?.monthly ?? []}
          xKey="month"
          series={[
            { key: 'spend', label: t('Gasto'), type: 'bar', color: COLOR.amber, format: money },
            { key: 'sales', label: t('Ventas'), type: 'bar', color: COLOR.blue, format: money },
            { key: 'roas', label: t('ROAS'), type: 'line', axis: 'right', color: COLOR.good, format: ratio },
          ]}
          rightFormat={(v) => `${v.toFixed(1)}x`}
          height={260}
        />
      </ChartCard>
    </div>
  )
}
