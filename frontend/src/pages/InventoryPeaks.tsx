// Picos de ventas diarias y su precio: los días que más se vendió, a qué precio y qué los rodeó; el pico de cada temporada y de cada
// producto; cuánto se vende según el precio y el perfil por día de la semana. Una vista general y una por canal.
// Importado por App.tsx. API: GET /api/inventory-simulator/peaks (backend: inventory_simulator_peaks.py). Solo lee y calcula.
import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { inventorySimulator, type PeakBucket, type PeakDay, type PeakEvent, type PeaksResponse } from '@/lib/inventorySimulator'
import { seasonRange, seasonYears } from '@/lib/seasonRange'
import type { AggregateSpec } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
type PeakChartDay = { date: string; units: number | null; peak: number | null; sales: number; price: number | null }
// Unidades normales y de días pico se suman; el precio del período es venta / unidades.
const PEAK_SPEC: AggregateSpec<PeakChartDay> = {
  dateKey: 'date',
  sum: ['units', 'peak', 'sales'],
  derive: (b) => {
    const all = (b.units ?? 0) + (b.peak ?? 0)
    return { units: Math.round(b.units ?? 0) || null, peak: Math.round(b.peak ?? 0) || null, price: all > 0 ? Number((b.sales / all).toFixed(2)) : null }
  },
}
const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
/** Índice de precio con signo: "-18 %" es 18 % por debajo del precio típico del producto. */
const idx = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const times = (v: number | null | undefined) => (v == null ? '—' : `${v >= 10 ? v.toFixed(0) : v.toFixed(1)}×`)
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
/** Nombre corto del día de la semana (0 = lunes) en el idioma de la pantalla. 2024-01-01 fue lunes. */
const weekday = (w: number) => new Date(2024, 0, 1 + w).toLocaleDateString(dl('es-MX'), { weekday: 'short' })
const eventLabel = (e: PeakEvent) => ({ thanksgiving: t('Thanksgiving'), black_friday: t('Black Friday'), cyber_monday: t('Cyber Monday') })[e]

/** Etiqueta de cada rango de precio (el mismo orden que BUCKETS del backend). */
function bucketLabel(b: PeakBucket): string {
  const lo = b.lo == null ? null : Math.round(b.lo * 100)
  const hi = b.hi == null ? null : Math.round(b.hi * 100)
  if (lo == null) return t('Descuento de más de {{n}} %', { n: Math.abs(hi ?? 0) })
  if (hi == null) return t('Alza de más de {{n}} %', { n: lo })
  if (lo < 0 && hi <= 0) return t('Descuento de {{a}} a {{b}} %', { a: Math.abs(hi), b: Math.abs(lo) })
  if (lo < 0 && hi > 0) return t('Precio normal (±{{n}} %)', { n: hi })
  return t('Alza de {{a}} a {{b}} %', { a: lo, b: hi })
}

export function InventoryPeaks() {
  const [channel, setChannel] = useState<string | null>(null) // null = general
  const [sku, setSku] = useState(ALL)
  const [range, setRange] = useState<{ start: string; end: string }>({ start: '', end: '' }) // vacío = el último año de historia
  const [applied, setApplied] = useState<{ start: string; end: string }>({ start: '', end: '' })
  const [by, setBy] = useState<'units' | 'sales'>('units')
  const [skuList, setSkuList] = useState<string[]>([])
  const years = seasonYears()

  const res = useAsync(async () => {
    const data = await inventorySimulator.peaks({ start: applied.start || undefined, end: applied.end || undefined, sku, channel })
    if (sku === ALL) setSkuList(data.skus.map((x) => x.sku).sort())
    return data
  }, [channel, sku, applied])

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
    setSkuList([])
  }
  const apply = (r: { start: string; end: string }) => {
    setRange(r)
    setApplied(r)
  }

  const d = res.data

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Picos de ventas y su precio')}</h1>
      <Hint>
        {t('Los días que más se vendió y a qué precio: el pico del período, de cada temporada y de cada producto, qué tanto se vende según el precio y cómo cambia la semana. Cada canal tiene su propia vista y hay una general que junta todos.')}
      </Hint>

      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist">
        <Button role="tab" aria-selected={channel === null} size="sm" variant={channel === null ? 'default' : 'outline'} onClick={() => pickChannel(null)}>
          {t('General')}
        </Button>
        {CHANNELS.map((c) => (
          <Button key={c} role="tab" aria-selected={channel === c} size="sm" variant={channel === c ? 'default' : 'outline'} onClick={() => pickChannel(c)}>
            {channelLabel(c)}
          </Button>
        ))}
      </div>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Período')}</span>
            <Button variant="outline" size="sm" onClick={() => apply({ start: '', end: '' })}>
              {t('Último año')}
            </Button>
            {years.map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => apply(seasonRange(y))}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:max-w-xl sm:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Desde')}</Label>
              <Input type="date" value={range.start} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Hasta')}</Label>
              <Input type="date" value={range.end} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
            </label>
            <label className="col-span-2 block space-y-1 sm:col-span-1">
              <Label>{t('Producto')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku} onChange={(e) => setSku(e.target.value)}>
                <option value={ALL}>{t('Todos los productos')}</option>
                {skuList.map((x) => (
                  <option key={x} value={x}>
                    {x}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex items-end">
              <Button disabled={res.loading} onClick={() => setApplied(range)}>
                {res.loading && <Loader2 className="mr-2 size-4 animate-spin" />}
                {t('Ver picos')}
              </Button>
            </div>
          </div>
          <ErrorAlert message={res.error} />
        </CardContent>
      </Card>

      {res.loading && !d && (
        <Card>
          <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
            <Loader2 className="size-4 animate-spin" />
            {t('Calculando…')}
          </CardContent>
        </Card>
      )}

      {d && <Results d={d} by={by} setBy={setBy} />}
    </div>
  )
}

function Narrative({ d }: { d: PeaksResponse }) {
  const s = d.summary
  const e = d.peaks.units[0]
  const where = e.event ? t('{{date}} ({{event}})', { date: day(s.peak_date), event: eventLabel(e.event) }) : day(s.peak_date)
  const price = s.peak_price == null ? '—' : money(s.peak_price)
  const index = s.peak_price_index
  const around = e.neighbor_price_index
  const text =
    index == null
      ? t('El mejor día fue el {{where}}: {{units}} unidades a {{price}}.', { where, units: count(Math.round(s.peak_units)), price })
      : Math.abs(index) < 0.03
        ? t('El mejor día fue el {{where}}: {{units}} unidades a {{price}}, al precio normal del producto. Los días vecinos estuvieron a {{around}}.', { where, units: count(Math.round(s.peak_units)), price, around: idx(around) })
        : index < 0
          ? t('El mejor día fue el {{where}}: {{units}} unidades a {{price}}, {{n}} % por debajo del precio normal. Los días vecinos estuvieron a {{around}}.', { where, units: count(Math.round(s.peak_units)), price, n: Math.abs(Math.round(index * 100)), around: idx(around) })
          : t('El mejor día fue el {{where}}: {{units}} unidades a {{price}}, {{n}} % por encima del precio normal. Los días vecinos estuvieron a {{around}}.', { where, units: count(Math.round(s.peak_units)), price, n: Math.round(index * 100), around: idx(around) })
  return <Callout tone="info">{text}</Callout>
}

function DayRow({ e, withDetail }: { e: PeakDay; withDetail: boolean }) {
  return (
    <TableRow>
      <TableCell className="whitespace-nowrap">
        {day(e.date)} <span className="text-muted-foreground text-xs">{weekday(e.weekday)}</span>
        {e.event && <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950 dark:text-amber-300">{eventLabel(e.event)}</span>}
      </TableCell>
      <TableCell className="text-right tabular-nums">{count(Math.round(e.units))}</TableCell>
      <TableCell className="text-right tabular-nums">{times(e.units_vs_median)}</TableCell>
      <TableCell className="text-right tabular-nums">{money(e.sales)}</TableCell>
      <TableCell className="text-right tabular-nums">{e.price == null ? '—' : money(e.price)}</TableCell>
      <TableCell className={`text-right tabular-nums ${e.price_index != null && e.price_index < -0.05 ? 'text-emerald-700 dark:text-emerald-400' : ''}`}>{idx(e.price_index)}</TableCell>
      <TableCell className="text-right tabular-nums">{idx(e.neighbor_price_index)}</TableCell>
      <TableCell className="text-right tabular-nums">{pct0(e.refund_rate)}</TableCell>
      {withDetail && (
        <>
          <TableCell className="text-xs">{e.top_skus.map((x) => `${x.sku} (${count(Math.round(x.units))})`).join(', ')}</TableCell>
          <TableCell className="text-xs">{e.channels.map((c) => `${channelLabel(c.channel)} ${pct0(c.share)}`).join(' · ')}</TableCell>
        </>
      )}
    </TableRow>
  )
}

function Results({ d, by, setBy }: { d: PeaksResponse; by: 'units' | 'sales'; setBy: (v: 'units' | 'sales') => void }) {
  const dayRows = useMemo<PeakChartDay[]>(
    () => d.series.map((p) => ({ date: p.date, units: p.peak ? 0 : p.units, peak: p.peak ? p.units : 0, sales: p.sales, price: null })),
    [d],
  )
  const timeline = usePeriodSeries(dayRows, PEAK_SPEC)
  const chart = timeline.data

  const s = d.summary
  const detail = d.params.sku === ALL
  const list = d.peaks[by]
  const buckets = d.buckets.map((b) => ({ label: bucketLabel(b), ratio: b.avg_volume_ratio == null ? null : Number(b.avg_volume_ratio.toFixed(2)), rows: b.rows }))
  return (
    <>
      <Callout tone="info">
        {t('Es el precio realizado (venta entre unidades), no el de lista. El índice de precio compara contra el precio típico de cada producto en cada canal, así que mezclar productos o canales no parece un cambio de precio. Los días de más ventas suelen ser también días de descuento: el volumen por rango de precio describe lo ocurrido, no es una elasticidad.')}
      </Callout>
      {d.params.end_effective < d.params.end && <Callout>{t('El historial de esta vista llega al {{date}}: el período se recortó hasta ahí.', { date: day(d.params.end_effective) })}</Callout>}
      <Narrative d={d} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <Kpi title={t('Pico de unidades')} value={count(Math.round(s.peak_units))} hint={day(s.peak_date)} />
        <Kpi title={t('Precio del pico')} value={s.peak_price == null ? '—' : money(s.peak_price)} hint={t('{{n}} contra el precio normal', { n: idx(s.peak_price_index) })} />
        <Kpi title={t('Veces un día normal')} value={times(s.peak_multiple)} hint={t('un día normal vende {{n}} unidades', { n: count(Math.round(s.median_daily_units)) })} />
        <Kpi title={t('Peso de los {{n}} mejores días', { n: d.params.top })} value={pct0(s.top_share)} hint={t('de las unidades del período')} />
        <Kpi title={t('Precio promedio del período')} value={s.avg_price == null ? '—' : money(s.avg_price)} hint={t('{{n}} contra el precio normal', { n: idx(s.price_index) })} />
        <Kpi title={t('Días con venta')} value={count(d.params.days_with_sales)} hint={t('{{a}} a {{b}}', { a: day(d.params.start), b: day(d.params.end_effective) })} />
      </div>

      <ChartCard
        title={t('Ventas y precio en el tiempo')}
        subtitle={t('Barras azules: unidades de cada período; en ámbar, las de los días pico. Línea: precio promedio del período (eje derecho).')}
        filename="picos-de-ventas"
        actions={timeline.controls}
        csv={d.series.map((p) => ({ fecha: p.date, unidades: Math.round(p.units), venta: Number(p.sales.toFixed(2)), precio: p.price == null ? '' : Number(p.price.toFixed(2)), indice_precio: p.price_index == null ? '' : Number(p.price_index.toFixed(3)), pico: p.peak ? 1 : 0 }))}
      >
        <ComboChart
          data={chart}
          xKey="date"
          xFormat={timeline.xFormat}
          titleFormat={timeline.titleFormat}
          height={300}
          leftFormat={(v) => count(v)}
          series={[
            { key: 'units', label: t('Unidades'), type: 'bar', color: COLOR.blue, format: count },
            { key: 'peak', label: t('Día pico'), type: 'bar', color: COLOR.amber, format: count },
            { key: 'price', label: t('Precio promedio'), type: 'line', axis: 'right', color: '#b91c1c', format: (v) => money(v) },
          ]}
        />
      </ChartCard>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t('Los días de más ventas')}</h3>
            <div className="flex gap-1">
              <Button size="sm" variant={by === 'units' ? 'default' : 'outline'} onClick={() => setBy('units')}>
                {t('Por unidades')}
              </Button>
              <Button size="sm" variant={by === 'sales' ? 'default' : 'outline'} onClick={() => setBy('sales')}>
                {t('Por venta')}
              </Button>
            </div>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Día')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Veces un día normal')}</TableHead>
                <TableHead className="text-right">{t('Venta')}</TableHead>
                <TableHead className="text-right">{t('Precio')}</TableHead>
                <TableHead className="text-right">{t('Contra el precio normal')}</TableHead>
                <TableHead className="text-right">{t('Días vecinos')}</TableHead>
                <TableHead className="text-right">{t('Reembolsos')}</TableHead>
                {detail && (
                  <>
                    <TableHead>{t('Productos que más vendieron')}</TableHead>
                    <TableHead>{t('Canales')}</TableHead>
                  </>
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.map((e) => (
                <DayRow key={e.date} e={e} withDetail={detail} />
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('«Días vecinos» es el índice de precio de los 3 días antes y después: si también estaban en descuento, el pico no se debió solo al precio de ese día.')}</p>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardContent className="space-y-3 overflow-x-auto pt-4">
            <h3 className="text-sm font-semibold">{t('Pico de cada temporada')}</h3>
            {d.seasons.length === 0 ? (
              <Hint>{t('El historial aún no tiene una temporada con suficientes días de venta.')}</Hint>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Temporada')}</TableHead>
                    <TableHead>{t('Día pico')}</TableHead>
                    <TableHead className="text-right">{t('Unidades')}</TableHead>
                    <TableHead className="text-right">{t('Precio')}</TableHead>
                    <TableHead className="text-right">{t('Contra el precio normal')}</TableHead>
                    <TableHead className="text-right">{t('Parte de la temporada')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.seasons.map((x) => (
                    <TableRow key={x.year}>
                      <TableCell className="font-medium">
                        {x.year}
                        {x.coverage < 0.7 && <span className="text-muted-foreground ml-2 text-[10px]">{t('datos parciales')}</span>}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        {day(x.entry.date)}
                        {x.entry.event && <span className="text-muted-foreground ml-1 text-xs">({eventLabel(x.entry.event)})</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{count(Math.round(x.entry.units))}</TableCell>
                      <TableCell className="text-right tabular-nums">{x.entry.price == null ? '—' : money(x.entry.price)}</TableCell>
                      <TableCell className="text-right tabular-nums">{idx(x.entry.price_index)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(x.peak_share)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <ChartCard
          title={t('Perfil por día de la semana')}
          subtitle={t('Unidades promedio de los días con venta en el período.')}
          filename="picos-dia-de-la-semana"
          csv={d.weekdays.map((w) => ({ dia: weekday(w.weekday), dias: w.days, unidades_promedio: w.avg_units == null ? '' : Number(w.avg_units.toFixed(1)) }))}
        >
          <ComboChart
            data={d.weekdays.map((w) => ({ label: weekday(w.weekday), avg: w.avg_units == null ? null : Math.round(w.avg_units) }))}
            xKey="label"
            height={220}
            leftFormat={(v) => count(v)}
            series={[{ key: 'avg', label: t('Unidades promedio'), type: 'bar', color: COLOR.blue, format: count }]}
          />
        </ChartCard>
      </div>

      <ChartCard
        title={t('Cuánto se vende según el precio')}
        subtitle={t('Volumen promedio de un día respecto al día normal del mismo producto y canal, por rango de precio. Describe lo ocurrido; no es elasticidad.')}
        filename="picos-volumen-por-precio"
        csv={d.buckets.map((b) => ({ rango: bucketLabel(b), dias_producto: b.rows, volumen_relativo: b.avg_volume_ratio == null ? '' : Number(b.avg_volume_ratio.toFixed(2)), unidades: Math.round(b.units) }))}
      >
        <ComboChart data={buckets} xKey="label" height={260} leftFormat={(v) => times(v)} series={[{ key: 'ratio', label: t('Volumen contra un día normal'), type: 'bar', color: COLOR.amber, format: (v) => times(v) }]} />
        {d.buckets.some((b) => !b.enough && b.rows > 0) && <p className="text-muted-foreground mt-2 text-[11px]">{t('Los rangos con menos de 5 observaciones son poco confiables.')}</p>}
      </ChartCard>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Pico de cada producto')}</h3>
          {d.skus.length === 0 ? (
            <Hint>{t('Sin ventas en el período.')}</Hint>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Producto')}</TableHead>
                  <TableHead className="text-right">{t('Unidades del período')}</TableHead>
                  <TableHead>{t('Día pico')}</TableHead>
                  <TableHead className="text-right">{t('Unidades')}</TableHead>
                  <TableHead className="text-right">{t('Veces un día normal')}</TableHead>
                  <TableHead className="text-right">{t('Precio')}</TableHead>
                  <TableHead className="text-right">{t('Contra el precio normal')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.skus.map((x) => (
                  <TableRow key={x.sku}>
                    <TableCell className="font-medium">{x.sku}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(Math.round(x.total_units))}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      {day(x.peak_date)}
                      {x.event && <span className="text-muted-foreground ml-1 text-xs">({eventLabel(x.event)})</span>}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{count(Math.round(x.peak_units))}</TableCell>
                    <TableCell className="text-right tabular-nums">{times(x.peak_vs_median)}</TableCell>
                    <TableCell className="text-right tabular-nums">{x.peak_price == null ? '—' : money(x.peak_price)}</TableCell>
                    <TableCell className="text-right tabular-nums">{idx(x.peak_price_index)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  )
}
