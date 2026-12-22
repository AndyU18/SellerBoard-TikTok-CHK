// Comparador de planes de lote y precio: ¿conviene más vender 10 000 unidades a $X o 2 000 a $Y? Cada plan corre las mismas
// simulaciones con los mismos supuestos; se comparan utilidad, riesgo, capital y ventas. Una vista general (mezcla de canales)
// y una por canal. Importado por App.tsx. API: POST /api/inventory-simulator/compare-plans (backend: inventory_simulator_plans.py)
// y GET /defaults para los valores calibrados. Solo calcula: no guarda nada.
import { useEffect, useMemo, useState } from 'react'
import { Loader2, Play, Plus, X } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, PALETTE } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { inventorySimulator, MAX_PLANS, type ComparePlansResponse, type PlanInput, type PlanResult } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const MIN_PLANS = 2

type Row = { name: string; units: string; price: string; ads: string }
const EMPTY_ROW: Row = { name: '', units: '', price: '', ads: '' }

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const day = (iso: string | null | undefined) => (iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : t('No se agota'))
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const num = (s: string): number | undefined => {
  const v = s.trim() === '' ? NaN : Number(s)
  return Number.isFinite(v) && v >= 0 ? v : undefined
}
const signed = (v: number, f: (n: number) => string) => `${v > 0 ? '+' : ''}${f(v)}`
const letter = (i: number) => String.fromCharCode(65 + i)
/** El nombre que puso el usuario o, si lo dejó vacío, "Plan A", "Plan B"… (en el idioma de la pantalla). */
const planLabel = (name: string, i: number) => name.trim() || t('Plan {{n}}', { n: letter(i) })

export function InventoryPlans() {
  const [channel, setChannel] = useState<string | null>(null) // null = general (mezcla de canales)
  const [sku, setSku] = useState<string | null>(null)
  const [rows, setRows] = useState<Row[]>([{ ...EMPTY_ROW }, { ...EMPTY_ROW }])
  const [start, setStart] = useState('')
  const [deadline, setDeadline] = useState('')
  const [cost, setCost] = useState('')
  const [run, setRun] = useState<{ data: ComparePlansResponse | null; loading: boolean; error: string | null; names: string[] }>({ data: null, loading: false, error: null, names: [] })

  const defs = useAsync(() => inventorySimulator.defaults(sku ?? ALL, channel ?? undefined), [sku, channel])
  const skus = defs.data?.skus ?? []

  // al abrir: el producto que más vendió la última temporada
  useEffect(() => {
    if (sku === null && skus.length) setSku(skus[0].sku)
  }, [sku, skus])

  // al cambiar de producto o de canal, dos planes de ejemplo con los valores calibrados (el segundo: lote menor, precio mayor)
  useEffect(() => {
    const d = defs.data
    if (!d || sku === null || d.calibration.scope !== sku || (d.channel ?? null) !== channel) return
    const x = d.defaults
    setRows([
      { name: '', units: String(x.units), price: String(x.price), ads: '' },
      { name: '', units: String(Math.max(10, Math.round(x.units / 5))), price: (x.price * 1.2).toFixed(2), ads: '' },
    ])
    setStart(x.start)
    setDeadline('')
    setCost('')
    setRun({ data: null, loading: false, error: null, names: [] })
  }, [defs.data, sku, channel])

  const set = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  const body = useMemo(() => {
    const plans: PlanInput[] = []
    for (const r of rows) {
      const units = num(r.units)
      if (units == null || units < 1) return null
      plans.push({ name: r.name.trim(), units: Math.round(units), price: num(r.price) || undefined, ads_budget: num(r.ads) })
    }
    return sku && plans.length >= MIN_PLANS ? { sku, channel: channel ?? undefined, start: start || undefined, deadline: deadline || undefined, unit_cost: num(cost), plans } : null
  }, [rows, sku, channel, start, deadline, cost])

  const go = async () => {
    if (!body) {
      setRun((r) => ({ ...r, error: t('Cada plan necesita un lote de al menos 1 unidad.') }))
      return
    }
    setRun({ data: null, loading: true, error: null, names: rows.map((r, i) => planLabel(r.name, i)) })
    try {
      const data = await inventorySimulator.comparePlans(body)
      setRun({ data, loading: false, error: null, names: rows.map((r, i) => planLabel(r.name, i)) })
    } catch (e) {
      setRun({ data: null, loading: false, error: e instanceof Error ? e.message : String(e), names: [] })
    }
  }

  const d = run.data
  const names = run.names
  const cal = defs.data?.defaults

  const curve = useMemo(() => (d ? d.curve.map((c) => ({ label: shortDay(c.date), ...Object.fromEntries(c.sold.map((v, i) => [`p${i}`, Math.round(v)])) })) : []), [d])
  const hist = useMemo(
    () =>
      d
        ? d.histogram.share[0].map((_, k) => ({
            label: money((d.histogram.edges[k] + d.histogram.edges[k + 1]) / 2),
            ...Object.fromEntries(d.histogram.share.map((s, i) => [`p${i}`, Number((s[k] * 100).toFixed(1))])),
          }))
        : [],
    [d],
  )

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Comparador de planes de precio')}</h1>
      <Hint>
        {t('Pon dos o más planes (por ejemplo 10 000 unidades a $X contra 2 000 a $Y) y compáralos con las mismas simulaciones: utilidad esperada y en el escenario malo, probabilidad de perder, de agotarse a tiempo, capital invertido y ventas. Cada canal tiene su propia vista y hay una general con la mezcla de canales.')}
      </Hint>

      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist">
        <Button role="tab" aria-selected={channel === null} size="sm" variant={channel === null ? 'default' : 'outline'} onClick={() => setChannel(null)}>
          {t('General')}
        </Button>
        {CHANNELS.map((c) => (
          <Button key={c} role="tab" aria-selected={channel === c} size="sm" variant={channel === c ? 'default' : 'outline'} onClick={() => setChannel(c)}>
            {channelLabel(c)}
          </Button>
        ))}
      </div>

      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="grid grid-cols-2 gap-3 sm:max-w-2xl sm:grid-cols-4">
            <label className="col-span-2 block space-y-1 sm:col-span-1">
              <Label>{t('Producto')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku ?? ''} onChange={(e) => setSku(e.target.value)}>
                {skus.map((s) => (
                  <option key={s.sku} value={s.sku}>
                    {t('{{sku}} · {{units}} u. la última temporada', { sku: s.sku, units: count(s.season_units) })}
                  </option>
                ))}
                <option value={ALL}>{t('Toda la marca')}</option>
              </select>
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
          </div>

          <div className="space-y-2">
            <div className="text-muted-foreground hidden grid-cols-[1.2fr_1fr_1fr_1fr_auto] gap-2 text-[11px] font-semibold tracking-wide uppercase sm:grid">
              <span>{t('Plan')}</span>
              <span>{t('Unidades a traer')}</span>
              <span>{t('Precio por unidad ($)')}</span>
              <span>{t('Presupuesto de anuncios ($)')}</span>
              <span className="w-9" />
            </div>
            {rows.map((r, i) => (
              <div key={i} className="grid grid-cols-2 items-center gap-2 sm:grid-cols-[1.2fr_1fr_1fr_1fr_auto]">
                <Input className="col-span-2 sm:col-span-1" value={r.name} placeholder={planLabel('', i)} aria-label={t('Nombre del plan')} onChange={(e) => set(i, { name: e.target.value })} />
                <Input inputMode="numeric" value={r.units} aria-label={t('Unidades a traer')} onChange={(e) => set(i, { units: e.target.value })} />
                <Input inputMode="decimal" value={r.price} placeholder={cal ? String(cal.price) : ''} aria-label={t('Precio por unidad ($)')} onChange={(e) => set(i, { price: e.target.value })} />
                <Input inputMode="decimal" value={r.ads} placeholder={cal ? String(Math.round(cal.ads_budget)) : ''} aria-label={t('Presupuesto de anuncios ($)')} onChange={(e) => set(i, { ads: e.target.value })} />
                <Button variant="ghost" size="icon" aria-label={t('Quitar plan')} disabled={rows.length <= MIN_PLANS} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>
                  <X className="size-4" />
                </Button>
              </div>
            ))}
            <p className="text-muted-foreground text-[11px]">{t('Precio o anuncios vacíos = el valor calibrado con tu historial (el gris). El costo, las comisiones, el crecimiento y la incertidumbre son los mismos para todos los planes.')}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" disabled={rows.length >= MAX_PLANS} onClick={() => setRows((rs) => [...rs, { ...EMPTY_ROW, units: rs.at(-1)?.units ?? '', price: rs.at(-1)?.price ?? '' }])}>
              <Plus className="mr-2 size-4" />
              {t('Agregar plan')}
            </Button>
            <Button disabled={run.loading || defs.loading || !body} onClick={go}>
              {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
              {run.loading ? t('Comparando…') : t('Comparar planes')}
            </Button>
          </div>
          <ErrorAlert message={defs.error} />
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {!d && !run.loading && !run.error && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">{t('Ajusta los planes y pulsa Comparar planes.')}</CardContent>
        </Card>
      )}

      {d && <Results d={d} names={names} curve={curve} hist={hist} />}
    </div>
  )
}

function Verdict({ d, names }: { d: ComparePlansResponse; names: string[] }) {
  const v = d.verdict
  const win = d.plans[v.winner]
  const safe = d.plans[v.safest]
  const nm = (p: PlanResult) => names[p.index] ?? planLabel(p.name, p.index)
  if (!v.clear) {
    return (
      <Callout tone="info">
        {t('No hay una diferencia clara en la utilidad esperada entre los planes (la mejor, {{name}}, apenas supera al resto por {{margin}}): decide por capital, riesgo y rapidez de venta.', { name: nm(win), margin: money(v.margin) })}
      </Callout>
    )
  }
  if (v.agree) {
    return (
      <Callout tone="info">
        {t('{{name}} es el que más conviene: deja la mayor utilidad esperada ({{mean}}) y también el mejor escenario malo ({{p10}}).', { name: nm(win), mean: money(win.profit.mean), p10: money(win.profit.p10) })}
      </Callout>
    )
  }
  return (
    <Callout tone="warning">
      {t('{{a}} deja la mayor utilidad esperada ({{mean}}), pero {{b}} protege mejor el escenario malo ({{p10}} contra {{other}}): elige según cuánto riesgo quieres tomar.', {
        a: nm(win),
        mean: money(win.profit.mean),
        b: nm(safe),
        p10: money(safe.profit.p10),
        other: money(win.profit.p10),
      })}
    </Callout>
  )
}

type Metric = { label: string; value: (p: PlanResult) => string; best?: number | null; delta?: (p: PlanResult) => string | null; bad?: (p: PlanResult) => boolean }

function Results({ d, names, curve, hist }: { d: ComparePlansResponse; names: string[]; curve: Record<string, string | number>[]; hist: Record<string, string | number>[] }) {
  const color = (i: number) => PALETTE[i % PALETTE.length]
  const nm = (p: PlanResult) => names[p.index] ?? planLabel(p.name, p.index)
  const b = d.best
  const metrics: Metric[] = [
    { label: t('Unidades a traer'), value: (p) => count(p.units) },
    { label: t('Precio por unidad'), value: (p) => (p.price_plan.length ? t('{{price}} (cambia por fecha)', { price: money(p.price) }) : money(p.price)) },
    { label: t('Presupuesto de anuncios'), value: (p) => money(p.ads_budget) },
    { label: t('Capital invertido'), value: (p) => money(p.capital), delta: (p) => (p.vs_first ? signed(p.vs_first.capital, money) : null) },
    { label: t('Utilidad esperada'), value: (p) => money(p.profit.mean), best: b.profit_mean, bad: (p) => p.profit.mean < 0, delta: (p) => (p.vs_first ? signed(p.vs_first.profit_mean, money) : null) },
    { label: t('Escenario malo (10 %)'), value: (p) => money(p.profit.p10), best: b.profit_p10, bad: (p) => p.profit.p10 < 0, delta: (p) => (p.vs_first ? signed(p.vs_first.profit_p10, money) : null) },
    { label: t('Escenario bueno (90 %)'), value: (p) => money(p.profit.p90) },
    { label: t('Retorno sobre el capital'), value: (p) => (p.roi == null ? '—' : pct0(p.roi)), best: b.roi },
    { label: t('Utilidad por unidad'), value: (p) => money(p.profit_per_unit) },
    { label: t('Prob. de pérdida'), value: (p) => pct0(p.p_loss), best: b.p_loss, bad: (p) => p.p_loss > 0.2 },
    { label: t('Prob. de agotarse a tiempo'), value: (p) => pct0(p.p_sold_deadline), best: b.p_sold_deadline },
    { label: t('Agotamiento típico'), value: (p) => day(p.sellout.p50) },
    { label: t('Unidades vendidas'), value: (p) => count(Math.round(p.units_sold)), delta: (p) => (p.vs_first ? signed(Math.round(p.vs_first.units_sold), count) : null) },
    { label: t('Sobrante esperado'), value: (p) => count(Math.round(p.leftover)) },
    { label: t('Demanda perdida por faltante'), value: (p) => count(Math.round(p.lost_demand)) },
    { label: t('Ingreso neto'), value: (p) => money(p.revenue) },
    { label: t('Anuncios gastados'), value: (p) => money(p.ads_spent) },
  ]
  return (
    <>
      <Verdict d={d} names={names} />
      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Planes lado a lado')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead />
                {d.plans.map((p) => (
                  <TableHead key={p.index} className="text-right">
                    <span className="mr-1.5 inline-block size-2.5 rounded-full align-middle" style={{ background: color(p.index) }} />
                    {nm(p)}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {metrics.map((m) => (
                <TableRow key={m.label}>
                  <TableCell className="text-muted-foreground">{m.label}</TableCell>
                  {d.plans.map((p) => {
                    const win = m.best != null && m.best === p.index
                    const delta = m.delta?.(p)
                    return (
                      <TableCell key={p.index} className={`text-right tabular-nums ${win ? 'bg-emerald-50 font-semibold dark:bg-emerald-950/40' : ''} ${m.bad?.(p) ? 'text-red-600 dark:text-red-400' : ''}`}>
                        {m.value(p)}
                        {delta && <span className="text-muted-foreground ml-1 text-[11px]">({delta})</span>}
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-[11px]">{t('En verde, el mejor plan de esa fila. Entre paréntesis, la diferencia contra el primer plan. {{n}} simulaciones por plan.', { n: count(d.params.n_sims) })}</p>
        </CardContent>
      </Card>

      <ChartCard
        title={t('Unidades vendidas acumuladas (caso típico)')}
        subtitle={t('Cada línea es un plan: sube hasta que se agota su lote o termina la temporada. Un lote grande a precio bajo sube más pero se agota tarde.')}
        filename="comparador-planes-ventas"
        csv={d.curve.map((c) => ({ fecha: c.date, ...Object.fromEntries(c.sold.map((v, i) => [nm(d.plans[i]), Math.round(v)])) }))}
      >
        <ComboChart data={curve} xKey="label" height={300} leftFormat={(v) => count(v)} series={d.plans.map((p) => ({ key: `p${p.index}`, label: nm(p), type: 'line' as const, color: color(p.index), format: count }))} />
      </ChartCard>

      <ChartCard
        title={t('Distribución de la utilidad')}
        subtitle={t('De cada 100 temporadas simuladas, en cuántas cae la utilidad en cada rango. Un plan más a la izquierda o más ancho es más arriesgado.')}
        filename="comparador-planes-utilidad"
        csv={hist.map((h) => ({ rango_medio: h.label, ...Object.fromEntries(d.plans.map((p) => [nm(p), h[`p${p.index}`]])) }))}
      >
        <ComboChart data={hist} xKey="label" height={260} leftFormat={(v) => `${v} %`} series={d.plans.map((p) => ({ key: `p${p.index}`, label: nm(p), type: 'bar' as const, color: color(p.index), format: (v: number) => `${v.toFixed(1)} %` }))} />
      </ChartCard>

      <Hint>{t('Los planes comparten calibración, costos y comisiones; solo cambian lote, precio y anuncios. El efecto del precio sobre la demanda usa la elasticidad medida de ese producto y canal: si es un valor típico, tómalo con cautela.')}</Hint>
    </>
  )
}
