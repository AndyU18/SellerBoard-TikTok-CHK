// Simulador de inventario: cuántas unidades traer, en cuánto se agotan y con qué utilidad.
// Importado por App.tsx. API: /api/inventory-simulator/{defaults,run,export} (ver lib/inventorySimulator.ts).
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, Download, Loader2, Play, Plus, X } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { FanChart } from '@/components/charts/FanChart'
import { ChartCard } from '@/components/charts/kit'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  ALL_CHANNELS,
  downloadSimulation,
  inventorySimulator,
  MIX,
  type ChannelInput,
  type OptimizeResponse,
  type CheckpointKey,
  type SimMarker,
  type SimulateBody,
  type SimulationResponse,
  type SimWarning,
  type ElasticitySource,
  type SweepRow,
} from '@/lib/inventorySimulator'
import { readRemembered, writeRemembered } from '@/lib/rememberedSimulator'
import { eventsToBody, eventsToRows, type EventRow } from '@/lib/simEvents'
import { clearQueuedEvents, peekQueuedEvents } from '@/lib/simEventsHandoff'
import { useAsync } from '@/lib/useAsync'
import { SimulatorBacktest } from '@/components/inventory/SimulatorBacktest'
import { SimulatorChannelValidation } from '@/components/inventory/SimulatorChannelValidation'
import { SimulatorReliability } from '@/components/inventory/SimulatorReliability'
import { SimulatorLab } from '@/components/inventory/SimulatorLab'
import { EventImpactCard, EventsEditor } from '@/components/inventory/SimulatorEvents'
import { ChannelBreakdown, channelLabel } from '@/components/inventory/ChannelBreakdown'
import { DemandChart, LotCharts, ProfitWaterfall, SweepCharts, VerdictCard } from '@/components/inventory/SimulatorCharts'
import { dl, t } from '@/i18n'

/** Pasos del asistente de Simular: lo mínimo primero, lo opcional al final. */
const STEPS: (() => string)[] = [() => t('Qué simular'), () => t('Lote y precio'), () => t('Costos y supuestos')]

type PlanRow = { from: string; price: string }
type ChannelForm = { price: string; ads: string; fee: string; refund: string; growth: string; elasticity: string }
type Form = {
  units: string
  start: string
  deadline: string
  price: string
  ads: string
  cost: string
  fee: string
  refund: string
  growth: string
  elasticity: string
  freight: string
  duty: string
  lotFixed: string
  storage: string
  organic: string
  sigma: string
  recovery: string
  seasonDemand: string
  corr: string
  plan: PlanRow[]
  events: EventRow[]
  chan: Record<string, ChannelForm>
}

const EMPTY: Form = {
  units: '1000',
  start: '',
  deadline: '',
  price: '',
  ads: '',
  cost: '',
  fee: '',
  refund: '',
  growth: '',
  elasticity: '',
  freight: '',
  duty: '',
  lotFixed: '',
  storage: '',
  organic: '',
  sigma: '',
  recovery: '',
  seasonDemand: '',
  corr: '50',
  plan: [],
  events: [],
  chan: {},
}

const ALL = 'ALL'
const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const num = (s: string): number | undefined => {
  const v = s.trim() === '' ? NaN : Number(s)
  return Number.isFinite(v) ? v : undefined
}
const fromPct = (s: string) => {
  const v = num(s)
  return v == null ? undefined : v / 100
}
const toPct = (v: number, digits = 0) => (v * 100).toFixed(digits)
const day = (iso: string | null | undefined) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : t('No se agota')
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })

const checkpointLabel = (k: CheckpointKey) =>
  ({
    oct_end: t('Fin de octubre'),
    black_friday: t('Black Friday'),
    cyber_monday: t('Cyber Monday'),
    nov_end: t('Fin de noviembre'),
    dec_15: t('15 de diciembre'),
    dec_24: t('24 de diciembre'),
    dec_31: t('31 de diciembre'),
    horizon_end: t('Fin del horizonte'),
  })[k]

const eventLabel = (e: SimMarker) =>
  e.key === 'custom'
    ? e.name || t('Evento propio')
    : ({ thanksgiving: t('Thanksgiving'), black_friday: t('Black Friday'), cyber_monday: t('Cyber Monday'), peak: t('Pico histórico') })[e.key]

const scenarioLabel = (k: 'none' | 'damped' | 'observed') =>
  ({ none: t('Sin crecimiento'), damped: t('Crecimiento frenado'), observed: t('Crecimiento observado completo') })[k]

function warningText(w: SimWarning): string {
  switch (w.code) {
    case 'partial_season':
      return t('La temporada de {{cutoff}} aún no cierra: se completó con la forma de los años completos.', { cutoff: day(w.cutoff) })
    case 'few_years':
      return t('Solo hay {{years}} años de historia: el nivel y el crecimiento son lo más incierto.', { years: w.years })
    case 'lost_demand':
      return t('Se infirieron {{days}} días sin stock en la temporada base (~{{units}} unidades, {{share}} de la demanda): se sumaron a la demanda base.', { days: w.days, units: count(w.units), share: pct0(w.share) })
    case 'thin_history':
      return t('El producto vendió solo {{units}} unidades la última temporada: usa la demanda manual de temporada.', { units: w.units })
    case 'family_economics':
      return t('Poco historial propio: precio, comisiones y costo salen de toda la marca.')
    case 'no_cost':
      return t('Sin costo por unidad: la utilidad está sobrestimada. Captúralo.')
    case 'cost_partial':
      return t('El {{share}} de las ventas base no tiene costo cargado: el costo por unidad puede estar subestimado.', { share: pct0(w.share) })
    case 'no_ads_history':
      return t('Sin historial de anuncios del producto: el presupuesto no cambia la demanda.')
    case 'ads_prior':
      return t('La respuesta a anuncios no es estable en las campañas: se usa un valor típico ({{beta}}).', { beta: w.beta.toFixed(2) })
    case 'elasticity_prior':
      return t('La elasticidad de precio ({{value}}) es la medida en TikTok y es frágil: revisa el barrido de precios.', { value: w.value.toFixed(2) })
    case 'channel_shape_borrowed':
      return t('{{channel}} tiene poca historia: su forma de temporada sale de toda la marca.', { channel: channelLabel(w.channel) })
    case 'growth_high':
      return t('El crecimiento observado ({{observed}}) es muy alto: no se repite, por eso se frena.', { observed: pct0(w.observed) })
  }
}

/** Dónde sale la elasticidad que trae el formulario: del dato, mezclada o la típica. */
function elasticityHint(e: { value: number; source: ElasticitySource } | undefined): string {
  const base = t('Negativa: más precio, menos unidades')
  if (!e) return base
  if (e.source === 'own') return `${base} · ${t('Medida con tus ventas')}`
  if (e.source === 'blend') return `${base} · ${t('Mezcla de tus ventas y el valor típico')}`
  return `${base} · ${t('Valor típico: tus ventas no mostraron cambios de precio suficientes')}`
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{label}</span>
      {children}
      {hint && <span className="text-muted-foreground block text-[11px] leading-tight">{hint}</span>}
    </label>
  )
}

/** Indicador con ayuda en contexto: el "?" abre una explicación corta de qué mide y cómo leerlo. */
function Kpi({ title, value, hint, tone, help }: { title: string; value: string; hint?: string; tone?: 'good' | 'warn' | 'bad'; help?: string }) {
  const [open, setOpen] = useState(false)
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'warn' ? 'text-amber-600 dark:text-amber-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground flex items-start justify-between gap-1 text-[11px] font-semibold tracking-wide uppercase">
        <span>{title}</span>
        {help && (
          <button
            type="button"
            aria-expanded={open}
            aria-label={t('Qué significa: {{name}}', { name: title })}
            className="text-muted-foreground hover:text-foreground focus-visible:ring-ring flex size-4 shrink-0 items-center justify-center rounded-full border text-[10px] leading-none normal-case focus-visible:ring-2 focus-visible:outline-none"
            onClick={() => setOpen((v) => !v)}
          >
            ?
          </button>
        )}
      </div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
      {help && open && <p className="text-muted-foreground mt-1 border-t pt-1 text-[11px] leading-snug">{help}</p>}
    </div>
  )
}

const probTone = (p: number): 'good' | 'warn' | 'bad' => (p >= 0.8 ? 'good' : p >= 0.5 ? 'warn' : 'bad')

function SweepTable({ title, first, rows }: { title: string; first: string; rows: { key: string; label: string; base: boolean; data: SweepRow }[] }) {
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold">{title}</h3>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{first}</TableHead>
            <TableHead className="text-right">{t('Prob. de agotarse a tiempo')}</TableHead>
            <TableHead className="text-right">{t('Fecha típica')}</TableHead>
            <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
            <TableHead className="text-right">{t('Escenario malo (10 %)')}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.key} className={r.base ? 'bg-blue-50 font-medium dark:bg-slate-800' : ''}>
              <TableCell>{r.label}</TableCell>
              <TableCell className="text-right tabular-nums">{pct0(r.data.p_sold_deadline)}</TableCell>
              <TableCell className="text-right">{day(r.data.sellout_p50)}</TableCell>
              <TableCell className="text-right tabular-nums">{money(r.data.profit_mean)}</TableCell>
              <TableCell className="text-right tabular-nums">{money(r.data.profit_p10)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

/** Un plan guardado (el cuerpo de /run) vuelve al formulario; lo que el plan no fijó queda con lo calibrado de hoy. */
function planToForm(plan: SimulateBody, f: Form): Form {
  const n = (v: number | undefined, keep: string) => (v == null ? keep : String(v))
  const p = (v: number | undefined, keep: string, digits = 0) => (v == null ? keep : toPct(v, digits))
  return {
    ...f,
    units: String(plan.units),
    start: plan.start ?? f.start,
    deadline: plan.deadline ?? '',
    price: n(plan.price, f.price),
    ads: n(plan.ads_budget, f.ads),
    cost: n(plan.unit_cost, f.cost),
    fee: p(plan.fee_rate, f.fee, 1),
    refund: p(plan.refund_rate, f.refund, 1),
    growth: p(plan.growth, f.growth),
    elasticity: n(plan.price_elasticity, f.elasticity),
    freight: n(plan.freight_per_unit, ''),
    duty: p(plan.duty_rate, ''),
    lotFixed: n(plan.lot_fixed_cost, ''),
    storage: n(plan.storage_per_unit_month, ''),
    organic: p(plan.organic_share, f.organic),
    sigma: p(plan.sigma, f.sigma),
    recovery: p(plan.leftover_recovery, f.recovery),
    seasonDemand: n(plan.season_demand, ''),
    corr: p(plan.channel_corr, f.corr),
    plan: (plan.price_plan ?? []).map((x) => ({ from: x.from, price: String(x.price) })),
    events: eventsToRows(plan.events),
    chan: Object.fromEntries(
      Object.entries(f.chan).map(([c, v]) => {
        const x = plan.channels?.[c]
        return [
          c,
          x
            ? { price: n(x.price, v.price), ads: n(x.ads_budget, v.ads), fee: p(x.fee_rate, v.fee, 1), refund: p(x.refund_rate, v.refund, 1), growth: p(x.growth, v.growth), elasticity: n(x.price_elasticity, v.elasticity) }
            : v,
        ]
      }),
    ),
  }
}

export function InventorySimulator() {
  const [sku, setSku] = useState<string | null>(null)
  const [saved] = useState(readRemembered) // lo que se recuerda de la visita anterior (ver lib/rememberedSimulator.ts)
  const [form, setForm] = useState<Form>(() => ({ ...EMPTY, ...Object.fromEntries(Object.entries(saved.landed ?? {}).filter(([, v]) => v !== undefined)), events: peekQueuedEvents() })) // eventos elegidos en Eventos desde promociones
  useEffect(() => clearQueuedEvents(), []) // ya se tomaron: no se repiten en la próxima visita
  const [sim, setSim] = useState<{ data: SimulationResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)
  const [channel, setChannel] = useState<string>(ALL_CHANNELS) // suma de canales, un canal o la mezcla de siempre
  const [view, setView] = useState<'simulate' | 'backtest' | 'channels' | 'lab'>('simulate')
  const [wizard, setWizard] = useState(saved.wizard ?? true) // asistente paso a paso; apagado = formulario completo
  const [step, setStep] = useState(0)
  const formRef = useRef<HTMLDivElement>(null)
  const resultsRef = useRef<HTMLDivElement>(null)
  const pendingPlan = useRef<SimulateBody | null>(null) // un escenario de otro producto o canal espera a que carguen sus valores calibrados
  const [backtestOpened, setBacktestOpened] = useState(false) // la prueba tarda unos segundos: solo se corre al abrirla
  const [channelsOpened, setChannelsOpened] = useState(false) // la validación por canal también tarda: solo al abrirla

  const defs = useAsync(() => inventorySimulator.defaults(sku ?? ALL, channel === MIX ? undefined : channel), [sku, channel])
  const channels = defs.data?.channels ?? []
  const skus = defs.data?.skus ?? []

  // al abrir: el producto que más vendió la última temporada; al cambiar de producto el formulario se recalibra
  useEffect(() => {
    if (sku === null && skus.length) setSku(saved.sku && skus.some((x) => x.sku === saved.sku) ? saved.sku : skus[0].sku)
  }, [sku, skus, saved.sku])
  useEffect(() => {
    const d = defs.data
    if (!d || sku === null || d.calibration.scope !== sku || (d.channel ?? MIX) !== channel) return
    const x = d.defaults
    const chan = Object.fromEntries(
      Object.entries(d.channel_defaults ?? {}).map(([c, v]) => [
        c,
        { price: String(v.price), ads: String(v.ads_budget), fee: toPct(v.fee_rate, 1), refund: toPct(v.refund_rate, 1), growth: toPct(v.growth), elasticity: String(v.price_elasticity) },
      ]),
    )
    const plan = pendingPlan.current
    pendingPlan.current = null
    const wanted = plan && plan.sku === sku && (plan.channel ?? MIX) === channel ? plan : null
    setForm((f) => {
      const base: Form = {
      ...EMPTY,
      units: String(x.units),
      start: x.start,
      price: String(x.price),
      ads: String(x.ads_budget),
      cost: String(x.unit_cost),
      fee: toPct(x.fee_rate, 1),
      refund: toPct(x.refund_rate, 1),
      growth: toPct(x.growth),
      elasticity: String(x.price_elasticity),
      organic: toPct(x.organic_share),
      sigma: toPct(x.sigma),
      recovery: toPct(x.leftover_recovery),
      plan: f.plan,
      events: f.events, // los eventos propios se repiten de un producto a otro, como el plan de precios
      corr: f.corr,
      // costos de llegada: se repiten de un producto a otro, así que no se borran al cambiar de producto
      freight: f.freight,
      duty: f.duty,
      lotFixed: f.lotFixed,
      storage: f.storage,
      chan,
      }
      return wanted ? planToForm(wanted, base) : base
    })
    setSim({ data: null, loading: false, error: null })
  }, [defs.data, sku, channel])

  useEffect(() => {
    if (sku !== null) writeRemembered({ sku, wizard, landed: { freight: form.freight, duty: form.duty, lotFixed: form.lotFixed, storage: form.storage } })
  }, [sku, wizard, form.freight, form.duty, form.lotFixed, form.storage])

  const set = (k: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))

  const setChan = (c: string, k: keyof ChannelForm) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, chan: { ...f.chan, [c]: { ...f.chan[c], [k]: e.target.value } } }))
  const summing = channel === ALL_CHANNELS

  const body = useMemo((): SimulateBody | null => {
    const units = num(form.units)
    if (sku === null || units == null || units < 1) return null
    const plan = form.plan.flatMap((p) => {
      const price = num(p.price)
      return p.from && price ? [{ from: p.from, price }] : []
    })
    const channels: Record<string, ChannelInput> = {}
    if (channel === ALL_CHANNELS) {
      for (const [c, v] of Object.entries(form.chan)) {
        channels[c] = { price: num(v.price), ads_budget: num(v.ads), fee_rate: fromPct(v.fee), refund_rate: fromPct(v.refund), growth: fromPct(v.growth), price_elasticity: num(v.elasticity) }
      }
    }
    return {
      sku,
      channel: channel === MIX ? undefined : channel,
      ...(channel === ALL_CHANNELS ? { channels, channel_corr: fromPct(form.corr) } : {}),
      units: Math.round(units),
      start: form.start || undefined,
      deadline: form.deadline || undefined,
      // en la suma de canales precio, anuncios, comisiones, devoluciones y crecimiento se capturan por canal
      ...(channel === ALL_CHANNELS
        ? {}
        : { price: num(form.price), ads_budget: num(form.ads), fee_rate: fromPct(form.fee), refund_rate: fromPct(form.refund), growth: fromPct(form.growth) }),
      unit_cost: num(form.cost),
      // en la suma de canales cada uno usa su propia elasticidad (o la que se fije abajo, por canal)
      ...(channel === ALL_CHANNELS ? {} : { price_elasticity: num(form.elasticity) }),
      freight_per_unit: num(form.freight),
      duty_rate: fromPct(form.duty),
      lot_fixed_cost: num(form.lotFixed),
      storage_per_unit_month: num(form.storage),
      organic_share: fromPct(form.organic),
      sigma: fromPct(form.sigma),
      leftover_recovery: fromPct(form.recovery),
      season_demand: num(form.seasonDemand),
      price_plan: plan,
      events: eventsToBody(form.events),
    }
  }, [form, sku, channel])

  const run = async () => {
    if (!body) return
    setSim((s) => ({ ...s, loading: true, error: null }))
    try {
      setSim({ data: await inventorySimulator.run(body), loading: false, error: null })
    } catch (e) {
      setSim({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  const openView = (v: 'simulate' | 'backtest' | 'channels' | 'lab') => {
    setView(v)
    if (v === 'backtest') setBacktestOpened(true)
    if (v === 'channels') setChannelsOpened(true)
  }

  // la prueba a ciegas sugiere incertidumbre y freno al crecimiento: se pasan al formulario
  const applyBacktest = (v: { sigma: number | null; damping: number | null }) => {
    const observed = Math.max(cal?.growth.observed ?? 0, 0)
    setForm((f) => ({
      ...f,
      ...(v.sigma != null ? { sigma: toPct(v.sigma) } : {}),
      ...(v.damping != null && cal ? { growth: toPct(observed * v.damping) } : {}),
    }))
    setSim((s) => ({ ...s, data: null, error: null }))
    setView('simulate')
  }

  // el punto óptimo (lote, precio y anuncios) pasa al formulario; en la suma de canales, a cada canal
  const applyOptimum = (best: OptimizeResponse['best']) => {
    setForm((f) => ({
      ...f,
      units: String(best.units),
      ...(summing ? {} : { price: best.price.toFixed(2), ads: String(Math.round(best.ads_budget)) }),
      chan: Object.fromEntries(
        Object.entries(f.chan).map(([c, v]) => {
          const o = best.by_channel.find((x) => x.channel === c)
          return [c, o ? { ...v, price: o.price.toFixed(2), ads: String(Math.round(o.ads_budget)) } : v]
        }),
      ),
    }))
    setSim((s) => ({ ...s, data: null, error: null }))
    setView('simulate')
  }

  // un lote sugerido por las metas pasa al formulario
  const applyUnits = (units: number) => {
    setForm((f) => ({ ...f, units: String(units) }))
    setSim((s) => ({ ...s, data: null, error: null }))
    setView('simulate')
  }

  // un escenario guardado vuelve al formulario; si es de otro producto o canal, primero se cargan sus valores calibrados
  const applyScenario = (plan: SimulateBody) => {
    const target = plan.channel ?? MIX
    if (plan.sku === sku && target === channel) {
      setForm((f) => planToForm(plan, f))
      setSim((s) => ({ ...s, data: null, error: null }))
    } else {
      pendingPlan.current = plan
      setSku(plan.sku)
      setChannel(target)
    }
    setView('simulate')
  }

  const exportXlsx = async () => {
    if (!body) return
    setExporting(true)
    setExportError(null)
    try {
      await downloadSimulation(body)
    } catch (e) {
      setExportError(e instanceof Error ? e.message : String(e))
    } finally {
      setExporting(false)
    }
  }

  const d = sim.data
  const r = d?.result
  // En pantallas angostas el formulario ocupa todo: al terminar una simulación se baja a los resultados
  useEffect(() => {
    if (sim.data && !window.matchMedia('(min-width: 1024px)').matches) resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [sim.data])
  const backToForm = () => formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  const show = (n: number) => !wizard || step === n
  const cal = defs.data?.calibration
  const curve = useMemo(() => (d ? d.curve.map((c) => ({ date: c.date, p10: c.sold_p10, p50: c.sold_p50, p90: c.sold_p90 })) : []), [d])
  const marks = useMemo(() => (d ? d.events.map((e) => ({ date: e.date, label: eventLabel(e) })) : []), [d])

  return (
    <div className={`space-y-6 ${view === 'simulate' ? 'pb-20 lg:pb-0' : ''}`}>
      <h1 className="text-2xl font-semibold">{t('Simulador de inventario')}</h1>
      <Hint>
        {t('Pon cuántas unidades traerías, cuándo empiezas a venderlas, el precio y el presupuesto de anuncios: el simulador corre miles de temporadas posibles con el historial diario de Amazon, TikTok y Walmart (incluye Black Friday, Cyber Monday y los picos de diciembre) y te dice con qué probabilidad se agota, cuándo y con qué utilidad. Es un pronóstico: da probabilidades, no una fecha segura. Lo que no captures se calibra solo con el historial.')}
      </Hint>

      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist">
        <Button role="tab" aria-selected={view === 'simulate'} size="sm" variant={view === 'simulate' ? 'default' : 'outline'} onClick={() => openView('simulate')}>
          {t('Simular')}
        </Button>
        <Button role="tab" aria-selected={view === 'backtest'} size="sm" variant={view === 'backtest' ? 'default' : 'outline'} onClick={() => openView('backtest')}>
          {t('Confiabilidad del modelo')}
        </Button>
        <Button role="tab" aria-selected={view === 'channels'} size="sm" variant={view === 'channels' ? 'default' : 'outline'} onClick={() => openView('channels')}>
          {t('Validación por canal')}
        </Button>
        <Button role="tab" aria-selected={view === 'lab'} size="sm" variant={view === 'lab' ? 'default' : 'outline'} onClick={() => openView('lab')}>
          {t('Laboratorio')}
        </Button>
      </div>

      <div hidden={view !== 'lab'}>
        <SimulatorLab body={body} sku={sku ?? ALL} onApply={applyOptimum} onLoadScenario={applyScenario} onUseUnits={applyUnits} />
      </div>

      {backtestOpened && (
        <div hidden={view !== 'backtest'} className="space-y-6">
          <SimulatorReliability />
          <SimulatorBacktest onApply={applyBacktest} />
        </div>
      )}

      {channelsOpened && (
        <div hidden={view !== 'channels'}>
          <SimulatorChannelValidation />
        </div>
      )}

      <div hidden={view !== 'simulate'}>
      <div className="grid gap-6 lg:grid-cols-[340px_1fr]">
        <Card className="h-fit scroll-mt-4" ref={formRef}>
          <CardContent className="space-y-4 pt-6">
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                  {wizard ? t('Paso {{n}} de {{total}}', { n: step + 1, total: STEPS.length }) : t('Todos los datos')}
                </span>
                <Button type="button" variant="ghost" size="sm" onClick={() => setWizard((w) => !w)}>
                  {wizard ? t('Ver formulario completo') : t('Usar el asistente')}
                </Button>
              </div>
              {wizard && (
                <ol className="grid grid-cols-3 gap-1" aria-label={t('Pasos')}>
                  {STEPS.map((label, i) => (
                    <li key={label()}>
                      <button
                        type="button"
                        aria-current={i === step ? 'step' : undefined}
                        onClick={() => setStep(i)}
                        className={`w-full rounded-md border px-2 py-1.5 text-left text-xs leading-tight ${i === step ? 'border-primary bg-primary/10 font-semibold' : i < step ? 'bg-muted/50' : ''}`}
                      >
                        <span className="text-muted-foreground block text-[10px]">{i + 1}</span>
                        {label()}
                      </button>
                    </li>
                  ))}
                </ol>
              )}
            </div>
            <div hidden={!show(0)} className="space-y-4">
            <Field label={t('Producto')}>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku ?? ''} onChange={(e) => setSku(e.target.value)}>
                {skus.map((s) => (
                  <option key={s.sku} value={s.sku}>
                    {t('{{sku}} · {{units}} u. la última temporada', { sku: s.sku, units: count(s.season_units) })}
                  </option>
                ))}
                <option value={ALL}>{t('Toda la marca')}</option>
              </select>
            </Field>
            <Field label={t('Canal')} hint={t('Todos los canales suma los canales simulados por separado; también puedes ver uno solo.')}>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={channel} onChange={(e) => setChannel(e.target.value)}>
                <option value={ALL_CHANNELS}>{t('Todos los canales (suma)')}</option>
                {channels.map((c) => (
                  <option key={c.channel} value={c.channel}>
                    {channelLabel(c.channel)}
                  </option>
                ))}
                <option value={MIX}>{t('Mezcla de canales')}</option>
              </select>
            </Field>
            </div>
            <div hidden={!show(1)} className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <Field label={t('Unidades a traer')}>
                <Input inputMode="numeric" value={form.units} onChange={set('units')} />
              </Field>
              <Field label={t('Inicio de venta')}>
                <Input type="date" value={form.start} onChange={set('start')} />
              </Field>
              {!summing && (
                <>
                  <Field label={t('Precio por unidad ($)')} hint={cal ? t('Referencia {{price}}', { price: money(cal.price_ref) }) : undefined}>
                    <Input inputMode="decimal" value={form.price} onChange={set('price')} />
                  </Field>
                  <Field label={t('Presupuesto de anuncios ($)')}>
                    <Input inputMode="decimal" value={form.ads} onChange={set('ads')} />
                  </Field>
                </>
              )}
              <Field label={t('Costo por unidad ($)')}>
                <Input inputMode="decimal" value={form.cost} onChange={set('cost')} />
              </Field>
              <Field label={t('Fecha límite para agotar')} hint={t('Vacío = 31 de diciembre')}>
                <Input type="date" value={form.deadline} onChange={set('deadline')} />
              </Field>
            </div>

            {summing && Object.keys(form.chan).length > 0 && (
              <div className="space-y-2">
                <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Supuestos por canal')}</span>
                {Object.entries(form.chan).map(([c, v]) => (
                  <div key={c} className="space-y-1 rounded-md border p-2">
                    <div className="text-sm font-medium">{channelLabel(c)}</div>
                    <div className="grid grid-cols-2 gap-2">
                      <Field label={t('Precio ($)')}>
                        <Input inputMode="decimal" value={v.price} onChange={setChan(c, 'price')} />
                      </Field>
                      <Field label={t('Anuncios ($)')}>
                        <Input inputMode="decimal" value={v.ads} onChange={setChan(c, 'ads')} />
                      </Field>
                      <Field label={t('Comisiones (%)')}>
                        <Input inputMode="decimal" value={v.fee} onChange={setChan(c, 'fee')} />
                      </Field>
                      <Field label={t('Devoluciones (%)')}>
                        <Input inputMode="decimal" value={v.refund} onChange={setChan(c, 'refund')} />
                      </Field>
                      <Field label={t('Crecimiento (%)')}>
                        <Input inputMode="decimal" value={v.growth} onChange={setChan(c, 'growth')} />
                      </Field>
                      <Field label={t('Elasticidad de precio')} hint={elasticityHint(defs.data?.channel_defaults?.[c] && { value: defs.data.channel_defaults[c].price_elasticity, source: defs.data.channel_defaults[c].elasticity_source })}>
                        <Input inputMode="decimal" value={v.elasticity} onChange={setChan(c, 'elasticity')} />
                      </Field>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Precios por temporada')}</span>
                <Button type="button" variant="ghost" size="sm" onClick={() => setForm((f) => ({ ...f, plan: [...f.plan, { from: '', price: '' }].slice(0, 6) }))}>
                  <Plus className="mr-1 size-3.5" />
                  {t('Agregar')}
                </Button>
              </div>
              {form.plan.length === 0 && <p className="text-muted-foreground text-[11px]">{t('Opcional: cambia el precio desde una fecha (por ejemplo, el Black Friday) y mira cómo cambia el resultado.')}</p>}
              {form.plan.map((p, i) => (
                <div key={i} className="flex items-center gap-2">
                  <Input type="date" value={p.from} onChange={(e) => setForm((f) => ({ ...f, plan: f.plan.map((x, j) => (j === i ? { ...x, from: e.target.value } : x)) }))} />
                  <Input className="w-24" inputMode="decimal" placeholder="$" value={p.price} onChange={(e) => setForm((f) => ({ ...f, plan: f.plan.map((x, j) => (j === i ? { ...x, price: e.target.value } : x)) }))} />
                  <Button type="button" variant="ghost" size="icon" aria-label={t('Quitar')} onClick={() => setForm((f) => ({ ...f, plan: f.plan.filter((_, j) => j !== i) }))}>
                    <X className="size-4" />
                  </Button>
                </div>
              ))}
            </div>

            <EventsEditor rows={form.events} start={form.start} onChange={(events) => setForm((f) => ({ ...f, events }))} />

            </div>
            <div hidden={!show(2)} className="space-y-4">
            <details className="rounded-md border p-3" open={wizard}>
              <summary className="cursor-pointer text-sm font-medium">{t('Costos puestos en bodega (opcional)')}</summary>
              <p className="text-muted-foreground mt-2 text-[11px]">{t('Lo que cuesta que el lote llegue a la bodega, además del costo por unidad. Vacío = 0.')}</p>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <Field label={t('Flete por unidad ($)')}>
                  <Input inputMode="decimal" value={form.freight} onChange={set('freight')} />
                </Field>
                <Field label={t('Arancel (% del costo)')}>
                  <Input inputMode="decimal" value={form.duty} onChange={set('duty')} />
                </Field>
                <Field label={t('Costo fijo del lote ($)')} hint={t('Despacho, inspección, trámites: se paga una vez por lote')}>
                  <Input inputMode="decimal" value={form.lotFixed} onChange={set('lotFixed')} />
                </Field>
                <Field label={t('Almacenaje por unidad al mes ($)')} hint={t('Se cobra mientras haya inventario')}>
                  <Input inputMode="decimal" value={form.storage} onChange={set('storage')} />
                </Field>
              </div>
            </details>

            <details className="rounded-md border p-3" open={wizard}>
              <summary className="cursor-pointer text-sm font-medium">{t('Supuestos (opcional)')}</summary>
              <div className="mt-3 grid grid-cols-2 gap-3">
                {!summing && (
                  <Field
                    label={t('Crecimiento (%)')}
                    hint={cal?.growth.pair ? t('Observado {{a}}→{{b}}: {{g}}; se frena a la mitad', { a: cal.growth.pair[0], b: cal.growth.pair[1], g: pct0(cal.growth.observed) }) : undefined}
                  >
                    <Input inputMode="decimal" value={form.growth} onChange={set('growth')} />
                  </Field>
                )}
                {!summing && (
                  <Field label={t('Elasticidad de precio')} hint={elasticityHint(cal?.elasticity)}>
                    <Input inputMode="decimal" value={form.elasticity} onChange={set('elasticity')} />
                  </Field>
                )}
                {!summing && (
                  <>
                    <Field label={t('Comisiones (% de la venta)')}>
                      <Input inputMode="decimal" value={form.fee} onChange={set('fee')} />
                    </Field>
                    <Field label={t('Devoluciones (% de la venta)')}>
                      <Input inputMode="decimal" value={form.refund} onChange={set('refund')} />
                    </Field>
                  </>
                )}
                {summing && (
                  <Field label={t('Correlación entre canales (%)')} hint={t('Qué tanto se mueven juntos: 0 = independientes, 100 = suben y bajan a la vez')}>
                    <Input inputMode="decimal" value={form.corr} onChange={set('corr')} />
                  </Field>
                )}
                <Field label={t('Demanda sin anuncios (%)')} hint={t('Parte de las ventas que no depende de anuncios')}>
                  <Input inputMode="decimal" value={form.organic} onChange={set('organic')} />
                </Field>
                <Field label={t('Incertidumbre (%)')} hint={t('Qué tanto puede variar el nivel de la temporada')}>
                  <Input inputMode="decimal" value={form.sigma} onChange={set('sigma')} />
                </Field>
                <Field label={t('Valor del sobrante (% del costo)')} hint={t('0 = el sobrante no se recupera')}>
                  <Input inputMode="decimal" value={form.recovery} onChange={set('recovery')} />
                </Field>
                <Field label={t('Demanda manual de temporada (u.)')} hint={t('Para un producto nuevo sin historial')}>
                  <Input inputMode="numeric" value={form.seasonDemand} onChange={set('seasonDemand')} />
                </Field>
              </div>
            </details>

            </div>
            {wizard && (
              <div className="flex items-center justify-between gap-2">
                <Button type="button" variant="outline" size="sm" disabled={step === 0} onClick={() => setStep((n) => Math.max(0, n - 1))}>
                  <ChevronLeft className="mr-1 size-4" />
                  {t('Atrás')}
                </Button>
                <Button type="button" size="sm" variant={step === STEPS.length - 1 ? 'outline' : 'default'} disabled={step === STEPS.length - 1} onClick={() => setStep((n) => Math.min(STEPS.length - 1, n + 1))}>
                  {t('Siguiente')}
                  <ChevronRight className="ml-1 size-4" />
                </Button>
              </div>
            )}
            <Button className="hidden w-full lg:flex" disabled={!body || sim.loading || defs.loading} onClick={run}>
              {sim.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
              {sim.loading ? t('Simulando…') : t('Simular')}
            </Button>
            <ErrorAlert message={defs.error} />
          </CardContent>
        </Card>

        <div className="scroll-mt-4 space-y-6" ref={resultsRef}>
          <Button type="button" variant="outline" size="sm" className="lg:hidden" onClick={backToForm}>
            {t('Cambiar los datos')}
          </Button>
          <ErrorAlert message={sim.error} />
          {!d && !sim.loading && !sim.error && (
            <Card>
              <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Ajusta los datos y pulsa Simular.')}</CardContent>
            </Card>
          )}
          {sim.loading && (
            <Card>
              <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
                <Loader2 className="size-4 animate-spin" />
                {t('Corriendo miles de temporadas posibles…')}
              </CardContent>
            </Card>
          )}

          {d && r && (
            <>
              <VerdictCard d={d} />
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                <Kpi title={t('Prob. de agotarse antes del {{date}}', { date: day(r.deadline) })} value={pct0(r.p_sold_deadline)} tone={probTone(r.p_sold_deadline)} hint={t('Se agota en el horizonte: {{p}}', { p: pct0(r.p_sold_out) })} help={t('De cada 100 temporadas simuladas, en cuántas vendes todo el lote antes de la fecha límite. Más alto es mejor, pero un 100 % puede significar que te quedaste corto de lote.')} />
                <Kpi
                  title={t('Agotamiento típico')}
                  value={day(r.sellout.p50)}
                  help={t('La fecha en que se agota el lote en la temporada típica (la mediana). El rango rápido–lento muestra qué tanto puede variar.')}
                  hint={t('Rápido (10 %) {{a}} · lento (90 %) {{b}}', { a: day(r.sellout.p10), b: day(r.sellout.p90) })}
                />
                <Kpi
                  title={t('Utilidad esperada')}
                  value={money(r.profit.mean)}
                  tone={r.profit.mean < 0 ? 'bad' : undefined}
                  help={t('El promedio de la utilidad en todas las temporadas simuladas, después de pagar el lote completo y los anuncios. El escenario malo es el 10 % peor de los casos.')}
                  hint={t('Escenario malo {{a}} · bueno {{b}}', { a: money(r.profit.p10), b: money(r.profit.p90) })}
                />
                <Kpi title={t('Sobrante esperado')} value={t('{{n}} u.', { n: count(Math.round(r.leftover.mean)) })} hint={t('Capital invertido en el lote: {{c}}', { c: money(r.capital) })} help={t('Las unidades que en promedio no se venden. Quedan como capital atrapado: se pagaron pero no generan ingreso en la temporada.')} />
                <Kpi title={t('Prob. de pérdida')} value={pct0(r.p_loss)} tone={r.p_loss > 0.2 ? 'bad' : r.p_loss > 0.05 ? 'warn' : 'good'} hint={t('Utilidad = ingreso neto − lote completo − anuncios')} help={t('De cada 100 temporadas simuladas, en cuántas terminas con utilidad negativa. Hasta 5 % se considera bajo; más de 20 % es alto.')} />
                <Kpi
                  title={t('Demanda esperada de la temporada')}
                  help={t('Las unidades que se venderían con inventario ilimitado. La diferencia con lo que vendes es la demanda perdida por quedarte sin stock.')}
                  value={t('{{n}} u.', { n: count(Math.round(d.expected_demand)) })}
                  hint={t('Sin anuncios: {{n}} u. · demanda perdida por faltante: {{lost}} u.', { n: count(Math.round(d.expected_demand_without_ads)), lost: count(Math.round(r.lost_demand.mean)) })}
                />
              </div>

              {d.warnings.length > 0 && (
                <Callout tone="warning">
                  <ul className="list-disc space-y-1 pl-4">
                    {d.warnings.map((w, i) => (
                      <li key={i}>{warningText(w)}</li>
                    ))}
                  </ul>
                </Callout>
              )}

              <div className="flex flex-wrap items-center justify-end gap-3">
                <ErrorAlert message={exportError} />
                <Button variant="outline" size="sm" disabled={exporting || !body} onClick={exportXlsx}>
                  {exporting ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Download className="mr-2 size-4" />}
                  {t('Descargar Excel')}
                </Button>
              </div>

              <ChannelBreakdown data={d} />

              <ChartCard
                title={t('Unidades vendidas acumuladas')}
                subtitle={t('La línea es el caso típico y la zona sombreada va del caso lento (10 %) al rápido (90 %). Cuando toca la línea roja del lote, el inventario se agotó.')}
                csv={d.curve.map((c) => ({ date: c.date, lento_10: c.sold_p10, tipico_50: c.sold_p50, rapido_90: c.sold_p90, demanda_dia: c.demand, precio: c.price }))}
                filename="simulacion-inventario"
              >
                <FanChart data={curve} limit={d.params.units} limitLabel={t('Lote: {{n}} u.', { n: count(d.params.units) })} marks={marks} xFormat={shortDay} />
              </ChartCard>

              <DemandChart d={d} />
              <ProfitWaterfall d={d} />

              <Card>
                <CardContent className="space-y-3 pt-6">
                  <h2 className="text-lg font-semibold">{t('Probabilidad de ya estar agotado')}</h2>
                  <div className="space-y-2">
                    {d.checkpoints.map((c) => (
                      <div key={c.key} className="grid grid-cols-[150px_1fr_52px] items-center gap-3 text-sm">
                        <span>
                          {checkpointLabel(c.key)} <span className="text-muted-foreground text-xs">{shortDay(c.date)}</span>
                        </span>
                        <div className="h-3 overflow-hidden rounded bg-slate-100 dark:bg-slate-800">
                          <div className={`h-full ${c.p >= 0.8 ? 'bg-emerald-500' : c.p >= 0.5 ? 'bg-amber-500' : 'bg-blue-500'}`} style={{ width: `${Math.round(c.p * 100)}%` }} />
                        </div>
                        <span className="text-right tabular-nums">{pct0(c.p)}</span>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>

              <EventImpactCard impact={d.event_impact ?? []} />

              <Card>
                <CardContent className="space-y-3 pt-6">
                  <div>
                    <h2 className="text-lg font-semibold">{t('¿Cuántas unidades traer?')}</h2>
                    <p className="text-muted-foreground text-xs">
                      {t('Mismo precio y anuncios, distinto tamaño de lote. Comprar de más cuesta: todo el lote se paga y lo que no se vende queda como capital atrapado.')}
                    </p>
                  </div>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Unidades')}</TableHead>
                        <TableHead className="text-right">{t('Prob. de agotarse a tiempo')}</TableHead>
                        <TableHead className="text-right">{t('Fecha típica')}</TableHead>
                        <TableHead className="text-right">{t('Sobrante prom.')}</TableHead>
                        <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                        <TableHead className="text-right">{t('Escenario malo (10 %)')}</TableHead>
                        <TableHead className="text-right">{t('Prob. de pérdida')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {d.risk_by_units.map((x) => (
                        <TableRow key={x.units} className={x.current ? 'bg-blue-50 font-medium dark:bg-slate-800' : ''}>
                          <TableCell>
                            {count(x.units)}
                            {x.current && <span className="ml-2 rounded bg-blue-100 dark:bg-blue-950 px-1.5 py-0.5 text-[10px] font-semibold text-blue-800 dark:text-blue-300">{t('Tu lote')}</span>}
                            {x.units === d.best.max_profit_units && <span className="ml-2 rounded bg-emerald-100 dark:bg-emerald-950 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 dark:text-emerald-300">{t('Máx. utilidad')}</span>}
                            {x.units === d.best.safe_units && (
                              <span className="ml-2 rounded bg-amber-100 dark:bg-amber-950 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300">{t('Seguro (≥ {{p}})', { p: pct0(d.best.safe_probability) })}</span>
                            )}
                          </TableCell>
                          <TableCell className="text-right tabular-nums">{pct0(x.p_sold_deadline)}</TableCell>
                          <TableCell className="text-right">{day(x.sellout_p50)}</TableCell>
                          <TableCell className="text-right tabular-nums">{count(Math.round(x.leftover_mean))}</TableCell>
                          <TableCell className={`text-right tabular-nums ${x.profit_mean < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(x.profit_mean)}</TableCell>
                          <TableCell className={`text-right tabular-nums ${x.profit_p10 < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(x.profit_p10)}</TableCell>
                          <TableCell className="text-right tabular-nums">{pct0(x.p_loss)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>

              <LotCharts d={d} />

              <SweepCharts d={d} />

              <Card>
                <CardContent className="space-y-5 pt-6">
                  <div>
                    <h2 className="text-lg font-semibold">{t('¿Y si cambio el precio, los anuncios o el crecimiento?')}</h2>
                    <p className="text-muted-foreground text-xs">{t('Cada fila repite la simulación con ese único cambio; la fila resaltada es la actual.')}</p>
                  </div>
                  <SweepTable
                    title={t('Precio')}
                    first={t('Precio por unidad')}
                    rows={d.price_sweep.map((x) => ({
                      key: String(x.factor),
                      label: `${money(x.price)} (${x.factor === 1 ? t('actual') : `${x.factor > 1 ? '+' : ''}${Math.round((x.factor - 1) * 100)} %`})`,
                      base: x.factor === 1,
                      data: x,
                    }))}
                  />
                  <SweepTable
                    title={t('Presupuesto de anuncios')}
                    first={t('Presupuesto')}
                    rows={d.ads_sweep.map((x) => ({
                      key: String(x.factor),
                      label: `${money(x.budget)} (${x.factor === 1 ? t('actual') : `${Math.round(x.factor * 100)} %`})`,
                      base: x.factor === 1,
                      data: x,
                    }))}
                  />
                  <SweepTable
                    title={t('Crecimiento')}
                    first={t('Escenario')}
                    rows={d.growth_sweep.map((x) => ({
                      key: x.scenario,
                      label: `${scenarioLabel(x.scenario)} (${pct0(x.growth)})`,
                      base: Math.abs(x.growth - d.params.growth) < 1e-9,
                      data: x,
                    }))}
                  />
                </CardContent>
              </Card>

              <Card>
                <CardContent className="space-y-2 pt-6 text-sm">
                  <h2 className="text-lg font-semibold">{t('Con qué se calibró')}</h2>
                  <ul className="text-muted-foreground list-disc space-y-1 pl-5">
                    <li>
                      {t('Temporada base {{year}}: {{units}} unidades estimadas para este producto (datos hasta {{cutoff}}).', {
                        year: d.calibration.base_year,
                        units: count(Math.round(d.calibration.base_units)),
                        cutoff: day(d.calibration.cutoff),
                      })}
                    </li>
                    {d.calibration.growth.pair && (
                      <li>
                        {t('Crecimiento observado de {{a}} a {{b}}: {{g}}. Se aplica {{applied}} (frenado), porque el salto reciente incluye canales nuevos que no se repiten.', {
                          a: d.calibration.growth.pair[0],
                          b: d.calibration.growth.pair[1],
                          g: pct0(d.calibration.growth.observed),
                          applied: pct0(d.params.growth),
                        })}
                      </li>
                    )}
                    <li>
                      {t('Forma de la temporada: días relativos al Thanksgiving, mezclando años con más peso al reciente; los picos históricos más altos son {{peaks}}.', {
                        peaks: d.events
                          .filter((e) => e.key !== 'thanksgiving' && e.key !== 'custom')
                          .map((e) => `${eventLabel(e)} (${shortDay(e.date)})`)
                          .join(', '),
                      })}
                    </li>
                    <li>
                      {t('Anuncios: {{rho}} por unidad en la temporada base; respuesta de las ventas al gasto (beta) {{beta}}, {{source}}.', {
                        rho: money(d.calibration.ads.rho_ref),
                        beta: d.calibration.ads.beta.toFixed(2),
                        source: d.calibration.ads.beta_source === 'campaigns' ? t('medida en {{n}} campañas de Amazon', { n: d.calibration.ads.campaigns }) : t('valor típico'),
                      })}
                    </li>
                    <li>
                      {t('Precio de referencia {{price}}, comisiones {{fee}} y devoluciones {{refund}} de la venta, tomados de las liquidaciones reales.', {
                        price: money(d.calibration.price_ref),
                        fee: pct1(d.calibration.fee_rate),
                        refund: pct1(d.calibration.refund_rate),
                      })}
                    </li>
                    <li>{t('{{n}} simulaciones. Con otra semilla el resultado cambia un poco: los porcentajes tienen un margen de error de pocos puntos.', { n: count(d.params.n_sims) })}</li>
                  </ul>
                </CardContent>
              </Card>
            </>
          )}
        </div>
      </div>
      </div>

      {view === 'simulate' && (
        <div className="bg-background/95 fixed inset-x-0 bottom-0 z-30 border-t p-3 backdrop-blur lg:hidden">
          <Button className="w-full" disabled={!body || sim.loading || defs.loading} onClick={run}>
            {sim.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
            {sim.loading ? t('Simulando…') : t('Simular')}
          </Button>
        </div>
      )}
    </div>
  )
}
