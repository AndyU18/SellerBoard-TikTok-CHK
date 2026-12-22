// Veredicto y gráficos del simulador de inventario. Importado por pages/InventorySimulator.tsx.
// Solo lee la respuesta de POST /api/inventory-simulator/run (SimulationResponse): no llama a la API ni calcula nada nuevo.
import { Callout } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisNumber, axisPct, ChartCard, COLOR } from '@/components/charts/kit'
import { Waterfall, type WaterfallStep } from '@/components/charts/Waterfall'
import { count, money } from '@/lib/format'
import type { SimulationResponse, SweepRow } from '@/lib/inventorySimulator'
import { dl, t } from '@/i18n'

const pct0 = (v: number) => `${(v * 100).toFixed(0)} %`
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const longDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })

type Verdict = 'solid' | 'risky' | 'weak'

/** Un solo juicio para quien no quiere leer todas las tablas: se agota a tiempo, gana dinero y no se arriesga mucho. */
function verdictOf(d: SimulationResponse): Verdict {
  const r = d.result
  if (r.profit.mean < 0 || r.p_loss > 0.2) return 'weak'
  if (r.p_sold_deadline >= 0.8 && r.p_loss <= 0.05) return 'solid'
  return 'risky'
}

export function VerdictCard({ d }: { d: SimulationResponse }) {
  const r = d.result
  const verdict = verdictOf(d)
  const title = verdict === 'solid' ? t('Plan sólido') : verdict === 'risky' ? t('Plan con riesgo') : t('Plan débil')
  const tone = verdict === 'solid' ? 'info' : verdict === 'risky' ? 'warning' : 'danger'
  const tips: string[] = []
  if (d.best.max_profit_units !== r.units) tips.push(t('La utilidad máxima estimada está en {{n}} u.', { n: count(d.best.max_profit_units) }))
  if (d.best.safe_units != null && d.best.safe_units !== r.units) {
    tips.push(t('Para tener al menos {{p}} de agotarte a tiempo: {{n}} u.', { p: pct0(d.best.safe_probability), n: count(d.best.safe_units) }))
  }
  return (
    <Callout tone={tone}>
      <div className="space-y-1">
        <div className="text-base font-semibold">{title}</div>
        <p>
          {t('Con {{units}} u. hay {{p}} de agotarse antes del {{date}}, utilidad esperada {{profit}} (escenario malo {{bad}}) y {{loss}} de perder dinero.', {
            units: count(r.units),
            p: pct0(r.p_sold_deadline),
            date: longDay(r.deadline),
            profit: money(r.profit.mean),
            bad: money(r.profit.p10),
            loss: pct0(r.p_loss),
          })}
        </p>
        {tips.length > 0 && (
          <ul className="list-disc pl-5">
            {tips.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        )}
      </div>
    </Callout>
  )
}

/** Utilidad y riesgo según cuántas unidades se traigan: de un vistazo se ve dónde está el máximo y dónde empieza a doler. */
export function LotCharts({ d }: { d: SimulationResponse }) {
  const rows = d.risk_by_units
  if (rows.length < 2) return null
  const mark = (x: number) => (x === d.result.units ? ` · ${t('tu lote')}` : x === d.best.max_profit_units ? ` · ${t('máx. utilidad')}` : '')
  const data = rows.map((x) => ({
    label: `${count(x.units)}${mark(x.units)}`,
    mean: Math.round(x.profit_mean),
    bad: Math.round(x.profit_p10),
    sold: x.p_sold_deadline,
    loss: x.p_loss,
  }))
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <ChartCard
        title={t('Utilidad según el tamaño del lote')}
        subtitle={t('Línea azul: utilidad promedio. Línea roja: escenario malo (10 %). Más unidades no siempre ganan más: el lote completo se paga y lo que no se vende queda como capital atrapado.')}
        filename="simulador-utilidad-por-lote"
        csv={rows.map((x) => ({ unidades: x.units, utilidad_promedio: x.profit_mean, escenario_malo_10: x.profit_p10, prob_perdida: x.p_loss }))}
      >
        <ComboChart
          data={data}
          xKey="label"
          height={260}
          series={[
            { key: 'mean', label: t('Utilidad promedio'), type: 'line', color: COLOR.blue, format: money },
            { key: 'bad', label: t('Escenario malo (10 %)'), type: 'line', color: COLOR.bad, format: money },
          ]}
        />
      </ChartCard>
      <ChartCard
        title={t('Riesgo según el tamaño del lote')}
        subtitle={t('Barras: probabilidad de agotarse a tiempo (más es mejor). Línea: probabilidad de perder dinero (menos es mejor).')}
        filename="simulador-riesgo-por-lote"
        csv={rows.map((x) => ({ unidades: x.units, prob_agotarse_a_tiempo: x.p_sold_deadline, prob_perdida: x.p_loss }))}
      >
        <ComboChart
          data={data}
          xKey="label"
          height={260}
          leftFormat={axisPct}
          series={[
            { key: 'sold', label: t('Se agota a tiempo'), type: 'bar', color: COLOR.good, format: pct0 },
            { key: 'loss', label: t('Pierde dinero'), type: 'line', color: COLOR.bad, format: pct0 },
          ]}
        />
      </ChartCard>
    </div>
  )
}

/** Demanda diaria esperada y precio vigente: explica POR QUÉ el inventario se agota cuando se agota. */
export function DemandChart({ d }: { d: SimulationResponse }) {
  if (d.curve.length === 0) return null
  const data = d.curve.map((c) => ({ date: c.date, label: shortDay(c.date), demand: Math.round(c.demand), price: c.price }))
  return (
    <ChartCard
      title={t('Demanda diaria esperada y precio')}
      subtitle={t('Barras: unidades que se esperan cada día (los picos son Black Friday, Cyber Monday y diciembre). Línea: precio que rige ese día.')}
      filename="simulador-demanda-diaria"
      csv={data.map((x) => ({ fecha: x.date, demanda_dia: x.demand, precio: x.price }))}
    >
      <ComboChart
        data={data}
        xKey="label"
        height={260}
        leftFormat={axisNumber}
        rightFormat={(v) => money(v)}
        series={[
          { key: 'demand', label: t('Demanda del día'), type: 'bar', color: COLOR.blue, format: (v) => `${count(Math.round(v))} u.` },
          { key: 'price', label: t('Precio'), type: 'line', axis: 'right', color: COLOR.amber, format: money },
        ]}
      />
    </ChartCard>
  )
}

type Sweep = (SweepRow & { factor: number })[]

function SweepChart({ title, rows, label, filename }: { title: string; rows: Sweep; label: (r: Sweep[number]) => string; filename: string }) {
  if (rows.length < 2) return null
  const data = rows.map((r) => ({ label: label(r), mean: Math.round(r.profit_mean), bad: Math.round(r.profit_p10) }))
  return (
    <ChartCard
      title={title}
      filename={filename}
      csv={rows.map((r) => ({ cambio: label(r), utilidad_promedio: r.profit_mean, escenario_malo_10: r.profit_p10, prob_perdida: r.p_loss }))}
    >
      <ComboChart
        data={data}
        xKey="label"
        height={220}
        series={[
          { key: 'mean', label: t('Utilidad promedio'), type: 'line', color: COLOR.blue, format: money },
          { key: 'bad', label: t('Escenario malo (10 %)'), type: 'line', color: COLOR.bad, format: money },
        ]}
      />
    </ChartCard>
  )
}

/** Qué pasa con la utilidad si se mueve el precio o los anuncios: la forma de la curva dice dónde hay margen y dónde no. */
export function SweepCharts({ d }: { d: SimulationResponse }) {
  const rel = (f: number) => (f === 1 ? t('actual') : `${f > 1 ? '+' : ''}${Math.round((f - 1) * 100)} %`)
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <SweepChart title={t('Utilidad según el precio')} rows={d.price_sweep} label={(r) => `${money((r as (typeof d.price_sweep)[number]).price)} (${rel(r.factor)})`} filename="simulador-precio" />
      <SweepChart title={t('Utilidad según los anuncios')} rows={d.ads_sweep} label={(r) => `${money((r as (typeof d.ads_sweep)[number]).budget)} (${rel(r.factor)})`} filename="simulador-anuncios" />
      <AdsRoasChart d={d} className="xl:col-span-2" />
    </div>
  )
}

/**
 * Retorno de los anuncios según el gasto: ROAS promedio (ingreso neto por dólar de anuncio) y ROAS marginal (lo que rinde
 * el último escalón de gasto). Donde el marginal cae por debajo de 1 cada dólar extra ya no se paga solo.
 */
export function AdsRoasChart({ d, className }: { d: SimulationResponse; className?: string }) {
  const rows = d.ads_sweep.filter((r) => r.ads_spent_mean > 0)
  if (rows.length < 2) return null
  const data = rows.map((r, i) => {
    const prev = rows[i - 1]
    const extra = prev ? r.ads_spent_mean - prev.ads_spent_mean : 0
    return {
      label: money(r.budget),
      roas: Number((r.revenue_mean / r.ads_spent_mean).toFixed(2)),
      marginal: prev && extra > 0 ? Number(((r.revenue_mean - prev.revenue_mean) / extra).toFixed(2)) : null,
      spend: Math.round(r.ads_spent_mean),
    }
  })
  const fmt = (v: number) => `${v.toFixed(2)}x`
  return (
    <ChartCard
      className={className}
      title={t('Retorno de los anuncios (ROAS)')}
      subtitle={t('Línea azul: ingreso neto por cada dólar de anuncios. Línea ámbar: lo que rinde el último escalón de gasto; cuando baja de 1,00x, ese gasto extra ya no se recupera.')}
      filename="simulador-roas"
      csv={data.map((x) => ({ gasto_anuncios: x.spend, roas: x.roas, roas_marginal: x.marginal }))}
    >
      <ComboChart
        data={data}
        xKey="label"
        height={240}
        leftFormat={fmt}
        series={[
          { key: 'roas', label: t('ROAS'), type: 'line', color: COLOR.blue, format: fmt },
          { key: 'marginal', label: t('ROAS marginal'), type: 'line', color: COLOR.amber, format: fmt },
        ]}
      />
    </ChartCard>
  )
}

/** De dónde sale la utilidad esperada: ingreso neto, lote pagado, anuncios y el resto (almacenaje y recuperación del sobrante). */
export function ProfitWaterfall({ d }: { d: SimulationResponse }) {
  const r = d.result
  const other = r.profit.mean - (r.revenue.mean - r.capital - r.ads_spent.mean)
  const steps: WaterfallStep[] = [
    { id: 'revenue', label: t('Ingreso neto'), kind: 'total', value: r.revenue.mean },
    { id: 'capital', label: t('Costo del lote'), kind: 'delta', value: -r.capital },
    { id: 'ads', label: t('Anuncios'), kind: 'delta', value: -r.ads_spent.mean },
    { id: 'other', label: t('Almacenaje y sobrante'), kind: 'delta', value: other },
    { id: 'profit', label: t('Utilidad'), kind: 'total', value: r.profit.mean },
  ]
  return (
    <ChartCard
      title={t('De dónde sale la utilidad')}
      subtitle={t('Ingreso neto (ya sin devoluciones ni comisiones), menos lo que cuesta todo el lote, menos anuncios; el último paso junta el almacenaje y lo que se recupera del sobrante.')}
      filename="simulador-cascada-utilidad"
      csv={steps.map((x) => ({ concepto: x.label, valor: Math.round(x.value) }))}
    >
      <Waterfall steps={steps} height={260} />
    </ChartCard>
  )
}
