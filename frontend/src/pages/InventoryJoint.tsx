// Punto óptimo conjunto: la mejor combinación de precio, gasto en anuncios y lote a la vez, con el criterio y los topes que se
// elijan, contra el plan actual; cómo cambia la utilidad moviendo una sola palanca desde el mejor punto, los mapas de calor
// precio x lote y anuncios x lote, las mejores combinaciones y la frontera entre utilidad esperada y escenario malo. Una vista
// general (mezcla de canales) y una por canal. Importado por App.tsx. API: POST /api/inventory-simulator/optimal-point y
// GET /defaults (backend: inventory_simulator_joint.py). Solo calcula: no guarda nada.
import { useMemo, useState } from 'react'
import { Loader2, Play } from 'lucide-react'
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
import { inventorySimulator, type JointHeat, type JointObjective, type JointVersus, type OptimalPointBody, type OptimalPointResponse } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const PRICE_RANGE: [number, number] = [0.7, 1.5] // lo que prueba la rejilla (el servidor la fija)
const ADS_MAX = 3
const LOT_RANGE: [number, number] = [0.25, 2.5]

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const factor = (f: number) => `${f.toFixed(2)}×`
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '-' : ''}${money(Math.abs(v))}`
const tone = (v: number) => (v > 0 ? 'text-emerald-700 dark:text-emerald-400' : v < 0 ? 'text-red-700 dark:text-red-400' : '')
const day = (iso: string | null) => (iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—')

const objectiveName = (o: JointObjective) => (o === 'mean' ? t('Utilidad promedio') : o === 'p10' ? t('Escenario malo (10 %)') : t('Retorno sobre el capital'))

export function InventoryJoint({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const [channel, setChannel] = useState<string | null>(null) // null = general (mezcla de canales)
  const [sku, setSku] = useState(ALL)
  const [units, setUnits] = useState('')
  const [start, setStart] = useState('')
  const [deadline, setDeadline] = useState('')
  const [cost, setCost] = useState('')
  const [price, setPrice] = useState('')
  const [ads, setAds] = useState('')
  const [objective, setObjective] = useState<JointObjective>('mean')
  const [maxLoss, setMaxLoss] = useState('')
  const [minDeadline, setMinDeadline] = useState('')
  const [maxCapital, setMaxCapital] = useState('')
  const [run, setRun] = useState<{ data: OptimalPointResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const [ran, setRan] = useState<OptimalPointBody | null>(null) // lo que se mandó en la última corrida: lo que se guarda como escenario

  const defs = useAsync(() => inventorySimulator.defaults(sku, channel ?? undefined), [sku, channel])
  const skus = defs.data?.skus ?? []
  const cal = defs.data && defs.data.calibration.scope === sku && (defs.data.channel ?? null) === channel ? defs.data.defaults : null

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
    setRun({ data: null, loading: false, error: null })
    setRan(null)
  }
  const num = (s: string): number | undefined => {
    const v = s.trim() === '' ? NaN : Number(s)
    return Number.isFinite(v) && v >= 0 ? v : undefined
  }

  const go = async () => {
    const lot = num(units) ?? cal?.units
    if (!lot || lot < 1) return setRun({ data: null, loading: false, error: t('El lote necesita al menos 1 unidad.') })
    const loss = num(maxLoss)
    const dead = num(minDeadline)
    if ((loss !== undefined && loss > 100) || (dead !== undefined && dead > 100)) return setRun({ data: null, loading: false, error: t('Las probabilidades van de 0 a 100 %.') })
    const cap = num(maxCapital)
    setRun({ data: null, loading: true, error: null })
    setRan(null)
    try {
      const body: OptimalPointBody = {
        sku,
        channel: channel ?? undefined,
        units: Math.round(lot),
        start: start || undefined,
        deadline: deadline || undefined,
        unit_cost: num(cost),
        price: num(price),
        ads_budget: num(ads),
        objective,
        max_p_loss: loss === undefined ? undefined : loss / 100,
        min_p_deadline: dead === undefined ? undefined : dead / 100,
        max_capital: cap && cap > 0 ? cap : undefined,
      }
      const data = await inventorySimulator.optimalPoint(body)
      setRun({ data, loading: false, error: null })
      setRan(body)
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Punto óptimo conjunto')}</h1>
      <Hint>
        {t('La mejor combinación de precio, gasto en anuncios y lote a la vez, probada con las simulaciones del simulador, con el criterio y los topes que elijas. Cada canal tiene su propia vista y hay una general con la mezcla de canales.')}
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
        <CardContent className="space-y-4 pt-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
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
              <Label>{t('Lote de referencia (unidades)')}</Label>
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
              <Label>{t('Precio actual ($)')}</Label>
              <Input inputMode="decimal" value={price} placeholder={cal ? cal.price.toFixed(2) : ''} onChange={(e) => setPrice(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Presupuesto de anuncios ($)')}</Label>
              <Input inputMode="decimal" value={ads} placeholder={cal ? String(Math.round(cal.ads_budget)) : ''} onChange={(e) => setAds(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Costo por unidad ($)')}</Label>
              <Input inputMode="decimal" value={cost} placeholder={cal ? cal.unit_cost.toFixed(2) : ''} onChange={(e) => setCost(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Criterio')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={objective} onChange={(e) => setObjective(e.target.value as JointObjective)}>
                {(['mean', 'p10', 'roi'] as const).map((o) => (
                  <option key={o} value={o}>
                    {objectiveName(o)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <Label>{t('Pérdida máxima (% de simulaciones)')}</Label>
              <Input inputMode="decimal" value={maxLoss} placeholder="100" onChange={(e) => setMaxLoss(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Agotarse a tiempo, mínimo (%)')}</Label>
              <Input inputMode="decimal" value={minDeadline} placeholder="0" onChange={(e) => setMinDeadline(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Capital máximo ($)')}</Label>
              <Input inputMode="decimal" value={maxCapital} placeholder={t('sin tope')} onChange={(e) => setMaxCapital(e.target.value)} />
            </label>
            <div className="flex items-end">
              <Button disabled={run.loading || defs.loading} onClick={go}>
                {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
                {run.loading ? t('Calculando…') : t('Buscar el punto óptimo')}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">
            {t('Prueba precios de 0.7× a 1.5× el actual, anuncios de 0× a 3× y lotes de 0.25× a 2.5× el de referencia. Los campos vacíos usan el valor calibrado con tu historial (el gris). Puede tardar unos segundos.')}
          </p>
          <ErrorAlert message={run.error} />
          <ErrorAlert message={defs.error} />
        </CardContent>
      </Card>

      {!run.data && !run.loading && !run.error && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Ajusta el plan y pulsa Buscar el punto óptimo.')}</CardContent>
        </Card>
      )}
      {run.data && <SaveGoalScenario tool="optimal" params={ran} onNavigate={onNavigate} />}
      {run.data && <Results d={run.data} />}
    </div>
  )
}

function Results({ d }: { d: OptimalPointResponse }) {
  const { best, current: cur, params: p } = d
  const priceChart = useMemo(() => d.slices.price.map((c) => ({ label: factor(c.price_factor), mean: Math.round(c.profit_mean), p10: Math.round(c.profit_p10) })), [d.slices.price])
  const adsChart = useMemo(() => d.slices.ads.map((c) => ({ label: factor(c.ads_factor), mean: Math.round(c.profit_mean), p10: Math.round(c.profit_p10) })), [d.slices.ads])
  const lotChart = useMemo(() => d.slices.lot.map((c) => ({ label: count(c.units), mean: Math.round(c.profit_mean), p10: Math.round(c.profit_p10) })), [d.slices.lot])
  const series = [
    { key: 'mean', label: t('Utilidad promedio'), type: 'bar' as const, color: COLOR.good, format: money },
    { key: 'p10', label: t('Escenario malo'), type: 'line' as const, color: '#b91c1c', format: money },
  ]
  const noAds = d.notes.includes('no_ads_lever')

  return (
    <>
      <Callout tone={d.edges.price || d.edges.ads || d.edges.lot ? 'warning' : 'info'}>
        {t('La mejor combinación ({{o}}) es precio {{price}} ({{pf}} el actual), anuncios {{ads}} ({{af}}) y un lote de {{units}} unidades: utilidad promedio {{a}} contra {{b}} del plan actual.', {
          o: objectiveName(d.objective),
          price: money(best.price),
          pf: factor(best.price_factor),
          ads: money(best.ads_budget),
          af: factor(best.ads_factor),
          units: count(best.units),
          a: money(best.profit_mean),
          b: money(cur.profit_mean),
        })}{' '}
        {d.gain_mean <= 0
          ? t('El plan actual ya es el mejor de los probados.')
          : d.clear
            ? t('La ganancia es clara: pasa de dos errores estándar de las simulaciones.')
            : t('La ganancia no es clara: cae dentro del ruido de las simulaciones.')}
      </Callout>
      {d.edges.price && <Callout tone="warning">{t('El mejor precio queda en el borde de lo probado (de {{a}} a {{b}}): es el límite de la rejilla, no un máximo. La utilidad seguía subiendo o la demanda responde poco al precio; no lo tomes como un precio seguro.', { a: factor(PRICE_RANGE[0]), b: factor(PRICE_RANGE[1]) })}</Callout>}
      {d.edges.ads && <Callout tone="warning">{t('Los anuncios quedan en el borde de lo probado (hasta {{n}}): es el límite de la rejilla, no un máximo.', { n: factor(ADS_MAX) })}</Callout>}
      {d.edges.lot && <Callout tone="warning">{t('El lote queda en el borde de lo probado (de {{a}} a {{b}} el de referencia): es el límite de la rejilla, no un máximo.', { a: factor(LOT_RANGE[0]), b: factor(LOT_RANGE[1]) })}</Callout>}
      {noAds && <Callout>{t('Este plan no tiene presupuesto de anuncios: la palanca de anuncios queda fija. Escribe un presupuesto para probarla.')}</Callout>}
      {d.notes.includes('none_feasible') && <Callout tone="warning">{t('Ninguna combinación cumple los topes que pusiste: se muestra la mejor sin cumplirlos.')}</Callout>}
      <Callout tone="info">
        {t('Se simula con la elasticidad al precio ({{e}}) y a los anuncios ({{b}}) calibradas con tu historial: si son débiles, el óptimo tiende al borde. Son {{n}} simulaciones por combinación y {{runs}} combinaciones de precio y anuncios, cada una con todos los lotes.', { e: p.price_elasticity.toFixed(2), b: p.ads_beta.toFixed(2), n: p.n_sims, runs: d.n_runs })}
      </Callout>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Precio')} value={money(best.price)} hint={t('{{pf}} el actual ({{p}})', { pf: factor(best.price_factor), p: money(cur.price) })} />
        <Kpi title={t('Anuncios')} value={money(best.ads_budget)} hint={t('{{af}} el actual ({{p}})', { af: factor(best.ads_factor), p: money(cur.ads_budget) })} />
        <Kpi title={t('Lote')} value={count(best.units)} hint={t('actual {{n}}', { n: count(cur.units) })} />
        <Kpi title={t('Utilidad promedio')} value={money(best.profit_mean)} hint={t('{{n}} contra el plan actual', { n: signed(d.gain_mean) })} tone={d.gain_mean > 0 ? 'good' : undefined} />
        <Kpi title={t('Escenario malo (10 %)')} value={money(best.profit_p10)} hint={t('{{n}} contra el plan actual', { n: signed(d.gain_p10) })} tone={d.gain_p10 < 0 ? 'bad' : undefined} />
        <Kpi title={t('Retorno sobre el capital')} value={pct0(best.roi)} hint={t('capital {{n}}', { n: money(best.capital) })} />
        <Kpi title={t('Probabilidad de perder')} value={pct0(best.p_loss)} hint={t('actual {{n}}', { n: pct0(cur.p_loss) })} tone={best.p_loss > cur.p_loss + 0.05 ? 'bad' : undefined} />
        <Kpi title={t('Agotarse a tiempo')} value={pct0(best.p_sold_deadline)} hint={t('mediana: {{d}}', { d: day(best.sellout_p50) })} />
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Según el criterio')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Criterio')}</TableHead>
                <TableHead className="text-right">{t('Precio')}</TableHead>
                <TableHead className="text-right">{t('Anuncios')}</TableHead>
                <TableHead className="text-right">{t('Lote')}</TableHead>
                <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                <TableHead className="text-right">{t('Escenario malo')}</TableHead>
                <TableHead className="text-right">{t('Retorno')}</TableHead>
                <TableHead className="text-right">{t('Capital')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(['mean', 'p10', 'roi'] as const).map((o) => {
                const c = d.alternatives[o]
                return c ? (
                  <TableRow key={o} className={o === d.objective ? 'bg-emerald-50 dark:bg-emerald-950/30' : undefined}>
                    <TableCell className="font-medium">{objectiveName(o)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.price)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.ads_budget)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(c.units)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.profit_mean)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.profit_p10)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(c.roi)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.capital)}</TableCell>
                  </TableRow>
                ) : null
              })}
              <TableRow className="text-muted-foreground">
                <TableCell>{t('Plan actual')}</TableCell>
                <TableCell className="text-right tabular-nums">{money(cur.price)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(cur.ads_budget)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(cur.units)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(cur.profit_mean)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(cur.profit_p10)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct0(cur.roi)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(cur.capital)}</TableCell>
              </TableRow>
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('Cada fila es la mejor combinación que cumple tus topes según ese criterio: si no coinciden, ganar más en promedio cuesta más riesgo.')}</p>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard title={t('Mover solo el precio')} subtitle={t('Con los anuncios y el lote del mejor punto.')} filename="optimo-precio" csv={d.slices.price.map((c) => ({ precio: c.price.toFixed(2), utilidad_promedio: Math.round(c.profit_mean), escenario_malo: Math.round(c.profit_p10) }))}>
          <ComboChart data={priceChart} xKey="label" height={240} series={series} />
        </ChartCard>
        <ChartCard title={t('Mover solo los anuncios')} subtitle={t('Con el precio y el lote del mejor punto.')} filename="optimo-anuncios" csv={d.slices.ads.map((c) => ({ anuncios: Math.round(c.ads_budget), utilidad_promedio: Math.round(c.profit_mean), escenario_malo: Math.round(c.profit_p10) }))}>
          <ComboChart data={adsChart} xKey="label" height={240} series={series} />
        </ChartCard>
        <ChartCard title={t('Mover solo el lote')} subtitle={t('Con el precio y los anuncios del mejor punto.')} filename="optimo-lote" csv={d.slices.lot.map((c) => ({ lote: c.units, utilidad_promedio: Math.round(c.profit_mean), escenario_malo: Math.round(c.profit_p10) }))}>
          <ComboChart data={lotChart} xKey="label" height={240} series={series} />
        </ChartCard>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <HeatCard title={t('Precio por lote')} subtitle={t('Con los anuncios del mejor punto. Más verde, mejor según el criterio.')} heat={d.heat.price_lot} bestRow={best.price_factor} bestLot={best.units} />
        <HeatCard title={t('Anuncios por lote')} subtitle={t('Con el precio del mejor punto. Más verde, mejor según el criterio.')} heat={d.heat.ads_lot} bestRow={best.ads_factor} bestLot={best.units} />
      </div>

      <VersusTable title={t('Las mejores combinaciones')} rows={d.top} note={t('Ordenadas por el criterio; «claro» es que la diferencia con el plan actual pasa de dos errores estándar.')} />
      <VersusTable title={t('Frontera: utilidad esperada contra escenario malo')} rows={d.frontier} note={t('Combinaciones que ninguna otra supera a la vez en utilidad promedio y en escenario malo: subir una cuesta bajar la otra.')} />
    </>
  )
}

function HeatCard({ title, subtitle, heat, bestRow, bestLot }: { title: string; subtitle: string; heat: JointHeat; bestRow: number; bestLot: number }) {
  const scores = heat.cells.flat().filter((c) => c.feasible).map((c) => c.score)
  const lo = scores.length ? Math.min(...scores) : 0
  const hi = scores.length ? Math.max(...scores) : 0
  const shade = (score: number) => {
    const x = hi > lo ? (score - lo) / (hi - lo) : 1
    return `rgba(5, 150, 105, ${(0.08 + 0.7 * x).toFixed(2)})`
  }
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <div>
          <h3 className="text-sm font-semibold">{title}</h3>
          <p className="text-muted-foreground text-[11px]">{subtitle}</p>
        </div>
        <table className="w-full border-separate border-spacing-0.5 text-[10px]">
          <thead>
            <tr>
              <th />
              {heat.lots.map((l) => (
                <th key={l} className="text-muted-foreground font-normal">
                  {count(l)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {heat.rows.map((r, i) => (
              <tr key={r}>
                <td className="text-muted-foreground pr-1 text-right">{factor(r)}</td>
                {heat.cells[i].map((c, j) => {
                  const isBest = Math.abs(r - bestRow) < 1e-6 && heat.lots[j] === bestLot
                  return (
                    <td
                      key={heat.lots[j]}
                      title={`${money(c.profit_mean)} · ${t('Escenario malo')} ${money(c.profit_p10)}${c.feasible ? '' : ` · ${t('no cumple los topes')}`}`}
                      className={`h-6 rounded-sm text-center tabular-nums ${isBest ? 'ring-2 ring-slate-800 dark:ring-slate-200' : ''} ${c.feasible ? '' : 'bg-slate-200 text-slate-400 dark:bg-slate-800'}`}
                      style={c.feasible ? { background: shade(c.score) } : undefined}
                    >
                      {c.feasible ? `${Math.round(c.profit_mean / 1000)}k` : ''}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-muted-foreground text-[11px]">{t('Cada celda es la utilidad promedio en miles de dólares; gris, no cumple tus topes; el cuadro marcado es el mejor punto.')}</p>
      </CardContent>
    </Card>
  )
}

function VersusTable({ title, rows, note }: { title: string; rows: JointVersus[]; note: string }) {
  if (!rows.length) return null
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <h3 className="text-sm font-semibold">{title}</h3>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Precio')}</TableHead>
              <TableHead className="text-right">{t('Anuncios')}</TableHead>
              <TableHead className="text-right">{t('Lote')}</TableHead>
              <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
              <TableHead className="text-right">{t('Contra el actual')}</TableHead>
              <TableHead className="text-right">{t('Escenario malo')}</TableHead>
              <TableHead className="text-right">{t('Probabilidad de perder')}</TableHead>
              <TableHead className="text-right">{t('Agotarse a tiempo')}</TableHead>
              <TableHead className="text-right">{t('Capital')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((c, i) => (
              <TableRow key={`${c.price_factor}-${c.ads_factor}-${c.units}-${i}`}>
                <TableCell className="font-medium">
                  {money(c.price)} <span className="text-muted-foreground text-[11px]">{factor(c.price_factor)}</span>
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {money(c.ads_budget)} <span className="text-muted-foreground text-[11px]">{factor(c.ads_factor)}</span>
                </TableCell>
                <TableCell className="text-right tabular-nums">{count(c.units)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(c.profit_mean)}</TableCell>
                <TableCell className={`text-right tabular-nums ${tone(c.d_profit_mean)}`}>
                  {signed(c.d_profit_mean)}
                  {c.clear && <span className="text-muted-foreground ml-1 text-[10px]">{t('claro')}</span>}
                </TableCell>
                <TableCell className="text-right tabular-nums">{money(c.profit_p10)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct0(c.p_loss)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct0(c.p_sold_deadline)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(c.capital)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-muted-foreground text-[11px]">{note}</p>
      </CardContent>
    </Card>
  )
}
