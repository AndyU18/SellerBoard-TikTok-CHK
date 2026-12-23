// Simulador base: el estado de resultados de un período con el precio, el costo por unidad y el volumen cambiados a mano, con
// cada fórmula a la vista (venta, reembolsos, comisiones, costo y utilidad), el volumen que mantiene la utilidad y una tabla
// de precio × volumen. Una vista general (todos los canales) y una por canal. Importado por App.tsx. API: GET
// /api/inventory-simulator/base-simulator y GET /defaults (backend: inventory_simulator_base.py). Solo lee.
import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { SaveGoalScenario } from '@/components/inventory/SaveGoalScenario'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { inventorySimulator, type BaseGridCell, type BaseGroup, type BaseLine, type BaseSimulatorResponse } from '@/lib/inventorySimulator'
import { seasonRange, seasonYears } from '@/lib/seasonRange'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const TOP_CHART = 10

type Form = { start: string; end: string; price: string; volume: string; cost: string; elasticity: string }
const EMPTY: Form = { start: '', end: '', price: '', volume: '', cost: '', elasticity: '' }

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const chg = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)} %`)
const signed = (v: number) => `${v > 0 ? '+' : ''}${money(v)}`
const tone = (v: number | null) => (v == null || v === 0 ? '' : v > 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400')
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })

/** Un número escrito en % ("10", "-5") como fracción; vacío o inválido: 0. */
const frac = (s: string): number => {
  const v = Number(s.replace(',', '.'))
  return s.trim() !== '' && Number.isFinite(v) ? v / 100 : 0
}
const num = (s: string): number => {
  const v = Number(s.replace(',', '.'))
  return s.trim() !== '' && Number.isFinite(v) ? v : 0
}

export function InventoryBase({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const [channel, setChannel] = useState<string | null>(null) // null = general
  const [sku, setSku] = useState(ALL)
  const [form, setForm] = useState<Form>(EMPTY)
  const [applied, setApplied] = useState<Form>(EMPTY)

  const defs = useAsync(() => inventorySimulator.defaults(ALL, channel ?? undefined), [channel])
  const skus = defs.data?.skus ?? []
  const res = useAsync(
    () =>
      inventorySimulator.baseSimulator({
        start: applied.start || undefined,
        end: applied.end || undefined,
        sku,
        channel,
        price: frac(applied.price),
        volume: frac(applied.volume),
        cost: frac(applied.cost),
        elasticity: num(applied.elasticity),
      }),
    [channel, sku, applied],
  )

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
  }
  const set = (k: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const range = (start: string, end: string) => {
    const f = { ...form, start, end }
    setForm(f)
    setApplied(f)
  }
  const d = res.data
  // Lo que se guarda como escenario: la consulta aplicada (con el período vacío si es el último año, para que siga rodando).
  const savedParams = {
    start: applied.start || undefined,
    end: applied.end || undefined,
    sku,
    channel: channel ?? undefined,
    price: frac(applied.price),
    volume: frac(applied.volume),
    cost: frac(applied.cost),
    elasticity: num(applied.elasticity),
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Simulador base')}</h1>
      <Hint>
        {t('El estado de resultados de un período con el precio, el costo y el volumen cambiados a mano, con cada fórmula a la vista. Cada canal tiene su propia vista y hay una general que junta todos. Es un cálculo directo sobre lo vendido, sin simulaciones.')}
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
            <Button variant="outline" size="sm" onClick={() => range('', '')}>
              {t('Último año')}
            </Button>
            <Button variant="outline" size="sm" onClick={() => range('2000-01-01', '')}>
              {t('Todo el historial')}
            </Button>
            {seasonYears().map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => range(seasonRange(y).start, seasonRange(y).end)}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Desde')}</Label>
              <Input type="date" value={form.start} onChange={set('start')} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Hasta')}</Label>
              <Input type="date" value={form.end} onChange={set('end')} />
            </label>
            <label className="col-span-2 block space-y-1">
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
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <label className="block space-y-1">
              <Label>{t('Cambio de precio (%)')}</Label>
              <Input inputMode="decimal" placeholder="0" value={form.price} onChange={set('price')} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Cambio de volumen (%)')}</Label>
              <Input inputMode="decimal" placeholder="0" value={form.volume} onChange={set('volume')} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Cambio de costo por unidad (%)')}</Label>
              <Input inputMode="decimal" placeholder="0" value={form.cost} onChange={set('cost')} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Elasticidad al precio')}</Label>
              <Input inputMode="decimal" placeholder="0" value={form.elasticity} onChange={set('elasticity')} />
            </label>
            <div className="flex items-end gap-2">
              <Button disabled={res.loading} onClick={() => setApplied(form)}>
                {res.loading && <Loader2 className="mr-2 size-4 animate-spin" />}
                {t('Calcular')}
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  const f = { ...form, price: '', volume: '', cost: '', elasticity: '' }
                  setForm(f)
                  setApplied(f)
                }}
              >
                {t('Restablecer')}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">
            {t('Escribe los cambios en porcentaje: 10 es +10 % y -5 es -5 %. La elasticidad (por ejemplo -1.5) hace que el volumen responda al cambio de precio; con 0 el volumen solo cambia por lo que escribas.')}
          </p>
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
      {d && !res.loading && <SaveGoalScenario tool="base" onNavigate={onNavigate} params={savedParams} />}
      {d && <Results d={d} />}
    </div>
  )
}

function Results({ d }: { d: BaseSimulatorResponse }) {
  const { base, scenario, delta, inputs } = d
  const changed = inputs.price !== 0 || inputs.volume !== 0 || inputs.cost !== 0 || inputs.elasticity !== 0
  const profitDelta = delta.profit ?? 0
  const chart = useMemo(
    () => d.products.slice(0, TOP_CHART).map((p) => ({ label: p.sku ?? '', base: Math.round(p.base.profit), scenario: Math.round(p.scenario.profit) })),
    [d.products],
  )

  return (
    <>
      <Callout tone={profitDelta < 0 ? 'warning' : 'info'}>
        {changed
          ? t('Del {{a}} al {{b}}: con precio {{p}}, volumen {{v}} y costo {{c}}, la utilidad pasa de {{u0}} a {{u1}} ({{d}}).', {
              a: day(d.start),
              b: day(d.end),
              p: chg(inputs.price),
              v: chg(inputs.volume_effective),
              c: chg(inputs.cost),
              u0: money(base.profit),
              u1: money(scenario.profit),
              d: signed(profitDelta),
            })
          : t('Del {{a}} al {{b}} ({{n}} días): esto es lo que se vendió. Mueve el precio, el volumen o el costo y pulsa Calcular para ver el escenario.', { a: day(d.start), b: day(d.end), n: d.days })}
      </Callout>
      {d.no_cost_share != null && d.no_cost_share > 0.02 && (
        <Callout tone="warning">
          {t('{{n}} de las unidades vendidas no tienen costo cargado: cuentan costo cero y la utilidad sale inflada.', { n: pct0(d.no_cost_share) })}
        </Callout>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Utilidad del período')} value={money(base.profit)} hint={t('margen {{n}}', { n: pct1(base.margin) })} />
        <Kpi title={t('Utilidad del escenario')} value={money(scenario.profit)} hint={t('margen {{n}}', { n: pct1(scenario.margin) })} tone={changed ? (profitDelta >= 0 ? 'good' : 'bad') : undefined} />
        <Kpi title={t('Cambio de la utilidad')} value={signed(profitDelta)} hint={chg(delta.profit_pct)} tone={changed ? (profitDelta >= 0 ? 'good' : 'bad') : undefined} />
        <Kpi
          title={t('Volumen para quedar igual')}
          value={d.breakeven_volume == null ? '—' : chg(d.breakeven_volume)}
          hint={d.breakeven_volume == null ? t('con ese precio y costo, ningún volumen lo compensa') : t('de volumen mantiene la utilidad del período')}
        />
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Estado de resultados y fórmulas')}</h3>
          <StatementTable base={base} scenario={scenario} delta={delta} changed={changed} />
          <p className="text-muted-foreground text-[11px]">
            {t('Utilidad antes de anuncios y almacenaje. Los reembolsos y las comisiones se mantienen como porcentaje de la venta; las unidades son las de las filas de venta (no restan reembolsos).')}
          </p>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardContent className="space-y-3 overflow-x-auto pt-4">
            <h3 className="text-sm font-semibold">{t('Cambio de la utilidad por precio y volumen')}</h3>
            <Grid d={d} />
            <p className="text-muted-foreground text-[11px]">
              {t('Cada celda es lo que cambia la utilidad en dinero con ese precio (filas) y volumen (columnas), con el costo y la elasticidad de arriba. Gris: sin cambio; el cuadro marcado es tu escenario.')}
            </p>
          </CardContent>
        </Card>
        {chart.length > 0 && (
          <ChartCard
            title={t('Utilidad por producto')}
            subtitle={t('Los {{n}} productos que más venden: el período contra el escenario.', { n: chart.length })}
            filename="simulador-base-productos"
            csv={d.products.map((p) => ({ producto: p.sku, utilidad_periodo: Math.round(p.base.profit), utilidad_escenario: Math.round(p.scenario.profit), cambio: Math.round(p.delta_profit) }))}
          >
            <ComboChart
              data={chart}
              xKey="label"
              height={300}
              series={[
                { key: 'base', label: t('Período'), type: 'bar', color: COLOR.neutral, format: money },
                { key: 'scenario', label: t('Escenario'), type: 'bar', color: COLOR.blue, format: money },
              ]}
            />
          </ChartCard>
        )}
      </div>

      {d.channels.length > 0 && <GroupTable title={t('Por canal')} rows={d.channels} name={(g) => channelLabel(g.channel ?? '')} />}
      <GroupTable title={t('Por producto')} rows={d.products} name={(g) => g.sku ?? ''} rest={d.products_rest} />
    </>
  )
}

function StatementTable({ base, scenario, delta, changed }: { base: BaseLine; scenario: BaseLine; delta: Record<string, number | null>; changed: boolean }) {
  const rows: { label: string; b: string; s: string; d: string; raw: number | null; dPct: number | null; formula: string; bold?: boolean }[] = [
    { label: t('Unidades'), b: count(base.units), s: count(scenario.units), d: `${(delta.units ?? 0) > 0 ? '+' : ''}${count(delta.units ?? 0)}`, raw: delta.units, dPct: delta.units_pct, formula: t('unidades × (1 + volumen) × (1 + precio) ^ elasticidad') },
    { label: t('Precio promedio'), b: money(base.price ?? 0), s: money(scenario.price ?? 0), d: signed((scenario.price ?? 0) - (base.price ?? 0)), raw: (scenario.price ?? 0) - (base.price ?? 0), dPct: base.price ? (scenario.price ?? 0) / base.price - 1 : null, formula: t('precio × (1 + cambio de precio)') },
    { label: t('Venta'), b: money(base.sales), s: money(scenario.sales), d: signed(delta.sales ?? 0), raw: delta.sales, dPct: delta.sales_pct, formula: t('precio × unidades'), bold: true },
    { label: t('Reembolsos'), b: money(-base.refunds), s: money(-scenario.refunds), d: signed(-(delta.refunds ?? 0)), raw: -(delta.refunds ?? 0), dPct: delta.refunds_pct, formula: t('tasa de reembolsos × venta') },
    { label: t('Comisiones y fletes'), b: money(-base.fees), s: money(-scenario.fees), d: signed(-(delta.fees ?? 0)), raw: -(delta.fees ?? 0), dPct: delta.fees_pct, formula: t('tasa de comisiones × venta') },
    { label: t('Costo de las unidades'), b: money(-base.cogs), s: money(-scenario.cogs), d: signed(-(delta.cogs ?? 0)), raw: -(delta.cogs ?? 0), dPct: delta.cogs_pct, formula: t('costo por unidad × (1 + cambio de costo) × unidades') },
    { label: t('Utilidad'), b: money(base.profit), s: money(scenario.profit), d: signed(delta.profit ?? 0), raw: delta.profit, dPct: delta.profit_pct, formula: t('venta − reembolsos − comisiones − costo'), bold: true },
    { label: t('Margen'), b: pct1(base.margin), s: pct1(scenario.margin), d: '—', raw: null, dPct: null, formula: t('utilidad ÷ venta') },
  ]
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Concepto')}</TableHead>
          <TableHead className="text-right">{t('Período')}</TableHead>
          <TableHead className="text-right">{t('Escenario')}</TableHead>
          <TableHead className="text-right">{t('Cambio')}</TableHead>
          <TableHead className="text-right">{t('Cambio %')}</TableHead>
          <TableHead>{t('Fórmula')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.label} className={r.bold ? 'font-semibold' : undefined}>
            <TableCell>{r.label}</TableCell>
            <TableCell className="text-right tabular-nums">{r.b}</TableCell>
            <TableCell className="text-right tabular-nums">{r.s}</TableCell>
            <TableCell className={`text-right tabular-nums ${changed ? tone(r.raw) : ''}`}>{r.d}</TableCell>
            <TableCell className={`text-right tabular-nums ${changed ? tone(r.dPct) : ''}`}>{chg(r.dPct)}</TableCell>
            <TableCell className="text-muted-foreground text-xs">{r.formula}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

/** Tabla precio × volumen con el cambio de la utilidad; el color va de rojo (pierde) a verde (gana) según el mayor cambio. */
function Grid({ d }: { d: BaseSimulatorResponse }) {
  const cell = (p: number, v: number): BaseGridCell | undefined => d.grid.find((c) => c.price === p && c.volume === v)
  const max = Math.max(1, ...d.grid.map((c) => Math.abs(c.delta)))
  const bg = (v: number) => (v === 0 ? undefined : `${v > 0 ? 'rgba(16,185,129,' : 'rgba(239,68,68,'}${Math.min(0.55, (Math.abs(v) / max) * 0.55).toFixed(2)})`)
  const mine = { p: d.inputs.price, v: d.inputs.volume }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Precio / Volumen')}</TableHead>
          {d.volume_grid.map((v) => (
            <TableHead key={v} className="text-right">
              {chg(v)}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {d.price_grid.map((p) => (
          <TableRow key={p}>
            <TableCell className="font-medium tabular-nums">{chg(p)}</TableCell>
            {d.volume_grid.map((v) => {
              const c = cell(p, v)
              const hit = Math.abs(p - mine.p) < 1e-9 && Math.abs(v - mine.v) < 1e-9
              return (
                <TableCell key={v} className={`text-right text-xs tabular-nums ${hit ? 'ring-primary ring-2 ring-inset' : ''}`} style={{ backgroundColor: bg(c?.delta ?? 0) }}>
                  {c ? signed(c.delta) : '—'}
                </TableCell>
              )
            })}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function GroupTable({ title, rows, name, rest = 0 }: { title: string; rows: BaseGroup[]; name: (g: BaseGroup) => string; rest?: number }) {
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <h3 className="text-sm font-semibold">{title}</h3>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Nombre')}</TableHead>
              <TableHead className="text-right">{t('Unidades')}</TableHead>
              <TableHead className="text-right">{t('Venta')}</TableHead>
              <TableHead className="text-right">{t('Utilidad del período')}</TableHead>
              <TableHead className="text-right">{t('Utilidad del escenario')}</TableHead>
              <TableHead className="text-right">{t('Cambio')}</TableHead>
              <TableHead className="text-right">{t('Margen')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((g) => (
              <TableRow key={name(g)}>
                <TableCell className="font-medium">{name(g)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(g.base.units)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(g.base.sales)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(g.base.profit)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(g.scenario.profit)}</TableCell>
                <TableCell className={`text-right tabular-nums ${tone(g.delta_profit)}`}>{signed(g.delta_profit)}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {pct1(g.base.margin)} → {pct1(g.scenario.margin)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {rest > 0 && <p className="text-muted-foreground text-[11px]">{t('y {{n}} productos más con menos venta.', { n: rest })}</p>}
      </CardContent>
    </Card>
  )
}
