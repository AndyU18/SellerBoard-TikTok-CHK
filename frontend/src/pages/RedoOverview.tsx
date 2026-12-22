import { useMemo } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut } from '@/components/charts/Donut'
import { HeatGrid } from '@/components/charts/HeatGrid'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, tone } from '@/lib/format'
import { daysFromPreset, redo, type RedoOrigin } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'

const WEEKDAYS = [t('Lun'), t('Mar'), t('Mié'), t('Jue'), t('Vie'), t('Sáb'), t('Dom')]
const DAY_MS = 86_400_000

const isoLocal = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const parseDay = (s: string) => new Date(`${s}T00:00:00`)

const ORIGIN: Record<RedoOrigin, { explain: string; pill: string }> = {
  tiktok_shop: { explain: t('Ya está en las ventas de la app.'), pill: PILL.green },
  walmart: { explain: t('Ya está en las ventas de la app.'), pill: PILL.green },
  tiktok_pendiente: {
    explain: t('Parece una orden de TikTok que la app todavía no ha sincronizado. Se acomodará sola al sincronizar.'),
    pill: PILL.amber,
  },
  shopify: {
    explain: t('Orden de Shopify: esa tienda aún no está integrada, por eso no hay venta con la que compararla.'),
    pill: PILL.blue,
  },
  otro: { explain: t('No coincide con ninguna venta conocida (órdenes viejas, otra tienda o sin número de orden).'), pill: PILL.slate },
}

type SpendDay = { date: string; net: number; avg7: number }
/** Por semana o mes el gasto se suma y el promedio móvil se promedia. */
const DAILY_SPEC: AggregateSpec<SpendDay> = { dateKey: 'date', sum: ['net'], mean: ['avg7'] }

export function RedoOverview() {
  const { preset } = useScope()
  const days = daysFromPreset(preset)
  const data = useAsync(() => redo.overview(days), [days])
  const d = data.data
  const k = d?.kpis
  const monthly = d?.by_month ?? []
  const covered = (d?.coverage ?? []).filter((c) => c.origin !== 'tiktok_shop' && c.origin !== 'walmart')
  const coveredOk = (d?.coverage ?? []).filter((c) => c.origin === 'tiktok_shop' || c.origin === 'walmart')
  const empty = (msg: string) => <EmptyChart>{data.loading ? t('Cargando…') : msg}</EmptyChart>

  // Serie diaria sin huecos (los días sin cargos cuentan 0) con promedio móvil de 7 días.
  const dailyRaw = useMemo(() => {
    const rows = d?.by_day ?? []
    if (!rows.length) return []
    const byDate = new Map(rows.map((r) => [r.date, r.net]))
    const out: SpendDay[] = []
    const last = parseDay(rows[rows.length - 1].date)
    const vals: number[] = []
    for (let day = parseDay(rows[0].date); day <= last; day = new Date(day.getTime() + DAY_MS)) {
      const key = isoLocal(day)
      const net = byDate.get(key) ?? 0
      vals.push(net)
      const win = vals.slice(-7)
      out.push({ date: key, net, avg7: Math.round((win.reduce((a, v) => a + v, 0) / win.length) * 100) / 100 })
    }
    return out
  }, [d?.by_day])
  const period = usePeriodSeries(dailyRaw, DAILY_SPEC)
  const daily = period.data

  // Gasto neto por día de la semana (filas) × semana (columnas, empiezan en lunes).
  const heat = useMemo(() => {
    const rows = d?.by_day ?? []
    if (!rows.length) return null
    const monday = (s: string) => {
      const tt = parseDay(s)
      return new Date(tt.getTime() - ((tt.getDay() + 6) % 7) * DAY_MS)
    }
    const first = monday(rows[0].date)
    const weeks = Math.round((monday(rows[rows.length - 1].date).getTime() - first.getTime()) / (7 * DAY_MS)) + 1
    const values = WEEKDAYS.map(() => Array.from({ length: weeks }, () => 0))
    for (const r of rows) {
      const tt = parseDay(r.date)
      const w = Math.round((monday(r.date).getTime() - first.getTime()) / (7 * DAY_MS))
      values[(tt.getDay() + 6) % 7][w] += r.net
    }
    const cols = Array.from({ length: weeks }, (_, i) => isoLocal(new Date(first.getTime() + i * 7 * DAY_MS)).slice(5))
    return { values, cols }
  }, [d?.by_day])

  const costSlices = (d?.by_subtype ?? []).filter((s) => s.is_cost).map((s) => ({ id: s.subtype, label: s.label, value: s.amount }))
  const covSlices = (d?.coverage ?? []).map((c) => ({ id: c.origin, label: c.label, value: c.orders }))

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{t('Redo: gasto en envíos')}</h1>
        {d && (
          <p className="text-muted-foreground text-xs">{t('Del {{start}} al {{end}} (período global: {{days}} días){{v}}', { start: d.window.start, end: d.window.end, days, v: d.last_charge ? t(' · último cargo: {{slice}}', { slice: d.last_charge.slice(0, 10) }) : '' })}
          </p>
        )}
      </div>

      <ErrorAlert message={data.error} />
      {data.loading && !d && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Gasto neto')} value={money(k?.net_cost ?? 0)} hint={t('etiquetas + correcciones − créditos + comisiones')} />
        <Kpi title={t('Etiquetas')} value={money(k?.labels ?? 0)} hint={t('{{count}} órdenes con etiqueta', { count: count(k?.orders ?? 0) })} />
        <Kpi
          title={t('Correcciones del carrier')}
          value={money(k?.surcharges ?? 0)}
          hint={t('{{pct1}} sobre el costo de etiquetas (recargos por peso o medidas distintos)', { pct1: pct1(k?.surcharge_rate) })}
          className={(k?.surcharges ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Anulaciones y créditos')}
          value={money((k?.voids ?? 0) + (k?.claim_payouts ?? 0))}
          hint={t('etiquetas anuladas {{money}} · reclamos pagados {{money2}}', { money: money(k?.voids ?? 0), money2: money(k?.claim_payouts ?? 0) })}
          className="text-green-700 dark:text-green-300"
        />
        <Kpi
          title={t('Comisiones')}
          value={money((k?.card_fees ?? 0) + (k?.claim_fees ?? 0))}
          hint={t('tarjeta {{money}} · reclamos {{money2}}', { money: money(k?.card_fees ?? 0), money2: money(k?.claim_fees ?? 0) })}
        />
        <Kpi
          title={t('Costo por orden')}
          value={money(k?.avg_cost_per_order)}
          hint={t('promedio · mediana {{money}}', { money: money(k?.median_cost_per_order) })}
        />
        <Kpi
          title={t('Órdenes con corrección')}
          value={pct1(k?.surcharge_orders_pct)}
          hint={t('{{count}} de {{count2}} órdenes', { count: count(k?.surcharge_orders ?? 0), count2: count(k?.orders ?? 0) })}
        />
        <Kpi
          title={t('Órdenes re-etiquetadas')}
          value={count(k?.relabel_orders ?? 0)}
          hint={t('se compró más de una etiqueta para la misma orden')}
          className={(k?.relabel_orders ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
      </div>

      {(k?.unassigned_cost ?? 0) !== 0 && (
        <Callout tone="info">
          {t('{{money}} de este gasto no tiene número de orden, por eso no cuenta en el costo por orden.', { money: money(k?.unassigned_cost ?? 0) })}</Callout>
      )}

      <ChartCard
        title={t('Gasto por mes')}
        subtitle={t('Barras: etiquetas, correcciones y anulaciones (apilan). Línea (eje derecho): costo promedio por orden. Toca la leyenda para apagar series.')}
        filename="redo-gasto-por-mes"
        csv={monthly.map((m) => ({
          Mes: m.month,
          Etiquetas: m.labels,
          Correcciones: m.surcharges,
          Anulaciones: m.voids,
          Neto: m.net,
          Ordenes: m.orders,
          'Costo promedio por orden': m.avg_per_order,
        }))}
      >
        {monthly.length === 0 ? (
          empty(t('Aún no hay cargos de Redo.'))
        ) : (
          <ComboChart
            data={monthly}
            xKey="month"
            rightFormat={(v) => `$${v.toFixed(0)}`}
            series={[
              { key: 'labels', label: t('Etiquetas'), type: 'bar', stack: 'm', color: '#2563eb', format: money },
              { key: 'surcharges', label: t('Correcciones'), type: 'bar', stack: 'm', color: COLOR.amber, format: money },
              { key: 'voids', label: t('Anulaciones'), type: 'bar', stack: 'm', color: COLOR.good, format: money },
              { key: 'avg_per_order', label: t('Costo promedio por orden'), type: 'line', axis: 'right', color: COLOR.bad, format: money },
            ]}
          />
        )}
      </ChartCard>

      <ChartCard
        title={t('Gasto neto')}
        actions={period.controls}
        subtitle={t('Barras: gasto del período. Línea: promedio móvil de 7 días (los días sin cargos cuentan como $0).')}
        filename="redo-gasto-diario"
        csv={daily.map((r) => ({ Fecha: r.date, 'Gasto neto': r.net, 'Promedio 7 dias': r.avg7 }))}
      >
        {daily.length === 0 ? (
          empty(t('Sin cargos en este período.'))
        ) : (
          <ComboChart
            data={daily}
            xKey="date"
            xFormat={period.xFormat}
            height={280}
            series={[
              { key: 'net', label: t('Gasto neto'), type: 'bar', color: '#93c5fd', format: money },
              { key: 'avg7', label: t('Promedio móvil 7 días'), type: 'line', color: '#1d4ed8', format: money },
            ]}
          />
        )}
      </ChartCard>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Por tipo de cargo')}
          subtitle={t('Solo costos (los créditos y ajustes de saldo no entran).')}
          filename="redo-tipo-de-cargo"
          csv={(d?.by_subtype ?? []).map((s) => ({ Tipo: s.label, Cargos: s.count, Monto: s.amount, 'Es costo': s.is_cost ? t('sí') : t('no') }))}
        >
          {costSlices.length === 0 ? empty(t('Sin cargos en este período.')) : <Donut slices={costSlices} format={money} centerLabel={t('costo total')} />}
        </ChartCard>

        <ChartCard
          title={t('Gasto neto: día de la semana × semana')}
          subtitle={t('Cada columna es una semana (empieza el lunes, MM-DD). Más oscuro = más gasto.')}
          filename="redo-mapa-de-calor"
          csv={
            heat
              ? heat.values.flatMap((row, ri) => row.map((v, ci) => ({ Dia: WEEKDAYS[ri], 'Semana desde': heat.cols[ci], 'Gasto neto': Math.round(v * 100) / 100 })))
              : []
          }
        >
          {heat ? <HeatGrid rowLabels={WEEKDAYS} colLabels={heat.cols} values={heat.values} format={money} /> : empty(t('Sin cargos en este período.'))}
        </ChartCard>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t('Detalle por tipo de cargo')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Tipo')}</TableHead>
                  <TableHead className="text-right">{t('Cargos')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.by_subtype.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={3} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin cargos en este periodo.')}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.by_subtype ?? []).map((s) => (
                  <TableRow key={s.subtype}>
                    <TableCell>
                      {t(s.label)}
                      {!s.is_cost && <span className="text-muted-foreground ml-2 text-xs">{t('(ajuste de saldo, no es costo)')}</span>}
                    </TableCell>
                    <TableCell className="text-right">{count(s.count)}</TableCell>
                    <TableCell className={`text-right ${s.amount < 0 ? 'text-green-700 dark:text-green-300' : tone(s.amount)}`}>
                      {money(s.amount)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t('Motivos de las correcciones del carrier')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Motivo')}</TableHead>
                  <TableHead className="text-right">{t('Veces')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.surcharge_reasons.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={3} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin correcciones en este periodo.')}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.surcharge_reasons ?? []).map((r) => (
                  <TableRow key={r.reason}>
                    <TableCell className="max-w-xs break-words whitespace-normal">{r.reason}</TableCell>
                    <TableCell className="text-right">{count(r.count)}</TableCell>
                    <TableCell className="text-right">{money(r.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <ChartCard
        title={t('Cobertura: etiquetas frente a las ventas de la app')}
        subtitle={t('Cada orden con etiqueta se busca entre las ventas de la app. Las que no se encuentran no tienen ingreso con el cual medir su costo.')}
        filename="redo-cobertura"
        csv={(d?.coverage ?? []).map((c) => ({ Origen: c.label, Ordenes: c.orders, Monto: c.amount }))}
      >
        <div className="space-y-4">
          {covSlices.length === 0 ? empty(t('Sin órdenes con etiqueta en este período.')) : <Donut slices={covSlices} format={count} centerLabel={t('órdenes')} />}
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Dónde está la orden')}</TableHead>
                  <TableHead>{t('Qué significa')}</TableHead>
                  <TableHead className="text-right">{t('Órdenes')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {[...coveredOk, ...covered].map((c) => (
                  <TableRow key={c.origin}>
                    <TableCell>
                      <Pill label={c.label} className={ORIGIN[c.origin]?.pill ?? PILL.slate} />
                    </TableCell>
                    <TableCell className="text-muted-foreground max-w-md text-sm break-words whitespace-normal">
                      {ORIGIN[c.origin]?.explain ?? ''}
                    </TableCell>
                    <TableCell className="text-right">{count(c.orders)}</TableCell>
                    <TableCell className="text-right">{money(c.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      </ChartCard>

      <Hint>
        {t('El gasto neto suma etiquetas, correcciones del carrier y comisiones, y resta las etiquetas anuladas y los reclamos pagados. Las recargas de saldo no son costo: son dinero que adelantas a Redo (ver Facturación).')}
      </Hint>
    </div>
  )
}
