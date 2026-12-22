import { useMemo, useState } from 'react'

import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { ChartCard, axisMoney, axisNumber, COLOR } from '@/components/charts/kit'
import { ComboChart } from '@/components/charts/ComboChart'
import { HeatGrid } from '@/components/charts/HeatGrid'
import { AsyncBody, HBars } from '@/components/operacion/shared'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api, type Filters } from '@/lib/api'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Metric = 'orders' | 'gross_sales'

const DAYS = [t('Lun'), t('Mar'), t('Mié'), t('Jue'), t('Vie'), t('Sáb'), t('Dom')]
const HOURS = Array.from({ length: 24 }, (_, h) => h)
const hourLabel = (h: number) => `${String(h).padStart(2, '0')}:00`
const WINDOW = 3 // horas seguidas de la "mejor franja"

export function Dayparting() {
  const scope = useScope()
  const [metric, setMetric] = useState<Metric>('orders')
  const [picked, setPicked] = useState<number | null>(null)

  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const data = useAsync(() => api.dayparting(filters), [filters])

  const isOrders = metric === 'orders'
  const fmt = isOrders ? count : money
  const label = isOrders ? t('Órdenes') : t('Ventas')

  const { values, hourly, perHour } = useMemo(() => {
    const grid = DAYS.map(() => HOURS.map(() => 0))
    const hours = HOURS.map((h) => ({ h, orders: 0, units: 0, gross_sales: 0 }))
    for (const c of data.data?.cells ?? []) {
      if (c.weekday < 0 || c.weekday > 6 || c.hour < 0 || c.hour > 23) continue
      grid[c.weekday][c.hour] = c[metric]
      hours[c.hour].orders += c.orders
      hours[c.hour].units += c.units
      hours[c.hour].gross_sales += c.gross_sales
    }
    const avg = hours.reduce((a, x) => a + x[metric], 0) / 24
    return {
      values: grid,
      hourly: hours,
      perHour: hours.map((x) => ({ hora: hourLabel(x.h), h: x.h, value: x[metric], avg })),
    }
  }, [data.data, metric])

  // Mejor franja: las 3 horas seguidas con más actividad, sumando todos los días.
  const best = useMemo(() => {
    let top = { start: 0, total: -1 }
    for (let s = 0; s + WINDOW <= 24; s++) {
      const total = hourly.slice(s, s + WINDOW).reduce((a, x) => a + x[metric], 0)
      if (total > top.total) top = { start: s, total }
    }
    const share = hourly.reduce((a, x) => a + x[metric], 0)
    return { ...top, share: share > 0 ? top.total / share : 0 }
  }, [hourly, metric])

  const coverage = data.data?.coverage
  const missing = coverage ? coverage.total - coverage.with_time : 0
  const empty = (data.data?.cells.length ?? 0) === 0
  const hourRow = picked != null ? hourly[picked] : null

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Dayparting: horas pico')}</h1>

      <ErrorAlert message={data.error} />

      {coverage && missing > 0 && (
        <Callout tone="warning">
          {t('{{count}} de {{count2}} órdenes no tienen hora registrada (vienen de un CSV o se sincronizaron antes de esta versión). Vuelve a sincronizar TikTok y Walmart desde Importar para completarlas.', { count: count(missing), count2: count(coverage.total) })}</Callout>
      )}

      <Tabs value={metric} onValueChange={(v) => setMetric(v as Metric)}>
        <TabsList>
          <TabsTrigger value="orders">{t('Por órdenes')}</TabsTrigger>
          <TabsTrigger value="gross_sales">{t('Por ventas')}</TabsTrigger>
        </TabsList>
      </Tabs>

      {!empty && best.total > 0 && (
        <Callout tone="info">
          <strong>{t('Mejor franja: {{hourLabel}} a {{hourLabel2}}', { hourLabel: hourLabel(best.start), hourLabel2: hourLabel(best.start + WINDOW) })}
          </strong>{' '}
          {t('con {{total}} ({{share}}% de {{what}} del período). Programa publicaciones, lives y anuncios en esa franja.', { total: fmt(best.total), share: (best.share * 100).toFixed(0), what: isOrders ? t('las órdenes') : t('las ventas') })}
        </Callout>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {(data.data?.best_hours ?? []).map((b, i) => (
          <Card key={b.hour}>
            <CardHeader>
              <CardTitle className="text-sm font-medium">{t('#{{v}} hora pico · {{hourLabel}}', { v: i + 1, hourLabel: hourLabel(b.hour) })}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-semibold">{t('{{count}} órdenes', { count: count(b.orders) })}</div>
              <div className="text-muted-foreground text-xs">
                {t('{{money}} en ventas · {{count}} unidades', { money: money(b.gross_sales), count: count(b.units) })}</div>
            </CardContent>
          </Card>
        ))}
      </div>

      <ChartCard
        title={t('Mapa de calor día × hora ({{v}})', { v: isOrders ? t('órdenes') : t('ventas') })}
        subtitle={t('Zona horaria {{v}}. Más oscuro = más {{v2}}. Clic en una celda para ver esa hora por día.', { v: data.data?.timezone ?? '—', v2: isOrders ? t('órdenes') : t('ventas') })}
        csv={(data.data?.cells ?? []).map((c) => ({ dia: DAYS[c.weekday], hora: hourLabel(c.hour), ordenes: c.orders, unidades: c.units, ventas: c.gross_sales }))}
        filename="horas-pico-mapa"
      >
        <AsyncBody state={data} empty={empty}>
          <HeatGrid
            rowLabels={DAYS}
            colLabels={HOURS.map(String)}
            values={values}
            format={fmt}
            unit={isOrders ? t('órdenes') : t('en ventas')}
            onCellClick={(_r, c) => setPicked((p) => (p === c ? null : c))}
          />
        </AsyncBody>
      </ChartCard>

      <ChartCard
        title={t('{{label}} por hora del día', { label })}
        subtitle={t('La línea es el promedio por hora; las barras que la superan son tus horas fuertes. Clic en una barra para ver el detalle por día.')}
        csv={hourly.map((x) => ({ hora: hourLabel(x.h), ordenes: x.orders, unidades: x.units, ventas: x.gross_sales }))}
        filename="horas-pico-por-hora"
      >
        <AsyncBody state={data} empty={empty}>
          <ComboChart
            data={perHour}
            xKey="hora"
            xFormat={(v) => String(v).slice(0, 2)}
            leftFormat={isOrders ? axisNumber : axisMoney}
            series={[
              { key: 'value', label, type: 'bar', color: COLOR.blue, format: fmt },
              { key: 'avg', label: t('Promedio por hora'), type: 'line', color: COLOR.amber, format: fmt },
            ]}
            onPointClick={(row) => setPicked((p) => (p === Number(row.h) ? null : Number(row.h)))}
          />
        </AsyncBody>
      </ChartCard>

      {picked != null && hourRow && (
        <ChartCard
          title={t('Detalle de las {{hourLabel}}', { hourLabel: hourLabel(picked) })}
          subtitle={t('{{count}} órdenes · {{money}} en ventas · {{count2}} unidades en todo el período.', { count: count(hourRow.orders), money: money(hourRow.gross_sales), count2: count(hourRow.units) })}
          csv={DAYS.map((d, i) => ({ dia: d, [isOrders ? 'ordenes' : t('ventas')]: values[i][picked] }))}
          filename={`horas-pico-${picked}`}
          actions={
            <button type="button" onClick={() => setPicked(null)} className="text-muted-foreground hover:text-foreground rounded px-2 text-xs hover:bg-slate-100 dark:hover:bg-slate-800">
              {t('Cerrar')}
            </button>
          }
        >
          <HBars data={DAYS.map((d, i) => ({ id: d, label: d, value: values[i][picked], color: COLOR.blue }))} format={fmt} valueLabel={label} axisFormat={isOrders ? axisNumber : axisMoney} />
        </ChartCard>
      )}
    </div>
  )
}
