// 100 casos extremos: el plan (lote, precio y anuncios) probado contra escenarios límite de demanda, precio, anuncios, costos y
// retraso de entrega, para ver cuántos casos lo rompen, dónde se rompe cada palanca por separado, qué palanca pesa más y qué
// lote aguanta mejor. Una vista general (mezcla de canales) y una por canal. Importado por App.tsx. API: POST
// /api/inventory-simulator/extreme-cases y GET /defaults (backend: inventory_simulator_extremes.py). Solo calcula.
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
import { inventorySimulator, type ExtremeBody, type ExtremeBreakpoint, type ExtremeCase, type ExtremeCasesResponse } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const CASE_ROWS = 15
const CASE_COUNTS = [50, 100, 200] as const

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const tone = (v: number) => (v > 0 ? 'text-emerald-700 dark:text-emerald-400' : v < 0 ? 'text-red-700 dark:text-red-400' : '')

const leverName = (k: string) => {
  switch (k) {
    case 'level':
      return t('Demanda de la temporada')
    case 'elasticity':
      return t('Sensibilidad al precio')
    case 'price':
      return t('Precio al que se vende')
    case 'ads':
      return t('Gasto en anuncios')
    case 'ads_beta':
      return t('Respuesta a los anuncios')
    case 'refunds':
      return t('Devoluciones')
    case 'cost':
      return t('Costo por unidad')
    case 'delay':
      return t('Retraso de la entrega')
    default:
      return k
  }
}

/** Un valor de palanca en su unidad: la demanda va como cambio en %, el retraso en días y el resto como múltiplo. */
const leverValue = (k: string, v: number) =>
  k === 'level' ? `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %` : k === 'delay' ? t('{{n}} días', { n: Math.round(v) }) : k === 'ads_beta' ? v.toFixed(2) : `${v.toFixed(2)}×`

function caseName(c: ExtremeCase): string {
  switch (c.kind) {
    case 'baseline':
      return t('Caso base')
    case 'collapse':
      return t('Tormenta mala')
    case 'boom':
      return t('Tormenta buena')
    case 'single':
      return t('Solo {{p}} {{side}}', { p: leverName(c.param ?? '').toLowerCase(), side: c.side === 'low' ? t('al mínimo') : t('al máximo') })
    default:
      return t('Combinación')
  }
}

export function InventoryExtremes({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const [channel, setChannel] = useState<string | null>(null) // null = general (mezcla de canales)
  const [sku, setSku] = useState(ALL)
  const [units, setUnits] = useState('')
  const [start, setStart] = useState('')
  const [deadline, setDeadline] = useState('')
  const [cost, setCost] = useState('')
  const [price, setPrice] = useState('')
  const [ads, setAds] = useState('')
  const [cases, setCases] = useState<number>(100)
  const [run, setRun] = useState<{ data: ExtremeCasesResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const [ran, setRan] = useState<ExtremeBody | null>(null) // lo que se mandó en la última corrida: lo que se guarda como escenario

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
    setRun({ data: null, loading: true, error: null })
    setRan(null)
    try {
      const body: ExtremeBody = {
        sku,
        channel: channel ?? undefined,
        units: Math.round(lot),
        start: start || undefined,
        deadline: deadline || undefined,
        unit_cost: num(cost),
        price: num(price),
        ads_budget: num(ads),
        cases,
      }
      const data = await inventorySimulator.extremeCases(body)
      setRun({ data, loading: false, error: null })
      setRan(body)
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Casos extremos')}</h1>
      <Hint>
        {t('Prueba tu plan contra 100 escenarios límite (la demanda se desploma o se dispara, el precio, los anuncios, los costos y el retraso de la entrega) y te dice dónde se rompe. Cada canal tiene su propia vista y hay una general con la mezcla de canales.')}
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
              <Label>{t('Lote (unidades)')}</Label>
              <Input inputMode="numeric" value={units} placeholder={cal ? String(cal.units) : ''} onChange={(e) => setUnits(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Precio ($)')}</Label>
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
              <Label>{t('Inicio de venta')}</Label>
              <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Fecha límite para agotar')}</Label>
              <Input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Casos')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={cases} onChange={(e) => setCases(Number(e.target.value))}>
                {CASE_COUNTS.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex items-end">
              <Button disabled={run.loading || defs.loading} onClick={go}>
                {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
                {run.loading ? t('Calculando…') : t('Probar los casos')}
              </Button>
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">
            {t('Un caso rompe el plan si pierde dinero o si el lote no se agota a tiempo en más de la mitad de las simulaciones. Los campos vacíos usan el valor calibrado con tu historial (el gris). Puede tardar unos segundos.')}
          </p>
          <ErrorAlert message={run.error} />
          <ErrorAlert message={defs.error} />
        </CardContent>
      </Card>

      {!run.data && !run.loading && !run.error && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Ajusta el plan y pulsa Probar los casos.')}</CardContent>
        </Card>
      )}
      {run.data && <SaveGoalScenario tool="extremes" params={ran} onNavigate={onNavigate} />}
      {run.data && <Results d={run.data} />}
    </div>
  )
}

function Results({ d }: { d: ExtremeCasesResponse }) {
  const s = d.summary
  const base = d.cases[0]
  const [filter, setFilter] = useState<'worst' | 'broken' | 'single' | 'all'>('worst')
  const [showAll, setShowAll] = useState(false)

  const sorted = useMemo(() => [...d.cases].sort((a, b) => a.metrics.profit_mean - b.metrics.profit_mean), [d.cases])
  const picked = useMemo(
    () => (filter === 'broken' ? sorted.filter((c) => c.breaks.length) : filter === 'single' ? sorted.filter((c) => c.kind === 'single') : sorted),
    [sorted, filter],
  )
  const rows = showAll ? picked : picked.slice(0, CASE_ROWS)

  const caseChart = useMemo(
    () => sorted.map((c) => ({ label: `#${c.id}`, gain: c.metrics.profit_mean >= 0 ? Math.round(c.metrics.profit_mean) : null, loss: c.metrics.profit_mean < 0 ? Math.round(c.metrics.profit_mean) : null })),
    [sorted],
  )
  const tornado = useMemo(
    () => d.breakpoints.map((b) => ({ label: leverName(b.param), low: Math.round(b.points[0].profit_mean), high: Math.round(b.points[b.points.length - 1].profit_mean) })),
    [d.breakpoints],
  )
  const drivers = useMemo(() => d.drivers.map((x) => ({ label: leverName(x.param), corr: Number(x.corr.toFixed(2)) })), [d.drivers])
  const sizes = useMemo(() => d.by_size.map((x) => ({ label: count(x.units), mean: Math.round(x.profit_mean), p10: Math.round(x.profit_p10) })), [d.by_size])
  const top = d.drivers[0]

  return (
    <>
      <Callout tone={s.share_broken > 0.25 ? 'warning' : 'info'}>
        {t('De {{n}} casos, {{k}} rompen el plan: {{l}} pierden dinero y {{o}} no agotan el lote a tiempo. El plan se sostiene en {{h}} de los casos.', {
          n: d.n_cases,
          k: s.n_broken,
          l: s.n_losing,
          o: s.n_stalled,
          h: pct0(s.share_holding),
        })}{' '}
        {top && t('Lo que más mueve la utilidad es «{{p}}».', { p: leverName(top.param).toLowerCase() })}
      </Callout>
      <Callout tone="info">
        {t('Los casos son: el base, cada palanca en sus dos extremos, una tormenta mala, una buena y combinaciones al azar en las colas. El retraso de entrega pierde la venta de esos días y los anuncios siguen corriendo. Son {{n}} simulaciones por caso; son extremos a propósito, no pronósticos.', { n: d.n_sims })}
      </Callout>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Casos que rompen el plan')} value={`${s.n_broken} / ${d.n_cases}`} hint={pct0(s.share_broken)} tone={s.share_broken > 0.25 ? 'bad' : undefined} />
        <Kpi title={t('Pierden dinero')} value={String(s.n_losing)} hint={pct0(s.share_losing)} tone={s.n_losing > 0 ? 'bad' : 'good'} />
        <Kpi title={t('No agotan a tiempo')} value={String(s.n_stalled)} hint={t('lote de {{n}} hasta {{d}}', { n: count(d.units), d: d.deadline })} tone={s.n_stalled > 0 ? 'bad' : 'good'} />
        <Kpi title={t('Utilidad del caso base')} value={money(base.metrics.profit_mean)} hint={t('escenario malo {{n}}', { n: money(base.metrics.profit_p10) })} />
        <Kpi title={t('Peor caso')} value={money(s.profit.worst)} hint={t('caso #{{n}}', { n: s.worst_case })} tone={s.profit.worst < 0 ? 'bad' : undefined} />
        <Kpi title={t('Caso típico (mediana)')} value={money(s.profit.p50)} hint={t('de {{a}} a {{b}} el 50 % central', { a: money(s.profit.p25), b: money(s.profit.p75) })} />
        <Kpi title={t('Mejor caso')} value={money(s.profit.best)} hint={t('caso #{{n}}', { n: s.best_case })} tone="good" />
        <Kpi title={t('Lote que más aguanta')} value={count(d.robust.min_broken_units)} hint={t('rompe menos casos; actual {{n}}', { n: count(d.units) })} />
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Dónde se rompe cada palanca')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Palanca')}</TableHead>
                <TableHead className="text-right">{t('Valor base')}</TableHead>
                <TableHead className="text-right">{t('Rango probado')}</TableHead>
                <TableHead>{t('Pierde dinero')}</TableHead>
                <TableHead>{t('No se agota a tiempo')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.breakpoints.map((b) => (
                <TableRow key={b.param}>
                  <TableCell className="font-medium">{leverName(b.param)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue(b.param, b.base)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">
                    {leverValue(b.param, b.min)} – {leverValue(b.param, b.max)}
                  </TableCell>
                  <TableCell className="text-xs">{breakText(b, 'loss')}</TableCell>
                  <TableCell className="text-xs">{breakText(b, 'stall')}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('Cada palanca se mueve sola con las demás en su valor base; el cruce es una interpolación entre 5 puntos, así que es una estimación. «Aguanta todo el rango» es que esa palanca sola no basta para romper el plan.')}</p>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Utilidad en los extremos de cada palanca')}
          subtitle={t('Utilidad promedio con la palanca en su mínimo y en su máximo, las demás en su valor base.')}
          filename="extremos-palancas"
          csv={d.breakpoints.map((b) => ({ palanca: b.param, valor_minimo: b.min, utilidad_minimo: Math.round(b.points[0].profit_mean), valor_maximo: b.max, utilidad_maximo: Math.round(b.points[b.points.length - 1].profit_mean) }))}
        >
          <ComboChart
            data={tornado}
            xKey="label"
            height={300}
            series={[
              { key: 'low', label: t('En su mínimo'), type: 'bar', color: COLOR.amber, format: money },
              { key: 'high', label: t('En su máximo'), type: 'bar', color: COLOR.blue, format: money },
            ]}
          />
        </ChartCard>
        <ChartCard
          title={t('Qué palanca pesa más')}
          subtitle={t('Correlación de cada palanca con la utilidad en los casos: arriba de 0 sube la utilidad, abajo la baja.')}
          filename="extremos-palancas-peso"
          csv={d.drivers.map((x) => ({ palanca: x.param, correlacion: Number(x.corr.toFixed(3)) }))}
        >
          <ComboChart data={drivers} xKey="label" height={300} leftFormat={(v) => v.toFixed(1)} series={[{ key: 'corr', label: t('Correlación'), type: 'bar', color: COLOR.blue, format: (v) => v.toFixed(2) }]} />
        </ChartCard>
      </div>

      <ChartCard
        title={t('Utilidad de cada caso')}
        subtitle={t('Los casos de peor a mejor; en rojo los que pierden dinero.')}
        filename="extremos-casos"
        csv={sorted.map((c) => ({ caso: c.id, tipo: c.kind, utilidad: Math.round(c.metrics.profit_mean), escenario_malo: Math.round(c.metrics.profit_p10), prob_perder: Number(c.metrics.p_loss.toFixed(3)), prob_agotar: Number(c.metrics.p_sold_deadline.toFixed(3)), ...c.values }))}
      >
        <ComboChart
          data={caseChart}
          xKey="label"
          height={260}
          series={[
            { key: 'gain', label: t('Gana'), type: 'bar', color: COLOR.good, format: money },
            { key: 'loss', label: t('Pierde'), type: 'bar', color: COLOR.bad, format: money },
          ]}
        />
      </ChartCard>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t('Los casos')}</h3>
            <div className="flex gap-2">
              {(
                [
                  ['worst', t('Los peores')],
                  ['broken', t('Los que rompen')],
                  ['single', t('Una palanca')],
                  ['all', t('Todos')],
                ] as const
              ).map(([k, label]) => (
                <Button key={k} size="sm" variant={filter === k ? 'default' : 'outline'} onClick={() => setFilter(k)}>
                  {label}
                </Button>
              ))}
            </div>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>#</TableHead>
                <TableHead>{t('Caso')}</TableHead>
                <TableHead className="text-right">{t('Demanda')}</TableHead>
                <TableHead className="text-right">{t('Precio')}</TableHead>
                <TableHead className="text-right">{t('Anuncios')}</TableHead>
                <TableHead className="text-right">{t('Costo')}</TableHead>
                <TableHead className="text-right">{t('Retraso')}</TableHead>
                <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                <TableHead className="text-right">{t('Escenario malo')}</TableHead>
                <TableHead className="text-right">{t('Agotarse a tiempo')}</TableHead>
                <TableHead>{t('Resultado')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="tabular-nums">{c.id}</TableCell>
                  <TableCell className="font-medium whitespace-nowrap">{caseName(c)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue('level', c.values.level)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue('price', c.values.price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue('ads', c.values.ads)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue('cost', c.values.cost)}</TableCell>
                  <TableCell className="text-right tabular-nums">{leverValue('delay', c.values.delay)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${tone(c.metrics.profit_mean)}`}>{money(c.metrics.profit_mean)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(c.metrics.profit_p10)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(c.metrics.p_sold_deadline)}</TableCell>
                  <TableCell className="text-xs whitespace-nowrap">
                    {c.breaks.length === 0 ? t('se sostiene') : c.breaks.map((b) => (b === 'loss' ? t('pierde') : t('no se agota'))).join(' · ')}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {picked.length > CASE_ROWS && (
            <Button size="sm" variant="outline" onClick={() => setShowAll((v) => !v)}>
              {showAll ? t('Ver menos') : t('Ver los {{n}} casos', { n: picked.length })}
            </Button>
          )}
          <p className="text-muted-foreground text-[11px]">{t('Cada fila es un caso con los valores de las palancas: la demanda es el cambio contra lo calibrado y el resto, múltiplos de lo planeado.')}</p>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardContent className="space-y-3 overflow-x-auto pt-4">
            <h3 className="text-sm font-semibold">{t('Qué lote aguanta mejor')}</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="text-right">{t('Lote')}</TableHead>
                  <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                  <TableHead className="text-right">{t('Escenario malo')}</TableHead>
                  <TableHead className="text-right">{t('Peor caso')}</TableHead>
                  <TableHead className="text-right">{t('Casos que pierden')}</TableHead>
                  <TableHead className="text-right">{t('Casos que rompen')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.by_size.map((x) => (
                  <TableRow key={x.units} className={x.units === d.robust.min_broken_units ? 'bg-emerald-50 dark:bg-emerald-950/30' : undefined}>
                    <TableCell className="text-right font-medium tabular-nums">
                      {count(x.units)}
                      {x.current && <span className="text-muted-foreground ml-1 text-[10px]">{t('actual')}</span>}
                    </TableCell>
                    <TableCell className={`text-right tabular-nums ${tone(x.profit_mean)}`}>{money(x.profit_mean)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(x.profit_p10)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(x.profit_worst)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(x.share_losing)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(x.share_broken)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <p className="text-muted-foreground text-[11px]">
              {t('En verde, el lote que rompe menos casos. Mayor utilidad promedio: lote de {{a}}; mejor escenario malo: {{b}}.', { a: count(d.robust.max_mean_units), b: count(d.robust.max_p10_units) })}
            </p>
          </CardContent>
        </Card>
        <ChartCard
          title={t('Utilidad por lote en los casos')}
          subtitle={t('Promedio y escenario malo del lote en todos los casos.')}
          filename="extremos-lotes"
          csv={d.by_size.map((x) => ({ lote: x.units, utilidad_promedio: Math.round(x.profit_mean), escenario_malo: Math.round(x.profit_p10), peor_caso: Math.round(x.profit_worst), pierden: Number(x.share_losing.toFixed(3)), rompen: Number(x.share_broken.toFixed(3)) }))}
        >
          <ComboChart
            data={sizes}
            xKey="label"
            height={280}
            series={[
              { key: 'mean', label: t('Utilidad promedio'), type: 'bar', color: COLOR.good, format: money },
              { key: 'p10', label: t('Escenario malo'), type: 'line', color: '#b91c1c', format: money },
            ]}
          />
        </ChartCard>
      </div>
    </>
  )
}

/** Dónde cruza la palanca la utilidad cero ('loss') o el límite de agotarse a tiempo ('stall'), con las unidades de la palanca. */
function breakText(b: ExtremeBreakpoint, kind: 'loss' | 'stall'): string {
  const already = kind === 'loss' ? b.already_losing : b.already_stalled
  if (already) return kind === 'loss' ? t('ya pierde con el valor base') : t('ya no se agota con el valor base')
  const low = kind === 'loss' ? b.loss_low : b.stall_low
  const high = kind === 'loss' ? b.loss_high : b.stall_high
  const parts: string[] = []
  if (low != null) parts.push(t('si baja a {{v}}', { v: leverValue(b.param, low) }))
  if (high != null) parts.push(t('si sube a {{v}}', { v: leverValue(b.param, high) }))
  return parts.length ? parts.join(' · ') : t('aguanta todo el rango')
}
