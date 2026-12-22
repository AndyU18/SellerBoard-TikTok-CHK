// Plan de compra con tope de efectivo: reparte un presupuesto entre varios SKU. Importado por SimulatorLab.
// API: POST /api/inventory-simulator/budget (backend: inventory_simulator_budget.py). Solo recomienda: no crea órdenes.
import { useState } from 'react'
import { Loader2, Play } from 'lucide-react'
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisMoney, axisPct, ChartCard, COLOR, TipBox } from '@/components/charts/kit'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  inventorySimulator,
  MAX_BUDGET_SKUS,
  type BudgetResponse,
  type BudgetSkipReason,
  type Objective,
  type SimulateBody,
} from '@/lib/inventorySimulator'
import { t } from '@/i18n'

type Run = { data: BudgetResponse | null; loading: boolean; error: string | null }
const IDLE: Run = { data: null, loading: false, error: null }

const pct0 = (v: number) => `${(v * 100).toFixed(0)} %`
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

function skipReason(code: BudgetSkipReason): string {
  switch (code) {
    case 'unknown_sku':
      return t('no tiene historial de ventas')
    case 'no_sales_in_channel':
      return t('no vende en ese canal')
    case 'no_cost':
      return t('no tiene costo por unidad')
    default:
      return t('no se pudo calibrar')
  }
}

export function BudgetPlan({ body }: { body: SimulateBody | null }) {
  const [cap, setCap] = useState('')
  const [skus, setSkus] = useState('')
  const [objective, setObjective] = useState<Objective>('mean')
  const [maxLoss, setMaxLoss] = useState('25')
  const [run, setRun] = useState<Run>(IDLE)

  const go = async () => {
    const cash = Number(cap)
    if (!(cash > 0)) {
      setRun({ data: null, loading: false, error: t('Escribe cuánto efectivo tienes para comprar (mayor que 0).') })
      return
    }
    const list = [...new Set(skus.split(/[,;\s]+/).filter(Boolean))]
    if (list.length > MAX_BUDGET_SKUS) {
      setRun({ data: null, loading: false, error: t('Máximo {{n}} productos por plan.', { n: MAX_BUDGET_SKUS }) })
      return
    }
    setRun({ data: null, loading: true, error: null })
    try {
      const loss = Math.min(100, Math.max(0, Number(maxLoss) || 0)) / 100
      const data = await inventorySimulator.budget({
        skus: list,
        cash_cap: cash,
        objective,
        max_p_loss: loss,
        channel: body?.channel,
        channel_corr: body?.channel_corr,
        start: body?.start,
        deadline: body?.deadline,
        growth_damping: body?.growth_damping,
        n_sims: body?.n_sims,
      })
      setRun({ data, loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const d = run.data
  const tot = d?.totals
  const scatter = d ? d.rows.filter((r) => r.units > 0).map((r) => ({ sku: r.sku, loss: r.p_loss, profit: Math.round(r.profit_mean), capital: Math.round(r.capital) })) : []
  const frontier = d ? d.frontier.map((f) => ({ label: money(f.cap), profit: Math.round(f.profit), capital: Math.round(f.capital) })) : []

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Reparte tu efectivo entre varios productos: cada uno se simula con su propio historial y se compra primero lo que más utilidad deja por cada dólar. Usa las fechas y el canal del plan de Simular.')}
          </p>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Efectivo disponible')}</Label>
              <Input inputMode="decimal" value={cap} placeholder="50000" onChange={(e) => setCap(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Optimizar')}</Label>
              <select className="border-input bg-background h-9 w-full rounded-md border px-2 text-sm" value={objective} onChange={(e) => setObjective(e.target.value as Objective)}>
                <option value="mean">{t('Utilidad esperada')}</option>
                <option value="p10">{t('Escenario malo (10 %)')}</option>
              </select>
            </label>
            <label className="block space-y-1">
              <Label>{t('Prob. máxima de perder dinero (%)')}</Label>
              <Input inputMode="numeric" value={maxLoss} onChange={(e) => setMaxLoss(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Productos (SKU, separados por coma)')}</Label>
              <Input value={skus} placeholder={t('Vacío: los más vendidos')} onChange={(e) => setSkus(e.target.value)} />
            </label>
          </div>
          <Button disabled={!body || run.loading} onClick={go}>
            {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
            {run.loading ? t('Calculando…') : t('Repartir el efectivo')}
          </Button>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && tot && (
        <>
          {d.skipped.length > 0 && (
            <Callout>
              {t('No se incluyeron: {{list}}.', { list: d.skipped.map((x) => `${x.sku} (${skipReason(x.reason)})`).join(', ') })}
            </Callout>
          )}
          <Callout tone={tot.binding ? 'warning' : 'info'}>
            {tot.binding
              ? t('El efectivo limita el plan: con presupuesto ilimitado comprarías {{free}} y ganarías {{profit}} más. Cada dólar extra rinde menos que el anterior; mira la curva de abajo.', { free: money(tot.free_capital), profit: money(tot.lost_profit) })
              : t('Tu efectivo alcanza para el lote de máxima utilidad de todos los productos ({{free}}); no hace falta recortar nada.', { free: money(tot.free_capital) })}
          </Callout>

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Efectivo usado')} value={money(tot.capital)} hint={t('{{n}} sin gastar', { n: money(tot.unspent) })} />
            <Kpi title={t('Utilidad esperada')} value={money(tot.profit_mean)} tone={tot.profit_mean >= 0 ? 'good' : 'bad'} />
            <Kpi title={t('Suma de escenarios malos')} value={money(tot.profit_p10)} hint={t('Cada producto en su escenario malo a la vez: es una cota prudente')} />
            <Kpi title={t('Productos con compra')} value={count(d.rows.filter((r) => r.units > 0).length)} hint={t('de {{n}} evaluados', { n: count(d.rows.length) })} />
          </div>

          <div className="grid gap-4 xl:grid-cols-2">
            <ChartCard
              title={t('Utilidad según el efectivo disponible')}
              subtitle={t('Cuánto ganarías con cada tope de efectivo. Donde la curva se aplana, más presupuesto ya no rinde.')}
              filename="simulador-presupuesto-frontera"
              csv={d.frontier.map((f) => ({ efectivo: f.cap, usado: f.capital, utilidad: f.profit }))}
            >
              <ComboChart
                data={frontier}
                xKey="label"
                height={260}
                series={[
                  { key: 'profit', label: t('Utilidad'), type: 'line', color: COLOR.blue, format: money },
                  { key: 'capital', label: t('Efectivo usado'), type: 'bar', color: COLOR.neutral, format: money },
                ]}
              />
            </ChartCard>
            <ChartCard
              title={t('Riesgo contra utilidad por producto')}
              subtitle={t('Cada punto es un producto con compra: a la derecha pierde dinero con más frecuencia, arriba gana más; el tamaño es el efectivo que lleva.')}
              filename="simulador-presupuesto-riesgo"
              csv={scatter.map((x) => ({ sku: x.sku, prob_perdida: x.loss, utilidad: x.profit, efectivo: x.capital }))}
            >
              <ResponsiveContainer width="100%" height={260}>
                <ScatterChart margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis type="number" dataKey="loss" name={t('Prob. de pérdida')} tickFormatter={axisPct} tick={{ fontSize: 11 }} domain={[0, 'auto']} />
                  <YAxis type="number" dataKey="profit" name={t('Utilidad')} tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
                  <ZAxis type="number" dataKey="capital" range={[60, 400]} />
                  <Tooltip
                    cursor={{ strokeDasharray: '3 3' }}
                    content={({ active, payload }) => {
                      const p = active ? (payload?.[0]?.payload as (typeof scatter)[number] | undefined) : undefined
                      return p ? (
                        <TipBox
                          title={p.sku}
                          rows={[
                            { label: t('Utilidad'), value: money(p.profit) },
                            { label: t('Prob. de pérdida'), value: pct0(p.loss) },
                            { label: t('Efectivo'), value: money(p.capital) },
                          ]}
                        />
                      ) : null
                    }}
                  />
                  <Scatter data={scatter} fill={COLOR.blue} fillOpacity={0.7} />
                </ScatterChart>
              </ResponsiveContainer>
            </ChartCard>
          </div>

          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>SKU</TableHead>
                    <TableHead className="text-right">{t('Comprar')}</TableHead>
                    <TableHead className="text-right">{t('Sin tope')}</TableHead>
                    <TableHead className="text-right">{t('Efectivo')}</TableHead>
                    <TableHead className="text-right">{t('Utilidad promedio')}</TableHead>
                    <TableHead className="text-right">{t('Escenario malo (10 %)')}</TableHead>
                    <TableHead className="text-right">{t('Prob. de pérdida')}</TableHead>
                    <TableHead className="text-right">{t('Prob. de agotarse a tiempo')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.rows.map((r) => (
                    <TableRow key={r.sku} className={r.units === 0 ? 'text-muted-foreground' : ''}>
                      <TableCell className="font-mono text-xs">{r.sku}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {count(r.units)}
                        {r.capped && <span className="ml-1 text-xs text-amber-600">{t('recortado')}</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{count(r.free_units)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.capital)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.profit_mean)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.profit_p10)}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.units ? pct0(r.p_loss) : '—'}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.units ? pct0(r.p_sold_deadline) : '—'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Hint>{t('Los lotes se prueban en pasos (de 0,25x a 2,5x del lote esperado de cada producto), así que las unidades son aproximadas. Los productos se simulan por separado: no se modela que compitan entre sí.')}</Hint>
        </>
      )}
    </div>
  )
}
