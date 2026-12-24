// Histórico de ventas por producto, día y canal: serie por día, semana o mes (con el reparto por canal), el rango contra el
// anterior de la misma duración, los productos, los canales y el perfil por día de la semana. Una vista general (todos los
// canales) y una por canal. Importado por App.tsx. API: GET /api/inventory-simulator/sales-history y GET /defaults
// (backend: inventory_simulator_history.py). Solo lee.
import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR, PALETTE } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { inventorySimulator, type HistoryChannel, type HistoryGrain, type SalesHistoryResponse } from '@/lib/inventorySimulator'
import { seasonRange, seasonYears } from '@/lib/seasonRange'
import { bucketLabel } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const TOP_SHORT = 25
const TOP_LONG = 100
const DETAIL_ROWS = 60

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const chg = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const change = (cur: number, prev: number | null | undefined) => (prev && prev > 0 ? (cur - prev) / prev : null)
const tone = (v: number | null) => (v == null ? '' : v > 0 ? 'text-emerald-700 dark:text-emerald-400' : v < 0 ? 'text-red-700 dark:text-red-400' : '')
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const weekday = (w: number) => new Date(2024, 0, 1 + w).toLocaleDateString(dl('es-MX'), { weekday: 'short' })

/** Etiqueta de un periodo según el nivel de la serie. */
function periodLabel(iso: string, grain: string): string {
  if (grain === 'quarter' || grain === 'year') return bucketLabel(iso, grain)
  const d = new Date(`${iso}T00:00:00`)
  return grain === 'month' ? d.toLocaleDateString(dl('es-MX'), { month: 'short', year: '2-digit' }) : d.toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
}

const grainName = (g: string) => (g === 'day' ? t('por día') : g === 'week' ? t('por semana') : g === 'quarter' ? t('por trimestre') : g === 'year' ? t('por año') : t('por mes'))

export function InventoryHistory() {
  const [channel, setChannel] = useState<string | null>(null) // null = general
  const [sku, setSku] = useState(ALL)
  const [range, setRange] = useState({ start: '', end: '' }) // vacío = el último año de historia
  const [applied, setApplied] = useState({ start: '', end: '' })
  const [grain, setGrain] = useState<HistoryGrain>('auto')
  const [top, setTop] = useState(TOP_SHORT)

  const defs = useAsync(() => inventorySimulator.defaults(ALL, channel ?? undefined), [channel])
  const skus = defs.data?.skus ?? []
  const res = useAsync(() => inventorySimulator.salesHistory({ start: applied.start || undefined, end: applied.end || undefined, sku, channel, grain, top }), [channel, sku, applied, grain, top])

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
  }
  const apply = (r: { start: string; end: string }) => {
    setRange(r)
    setApplied(r)
  }
  const d = res.data

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Histórico de ventas')}</h1>
      <Hint>
        {t('La venta por día, semana o mes, por producto y por canal, contra el período anterior de la misma duración. Cada canal tiene su propia vista y hay una general que junta todos; pulsa un producto de la tabla para ver solo ese.')}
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
            <Button variant="outline" size="sm" onClick={() => apply({ start: '2000-01-01', end: '' })}>
              {t('Todo el historial')}
            </Button>
            {seasonYears().map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => apply(seasonRange(y))}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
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
                {skus.map((s) => (
                  <option key={s.sku} value={s.sku}>
                    {s.sku}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <Label>{t('Nivel')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={grain} onChange={(e) => setGrain(e.target.value as HistoryGrain)}>
                <option value="auto">{t('Automático')}</option>
                <option value="day">{t('Por día')}</option>
                <option value="week">{t('Por semana')}</option>
                <option value="month">{t('Por mes')}</option>
                <option value="quarter">{t('Por trimestre')}</option>
                <option value="year">{t('Por año')}</option>
              </select>
            </label>
            <div className="flex items-end">
              <Button disabled={res.loading} onClick={() => setApplied(range)}>
                {res.loading && <Loader2 className="mr-2 size-4 animate-spin" />}
                {t('Consultar')}
              </Button>
            </div>
          </div>
          <ErrorAlert message={res.error} />
          <ErrorAlert message={defs.error} />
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
      {d && <Results d={d} top={top} setTop={setTop} setSku={setSku} />}
    </div>
  )
}

function Results({ d, top, setTop, setSku }: { d: SalesHistoryResponse; top: number; setTop: (n: number) => void; setSku: (s: string) => void }) {
  const { totals: tt, previous: pv, params: p } = d
  const grain = p.grain
  const general = p.channel === null
  const color = (c: string) => PALETTE[Math.max(0, p.channels.indexOf(c)) % PALETTE.length]

  const salesChart = useMemo(
    () => d.series.map((x) => ({ label: periodLabel(x.start, grain), sales: Math.round(x.sales), ...Object.fromEntries(p.channels.map((c) => [c, Math.round(x.channels[c] ?? 0)])) })),
    [d.series, grain, p.channels],
  )
  const unitsChart = useMemo(() => d.series.map((x) => ({ label: periodLabel(x.start, grain), units: Math.round(x.units), price: x.avg_price == null ? null : Number(x.avg_price.toFixed(2)), profit: Math.round(x.profit) })), [d.series, grain])
  const detail = useMemo(() => [...d.series].reverse().slice(0, DETAIL_ROWS), [d.series])

  const vs = (cur: number, prev: number | null | undefined) => {
    const v = pv ? change(cur, prev) : null
    return { delta: v, hint: pv ? t('{{n}} contra el período anterior', { n: chg(v) }) : t('sin período anterior') }
  }
  const kpis: { title: string; value: string; delta: number | null; hint: string }[] = [
    { title: t('Venta'), value: money(tt.sales), ...vs(tt.sales, pv?.sales) },
    { title: t('Unidades'), value: count(Math.round(tt.units)), ...vs(tt.units, pv?.units) },
    { title: t('Utilidad'), value: money(tt.profit), ...vs(tt.profit, pv?.profit) },
    { title: t('Precio promedio'), value: tt.avg_price == null ? '—' : money(tt.avg_price), ...(tt.avg_price == null ? { delta: null, hint: '' } : vs(tt.avg_price, pv?.avg_price)) },
    { title: t('Reembolsos'), value: pct1(tt.refund_rate), delta: null, hint: pv ? t('antes {{n}}', { n: pct1(pv.refund_rate) }) : t('sin período anterior') },
    { title: t('Días con venta'), value: `${tt.days} / ${p.range_days}`, delta: null, hint: t('{{n}} de margen', { n: pct0(tt.margin) }) },
  ]

  return (
    <>
      <Callout tone="info">
        {t('Del {{a}} al {{b}}, {{grain}}. La utilidad es venta menos reembolsos, comisiones y costo de las unidades, antes de anuncios y fletes. El historial trae reembolsos, no cancelaciones, y un producto sin costo cargado cuenta costo cero.', { a: day(p.start), b: day(p.end_effective), grain: grainName(grain) })}
      </Callout>
      {pv?.partial && <Callout>{t('El período anterior solo está completo en parte: el historial empieza el {{date}}.', { date: day(p.first_day) })}</Callout>}
      {p.end_effective < p.end && <Callout>{t('El historial de esta vista llega al {{date}}: el período se recortó hasta ahí.', { date: day(p.end_effective) })}</Callout>}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        {kpis.map((k) => (
          <Kpi key={k.title} title={k.title} value={k.value} tone={k.delta == null ? undefined : k.delta > 0 ? 'good' : k.delta < 0 ? 'bad' : undefined} hint={k.hint} />
        ))}
      </div>

      <ChartCard
        title={general ? t('Venta por canal') : t('Venta')}
        subtitle={t('Venta de cada período; en la vista general, apilada por canal.')}
        filename="historico-venta"
        csv={d.series.map((x) => ({ periodo: x.start, venta: Math.round(x.sales), unidades: Math.round(x.units), utilidad: Math.round(x.profit), precio_promedio: x.avg_price == null ? '' : Number(x.avg_price.toFixed(2)), dias_con_venta: x.days, ...Object.fromEntries(p.channels.map((c) => [c, Math.round(x.channels[c] ?? 0)])) }))}
      >
        <ComboChart
          data={salesChart}
          xKey="label"
          height={300}
          series={general ? p.channels.map((c) => ({ key: c, label: channelLabel(c), type: 'bar' as const, stack: 's', color: color(c), format: money })) : [{ key: 'sales', label: t('Venta'), type: 'bar' as const, color: COLOR.blue, format: money }]}
        />
      </ChartCard>

      <ChartCard title={t('Unidades, precio y utilidad')} subtitle={t('Unidades de cada período (barras) con el precio promedio realizado y la utilidad (líneas).')} filename="historico-unidades">
        <ComboChart
          data={unitsChart}
          xKey="label"
          height={280}
          series={[
            { key: 'units', label: t('Unidades'), type: 'bar', color: COLOR.blue, format: count },
            { key: 'profit', label: t('Utilidad'), type: 'line', color: COLOR.good, format: money },
            { key: 'price', label: t('Precio promedio'), type: 'line', axis: 'right', color: '#b91c1c', format: (v) => money(v) },
          ]}
        />
      </ChartCard>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t('Productos')}</h3>
            {d.products_total > TOP_SHORT && (
              <Button size="sm" variant="outline" onClick={() => setTop(top === TOP_SHORT ? TOP_LONG : TOP_SHORT)}>
                {top === TOP_SHORT ? t('Ver hasta {{n}}', { n: TOP_LONG }) : t('Ver menos')}
              </Button>
            )}
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Venta')}</TableHead>
                <TableHead className="text-right">{t('Parte de la venta')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Cambio en unidades')}</TableHead>
                <TableHead className="text-right">{t('Precio promedio')}</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Margen')}</TableHead>
                <TableHead className="text-right">{t('Reembolsos')}</TableHead>
                <TableHead>{t('Mejor día')}</TableHead>
                {general && <TableHead>{t('Canales')}</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.products.map((x) => (
                <TableRow key={x.sku} className={p.sku === ALL ? 'cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-900/50' : undefined} onClick={p.sku === ALL ? () => setSku(x.sku) : undefined}>
                  <TableCell className="font-medium">{x.sku}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(x.sales)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(x.share)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(x.units))}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(x.change_units)}`}>{chg(x.change_units)}</TableCell>
                  <TableCell className="text-right tabular-nums">{x.avg_price == null ? '—' : money(x.avg_price)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(x.profit)}`}>{money(x.profit)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(x.margin)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct1(x.refund_rate)}</TableCell>
                  <TableCell className="whitespace-nowrap">{t('{{date}} ({{units}} u.)', { date: day(x.best_day), units: count(Math.round(x.best_day_units)) })}</TableCell>
                  {general && (
                    <TableCell className="text-xs">
                      {Object.entries(x.channels)
                        .sort((a, b) => b[1] - a[1])
                        .map(([c, v]) => `${channelLabel(c)} ${pct0(x.sales > 0 ? v / x.sales : null)}`)
                        .join(' · ')}
                    </TableCell>
                  )}
                </TableRow>
              ))}
              {d.other && (
                <TableRow className="text-muted-foreground">
                  <TableCell>{t('Otros {{n}} productos', { n: d.other.count })}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(d.other.sales)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(tt.sales > 0 ? d.other.sales / tt.sales : null)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(d.other.units))}</TableCell>
                  <TableCell colSpan={general ? 7 : 6} />
                </TableRow>
              )}
            </TableBody>
          </Table>
          {p.sku === ALL && <p className="text-muted-foreground text-[11px]">{t('Pulsa un producto para ver solo su historial.')}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        {d.channels.length > 0 && <ChannelTable rows={d.channels} />}
        <ChartCard
          title={t('Perfil por día de la semana')}
          subtitle={t('Unidades promedio de los días con venta en el período.')}
          filename="historico-dia-de-la-semana"
          csv={d.weekdays.map((w) => ({ dia: weekday(w.weekday), dias: w.days, unidades_promedio: w.avg_units == null ? '' : Number(w.avg_units.toFixed(1)), venta: Math.round(w.sales) }))}
        >
          <ComboChart data={d.weekdays.map((w) => ({ label: weekday(w.weekday), avg: w.avg_units == null ? null : Math.round(w.avg_units) }))} xKey="label" height={220} leftFormat={(v) => count(v)} series={[{ key: 'avg', label: t('Unidades promedio'), type: 'bar', color: COLOR.blue, format: count }]} />
        </ChartCard>
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Detalle {{grain}}', { grain: grainName(grain) })}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{grain === 'day' ? t('Día') : grain === 'week' ? t('Semana del') : grain === 'quarter' ? t('Trimestre') : grain === 'year' ? t('Año') : t('Mes')}</TableHead>
                <TableHead className="text-right">{t('Venta')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Precio promedio')}</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Días con venta')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {detail.map((x) => (
                <TableRow key={x.start}>
                  <TableCell className="whitespace-nowrap">{grain === 'month' || grain === 'quarter' || grain === 'year' ? periodLabel(x.start, grain) : day(x.start)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(x.sales)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(x.units))}</TableCell>
                  <TableCell className="text-right tabular-nums">{x.avg_price == null ? '—' : money(x.avg_price)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(x.profit)}`}>{money(x.profit)}</TableCell>
                  <TableCell className="text-right tabular-nums">{x.days}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {d.series.length > DETAIL_ROWS && <p className="text-muted-foreground text-[11px]">{t('Se muestran los últimos {{n}} períodos; la descarga de la gráfica trae todos.', { n: DETAIL_ROWS })}</p>}
        </CardContent>
      </Card>
    </>
  )
}

function ChannelTable({ rows }: { rows: HistoryChannel[] }) {
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <h3 className="text-sm font-semibold">{t('Canales')}</h3>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Canal')}</TableHead>
              <TableHead className="text-right">{t('Venta')}</TableHead>
              <TableHead className="text-right">{t('Parte de la venta')}</TableHead>
              <TableHead className="text-right">{t('Cambio en venta')}</TableHead>
              <TableHead className="text-right">{t('Unidades')}</TableHead>
              <TableHead className="text-right">{t('Productos')}</TableHead>
              <TableHead className="text-right">{t('Utilidad')}</TableHead>
              <TableHead className="text-right">{t('Reembolsos')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((c) => (
              <TableRow key={c.channel}>
                <TableCell className="font-medium">{channelLabel(c.channel)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(c.sales)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct0(c.share)}</TableCell>
                <TableCell className={`text-right tabular-nums ${tone(c.change_sales)}`}>{chg(c.change_sales)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(Math.round(c.units))}</TableCell>
                <TableCell className="text-right tabular-nums">{c.products}</TableCell>
                <TableCell className={`text-right tabular-nums ${tone(c.profit)}`}>{money(c.profit)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct1(c.refund_rate)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
