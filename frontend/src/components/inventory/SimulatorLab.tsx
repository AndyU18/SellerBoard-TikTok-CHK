// Laboratorio del simulador de inventario: punto óptimo (precio x anuncios x lote), elasticidades, 100 casos extremos y
// todas las variables por canal. Importado por pages/InventorySimulator. API: /api/inventory-simulator/{optimize,stress,variables}.
import { useState, type ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Download, Loader2, Play } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { axisMoney, ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { OrderPlan, Scenarios } from '@/components/inventory/SimulatorPlan'
import { BudgetPlan } from '@/components/inventory/SimulatorBudget'
import { GoalSeek, StagedPlan } from '@/components/inventory/SimulatorSupply'
import { SimulatorCannibalization } from '@/components/inventory/SimulatorCannibalization'
import { InventoryTimeline } from '@/components/inventory/SimulatorTimeline'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  ALL_CHANNELS,
  downloadOptimization,
  downloadStress,
  inventorySimulator,
  type Objective,
  type OptimizeResponse,
  type OptPoint,
  type SimulateBody,
  type StressCase,
  type StressParam,
  type StressResponse,
  type VariablesResponse,
  type VariableUnit,
} from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type Section = 'optimize' | 'goals' | 'staged' | 'timeline' | 'cannibal' | 'budget' | 'stress' | 'variables' | 'order' | 'scenarios'
type Run<T> = { data: T | null; loading: boolean; error: string | null }
const IDLE = { data: null, loading: false, error: null }

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signed = (v: number) => `${v >= 0 ? '+' : '−'}${money(Math.abs(v))}`
const num2 = (v: number | null | undefined) => (v == null ? '—' : v.toFixed(2))

const paramLabel = (k: StressParam) =>
  ({
    level: t('Nivel de demanda'),
    elasticity: t('Elasticidad de precio'),
    ads_beta: t('Respuesta a anuncios'),
    organic_share: t('Demanda sin anuncios'),
    sigma: t('Incertidumbre'),
    dispersion: t('Ruido diario'),
    price: t('Precio real de venta'),
    ads: t('Gasto real en anuncios'),
    refunds: t('Devoluciones'),
    cost: t('Costo por unidad'),
    corr: t('Correlación entre canales'),
  })[k]

const paramValue = (k: StressParam, v: number) => {
  switch (k) {
    case 'level':
      return `${v >= 0 ? '+' : ''}${(v * 100).toFixed(0)} %`
    case 'organic_share':
    case 'sigma':
    case 'corr':
      return pct0(v)
    case 'ads_beta':
    case 'dispersion':
      return v.toFixed(2)
    default:
      return `×${v.toFixed(2)}`
  }
}

const caseLabel = (c: StressCase) => {
  if (c.kind === 'baseline') return t('Base (sin cambios)')
  if (c.kind === 'collapse') return t('Tormenta: todo en contra')
  if (c.kind === 'boom') return t('Tormenta: todo a favor')
  if (c.kind === 'single' && c.param) return t('{{param}}: {{side}}', { param: paramLabel(c.param), side: c.side === 'low' ? t('mínimo') : t('máximo') })
  return t('Combinación {{n}}', { n: c.id })
}

const VAR_LABEL: Record<string, () => string> = {
  base_units: () => t('Unidades de la temporada base'),
  base_units_observed: () => t('Unidades observadas hasta el corte'),
  expected_demand: () => t('Demanda esperada de la próxima temporada'),
  growth_observed: () => t('Crecimiento observado'),
  growth_applied: () => t('Crecimiento aplicado (frenado)'),
  off_rate: () => t('Ventas diarias fuera de temporada'),
  price_ref: () => t('Precio de referencia'),
  fee_rate: () => t('Comisiones (% de la venta)'),
  refund_rate: () => t('Devoluciones (% de la venta)'),
  unit_cost: () => t('Costo por unidad'),
  unit_margin: () => t('Margen por unidad (neto)'),
  cogs_missing_share: () => t('Ventas sin costo cargado'),
  own_economics: () => t('Economía con datos propios'),
  elasticity: () => t('Elasticidad de precio'),
  elasticity_source: () => t('Origen de la elasticidad'),
  elasticity_raw: () => t('Elasticidad medida (sin mezclar)'),
  elasticity_weeks: () => t('Semanas usadas para medir la elasticidad'),
  ads_curvature: () => t('Saturación de anuncios (curvatura)'),
  lost_units: () => t('Demanda perdida inferida (unidades)'),
  lost_days: () => t('Días sin stock inferidos'),
  lost_share: () => t('Parte de la demanda que se perdió'),
  ads_rho_ref: () => t('Anuncios de referencia ($ por unidad)'),
  ads_beta: () => t('Respuesta de las ventas a anuncios (beta)'),
  ads_beta_source: () => t('Origen de la beta'),
  ads_campaigns: () => t('Campañas medidas'),
  ads_spend_total: () => t('Gasto total en anuncios'),
  ads_roas: () => t('ROAS del historial'),
  ads_cost_per_unit: () => t('Anuncio por unidad vendida'),
  shape_source: () => t('Forma de temporada'),
  history_seasons: () => t('Temporadas con ventas'),
  base_year: () => t('Año base'),
  cutoff: () => t('Corte de datos'),
  partial: () => t('Temporada aún abierta'),
}

const GROUP_LABEL = {
  demand: () => t('Demanda'),
  economics: () => t('Economía por unidad'),
  response: () => t('Respuesta al precio'),
  ads: () => t('Anuncios'),
  history: () => t('Historial'),
} as const

const TEXT_VALUE: Record<string, () => string> = {
  tiktok: () => t('Medida en TikTok'),
  campaigns: () => t('Campañas'),
  prior: () => t('Valor típico'),
  typical: () => t('Valor típico'),
  blend: () => t('Mezcla de lo medido y lo típico'),
  own: () => t('Propia'),
  brand: () => t('De toda la marca'),
}

function varValue(unit: VariableUnit, v: string | number | boolean | null): string {
  if (v == null) return '—'
  if (unit === 'flag') return v ? t('Sí') : t('No')
  if (unit === 'text') return TEXT_VALUE[String(v)]?.() ?? String(v)
  if (typeof v !== 'number') return String(v)
  switch (unit) {
    case 'usd':
      return money(v)
    case 'pct':
      return `${(v * 100).toFixed(1)} %`
    case 'units':
    case 'count':
      return count(Math.round(v))
    case 'per_day':
      return v.toFixed(1)
    case 'year':
      return String(v)
    default:
      return v.toFixed(2)
  }
}

function Kpi({ title, value, hint, tone }: { title: string; value: string; hint?: string; tone?: 'good' | 'bad' }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

function RunButton({ loading, disabled, onClick, children }: { loading: boolean; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <Button disabled={disabled || loading} onClick={onClick}>
      {loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
      {loading ? t('Calculando…') : children}
    </Button>
  )
}

/** Descarga el resultado en Excel; el error de la descarga se muestra debajo del botón. */
function ExcelButton({ disabled, onDownload }: { disabled: boolean; onDownload: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const go = async () => {
    setBusy(true)
    setError(null)
    try {
      await onDownload()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-1">
      <Button variant="outline" disabled={disabled || busy} onClick={go}>
        {busy ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Download className="mr-2 size-4" />}
        {t('Descargar Excel')}
      </Button>
      <ErrorAlert message={error} />
    </div>
  )
}

// ------------------------------------------------------------------------------------------ óptimo
function Optimizer({ body, onApply }: { body: SimulateBody | null; onApply: (best: OptimizeResponse['best']) => void }) {
  const [objective, setObjective] = useState<Objective>('mean')
  const [maxLoss, setMaxLoss] = useState('')
  const [minDeadline, setMinDeadline] = useState('')
  const [run, setRun] = useState<Run<OptimizeResponse>>(IDLE)

  const pctOrUndef = (s: string) => (s.trim() === '' || !Number.isFinite(Number(s)) ? undefined : Math.min(Math.max(Number(s) / 100, 0), 1))
  const optBody = (b: SimulateBody) => ({ ...b, objective, max_p_loss: pctOrUndef(maxLoss), min_p_deadline: pctOrUndef(minDeadline) })

  const go = async () => {
    if (!body) return
    setRun({ data: null, loading: true, error: null })
    try {
      const data = await inventorySimulator.optimize(optBody(body))
      setRun({ data, loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  const d = run.data
  const prices = d ? [...new Set(d.grid.map((g) => g.price_factor))] : []
  const adsFactors = d ? [...new Set(d.grid.map((g) => g.ads_factor))] : []
  const scores = d ? d.grid.map((g) => (d.objective === 'p10' ? g.profit_p10 : g.profit_mean)) : []
  const hi = Math.max(...scores, 1)
  const cellOf = (pf: number, af: number): OptPoint | undefined => d?.grid.find((g) => g.price_factor === pf && g.ads_factor === af)

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Prueba combinaciones de precio, presupuesto de anuncios y tamaño de lote con el plan de la izquierda como punto de partida, y te dice cuál deja más utilidad.')}
          </p>
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="block space-y-1">
              <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Objetivo')}</span>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={objective} onChange={(e) => setObjective(e.target.value as Objective)}>
                <option value="mean">{t('Máxima utilidad promedio')}</option>
                <option value="p10">{t('Máxima utilidad en el escenario malo (10 %)')}</option>
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Prob. de pérdida máxima (%)')}</span>
              <Input inputMode="decimal" placeholder={t('Sin tope')} value={maxLoss} onChange={(e) => setMaxLoss(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Prob. mínima de agotarse a tiempo (%)')}</span>
              <Input inputMode="decimal" placeholder={t('Sin mínimo')} value={minDeadline} onChange={(e) => setMinDeadline(e.target.value)} />
            </label>
          </div>
          <RunButton loading={run.loading} disabled={!body} onClick={go}>
            {t('Buscar el punto óptimo')}
          </RunButton>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi title={t('Lote óptimo')} value={t('{{n}} u.', { n: count(d.best.units) })} hint={t('Ahora: {{n}} u.', { n: count(d.units) })} />
            <Kpi
              title={d.channel === ALL_CHANNELS ? t('Precio promedio óptimo') : t('Precio óptimo')}
              value={money(d.best.price)}
              hint={t('{{f}} del precio actual', { f: `×${d.best.price_factor.toFixed(2)}` })}
            />
            <Kpi title={t('Anuncios óptimos')} value={money(d.best.ads_budget)} hint={t('{{f}} del presupuesto actual', { f: `×${d.best.ads_factor.toFixed(2)}` })} />
            <Kpi
              title={t('Utilidad esperada')}
              value={money(d.best.profit_mean)}
              tone={d.gain_mean >= 0 ? 'good' : 'bad'}
              hint={t('{{g}} vs el plan actual · escenario malo {{b}}', { g: signed(d.gain_mean), b: money(d.best.profit_p10) })}
            />
          </div>

          {(!d.any_feasible || d.price_at_edge || d.ads_at_edge || d.lot_at_edge) && (
            <Callout tone="warning">
              <ul className="list-disc space-y-1 pl-4">
                {!d.any_feasible && <li>{t('Ninguna combinación cumple los topes: se muestra la mejor sin cumplirlos.')}</li>}
                {d.price_at_edge && <li>{t('El mejor precio está en el borde de lo probado: es una extrapolación; valida con un piloto antes de moverlo tanto.')}</li>}
                {d.ads_at_edge && <li>{t('El mejor presupuesto de anuncios está en el borde de lo probado: la respuesta a anuncios se conoce poco a ese nivel.')}</li>}
                {d.lot_at_edge && <li>{t('El lote óptimo está en el borde de los tamaños probados: cambia las unidades del plan y vuelve a buscar.')}</li>}
              </ul>
            </Callout>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-muted-foreground text-xs">
              {t('Probabilidad de pérdida {{a}} · se agota a tiempo {{b}} · {{n}} simulaciones por punto', { a: pct0(d.best.p_loss), b: pct0(d.best.p_sold_deadline), n: count(d.n_sims) })}
            </span>
            <div className="flex flex-wrap items-start gap-2">
              <Button variant="outline" onClick={() => onApply(d.best)}>
                {t('Usar en el simulador')}
              </Button>
              <ExcelButton disabled={!body} onDownload={() => downloadOptimization(optBody(body as SimulateBody))} />
            </div>
          </div>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <h2 className="text-lg font-semibold">{t('Mapa de utilidad: precio y anuncios')}</h2>
              <p className="text-muted-foreground text-xs">{t('Cada celda es la utilidad con el mejor lote para ese precio y presupuesto. Verde = más utilidad; rojo = pérdida.')}</p>
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Precio ↓ / Anuncios →')}</TableHead>
                      {adsFactors.map((a) => (
                        <TableHead key={a} className="text-right">{`×${a}`}</TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {prices.map((pf) => (
                      <TableRow key={pf}>
                        <TableCell className="font-medium">{`×${pf} · ${money(d.current.price * pf)}`}</TableCell>
                        {adsFactors.map((af) => {
                          const g = cellOf(pf, af)
                          const v = g ? (d.objective === 'p10' ? g.profit_p10 : g.profit_mean) : 0
                          const isBest = g && g.price_factor === d.best.price_factor && g.ads_factor === d.best.ads_factor
                          const bg = v >= 0 ? `rgba(16,185,129,${0.08 + 0.6 * (v / hi)})` : 'rgba(239,68,68,0.25)'
                          return (
                            <TableCell key={af} className={`text-right tabular-nums ${isBest ? 'font-bold ring-2 ring-blue-500 ring-inset' : ''}`} style={{ background: bg }} title={g ? t('Lote {{n}} u.', { n: count(g.units) }) : undefined}>
                              {g ? axisMoney(v) : '—'}
                            </TableCell>
                          )
                        })}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <h2 className="text-lg font-semibold">{t('Mejores combinaciones')}</h2>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Precio')}</TableHead>
                    <TableHead className="text-right">{t('Anuncios')}</TableHead>
                    <TableHead className="text-right">{t('Lote')}</TableHead>
                    <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                    <TableHead className="text-right">{t('Escenario malo (10 %)')}</TableHead>
                    <TableHead className="text-right">{t('Prob. de pérdida')}</TableHead>
                    <TableHead className="text-right">{t('Prob. de agotarse a tiempo')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.top.map((g, i) => (
                    <TableRow key={i} className={i === 0 ? 'bg-blue-50 font-medium dark:bg-slate-800' : ''}>
                      <TableCell>{`${money(g.price)} (×${g.price_factor.toFixed(2)})`}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(g.ads_budget)}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(g.units)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(g.profit_mean)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(g.profit_p10)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(g.p_loss)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(g.p_sold_deadline)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {d.best.by_channel.length > 0 && (
                <div>
                  <h3 className="mb-1 text-sm font-semibold">{t('El óptimo por canal')}</h3>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Canal')}</TableHead>
                        <TableHead className="text-right">{t('Precio')}</TableHead>
                        <TableHead className="text-right">{t('Anuncios')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.best.by_channel.map((c) => (
                        <TableRow key={c.channel}>
                          <TableCell className="font-medium">{channelLabel(c.channel)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(c.price)}</TableCell>
                          <TableCell className="text-right tabular-nums">{money(c.ads_budget)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-4 pt-6">
              <div>
                <h2 className="text-lg font-semibold">{t('Elasticidades')}</h2>
                <p className="text-muted-foreground text-xs">
                  {t('Qué haría la demanda del mercado (sin límite de inventario) si cambia el precio o los anuncios. Elasticidad −1.2 = 10 % más de precio, 12 % menos de unidades. Retorno marginal mayor a 1 = el dólar de anuncios deja más de un dólar de margen.')}
                </p>
              </div>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Precio')}</TableHead>
                    <TableHead className="text-right">{t('Demanda')}</TableHead>
                    <TableHead className="text-right">{t('Elasticidad')}</TableHead>
                    <TableHead className="text-right">{t('Margen − anuncios')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.curves.price.map((r) => (
                    <TableRow key={r.factor} className={r.factor === d.curves.best_price_factor ? 'bg-emerald-50 font-medium dark:bg-slate-800' : ''}>
                      <TableCell>{`${money(r.price)} (×${r.factor})`}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(Math.round(r.demand))}</TableCell>
                      <TableCell className="text-right tabular-nums">{num2(r.elasticity)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.profit)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Anuncios')}</TableHead>
                    <TableHead className="text-right">{t('Demanda')}</TableHead>
                    <TableHead className="text-right">{t('Unidades extra por $')}</TableHead>
                    <TableHead className="text-right">{t('Retorno marginal')}</TableHead>
                    <TableHead className="text-right">{t('Elasticidad')}</TableHead>
                    <TableHead className="text-right">{t('Margen − anuncios')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.curves.ads.map((r) => (
                    <TableRow key={r.factor} className={r.factor === d.curves.best_ads_factor ? 'bg-emerald-50 font-medium dark:bg-slate-800' : ''}>
                      <TableCell>{`${money(r.budget)} (×${r.factor})`}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(Math.round(r.demand))}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.extra_units_per_dollar == null ? '—' : r.extra_units_per_dollar.toFixed(3)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${r.marginal_return != null && r.marginal_return < 1 ? 'text-red-600 dark:text-red-400' : ''}`}>{num2(r.marginal_return)}</TableCell>
                      <TableCell className="text-right tabular-nums">{num2(r.elasticity)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.profit)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------ casos extremos
function StressTest({ body }: { body: SimulateBody | null }) {
  const [cases, setCases] = useState('100')
  const [run, setRun] = useState<Run<StressResponse>>(IDLE)
  const [showAll, setShowAll] = useState(false)
  const casesN = Math.min(Math.max(Math.round(Number(cases)) || 100, 20), 200)

  const go = async () => {
    if (!body) return
    setRun({ data: null, loading: true, error: null })
    try {
      setRun({ data: await inventorySimulator.stress({ ...body, cases: casesN }), loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  const d = run.data
  const sorted = d ? [...d.cases].sort((a, b) => a.metrics.profit_mean - b.metrics.profit_mean) : []
  const dist = sorted.map((c, i) => ({ i: i + 1, id: c.id, label: caseLabel(c), profit: c.metrics.profit_mean }))
  const maxCorr = Math.max(...(d?.drivers.map((x) => Math.abs(x.corr)) ?? [0]), 0.01)

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Prueba el lote y el plan actuales contra casos extremos: cada parámetro en su mínimo y máximo, dos tormentas (todo en contra y todo a favor) y combinaciones aleatorias en las colas. Sirve para saber cuánto puedes perder y qué lote aguanta.')}
          </p>
          <div className="flex flex-wrap items-end gap-3">
            <label className="block space-y-1">
              <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Número de casos')}</span>
              <Input className="w-28" inputMode="numeric" value={cases} onChange={(e) => setCases(e.target.value)} />
            </label>
            <RunButton loading={run.loading} disabled={!body} onClick={go}>
              {t('Correr casos extremos')}
            </RunButton>
            {d && <ExcelButton disabled={!body} onDownload={() => downloadStress({ ...(body as SimulateBody), cases: casesN })} />}
          </div>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi title={t('Peor caso')} value={money(d.summary.profit.worst)} tone={d.summary.profit.worst < 0 ? 'bad' : undefined} hint={t('Caso {{n}}', { n: d.summary.worst_case })} />
            <Kpi title={t('Utilidad mediana')} value={money(d.summary.profit.p50)} hint={t('5 % peor {{a}} · 5 % mejor {{b}}', { a: money(d.summary.profit.p5), b: money(d.summary.profit.p95) })} />
            <Kpi title={t('Casos con pérdida')} value={pct0(d.summary.share_losing)} tone={d.summary.share_losing > 0.2 ? 'bad' : undefined} hint={t('{{n}} casos de {{total}}', { n: Math.round(d.summary.share_losing * d.n_cases), total: d.n_cases })} />
            <Kpi title={t('Lote que más aguanta')} value={t('{{n}} u.', { n: count(d.robust.max_p10_units) })} hint={t('Mejor en el 10 % peor de los casos · ahora {{n}} u.', { n: count(d.units) })} />
          </div>

          <ChartCard
            title={t('Utilidad en cada caso')}
            subtitle={t('Los casos van de peor a mejor. Rojo = pierde dinero con el lote actual.')}
            csv={sorted.map((c) => ({ caso: c.id, descripcion: caseLabel(c), utilidad: c.metrics.profit_mean, prob_perdida: c.metrics.p_loss, prob_agotarse: c.metrics.p_sold_deadline }))}
            filename="simulacion-casos-extremos"
          >
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={dist} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="i" tick={{ fontSize: 11 }} />
                <YAxis tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
                <Tooltip formatter={(v) => money(Number(v))} labelFormatter={(_, p) => (p?.[0]?.payload ? `${p[0].payload.label}` : '')} />
                <Bar dataKey="profit">
                  {dist.map((x) => (
                    <Cell key={x.id} fill={x.profit < 0 ? COLOR.bad : COLOR.good} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </ChartCard>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardContent className="space-y-3 pt-6">
                <h2 className="text-lg font-semibold">{t('Qué parámetros mandan')}</h2>
                <p className="text-muted-foreground text-xs">{t('Correlación entre cada parámetro y la utilidad en los casos. Positivo: al subir, sube la utilidad.')}</p>
                {d.drivers.map((x) => (
                  <div key={x.param} className="grid grid-cols-[150px_1fr_48px] items-center gap-2 text-sm">
                    <span>{paramLabel(x.param)}</span>
                    <div className="h-3 overflow-hidden rounded bg-slate-100 dark:bg-slate-800">
                      <div className={`h-full ${x.corr >= 0 ? 'bg-emerald-500' : 'bg-red-500'}`} style={{ width: `${Math.round((Math.abs(x.corr) / maxCorr) * 100)}%` }} />
                    </div>
                    <span className="text-right tabular-nums">{x.corr.toFixed(2)}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardContent className="space-y-3 pt-6">
                <h2 className="text-lg font-semibold">{t('Peores casos')}</h2>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Caso')}</TableHead>
                      <TableHead className="text-right">{t('Utilidad')}</TableHead>
                      <TableHead className="text-right">{t('Demanda')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sorted.slice(0, 5).map((c) => (
                      <TableRow key={c.id}>
                        <TableCell>{caseLabel(c)}</TableCell>
                        <TableCell className="text-right tabular-nums text-red-600 dark:text-red-400">{money(c.metrics.profit_mean)}</TableCell>
                        <TableCell className="text-right tabular-nums">{count(Math.round(c.demand))}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <h2 className="text-lg font-semibold">{t('¿Qué lote aguanta mejor?')}</h2>
              <p className="text-muted-foreground text-xs">{t('El mismo conjunto de casos con distintos tamaños de lote. El lote más seguro no es el de mayor utilidad promedio.')}</p>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Unidades')}</TableHead>
                    <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                    <TableHead className="text-right">{t('10 % peor de los casos')}</TableHead>
                    <TableHead className="text-right">{t('Peor caso')}</TableHead>
                    <TableHead className="text-right">{t('Casos con pérdida')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.by_size.map((x) => (
                    <TableRow key={x.units} className={x.current ? 'bg-blue-50 font-medium dark:bg-slate-800' : ''}>
                      <TableCell>
                        {count(x.units)}
                        {x.current && <span className="ml-2 rounded bg-blue-100 dark:bg-blue-950 px-1.5 py-0.5 text-[10px] font-semibold text-blue-800 dark:text-blue-300">{t('Tu lote')}</span>}
                        {x.units === d.robust.max_mean_units && <span className="ml-2 rounded bg-emerald-100 dark:bg-emerald-950 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 dark:text-emerald-300">{t('Máx. utilidad')}</span>}
                        {x.units === d.robust.max_p10_units && <span className="ml-2 rounded bg-amber-100 dark:bg-amber-950 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300">{t('Más resistente')}</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{money(x.profit_mean)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${x.profit_p10 < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(x.profit_p10)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${x.profit_worst < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(x.profit_worst)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(x.share_losing)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold">{t('Todos los casos')}</h2>
                <Button variant="ghost" size="sm" onClick={() => setShowAll((v) => !v)}>
                  {showAll ? t('Ocultar') : t('Mostrar')}
                </Button>
              </div>
              {showAll && (
                <div className="max-h-96 overflow-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Caso')}</TableHead>
                        {(Object.keys(d.ranges) as StressParam[]).map((k) => (
                          <TableHead key={k} className="text-right">
                            {paramLabel(k)}
                          </TableHead>
                        ))}
                        <TableHead className="text-right">{t('Utilidad')}</TableHead>
                        <TableHead className="text-right">{t('Prob. de agotarse a tiempo')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.cases.map((c) => (
                        <TableRow key={c.id}>
                          <TableCell>{`${c.id}. ${caseLabel(c)}`}</TableCell>
                          {(Object.keys(d.ranges) as StressParam[]).map((k) => (
                            <TableCell key={k} className="text-right tabular-nums">
                              {paramValue(k, c.values[k])}
                            </TableCell>
                          ))}
                          <TableCell className={`text-right tabular-nums ${c.metrics.profit_mean < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(c.metrics.profit_mean)}</TableCell>
                          <TableCell className="text-right tabular-nums">{pct0(c.metrics.p_sold_deadline)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
              <p className="text-muted-foreground text-xs">{t('{{n}} simulaciones por caso. Los casos son hipótesis de estrés, no pronósticos.', { n: count(d.n_sims) })}</p>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------ variables
function Variables({ sku }: { sku: string }) {
  const vars = useAsync<VariablesResponse>(() => inventorySimulator.variables(sku), [sku])
  const d = vars.data
  const groups = d ? (Object.keys(GROUP_LABEL) as (keyof typeof GROUP_LABEL)[]) : []
  const colLabel = (c: string) => (c === ALL_CHANNELS ? t('Toda la marca') : channelLabel(c))
  return (
    <Card>
      <CardContent className="space-y-4 pt-6">
        <p className="text-muted-foreground text-xs">
          {t('Todo lo que el simulador aprendió del historial, de toda la marca y de cada canal por separado. Cada canal alimenta su propio pronóstico en la suma de canales.')}
        </p>
        <ErrorAlert message={vars.error} />
        {vars.loading && <Loader2 className="size-4 animate-spin" />}
        {d && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Variable')}</TableHead>
                {d.columns.map((c) => (
                  <TableHead key={c} className="text-right">
                    {colLabel(c)}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {groups.flatMap((g) => [
                <TableRow key={`g-${g}`} className="bg-slate-50 dark:bg-slate-800">
                  <TableCell colSpan={d.columns.length + 1} className="text-xs font-semibold tracking-wide uppercase">
                    {GROUP_LABEL[g]()}
                  </TableCell>
                </TableRow>,
                ...d.variables
                  .filter((v) => v.group === g)
                  .map((v) => (
                    <TableRow key={v.key}>
                      <TableCell>{VAR_LABEL[v.key]?.() ?? v.key}</TableCell>
                      {d.columns.map((c) => (
                        <TableCell key={c} className="text-right tabular-nums">
                          {varValue(v.unit, v.values[c] ?? null)}
                        </TableCell>
                      ))}
                    </TableRow>
                  )),
              ])}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

// ------------------------------------------------------------------------------------------ pantalla
export function SimulatorLab({
  body,
  sku,
  onApply,
  onLoadScenario,
  onUseUnits,
}: {
  body: SimulateBody | null
  sku: string
  onApply: (best: OptimizeResponse['best']) => void
  onLoadScenario: (plan: SimulateBody) => void
  onUseUnits: (units: number) => void
}) {
  const [section, setSection] = useState<Section>('optimize')
  const tabs: [Section, string][] = [
    ['optimize', t('Punto óptimo')],
    ['goals', t('Metas')],
    ['staged', t('Reposiciones')],
    ['timeline', t('Línea de tiempo')],
    ['cannibal', t('Canibalización')],
    ['budget', t('Presupuesto')],
    ['stress', t('Casos extremos')],
    ['order', t('Pedido')],
    ['scenarios', t('Escenarios')],
    ['variables', t('Variables por canal')],
  ]
  return (
    <div className="space-y-4">
      <Hint>{t('Usa el plan que armaste en Simular (producto, canal, lote, precios y anuncios) como punto de partida. Cada prueba tarda unos segundos.')}</Hint>
      <div className="flex flex-wrap gap-2" role="tablist">
        {tabs.map(([k, label]) => (
          <Button key={k} role="tab" aria-selected={section === k} size="sm" variant={section === k ? 'default' : 'outline'} onClick={() => setSection(k)}>
            {label}
          </Button>
        ))}
      </div>
      <div hidden={section !== 'optimize'}>
        <Optimizer body={body} onApply={onApply} />
      </div>
      <div hidden={section !== 'goals'}>
        <GoalSeek body={body} onUseUnits={onUseUnits} />
      </div>
      <div hidden={section !== 'staged'}>
        <StagedPlan body={body} />
      </div>
      <div hidden={section !== 'timeline'}>
        <InventoryTimeline body={body} />
      </div>
      {section === 'cannibal' && <SimulatorCannibalization sku={sku} />}
      <div hidden={section !== 'budget'}>
        <BudgetPlan body={body} />
      </div>
      <div hidden={section !== 'stress'}>
        <StressTest body={body} />
      </div>
      <div hidden={section !== 'order'}>
        <OrderPlan body={body} />
      </div>
      {section === 'scenarios' && <Scenarios body={body} sku={sku} onLoad={onLoadScenario} />}
      {section === 'variables' && <Variables sku={sku} />}
    </div>
  )
}
