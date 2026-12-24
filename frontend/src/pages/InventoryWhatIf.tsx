// ¿Qué hubiera pasado con stock ilimitado?: ventas reales de una temporada o rango de fechas contra lo que el mercado habría comprado
// sin quiebres, con su efecto en reembolsos (el historial no trae cancelaciones) y utilidad. Una vista general y una por canal.
// Importado por App.tsx. API: GET /api/inventory-simulator/whatif (backend: inventory_simulator_whatif.py). Solo calcula.
import { useMemo, useState } from 'react'
import { Loader2, Play } from 'lucide-react'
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
import { inventorySimulator, type WhatIfResponse } from '@/lib/inventorySimulator'
import type { AggregateSpec } from '@/lib/timeSeries'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
type WhatIfDay = { date: string; real: number; lost: number; unlimited: number }
const WHATIF_SPEC: AggregateSpec<WhatIfDay> = { dateKey: 'date', sum: ['real', 'lost', 'unlimited'] }
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)

/** Thanksgiving: cuarto jueves de noviembre. La temporada del simulador va de 60 días antes a 40 después. */
function thanksgiving(year: number): Date {
  const first = new Date(year, 10, 1)
  return new Date(year, 10, 1 + ((4 - first.getDay() + 7) % 7) + 21)
}
const season = (year: number) => ({ start: iso(addDays(thanksgiving(year), -60)), end: iso(addDays(thanksgiving(year), 40)) })

export function InventoryWhatIf() {
  const now = new Date()
  const years = [now.getFullYear(), now.getFullYear() - 1, now.getFullYear() - 2]
  const [channel, setChannel] = useState<string | null>(null) // null = general
  const [range, setRange] = useState(() => season(now.getFullYear()))
  const [sku, setSku] = useState(ALL)
  const [skuList, setSkuList] = useState<string[]>([])
  const [run, setRun] = useState<{ data: WhatIfResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })

  const go = async (next?: { channel?: string | null; sku?: string }) => {
    const ch = next && 'channel' in next ? (next.channel ?? null) : channel
    const sk = next?.sku ?? sku
    if (!range.start || !range.end) {
      setRun({ data: null, loading: false, error: t('Elige la fecha de inicio y la de fin.') })
      return
    }
    setRun((r) => ({ data: r.data, loading: true, error: null }))
    try {
      const data = await inventorySimulator.whatif({ start: range.start, end: range.end, sku: sk, channel: ch })
      if (sk === ALL) setSkuList(data.skus.map((x) => x.sku).sort())
      setRun({ data, loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
    setSkuList([])
    if (run.data) void go({ channel: c, sku: ALL })
  }

  const d = run.data
  const s = d?.summary
  const dayRows = useMemo<WhatIfDay[]>(
    () => (d ? d.series.map((p) => ({ date: p.date, real: p.units, lost: p.lost_units, unlimited: p.units + p.lost_units })) : []),
    [d],
  )
  const timeline = usePeriodSeries(dayRows, WHATIF_SPEC)
  const chart = timeline.data

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Stock ilimitado: qué hubiera pasado')}</h1>
      <Hint>
        {t('Elige una temporada o un rango de fechas y mira cuánto habrías vendido sin quedarte sin producto: unidades y venta perdidas, los reembolsos que habrían venido con ellas y la utilidad que faltó. Cada canal tiene su propia vista y hay una general que junta todos.')}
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
            <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Temporada')}</span>
            {years.map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => setRange(season(y))}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:max-w-xl sm:grid-cols-3">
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
              <select
                className="bg-background w-full rounded-md border px-2 py-1.5 text-sm"
                value={sku}
                onChange={(e) => {
                  setSku(e.target.value)
                  void go({ sku: e.target.value })
                }}
              >
                <option value={ALL}>{t('Todos los productos')}</option>
                {skuList.map((x) => (
                  <option key={x} value={x}>
                    {x}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <Button disabled={run.loading} onClick={() => go()}>
            {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
            {run.loading ? t('Calculando…') : t('Ver qué hubiera pasado')}
          </Button>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {!d && !run.loading && !run.error && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Elige el rango y pulsa Ver qué hubiera pasado.')}</CardContent>
        </Card>
      )}

      {d && s && (
        <>
          <Callout tone="info">
            {t('Es una inferencia, no un dato: no hay historial de existencias, así que los quiebres se detectan donde las ventas caen muy por debajo de lo que la temporada y los días vecinos predicen. Solo se reconstruyen días dentro de la temporada (de 60 días antes a 40 después de Thanksgiving). El historial no trae cancelaciones: se usan los reembolsos como su sustituto. Se supone el mismo precio que se vendió.')}
          </Callout>
          {d.params.end_effective < d.params.end && (
            <Callout>{t('El historial llega al {{date}}: el rango se recortó hasta ahí.', { date: day(d.params.last_day) })}</Callout>
          )}
          {d.params.season_days === 0 && <Callout>{t('Ningún día del rango cae dentro de una temporada alta: no se reconstruyen quiebres.')}</Callout>}

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Unidades vendidas')} value={count(Math.round(s.units))} hint={money(s.sales)} />
            <Kpi title={t('Con stock ilimitado')} value={count(Math.round(s.unlimited_units))} hint={s.uplift_units == null ? undefined : t('{{p}} más que lo real', { p: pct0(s.uplift_units) })} />
            <Kpi title={t('Venta perdida por quiebre')} value={money(s.lost_revenue)} tone={s.lost_revenue > 0 ? 'bad' : 'good'} hint={t('{{n}} unidades ({{p}} de la demanda)', { n: count(Math.round(s.lost_units)), p: pct1(s.lost_share) })} />
            <Kpi title={t('Utilidad que faltó')} value={money(s.extra_profit)} hint={t('antes de anuncios y fletes')} />
            <Kpi title={t('Reembolsos reales')} value={money(s.refunds)} hint={t('{{p}} de la venta', { p: pct1(s.refund_rate) })} />
            <Kpi title={t('Reembolsos extra')} value={money(s.extra_returns)} hint={t('con stock ilimitado serían {{n}}', { n: money(s.unlimited_refunds) })} />
            <Kpi title={t('Comisiones extra')} value={money(s.extra_fees)} />
            <Kpi title={t('Productos con quiebre')} value={`${s.skus_with_stockout} / ${s.skus_total}`} hint={t('hasta {{n}} días sin stock en uno', { n: s.lost_days })} />
          </div>

          <ChartCard
            title={t('Real contra stock ilimitado en el tiempo')}
            subtitle={t('Barras azules: unidades que sí se vendieron. Barras rojas: unidades que se perdieron por quiebre. Línea: demanda sin quiebres.')}
            filename="stock-ilimitado"
            actions={timeline.controls}
            csv={d.series.map((p) => ({
              fecha: p.date,
              en_temporada: p.in_season ? 1 : 0,
              unidades: Math.round(p.units),
              unidades_perdidas: Number(p.lost_units.toFixed(2)),
              venta: Number(p.sales.toFixed(2)),
              venta_perdida: Number(p.lost_revenue.toFixed(2)),
              reembolsos: Number(p.refunds.toFixed(2)),
              reembolsos_extra: Number(p.lost_returns.toFixed(2)),
            }))}
          >
            <ComboChart
              data={chart}
              xKey="date"
              xFormat={timeline.xFormat}
              titleFormat={timeline.titleFormat}
              height={300}
              leftFormat={(v) => count(v)}
              series={[
                { key: 'real', label: t('Vendidas'), type: 'bar', color: COLOR.blue, format: count },
                { key: 'lost', label: t('Perdidas por quiebre'), type: 'bar', color: COLOR.bad, format: (v) => v.toFixed(1) },
                { key: 'unlimited', label: t('Con stock ilimitado'), type: 'line', color: COLOR.amber, format: count },
              ]}
            />
          </ChartCard>

          <div className="grid gap-4 xl:grid-cols-[2fr_1fr]">
            <Card>
              <CardContent className="space-y-3 overflow-x-auto pt-4">
                <h3 className="text-sm font-semibold">{t('Por producto')}</h3>
                {d.skus.length === 0 ? (
                  <Hint>{t('Sin ventas en el rango.')}</Hint>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Producto')}</TableHead>
                        <TableHead className="text-right">{t('Vendidas')}</TableHead>
                        <TableHead className="text-right">{t('Perdidas')}</TableHead>
                        <TableHead className="text-right">{t('Venta perdida')}</TableHead>
                        <TableHead className="text-right">{t('Reembolsos extra')}</TableHead>
                        <TableHead className="text-right">{t('Utilidad que faltó')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.skus.map((x) => (
                        <TableRow key={x.sku}>
                          <TableCell className="font-medium">{x.sku}</TableCell>
                          <TableCell className="text-right tabular-nums">{count(Math.round(x.units))}</TableCell>
                          <TableCell className="text-right tabular-nums">
                            {count(Math.round(x.lost_units))} <span className="text-muted-foreground text-xs">({pct0(x.lost_share)})</span>
                          </TableCell>
                          <TableCell className="text-right tabular-nums">{money(x.lost_revenue)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(x.extra_returns)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(x.extra_profit)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardContent className="space-y-3 overflow-x-auto pt-4">
                <h3 className="text-sm font-semibold">{t('Tramos sin stock detectados')}</h3>
                {d.runs.length === 0 ? (
                  <Hint>{t('No se detectó ningún tramo sin stock en el rango.')}</Hint>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Producto')}</TableHead>
                        <TableHead>{t('Tramo')}</TableHead>
                        <TableHead className="text-right">{t('Perdidas')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.runs.map((r, i) => (
                        <TableRow key={`${r.sku}-${r.start}-${i}`}>
                          <TableCell className="font-medium">{r.sku}</TableCell>
                          <TableCell className="text-xs">
                            {shortDay(r.start)} – {shortDay(r.end)} <span className="text-muted-foreground">({t('{{n}} días', { n: r.days })})</span>
                          </TableCell>
                          <TableCell className="text-right tabular-nums">{count(Math.round(r.lost_units))}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
