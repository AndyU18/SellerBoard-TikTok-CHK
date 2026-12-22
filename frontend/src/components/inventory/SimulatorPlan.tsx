// Del lote al pedido y escenarios guardados del simulador de inventario. Importado por SimulatorLab.
// API: /api/inventory-simulator/order-plan y /api/inventory-simulator/scenarios (backend: inventory_simulator_order.py y
// inventory_simulator_scenarios*.py). El pedido solo se calcula: no crea órdenes. Los escenarios sí se guardan (permiso de edición).
import { useState, type ReactNode } from 'react'
import { Loader2, Play, Save, Trash2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  ALL_CHANNELS,
  inventorySimulator,
  type OrderPlanResponse,
  type OrderWarning,
  type ScenarioComparison,
  type ScenarioFull,
  type ScenarioList,
  type ScenarioMetric,
  type SimulateBody,
} from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const day = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—'
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function Kpi({ title, value, hint, tone }: { title: string; value: string; hint?: string; tone?: 'good' | 'bad' }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function Label({ children }: { children: ReactNode }) {
  return <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{children}</span>
}

// ------------------------------------------------------------------------------------------ pedido
function orderWarning(w: OrderWarning): string {
  switch (w.code) {
    case 'single_channel':
      return t('El lote es de un solo canal, pero se compara con las existencias de todos los canales y la bodega.')
    case 'no_planner_data':
      return t('Este producto no está en el planificador (sin existencias ni ventas recientes): el pedido sería el lote completo.')
    case 'pipeline_after_start':
      return t('La próxima llegada ({{date}}) es posterior al inicio de la temporada: esas unidades no cuentan a tiempo.', { date: day(w.date) })
    case 'no_recent_sales':
      return t('Sin ventas en los últimos 30 días: se supone que las existencias no bajan antes de la temporada.')
  }
}

export function OrderPlan({ body }: { body: SimulateBody | null }) {
  const [useOptimum, setUseOptimum] = useState(true)
  const [lead, setLead] = useState('60')
  const [run, setRun] = useState<{ data: OrderPlanResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const whole = body?.sku === ALL_CHANNELS

  const go = async () => {
    if (!body) return
    setRun({ data: null, loading: true, error: null })
    const lead_time_days = Math.min(Math.max(Math.round(Number(lead)) || 60, 1), 365)
    try {
      setRun({ data: await inventorySimulator.orderPlan({ ...body, use_optimum: useOptimum, lead_time_days }), loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const d = run.data
  const o = d?.order
  const p = d?.planner
  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Convierte el lote del simulador en un pedido: al lote le resta lo que ya hay en los canales, la bodega, el tránsito y la producción (del planificador) y te dice cuánto pedir y para cuándo.')}
          </p>
          {whole && <Callout tone="info">{t('El pedido se calcula por producto: elige un SKU en Simular.')}</Callout>}
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={useOptimum} onChange={(e) => setUseOptimum(e.target.checked)} />
              {t('Usar el lote óptimo (si no, el lote del plan)')}
            </label>
            <label className="block space-y-1">
              <Label>{t('Plazo de entrega (días)')}</Label>
              <Input className="w-28" inputMode="numeric" value={lead} onChange={(e) => setLead(e.target.value)} />
            </label>
            <Button disabled={!body || whole || run.loading} onClick={go}>
              {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
              {run.loading ? t('Calculando…') : t('Calcular pedido')}
            </Button>
          </div>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && (
        <>
          {d.warnings.map((w, i) => (
            <Callout key={i}>{orderWarning(w)}</Callout>
          ))}
          {o && p && (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                <Kpi
                  title={d.source === 'optimum' ? t('Lote óptimo') : t('Lote del plan')}
                  value={t('{{n}} u.', { n: count(d.lot) })}
                  hint={d.source === 'optimum' ? t('El plan tenía {{n}} u.', { n: count(d.plan_lot) }) : undefined}
                />
                <Kpi
                  title={t('Existencias al inicio')}
                  value={t('{{n}} u.', { n: count(Math.round(o.stock_at_start)) })}
                  hint={t('Hay {{a}} hoy y faltan {{b}} días para empezar', { a: count(p.supply_total), b: o.days_to_start })}
                />
                <Kpi
                  title={t('Pedido neto')}
                  value={t('{{n}} u.', { n: count(o.net_to_order) })}
                  tone={o.net_to_order > 0 ? undefined : 'good'}
                  hint={o.surplus > 0 ? t('Sobran {{n}} u. frente al lote', { n: count(o.surplus) }) : undefined}
                />
                <Kpi title={t('Pedir antes del')} value={day(o.order_by)} tone={o.late ? 'bad' : undefined} hint={o.late ? t('Llega tarde por {{n}} días', { n: o.days_late }) : undefined} />
                <Kpi title={t('Costo del pedido')} value={money(o.order_cost)} hint={t('{{c}} por unidad puesta en bodega', { c: money(d.landed_unit_cost) })} />
              </div>
              <Card>
                <CardContent className="space-y-3 pt-6">
                  <h2 className="text-lg font-semibold">{t('Lo que ya tiene el planificador')}</h2>
                  <Table>
                    <TableBody>
                      {(
                        [
                          [t('Vendible en los canales'), count(p.sellable)],
                          [t('En bodega (disponible)'), count(p.warehouse)],
                          [t('En tránsito'), count(p.transit)],
                          [t('En producción'), count(p.production)],
                          [t('Total'), count(p.supply_total)],
                          [t('Ritmo de venta actual (u. por día)'), p.daily_units.toFixed(1)],
                          [t('Se agota (sin pedir nada)'), p.stockout_date ? day(p.stockout_date) : '—'],
                          [t('Próxima llegada'), p.next_arrival ? day(p.next_arrival) : '—'],
                        ] as [string, string][]
                      ).map(([label, v]) => (
                        <TableRow key={label}>
                          <TableCell>{label}</TableCell>
                          <TableCell className="text-right tabular-nums">{v}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  <Hint>
                    {t('El planificador, por su cuenta, sugiere pedir {{n}} u. para cubrir plazo, colchón y días a cubrir con el ritmo actual; el pedido de arriba parte del lote de temporada.', { n: count(p.order_qty) })}
                  </Hint>
                </CardContent>
              </Card>
            </>
          )}
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------ escenarios
const METRIC_LABEL: Record<ScenarioMetric, () => string> = {
  units: () => t('Lote'),
  price: () => t('Precio'),
  ads_budget: () => t('Presupuesto de anuncios'),
  landed_unit_cost: () => t('Costo puesto en bodega por unidad'),
  profit_mean: () => t('Utilidad (promedio)'),
  profit_p10: () => t('Utilidad en el escenario malo (10 %)'),
  profit_p90: () => t('Utilidad en el escenario bueno (90 %)'),
  p_loss: () => t('Probabilidad de pérdida'),
  p_sold_deadline: () => t('Probabilidad de agotarse a tiempo'),
  sellout_p50: () => t('Se agota (mediana)'),
  units_sold_mean: () => t('Unidades vendidas'),
  leftover_mean: () => t('Sobrante'),
  lost_mean: () => t('Demanda perdida'),
  ads_spent_mean: () => t('Gasto en anuncios'),
  capital: () => t('Capital en inventario'),
}

function metricValue(key: ScenarioMetric, v: number | string | null | undefined): string {
  if (v == null) return key === 'sellout_p50' ? t('No se agota') : '—'
  if (key === 'sellout_p50') return day(String(v))
  const n = Number(v)
  switch (key) {
    case 'p_loss':
    case 'p_sold_deadline':
      return pct0(n)
    case 'units':
    case 'units_sold_mean':
    case 'leftover_mean':
    case 'lost_mean':
      return count(Math.round(n))
    default:
      return money(n)
  }
}

export function Scenarios({ body, sku, onLoad }: { body: SimulateBody | null; sku: string; onLoad: (plan: ScenarioFull['body']) => void }) {
  const [version, setVersion] = useState(0) // sube al guardar o borrar para recargar la lista
  const whole = sku === ALL_CHANNELS
  const list = useAsync<ScenarioList>(() => inventorySimulator.scenarios(whole ? undefined : sku), [sku, version])
  const [name, setName] = useState('')
  const [picked, setPicked] = useState<number[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [cmp, setCmp] = useState<ScenarioComparison | null>(null)

  const act = async (what: string, fn: () => Promise<void>) => {
    setBusy(what)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(null)
    }
  }
  const save = () =>
    act('save', async () => {
      if (!body) return
      await inventorySimulator.saveScenario({ ...body, name: name.trim() })
      setName('')
      setCmp(null)
      setVersion((v) => v + 1)
    })
  const remove = (id: number) =>
    act(`del${id}`, async () => {
      await inventorySimulator.deleteScenario(id)
      setPicked((p) => p.filter((x) => x !== id))
      setCmp(null)
      setVersion((v) => v + 1)
    })
  const load = (id: number) => act(`load${id}`, async () => onLoad((await inventorySimulator.scenario(id)).body))
  const compare = () => act('cmp', async () => setCmp(await inventorySimulator.compareScenarios(picked)))
  const toggle = (id: number) => {
    setCmp(null)
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < 6 ? [...p, id] : p))
  }

  const rows = list.data?.scenarios ?? []
  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Guarda el plan que tienes en Simular (con sus resultados de hoy) y compara varios lado a lado: lote, precio, anuncios, utilidad y riesgo.')}
          </p>
          {whole && <Callout tone="info">{t('Los escenarios se guardan por producto: elige un SKU en Simular.')}</Callout>}
          <div className="flex flex-wrap items-end gap-3">
            <label className="block space-y-1">
              <Label>{t('Nombre del escenario')}</Label>
              <Input className="w-64" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder={t('Por ejemplo: lote grande, precio −10 %')} />
            </label>
            <Button disabled={!body || whole || !name.trim() || busy !== null} onClick={save}>
              {busy === 'save' ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Save className="mr-2 size-4" />}
              {t('Guardar el plan actual')}
            </Button>
          </div>
          <ErrorAlert message={error ?? list.error} />
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">{whole ? t('Escenarios guardados (todos los productos)') : t('Escenarios guardados de {{sku}}', { sku })}</h2>
            <Button variant="outline" disabled={picked.length < 2 || busy !== null} onClick={compare}>
              {t('Comparar ({{n}})', { n: picked.length })}
            </Button>
          </div>
          {list.loading && <Loader2 className="size-4 animate-spin" />}
          {!list.loading && rows.length === 0 && <Hint>{t('Aún no hay escenarios guardados.')}</Hint>}
          {rows.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-8" />
                  <TableHead>{t('Escenario')}</TableHead>
                  {whole && <TableHead>{t('Producto')}</TableHead>}
                  <TableHead>{t('Guardado')}</TableHead>
                  <TableHead className="text-right">{t('Lote')}</TableHead>
                  <TableHead className="text-right">{t('Utilidad (promedio)')}</TableHead>
                  <TableHead className="text-right">{t('Probabilidad de pérdida')}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell>
                      <input type="checkbox" aria-label={t('Elegir {{name}}', { name: s.name })} checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                    </TableCell>
                    <TableCell className="font-medium">
                      {s.name}
                      {s.channel && <span className="text-muted-foreground ml-2 text-[11px]">{s.channel === ALL_CHANNELS ? t('Todos los canales (suma)') : channelLabel(s.channel)}</span>}
                    </TableCell>
                    {whole && <TableCell>{s.sku}</TableCell>}
                    <TableCell>{day(s.created_at)}</TableCell>
                    <TableCell className="text-right tabular-nums">{metricValue('units', s.summary.units)}</TableCell>
                    <TableCell className="text-right tabular-nums">{metricValue('profit_mean', s.summary.profit_mean)}</TableCell>
                    <TableCell className="text-right tabular-nums">{metricValue('p_loss', s.summary.p_loss)}</TableCell>
                    <TableCell className="space-x-1 text-right whitespace-nowrap">
                      <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => load(s.id)}>
                        {t('Cargar en Simular')}
                      </Button>
                      <Button size="icon" variant="ghost" aria-label={t('Borrar {{name}}', { name: s.name })} disabled={busy !== null} onClick={() => remove(s.id)}>
                        <Trash2 className="size-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {cmp && (
        <Card>
          <CardContent className="space-y-3 pt-6">
            <h2 className="text-lg font-semibold">{t('Comparación lado a lado')}</h2>
            {cmp.cutoffs.length > 1 && (
              <Callout>{t('Los escenarios se calcularon con cortes de datos distintos ({{cuts}}): vuelve a cargarlos y a guardarlos para compararlos con el mismo historial.', { cuts: cmp.cutoffs.map(day).join(', ') })}</Callout>
            )}
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead />
                  {cmp.scenarios.map((s) => (
                    <TableHead key={s.id} className="text-right">
                      {s.name}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {cmp.metrics.map((m) => (
                  <TableRow key={m.key}>
                    <TableCell className="font-medium">{METRIC_LABEL[m.key]()}</TableCell>
                    {m.values.map((v, i) => (
                      <TableCell key={cmp.scenarios[i].id} className={`text-right tabular-nums ${m.best === i ? 'bg-emerald-50 font-semibold text-emerald-700 dark:text-emerald-300 dark:bg-emerald-950/40' : ''}`}>
                        {metricValue(m.key, v)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Hint>{t('En verde, el mejor de cada fila (solo donde hay un sentido claro: más utilidad, menos pérdida, menos sobrante).')}</Hint>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
