// Reposiciones escalonadas y metas que sugieren el lote, del laboratorio del simulador. Importado por SimulatorLab.
// API: POST /api/inventory-simulator/staged y /goals (backend: inventory_simulator_supply.py). Solo calcula: no guarda nada.
import { useState } from 'react'
import { Loader2, Play, Plus, Trash2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisMoney, axisPct, ChartCard, COLOR } from '@/components/charts/kit'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  ALL_CHANNELS,
  GOAL_KEYS,
  inventorySimulator,
  MAX_RESTOCKS,
  type GoalKey,
  type GoalRow,
  type GoalsBody,
  type GoalsResponse,
  type SimulateBody,
  type StagedResponse,
  type StagedWarning,
} from '@/lib/inventorySimulator'
import { dl, t } from '@/i18n'

type Run<T> = { data: T | null; loading: boolean; error: string | null }
const IDLE = { data: null, loading: false, error: null }

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signedMoney = (v: number) => `${v >= 0 ? '+' : '−'}${money(Math.abs(v))}`
const signedCount = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${count(Math.abs(v))}`
const signedPoints = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)} pts`
const day = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—'
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const addDays = (from: string | undefined, n: number) => {
  const d = from ? new Date(`${from}T00:00:00`) : new Date()
  d.setDate(d.getDate() + n)
  return iso(d)
}

export function stagedWarning(w: StagedWarning): string {
  switch (w.code) {
    case 'restock_after_horizon':
      return t('La reposición del {{date}} llega después del fin del horizonte: no se tomó en cuenta.', { date: day(w.date) })
    case 'restock_before_start':
      return t('La reposición del {{date}} llega antes del inicio de venta: se tomó como parte del lote inicial.', { date: day(w.date) })
    case 'delayed_past_horizon':
      return t('Con el retraso, la reposición del {{date}} llega después del fin del horizonte: no se vendió.', { date: day(w.date) })
  }
}

// ------------------------------------------------------------------------------------------ reposiciones
export interface RestockRow {
  day: string
  units: string
}

export function StagedPlan({ body }: { body: SimulateBody | null }) {
  const [rows, setRows] = useState<RestockRow[]>([])
  const [run, setRun] = useState<Run<StagedResponse>>(IDLE)
  const [delay, setDelay] = useState('')
  const [initialDelay, setInitialDelay] = useState('')
  const [maxRestocks, setMaxRestocks] = useState('3')
  const [earliest, setEarliest] = useState('')
  const [found, setFound] = useState<{ gain: number; evaluations: number } | null>(null)
  const delays = () => ({ delay_days: Math.max(0, Math.round(Number(delay) || 0)), initial_delay_days: Math.max(0, Math.round(Number(initialDelay) || 0)) })
  const set = (i: number, patch: Partial<RestockRow>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  const add = () => setRows((rs) => [...rs, { day: addDays(rs.at(-1)?.day ?? body?.start, 30), units: '' }])

  const go = async () => {
    if (!body) return
    const restocks = rows.map((r) => ({ day: r.day, units: Math.round(Number(r.units)) }))
    if (restocks.length === 0 || restocks.some((r) => !r.day || !(r.units >= 1))) {
      setRun({ data: null, loading: false, error: t('Cada reposición necesita fecha y unidades (al menos 1).') })
      return
    }
    setRun({ data: null, loading: true, error: null })
    setFound(null)
    try {
      setRun({ data: await inventorySimulator.staged({ ...body, restocks, ...delays() }), loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const suggest = async () => {
    if (!body) return
    setRun({ data: null, loading: true, error: null })
    setFound(null)
    try {
      const r = await inventorySimulator.suggestRestocks({
        ...body,
        max_restocks: Math.min(MAX_RESTOCKS, Math.max(1, Math.round(Number(maxRestocks) || 3))),
        earliest: earliest || undefined,
        delay_days: delays().delay_days,
      })
      setRows(r.suggested.map((x) => ({ day: x.date, units: String(x.units) })))
      setFound({ gain: r.search.gain_estimate, evaluations: r.search.evaluations })
      setRun({ data: r, loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const d = run.data
  const s = d?.staged
  const one = d?.single
  const chart = d && s && one ? s.inventory.map((p, i) => ({ label: shortDay(p.date), p10: Math.round(p.p10), p50: Math.round(p.p50), p90: Math.round(p.p90), single: Math.round(one.inventory[i]?.p50 ?? 0) })) : []

  const lines: { label: string; staged: string; single: string; delta: string; good: boolean | null }[] =
    d && s && one
      ? [
          { label: t('Utilidad esperada'), staged: money(s.profit.mean), single: money(one.profit.mean), delta: signedMoney(d.delta.profit_mean), good: d.delta.profit_mean > 0 ? true : d.delta.profit_mean < 0 ? false : null },
          { label: t('Utilidad en el escenario malo (10 %)'), staged: money(s.profit.p10), single: money(one.profit.p10), delta: signedMoney(d.delta.profit_p10), good: d.delta.profit_p10 > 0 ? true : d.delta.profit_p10 < 0 ? false : null },
          { label: t('Demanda atendida'), staged: pct0(s.fill_rate), single: pct0(one.fill_rate), delta: signedPoints(d.delta.fill_rate), good: d.delta.fill_rate > 0 ? true : d.delta.fill_rate < 0 ? false : null },
          { label: t('Probabilidad de quedarte sin stock'), staged: pct0(s.p_stockout), single: pct0(one.p_stockout), delta: signedPoints(d.delta.p_stockout), good: d.delta.p_stockout < 0 ? true : d.delta.p_stockout > 0 ? false : null },
          { label: t('Sobrante promedio'), staged: `${count(s.leftover.mean)} u.`, single: `${count(one.leftover.mean)} u.`, delta: `${signedCount(d.delta.leftover_mean)} u.`, good: d.delta.leftover_mean < 0 ? true : d.delta.leftover_mean > 0 ? false : null },
          { label: t('Demanda perdida promedio'), staged: `${count(s.lost_demand.mean)} u.`, single: `${count(one.lost_demand.mean)} u.`, delta: `${signedCount(s.lost_demand.mean - one.lost_demand.mean)} u.`, good: s.lost_demand.mean < one.lost_demand.mean ? true : s.lost_demand.mean > one.lost_demand.mean ? false : null },
          { label: t('Capital comprometido'), staged: money(s.capital), single: money(one.capital), delta: signedMoney(s.capital - one.capital), good: null },
        ]
      : []

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('El lote de arriba llega al inicio de la temporada; aquí agregas reposiciones que llegan después (hasta {{n}}). Se compara contra traer el mismo total de unidades todo junto al inicio. Las ventas que no se pueden atender por falta de stock se pierden.', { n: MAX_RESTOCKS })}
          </p>
          {body?.sku === ALL_CHANNELS && <Callout tone="info">{t('Con toda la marca, las reposiciones se reparten igual que el lote entre los canales.')}</Callout>}
          {rows.length === 0 && <Hint>{t('Todavía no hay reposiciones: agrega la primera.')}</Hint>}
          <div className="space-y-2">
            {rows.map((r, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 sm:max-w-md">
                <label className="block space-y-1">
                  <Label>{t('Llega el')}</Label>
                  <Input type="date" value={r.day} onChange={(e) => set(i, { day: e.target.value })} />
                </label>
                <label className="block space-y-1">
                  <Label>{t('Unidades')}</Label>
                  <Input inputMode="numeric" value={r.units} onChange={(e) => set(i, { units: e.target.value })} />
                </label>
                <Button variant="outline" size="icon" aria-label={t('Quitar reposición')} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:max-w-md">
            <label className="block space-y-1">
              <Label>{t('Retraso del lote inicial (días)')}</Label>
              <Input inputMode="numeric" value={initialDelay} placeholder="0" onChange={(e) => setInitialDelay(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Retraso de cada reposición (días)')}</Label>
              <Input inputMode="numeric" value={delay} placeholder="0" onChange={(e) => setDelay(e.target.value)} />
            </label>
          </div>
          <Hint>{t('Riesgo de proveedor: con retraso, los lotes llegan después de lo planeado y se mide cuánta venta se pierde por eso.')}</Hint>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" disabled={rows.length >= MAX_RESTOCKS} onClick={add}>
              <Plus className="mr-2 size-4" />
              {t('Agregar reposición')}
            </Button>
            <Button disabled={!body || run.loading} onClick={go}>
              {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
              {run.loading ? t('Calculando…') : t('Simular reposiciones')}
            </Button>
          </div>
          <div className="flex flex-wrap items-end gap-2 border-t pt-3">
            <label className="block w-28 space-y-1">
              <Label>{t('Máx. reposiciones')}</Label>
              <Input inputMode="numeric" value={maxRestocks} onChange={(e) => setMaxRestocks(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Primera llegada posible')}</Label>
              <Input type="date" value={earliest} onChange={(e) => setEarliest(e.target.value)} />
            </label>
            <Button variant="outline" disabled={!body || run.loading} onClick={suggest}>
              {t('Sugerir reposiciones')}
            </Button>
          </div>
          <Hint>{t('Busca cuándo y cuánto reponer para maximizar la utilidad esperada con el lote inicial fijo; llena la tabla de arriba para que la ajustes.')}</Hint>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && s && one && (
        <>
          {d.warnings.map((w, i) => (
            <Callout key={i}>{stagedWarning(w)}</Callout>
          ))}
          {found && (
            <Callout tone="info">
              {found.gain > 0
                ? t('Sugerencia: {{n}} reposiciones que suman {{profit}} de utilidad esperada frente a no reponer ({{ev}} alternativas probadas).', { n: count(d.lots.length - 1), profit: signedMoney(found.gain), ev: count(found.evaluations) })
                : t('Reponer no mejora la utilidad esperada de forma clara: el lote inicial ya cubre la temporada.')}
            </Callout>
          )}
          {d.delay && (
            <Callout tone={d.delay.profit_mean < 0 ? 'warning' : 'info'}>
              {t('El retraso cuesta {{profit}} de utilidad esperada ({{p10}} en el escenario malo), {{lost}} u. de demanda perdida y {{fill}} de demanda atendida.', {
                profit: signedMoney(d.delay.profit_mean),
                p10: signedMoney(d.delay.profit_p10),
                lost: signedCount(d.delay.lost_demand_mean),
                fill: signedPoints(d.delay.fill_rate),
              })}
            </Callout>
          )}
          <Callout tone={d.delta.profit_mean > 0 ? 'info' : 'warning'}>
            {d.delta.profit_mean > 0
              ? t('Escalonar mejora la utilidad esperada en {{profit}} y el sobrante cambia {{left}} u. frente a traer las {{total}} u. juntas.', { profit: money(d.delta.profit_mean), left: signedCount(d.delta.leftover_mean), total: count(d.params.total_units) })
              : t('Escalonar no mejora la utilidad esperada ({{profit}}) frente a traer las {{total}} u. juntas: cada llegada extra cuesta costo fijo y arriesga faltantes.', { profit: signedMoney(d.delta.profit_mean), total: count(d.params.total_units) })}
          </Callout>

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Lotes que llegan')} value={count(s.lots)} hint={t('{{n}} u. en total', { n: count(s.units) })} />
            <Kpi title={t('Utilidad esperada')} value={money(s.profit.mean)} tone={d.delta.profit_mean >= 0 ? 'good' : 'bad'} hint={t('{{d}} contra todo junto', { d: signedMoney(d.delta.profit_mean) })} />
            <Kpi title={t('Demanda atendida')} value={pct0(s.fill_rate)} hint={t('{{p}} de quedarte sin stock', { p: pct0(s.p_stockout) })} />
            <Kpi title={t('Primer faltante típico')} value={s.first_stockout ? day(s.first_stockout) : t('Casi nunca')} hint={t('{{n}} días sin stock en promedio', { n: s.stockout_days.mean.toFixed(1) })} />
          </div>

          <ChartCard
            title={t('Inventario durante la temporada')}
            subtitle={t('Azul: inventario típico con reposiciones, con su rango de 10 % a 90 %. Gris: lo mismo si todo llega al inicio.')}
            filename="simulador-reposiciones"
            csv={chart.map((x) => ({ fecha: x.label, p10: x.p10, mediana: x.p50, p90: x.p90, todo_junto: x.single }))}
          >
            <ComboChart
              data={chart}
              xKey="label"
              height={280}
              leftFormat={(v) => count(v)}
              series={[
                { key: 'p90', label: t('Inventario alto (90 %)'), type: 'line', color: '#93c5fd', format: count },
                { key: 'p50', label: t('Inventario típico'), type: 'line', color: COLOR.blue, format: count },
                { key: 'p10', label: t('Inventario bajo (10 %)'), type: 'line', color: '#bfdbfe', format: count },
                { key: 'single', label: t('Todo junto (típico)'), type: 'line', color: COLOR.neutral, format: count },
              ]}
            />
          </ChartCard>

          <div className="grid gap-4 xl:grid-cols-[1fr_2fr]">
            <Card>
              <CardContent className="overflow-x-auto pt-4">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Llega el')}</TableHead>
                      <TableHead className="text-right">{t('Unidades')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {d.lots.map((l, i) => (
                      <TableRow key={`${l.date}-${i}`}>
                        <TableCell>
                          {day(l.date)}
                          {i === 0 && <span className="text-muted-foreground ml-2 text-xs">{t('lote inicial')}</span>}
                          {l.planned !== l.date && <span className="text-muted-foreground ml-2 text-xs">{t('planeado {{date}}', { date: day(l.planned) })}</span>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{count(l.units)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="overflow-x-auto pt-4">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Indicador')}</TableHead>
                      <TableHead className="text-right">{t('Con reposiciones')}</TableHead>
                      <TableHead className="text-right">{t('Todo junto')}</TableHead>
                      <TableHead className="text-right">{t('Diferencia')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {lines.map((l) => (
                      <TableRow key={l.label}>
                        <TableCell>{l.label}</TableCell>
                        <TableCell className="text-right whitespace-nowrap tabular-nums">{l.staged}</TableCell>
                        <TableCell className="text-right whitespace-nowrap tabular-nums">{l.single}</TableCell>
                        <TableCell className={`text-right whitespace-nowrap tabular-nums ${l.good === true ? 'text-emerald-600 dark:text-emerald-400' : l.good === false ? 'text-red-600 dark:text-red-400' : ''}`}>{l.delta}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </div>
          <Hint>{t('Se simulan {{n}} temporadas posibles con la misma demanda en los dos casos, así que la diferencia es de verdad por el escalonado y no por azar.', { n: count(d.params.n_sims) })}</Hint>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------ metas
const PERCENT_GOALS: GoalKey[] = ['service_level', 'fill_rate', 'min_deadline_prob', 'max_loss_prob']

const goalLabel = (k: GoalKey) =>
  ({
    service_level: t('Nivel de servicio (probabilidad de no agotarte)'),
    fill_rate: t('Demanda atendida'),
    min_deadline_prob: t('Probabilidad de agotarte antes de la fecha límite'),
    max_loss_prob: t('Probabilidad máxima de perder dinero'),
    min_profit: t('Utilidad esperada mínima'),
    min_profit_p10: t('Utilidad mínima en el escenario malo (10 %)'),
  })[k]

const goalHint = (k: GoalKey) =>
  ({
    service_level: t('Ej. 90 = en 9 de 10 temporadas no se agota'),
    fill_rate: t('Ej. 95 = se atiende el 95 % de la demanda'),
    min_deadline_prob: t('Ej. 80 = 8 de 10 veces se agota a tiempo'),
    max_loss_prob: t('Ej. 5 = pierdes dinero en 1 de 20'),
    min_profit: t('En dólares'),
    min_profit_p10: t('En dólares; puede ser 0'),
  })[k]

const goalValue = (k: GoalKey, v: number) => (PERCENT_GOALS.includes(k) ? pct0(v) : money(v))
const goalSide = (k: GoalKey) => (k === 'max_loss_prob' ? t('como máximo') : t('al menos'))

function goalMet(key: GoalKey, target: number, row: GoalRow): boolean {
  switch (key) {
    case 'service_level':
      return row.service_level >= target
    case 'fill_rate':
      return row.fill_rate >= target
    case 'min_profit':
      return row.profit_mean >= target
    case 'min_profit_p10':
      return row.profit_p10 >= target
    case 'max_loss_prob':
      return row.p_loss <= target
    case 'min_deadline_prob':
      return row.p_sold_deadline >= target
  }
}

export function GoalSeek({ body, onUseUnits }: { body: SimulateBody | null; onUseUnits: (units: number) => void }) {
  const [vals, setVals] = useState<Record<GoalKey, string>>({ service_level: '', fill_rate: '', min_profit: '', min_profit_p10: '', max_loss_prob: '', min_deadline_prob: '' })
  const [run, setRun] = useState<Run<GoalsResponse>>(IDLE)

  const go = async () => {
    if (!body) return
    const goals: Partial<Record<GoalKey, number>> = {}
    for (const k of GOAL_KEYS) {
      if (vals[k].trim() === '') continue
      const n = Number(vals[k].replace(',', '.'))
      if (!Number.isFinite(n)) {
        setRun({ data: null, loading: false, error: t('{{goal}}: escribe un número.', { goal: goalLabel(k) }) })
        return
      }
      goals[k] = PERCENT_GOALS.includes(k) ? n / 100 : n
    }
    if (Object.keys(goals).length === 0) {
      setRun({ data: null, loading: false, error: t('Fija al menos una meta.') })
      return
    }
    setRun({ data: null, loading: true, error: null })
    try {
      const request: GoalsBody = { ...body, ...goals }
      setRun({ data: await inventorySimulator.goals(request), loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const d = run.data
  const pick: GoalRow | null = d ? (d.recommended ?? d.closest) : null
  const metCount = d && pick ? d.goals.filter((g) => goalMet(g.key, g.target, pick)).length : 0
  const curve = (d?.curve ?? []).map((r) => ({ label: count(r.units), profit: Math.round(r.profit_mean), p10: Math.round(r.profit_p10), service: r.service_level, fill: r.fill_rate }))

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Dices qué quieres lograr y el simulador busca el lote más chico que lo cumple. Deja en blanco lo que no te importe; con varias metas, el lote debe cumplirlas todas a la vez.')}
          </p>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {GOAL_KEYS.map((k) => (
              <label key={k} className="block space-y-1">
                <Label>{goalLabel(k)}</Label>
                <Input inputMode="decimal" value={vals[k]} placeholder={goalHint(k)} onChange={(e) => setVals((v) => ({ ...v, [k]: e.target.value }))} />
              </label>
            ))}
          </div>
          <Button disabled={!body || run.loading} onClick={go}>
            {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
            {run.loading ? t('Buscando…') : t('Sugerir lote')}
          </Button>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && pick && (
        <>
          <Callout tone={d.recommended ? 'info' : 'warning'}>
            <div className="space-y-1">
              <div className="text-base font-semibold">
                {d.recommended ? t('Lote sugerido: {{n}} u.', { n: count(pick.units) }) : t('Ningún lote cumple todas las metas a la vez')}
              </div>
              {d.recommended ? (
                <p>
                  {t('Es el lote más chico que cumple las {{k}} metas. Utilidad esperada {{profit}} (escenario malo {{bad}}), {{service}} de no agotarte y {{loss}} de perder dinero.', {
                    k: d.goals.length,
                    profit: money(pick.profit_mean),
                    bad: money(pick.profit_p10),
                    service: pct0(pick.service_level),
                    loss: pct0(pick.p_loss),
                  })}
                  {d.feasible && d.feasible.max_units > pick.units && ' ' + t('Cualquier lote hasta {{n}} u. también las cumple.', { n: count(d.feasible.max_units) })}
                </p>
              ) : (
                <p>
                  {t('El más cercano es {{n}} u., que cumple {{met}} de {{total}} metas. Prueba bajar alguna meta o cambia el precio y los anuncios en Simular.', { n: count(pick.units), met: metCount, total: d.goals.length })}
                </p>
              )}
              <Button size="sm" variant="outline" onClick={() => onUseUnits(pick.units)}>
                {t('Usar {{n}} u. en el plan', { n: count(pick.units) })}
              </Button>
            </div>
          </Callout>

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Utilidad esperada')} value={money(pick.profit_mean)} tone={pick.profit_mean >= 0 ? 'good' : 'bad'} hint={t('máxima posible {{p}}', { p: money(d.best_profit.profit_mean) })} />
            <Kpi title={t('Escenario malo (10 %)')} value={money(pick.profit_p10)} tone={pick.profit_p10 >= 0 ? 'good' : 'bad'} />
            <Kpi title={t('Nivel de servicio')} value={pct0(pick.service_level)} hint={t('demanda atendida {{p}}', { p: pct0(pick.fill_rate) })} />
            <Kpi title={t('Capital comprometido')} value={money(pick.capital)} hint={t('sobrante {{n}} u.', { n: count(pick.leftover_mean) })} />
          </div>

          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Meta')}</TableHead>
                    <TableHead className="text-right">{t('Objetivo')}</TableHead>
                    <TableHead className="text-right">{t('Lote mínimo que la cumple')}</TableHead>
                    <TableHead className="text-right">{t('Lote máximo que la cumple')}</TableHead>
                    <TableHead className="text-right">{t('Con el lote del plan ({{n}} u.)', { n: count(d.params.reference_units) })}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.goals.map((g) => (
                    <TableRow key={g.key}>
                      <TableCell>{goalLabel(g.key)}</TableCell>
                      <TableCell className="text-right whitespace-nowrap tabular-nums">{goalSide(g.key)} {goalValue(g.key, g.target)}</TableCell>
                      <TableCell className="text-right tabular-nums">{g.min_units == null ? t('Ninguno') : `${count(g.min_units)} u.`}</TableCell>
                      <TableCell className="text-right tabular-nums">{g.max_units == null ? '—' : `${count(g.max_units)} u.`}</TableCell>
                      <TableCell className={`text-right ${g.met_at_reference ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'}`}>{g.met_at_reference ? t('Cumple') : t('No cumple')}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <ChartCard
            title={t('Qué pasa según el lote')}
            subtitle={t('Líneas de dinero (eje izquierdo): utilidad esperada y escenario malo. Líneas de porcentaje (eje derecho): nivel de servicio y demanda atendida.')}
            filename="simulador-metas"
            csv={(d.curve ?? []).map((r) => ({ unidades: r.units, utilidad: Math.round(r.profit_mean), utilidad_p10: Math.round(r.profit_p10), servicio: r.service_level, demanda_atendida: r.fill_rate, perdida: r.p_loss }))}
          >
            <ComboChart
              data={curve}
              xKey="label"
              height={280}
              leftFormat={axisMoney}
              rightFormat={axisPct}
              series={[
                { key: 'profit', label: t('Utilidad esperada'), type: 'line', color: COLOR.good, format: money },
                { key: 'p10', label: t('Escenario malo (10 %)'), type: 'line', color: COLOR.bad, format: money },
                { key: 'service', label: t('Nivel de servicio'), type: 'line', axis: 'right', color: COLOR.blue, format: pct0 },
                { key: 'fill', label: t('Demanda atendida'), type: 'line', axis: 'right', color: COLOR.amber, format: pct0 },
              ]}
            />
          </ChartCard>
          <Hint>{t('El nivel de servicio es la probabilidad de no agotarte en toda la temporada; la demanda atendida es la parte de las ventas posibles que sí pudiste cubrir. Se simulan {{n}} temporadas posibles por cada lote probado.', { n: count(d.params.n_sims) })}</Hint>
        </>
      )}
    </div>
  )
}
