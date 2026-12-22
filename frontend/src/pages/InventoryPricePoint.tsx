// Precio z y precio óptimo: cuánto se hubiera vendido a otro precio (lo ocurrido rehecho con la elasticidad del producto o
// canal) y qué precio deja más utilidad, y el mismo barrido de precios para el próximo lote con las simulaciones del simulador.
// Una vista general (mezcla de canales) y una por canal. Importado por App.tsx.
// API: GET /api/inventory-simulator/price-point, POST /price-sweep y GET /defaults (backend: inventory_simulator_pricing.py).
// Solo calcula: no guarda nada.
import { useMemo, useState } from 'react'
import { Loader2, Play } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  inventorySimulator,
  type DefaultsResponse,
  type PriceBest,
  type PriceElasticity,
  type PriceGroup,
  type PricePointResponse,
  type PriceScenario,
  type PriceSweepResponse,
} from '@/lib/inventorySimulator'
import { seasonRange, seasonYears } from '@/lib/seasonRange'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const MAX_PRICES = 6
const BLUE = COLOR.blue
const GREEN = COLOR.good
const RED = COLOR.bad

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
/** Cambio con signo: "+10 %" es 10 % más caro que el precio real. */
const chg = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const signed = (v: number, f: (n: number) => string) => `${v > 0 ? '+' : ''}${f(v)}`
const eFmt = (v: number) => v.toFixed(2)
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const tone = (v: number) => (v > 0 ? 'text-emerald-700 dark:text-emerald-400' : v < 0 ? 'text-red-700 dark:text-red-400' : '')

/** Números de un campo de texto separados por coma, punto y coma o espacio; `null` si alguno no es un número. */
function parseNumbers(text: string): number[] | null {
  const parts = text.split(/[;,\s]+/).filter(Boolean)
  const nums = parts.map(Number)
  return nums.every((n) => Number.isFinite(n)) ? nums : null
}

type Mode = 'past' | 'next'

export function InventoryPricePoint() {
  const [channel, setChannel] = useState<string | null>(null) // null = general (mezcla de canales)
  const [sku, setSku] = useState(ALL)
  const [mode, setMode] = useState<Mode>('past')

  const defs = useAsync(() => inventorySimulator.defaults(sku, channel ?? undefined), [sku, channel])
  const skus = defs.data?.skus ?? []

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Precio z y precio óptimo')}</h1>
      <Hint>
        {t('Cuánto se hubiera vendido a otro precio y cuál deja más utilidad: sobre lo que ya ocurrió (con la elasticidad de cada producto y canal) y para el próximo lote (con las simulaciones del simulador). Cada canal tiene su propia vista y hay una general que junta todos.')}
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

      <div className="flex flex-wrap items-end gap-3">
        <label className="block min-w-64 space-y-1">
          <Label>{t('Producto')}</Label>
          <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku} onChange={(e) => setSku(e.target.value)}>
            <option value={ALL}>{t('Toda la marca')}</option>
            {skus.map((s) => (
              <option key={s.sku} value={s.sku}>
                {t('{{sku}} · {{units}} u. la última temporada', { sku: s.sku, units: count(s.season_units) })}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-1" role="tablist">
          <Button role="tab" aria-selected={mode === 'past'} size="sm" variant={mode === 'past' ? 'default' : 'outline'} onClick={() => setMode('past')}>
            {t('Lo que hubiera pasado')}
          </Button>
          <Button role="tab" aria-selected={mode === 'next'} size="sm" variant={mode === 'next' ? 'default' : 'outline'} onClick={() => setMode('next')}>
            {t('Para el próximo lote')}
          </Button>
        </div>
      </div>
      <ErrorAlert message={defs.error} />

      {mode === 'past' ? <PastView channel={channel} sku={sku} /> : <NextView channel={channel} sku={sku} defs={defs.data} loading={defs.loading} />}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------- lo que hubiera pasado
type Applied = { start: string; end: string; prices: number[]; changes: number[]; elasticity?: number }
const EMPTY: Applied = { start: '', end: '', prices: [], changes: [] }

function PastView({ channel, sku }: { channel: string | null; sku: string }) {
  const [range, setRange] = useState({ start: '', end: '' }) // vacío = el último año de historia
  const [prices, setPrices] = useState('')
  const [changes, setChanges] = useState('')
  const [elasticity, setElasticity] = useState('')
  const [applied, setApplied] = useState<Applied>(EMPTY)
  const [formError, setFormError] = useState<string | null>(null)
  const single = sku !== ALL

  const res = useAsync(
    () =>
      inventorySimulator.pricePoint({
        start: applied.start || undefined,
        end: applied.end || undefined,
        sku,
        channel,
        prices: single ? applied.prices : [],
        changes: applied.changes,
        elasticity: applied.elasticity,
      }),
    [channel, sku, applied],
  )

  const submit = (r = range) => {
    const p = single ? parseNumbers(prices) : []
    const c = parseNumbers(changes)
    const e = elasticity.trim() === '' ? undefined : Number(elasticity)
    if (p === null || c === null || (e !== undefined && !(Number.isFinite(e) && e < 0))) {
      setFormError(t('Revisa los números: usa punto para los decimales y una elasticidad negativa.'))
      return
    }
    if (p.length + c.length > MAX_PRICES) {
      setFormError(t('Máximo {{n}} precios por vez.', { n: MAX_PRICES }))
      return
    }
    setFormError(null)
    setApplied({ start: r.start, end: r.end, prices: p, changes: c, elasticity: e })
  }
  const preset = (r: { start: string; end: string }) => {
    setRange(r)
    submit(r)
  }

  const d = res.data
  return (
    <>
      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Período')}</span>
            <Button variant="outline" size="sm" onClick={() => preset({ start: '', end: '' })}>
              {t('Último año')}
            </Button>
            {seasonYears().map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => preset(seasonRange(y))}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Desde')}</Label>
              <Input type="date" value={range.start} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Hasta')}</Label>
              <Input type="date" value={range.end} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Precios z ($)')}</Label>
              <Input inputMode="decimal" disabled={!single} value={single ? prices : ''} placeholder={single ? '45, 52.5' : t('Elige un producto')} onChange={(e) => setPrices(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Cambios de precio (%)')}</Label>
              <Input inputMode="decimal" value={changes} placeholder="-10, 15" onChange={(e) => setChanges(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Elasticidad (opcional)')}</Label>
              <Input inputMode="decimal" value={elasticity} placeholder={t('medida con el historial')} onChange={(e) => setElasticity(e.target.value)} />
            </label>
            <div className="flex items-end">
              <Button disabled={res.loading} onClick={() => submit()}>
                {res.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
                {t('Calcular')}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">
            {t('Sin precios ni cambios se prueban -20 %, -10 %, +10 % y +20 %. Un precio z fijo solo se puede con un producto; los cambios en % aplican sobre el precio real de cada día.')}
          </p>
          {formError && <ErrorAlert message={formError} />}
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
      {d && <PastResults d={d} />}
    </>
  )
}

function elasticityText(e: PriceElasticity): string {
  const x = { e: eFmt(e.value), lo: eFmt(e.low), hi: eFmt(e.high) }
  const base =
    e.source === 'own'
      ? t('Elasticidad medida con el historial de este alcance: {{e}} (rango {{lo}} a {{hi}}).', x)
      : e.source === 'blend'
        ? t('Elasticidad medida y mezclada con la típica porque el historial varía poco de precio: {{e}} (rango {{lo}} a {{hi}}).', x)
        : e.source === 'manual'
          ? t('Elasticidad fijada por ti: {{e}} (rango {{lo}} a {{hi}}).', x)
          : t('El historial no trae variación de precio suficiente para medirla: se usa la elasticidad típica ({{e}}, rango {{lo}} a {{hi}}). Toma los resultados como una guía, no como una predicción.', x)
  return e.level === 'family' && e.source !== 'manual' && e.source !== 'typical' ? `${base} ${t('Se usó la de toda la marca porque este producto no tiene datos suficientes.')}` : base
}

function bestText(b: PriceBest, observed: { low: number; high: number }, elasticityValue: number): string {
  const price = b.price == null ? '—' : money(b.price)
  if (b.plain) return t('Cambiar el precio casi no mueve la utilidad: el precio real ya está cerca de lo mejor.')
  if (b.at_edge) {
    const beyond = b.change > observed.high || b.change < observed.low
    const key =
      b.change > 0
        ? t('La utilidad sigue subiendo hasta el borde de la curva ({{n}}, precio promedio {{price}}): con esta elasticidad no hay un precio máximo dentro del rango.', { n: chg(b.change), price })
        : t('La utilidad sigue subiendo al bajar el precio hasta el borde de la curva ({{n}}, precio promedio {{price}}): con esta elasticidad no hay un precio máximo dentro del rango.', { n: chg(b.change), price })
    const far = beyond ? ` ${t('Además es un precio que el historial no ha visto: es una extrapolación.')}` : ''
    const inelastic = elasticityValue > -1 ? ` ${t('Con un producto poco sensible al precio, subirlo casi no baja las unidades; la prueba real es subir poco a poco y medir.')}` : ''
    return `${key}${far}${inelastic}`
  }
  return t('El precio que más utilidad deja es {{price}} ({{n}} contra el precio real): {{units}} unidades y {{profit}} de utilidad, {{gain}} más que lo real.', {
    price,
    n: chg(b.change),
    units: count(Math.round(b.units)),
    profit: money(b.profit),
    gain: money(b.d_profit),
  })
}

function scenarioLabel(s: PriceScenario) {
  return s.kind === 'price' ? t('Precio {{p}}', { p: money(s.value) }) : t('Precio {{n}} contra el real', { n: chg(s.value) })
}

function PastResults({ d }: { d: PricePointResponse }) {
  const a = d.actual
  const best = d.best.profit
  const detail = d.params.sku === ALL
  const sens = d.best.sensitivity
  const curve = useMemo(
    () =>
      d.curve.map((c) => ({
        label: chg(c.change),
        profit: Math.round(c.profit),
        low: Math.round(c.profit_range[0]),
        high: Math.round(c.profit_range[1]),
        units: Math.round(c.units),
      })),
    [d.curve],
  )
  return (
    <>
      <Callout tone={d.elasticity.source === 'typical' ? 'warning' : 'info'}>{elasticityText(d.elasticity)}</Callout>
      {d.params.end_effective < d.params.end && <Callout>{t('El historial de esta vista llega al {{date}}: el período se recortó hasta ahí.', { date: day(d.params.end_effective) })}</Callout>}
      <Callout tone="info">{bestText(best, d.observed, d.elasticity.value)}</Callout>
      {sens.strong !== sens.weak && (
        <Hint>{t('Con una elasticidad más fuerte el mejor cambio sería {{a}} y con una más débil {{b}}: cuanto más se parezcan, más confiable es el óptimo.', { a: chg(sens.strong), b: chg(sens.weak) })}</Hint>
      )}
      {d.cogs_missing_share > 0.05 && <Callout tone="warning">{t('{{n}} de la venta es de productos sin costo cargado: su utilidad sale inflada.', { n: pct0(d.cogs_missing_share) })}</Callout>}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <Kpi title={t('Utilidad real del período')} value={money(a.profit)} hint={t('{{n}} de margen, antes de anuncios y fletes', { n: pct0(a.margin) })} />
        <Kpi title={t('Precio promedio real')} value={money(a.avg_price)} hint={t('{{units}} unidades', { units: count(Math.round(a.units)) })} />
        <Kpi
          title={best.at_edge ? t('Mejor precio de la curva') : t('Precio que más utilidad deja')}
          value={best.price == null ? '—' : money(best.price)}
          hint={t('{{n}} contra el precio real', { n: chg(best.change) })}
        />
        <Kpi title={t('Utilidad extra con ese precio')} value={signed(best.d_profit, money)} tone={best.d_profit > 0 ? 'good' : best.d_profit < 0 ? 'bad' : undefined} hint={t('{{units}} unidades', { units: signed(Math.round(best.units - a.units), count) })} />
        <Kpi title={t('Precio que más venta deja')} value={d.best.sales.price == null ? '—' : money(d.best.sales.price)} hint={t('{{n}} contra el precio real', { n: chg(d.best.sales.change) })} />
        <Kpi title={t('Precios ya vistos en el historial')} value={`${chg(d.observed.low)} / ${chg(d.observed.high)}`} hint={t('fuera de ahí es extrapolar')} />
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Cuánto hubiera vendido a cada precio')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Escenario')}</TableHead>
                <TableHead className="text-right">{t('Precio promedio')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Unidades contra lo real')}</TableHead>
                <TableHead className="text-right">{t('Venta')}</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Utilidad contra lo real')}</TableHead>
                <TableHead className="text-right">{t('Rango de la utilidad')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow className="bg-slate-50 dark:bg-slate-900/50">
                <TableCell className="font-medium">{t('Lo real')}</TableCell>
                <TableCell className="text-right tabular-nums">{money(a.avg_price)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(Math.round(a.units))}</TableCell>
                <TableCell />
                <TableCell className="text-right tabular-nums">{money(a.sales)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(a.profit)}</TableCell>
                <TableCell />
                <TableCell />
              </TableRow>
              {d.scenarios.map((s, i) => (
                <TableRow key={i}>
                  <TableCell className="font-medium">
                    {scenarioLabel(s)}
                    {s.extrapolated && <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950 dark:text-amber-300">{t('fuera de lo visto')}</span>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{s.price == null ? '—' : money(s.price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(s.units))}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(s.d_units)}`}>{signed(Math.round(s.d_units), count)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(s.sales)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(s.profit)}</TableCell>
                  <TableCell className={`text-right font-medium tabular-nums ${tone(s.d_profit)}`}>{signed(s.d_profit, money)}</TableCell>
                  <TableCell className="text-muted-foreground text-right text-xs tabular-nums">{`${money(s.range.profit[0])} / ${money(s.range.profit[1])}`}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('Reembolsos y comisiones siguen a la venta y el costo a las unidades. No incluye anuncios ni fletes. El rango usa una elasticidad más fuerte y una más débil que la central.')}</p>
        </CardContent>
      </Card>

      <ChartCard
        title={t('Curva de precios')}
        subtitle={t('Utilidad del período si todos los precios hubieran sido distintos (de -40 % a +40 %); las líneas finas son el rango por la incertidumbre de la elasticidad. Barras: unidades.')}
        filename="precio-curva"
        csv={d.curve.map((c) => ({ cambio: c.change, precio_promedio: c.price == null ? '' : Number(c.price.toFixed(2)), unidades: Math.round(c.units), venta: Math.round(c.sales), utilidad: Math.round(c.profit), utilidad_min: Math.round(c.profit_range[0]), utilidad_max: Math.round(c.profit_range[1]) }))}
      >
        <ComboChart
          data={curve}
          xKey="label"
          height={320}
          series={[
            { key: 'units', label: t('Unidades'), type: 'bar', axis: 'right', color: BLUE, format: count },
            { key: 'profit', label: t('Utilidad'), type: 'line', color: GREEN, format: money },
            { key: 'low', label: t('Utilidad (elasticidad más fuerte)'), type: 'line', color: '#94a3b8', format: money },
            { key: 'high', label: t('Utilidad (elasticidad más débil)'), type: 'line', color: '#cbd5e1', format: money },
          ]}
        />
      </ChartCard>

      {d.channels.length > 0 && <GroupTable title={t('Qué le conviene a cada canal')} first={t('Canal')} rows={d.channels} label={(n) => channelLabel(n)} />}
      {detail && d.skus.length > 0 && <GroupTable title={t('Qué le conviene a cada producto')} first={t('Producto')} rows={d.skus} label={(n) => n} />}
    </>
  )
}

function GroupTable({ title, first, rows, label }: { title: string; first: string; rows: PriceGroup[]; label: (n: string) => string }) {
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <h3 className="text-sm font-semibold">{title}</h3>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{first}</TableHead>
              <TableHead className="text-right">{t('Unidades')}</TableHead>
              <TableHead className="text-right">{t('Precio promedio')}</TableHead>
              <TableHead className="text-right">{t('Utilidad real')}</TableHead>
              <TableHead className="text-right">{t('Mejor cambio de precio')}</TableHead>
              <TableHead className="text-right">{t('Utilidad extra')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((g) => (
              <TableRow key={g.name}>
                <TableCell className="font-medium">{label(g.name)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(Math.round(g.units))}</TableCell>
                <TableCell className="text-right tabular-nums">{money(g.avg_price)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(g.profit)}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {g.best.plain ? t('dejarlo igual') : chg(g.best.change)}
                  {g.best.at_edge && !g.best.plain && <span className="text-muted-foreground ml-1 text-[10px]">{t('(borde)')}</span>}
                </TableCell>
                <TableCell className={`text-right tabular-nums ${tone(g.best.d_profit)}`}>{signed(g.best.d_profit, money)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-muted-foreground text-[11px]">{t('Cada fila usa la misma elasticidad que el total; «(borde)» es que la utilidad seguía subiendo al llegar al límite de la curva, así que no es un máximo.')}</p>
      </CardContent>
    </Card>
  )
}

// ---------------------------------------------------------------------------------------------- para el próximo lote
function NextView({ channel, sku, defs, loading }: { channel: string | null; sku: string; defs: DefaultsResponse | null; loading: boolean }) {
  const [units, setUnits] = useState('')
  const [start, setStart] = useState('')
  const [deadline, setDeadline] = useState('')
  const [cost, setCost] = useState('')
  const [ads, setAds] = useState('')
  const [prices, setPrices] = useState('')
  const [run, setRun] = useState<{ data: PriceSweepResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const cal = defs && defs.calibration.scope === sku && (defs.channel ?? null) === channel ? defs.defaults : null

  const num = (s: string): number | undefined => {
    const v = s.trim() === '' ? NaN : Number(s)
    return Number.isFinite(v) && v >= 0 ? v : undefined
  }

  const go = async () => {
    const lot = num(units) ?? cal?.units
    const z = parseNumbers(prices)
    if (!lot || lot < 1) return setRun({ data: null, loading: false, error: t('El lote necesita al menos 1 unidad.') })
    if (z === null || z.length > MAX_PRICES || z.some((n) => n <= 0)) return setRun({ data: null, loading: false, error: t('Revisa los precios z: números positivos separados por comas, hasta {{n}}.', { n: MAX_PRICES }) })
    setRun({ data: null, loading: true, error: null })
    try {
      const data = await inventorySimulator.priceSweep({
        sku,
        channel: channel ?? undefined,
        units: Math.round(lot),
        start: start || undefined,
        deadline: deadline || undefined,
        unit_cost: num(cost),
        ads_budget: num(ads),
        prices: z,
      })
      setRun({ data, loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <>
      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Unidades a traer')}</Label>
              <Input inputMode="numeric" value={units} placeholder={cal ? String(cal.units) : ''} onChange={(e) => setUnits(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Inicio de venta')}</Label>
              <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Fecha límite para agotar')}</Label>
              <Input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Costo por unidad ($)')}</Label>
              <Input inputMode="decimal" value={cost} placeholder={cal ? String(cal.unit_cost) : ''} onChange={(e) => setCost(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Presupuesto de anuncios ($)')}</Label>
              <Input inputMode="decimal" value={ads} placeholder={cal ? String(Math.round(cal.ads_budget)) : ''} onChange={(e) => setAds(e.target.value)} />
            </label>
            <label className="col-span-2 block space-y-1">
              <Label>{t('Precios z a probar ($)')}</Label>
              <Input inputMode="decimal" value={prices} placeholder="45, 60" onChange={(e) => setPrices(e.target.value)} />
            </label>
            <div className="flex items-end">
              <Button disabled={run.loading || loading} onClick={go}>
                {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
                {run.loading ? t('Calculando…') : t('Barrer precios')}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">
            {t('Lote, anuncios y costos quedan fijos y solo cambia el precio: de 0.6× a 1.5× el precio calibrado, más los precios z que escribas. Los campos vacíos usan el valor calibrado con tu historial (el gris).')}
          </p>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>
      {!run.data && !run.loading && !run.error && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Ajusta el lote y pulsa Barrer precios.')}</CardContent>
        </Card>
      )}
      {run.data && <NextResults d={run.data} />}
    </>
  )
}

function NextResults({ d }: { d: PriceSweepResponse }) {
  const pts = d.points
  const best = pts[d.best.profit_mean]
  const safe = pts[d.best.profit_p10]
  const ref = pts[d.reference]
  const last = pts.length - 1
  const chart = useMemo(() => pts.map((p) => ({ label: money(p.price), sold: Math.round(p.units_sold), mean: Math.round(p.profit.mean), p10: Math.round(p.profit.p10) })), [pts])
  const mult = (p: { mult: number }) => `${p.mult.toFixed(2)}×`

  return (
    <>
      <Callout tone="info">
        {d.best.profit_mean === d.reference
          ? t('El precio actual ({{price}}) ya es el que más utilidad promedio deja entre los probados.', { price: money(ref.price) })
          : d.best.clear
            ? t('El precio que más utilidad promedio deja es {{price}} ({{m}} el actual): {{gain}} más que a {{ref}}, una diferencia clara (mayor a dos errores estándar).', { price: money(best.price), m: mult(best), gain: money(d.best.gain), ref: money(ref.price) })
            : t('El precio que más utilidad promedio deja es {{price}} ({{m}} el actual), {{gain}} más que a {{ref}}, pero la diferencia no es clara: está dentro del ruido de las simulaciones.', { price: money(best.price), m: mult(best), gain: money(d.best.gain), ref: money(ref.price) })}
      </Callout>
      {d.best.profit_p10 !== d.best.profit_mean && (
        <Callout tone="info">{t('En el escenario malo (10 % peor) el mejor precio es {{price}}, con una utilidad de {{profit}}: el precio que más deja en promedio no es el más seguro.', { price: money(safe.price), profit: money(safe.profit.p10) })}</Callout>
      )}
      {d.best.at_edge && (
        <Callout tone="warning">
          {d.best.profit_mean === last
            ? t('La mejor utilidad está en el precio más alto de la rejilla: el óptimo puede estar más arriba. Agrega un precio z mayor para probarlo; ojo, cuanto más lejos del historial, menos confiable.')
            : t('La mejor utilidad está en el precio más bajo de la rejilla: el óptimo puede estar más abajo. Agrega un precio z menor para probarlo.')}
        </Callout>
      )}
      <Hint>{t('Elasticidad de precio usada: {{e}} ({{src}}).', { e: eFmt(d.params.elasticity.value), src: d.params.elasticity.source === 'typical' ? t('la típica, el historial no alcanza para medirla') : d.params.elasticity.source === 'blend' ? t('mezcla de la medida y la típica') : t('medida con el historial') })}</Hint>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <Kpi title={t('Mejor precio (utilidad promedio)')} value={money(best.price)} hint={t('{{n}} de utilidad', { n: money(best.profit.mean) })} />
        <Kpi title={t('Mejor precio (escenario malo)')} value={money(safe.price)} hint={t('{{n}} de utilidad', { n: money(safe.profit.p10) })} />
        <Kpi title={t('Precio que más vende')} value={money(pts[d.best.units_sold].price)} hint={t('{{n}} unidades', { n: count(Math.round(pts[d.best.units_sold].units_sold)) })} />
        <Kpi title={t('Precio actual')} value={money(ref.price)} hint={t('{{n}} de utilidad', { n: money(ref.profit.mean) })} />
        <Kpi title={t('Lote')} value={count(d.params.units)} hint={t('{{n}} de capital', { n: money(ref.capital) })} />
        <Kpi title={t('Ganancia del mejor precio')} value={signed(d.best.gain, money)} tone={d.best.gain > 0 ? 'good' : undefined} hint={d.best.clear ? t('diferencia clara') : t('dentro del ruido')} />
      </div>

      <ChartCard
        title={t('Utilidad y ventas por precio')}
        subtitle={t('Utilidad promedio y del escenario malo del lote a cada precio (eje izquierdo) y unidades vendidas (barras, eje derecho).')}
        filename="precio-barrido"
        csv={pts.map((p) => ({ precio: Number(p.price.toFixed(2)), contra_actual: Number(p.mult.toFixed(3)), unidades_vendidas: Math.round(p.units_sold), demanda: Math.round(p.demand), utilidad_promedio: Math.round(p.profit.mean), utilidad_p10: Math.round(p.profit.p10), prob_perder: p.p_loss }))}
      >
        <ComboChart
          data={chart}
          xKey="label"
          height={320}
          series={[
            { key: 'sold', label: t('Unidades vendidas'), type: 'bar', axis: 'right', color: BLUE, format: count },
            { key: 'mean', label: t('Utilidad promedio'), type: 'line', color: GREEN, format: money },
            { key: 'p10', label: t('Utilidad en el escenario malo'), type: 'line', color: RED, format: money },
          ]}
        />
      </ChartCard>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Cuánto vendería a cada precio')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Precio')}</TableHead>
                <TableHead className="text-right">{t('Contra el actual')}</TableHead>
                <TableHead className="text-right">{t('Unidades vendidas')}</TableHead>
                <TableHead className="text-right">{t('Demanda')}</TableHead>
                <TableHead className="text-right">{t('Sobrantes')}</TableHead>
                <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                <TableHead className="text-right">{t('Escenario malo')}</TableHead>
                <TableHead className="text-right">{t('Prob. de perder')}</TableHead>
                <TableHead className="text-right">{t('Prob. de agotar a tiempo')}</TableHead>
                <TableHead className="text-right">{t('Retorno')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {pts.map((p, i) => (
                <TableRow key={p.price} className={i === d.best.profit_mean ? 'bg-emerald-50 dark:bg-emerald-950/30' : undefined}>
                  <TableCell className="font-medium whitespace-nowrap">
                    {money(p.price)}
                    {i === d.reference && <span className="ml-2 rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 dark:bg-slate-700 dark:text-slate-200">{t('actual')}</span>}
                    {p.custom && i !== d.reference && <span className="ml-2 rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-800 dark:bg-blue-950 dark:text-blue-300">{t('tu precio')}</span>}
                    {i === d.best.profit_mean && <span className="ml-2 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">{t('mejor utilidad')}</span>}
                    {i === d.best.profit_p10 && i !== d.best.profit_mean && <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:bg-amber-950 dark:text-amber-300">{t('más seguro')}</span>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{mult(p)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(p.units_sold))}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(p.demand))}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(p.leftover))}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(p.profit.mean)}`}>{money(p.profit.mean)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(p.profit.p10)}`}>{money(p.profit.p10)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(p.p_loss)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(p.p_sold_deadline)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(p.roi)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('Unidades vendidas es lo que el lote alcanza a vender; demanda es lo que el mercado hubiera comprado sin tope de lote. A precios bajos la demanda supera al lote y se agota antes.')}</p>
        </CardContent>
      </Card>
    </>
  )
}
