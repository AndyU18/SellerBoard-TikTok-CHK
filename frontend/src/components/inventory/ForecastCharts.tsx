// Gráficos extra de "Pronóstico de temporada". Importado por pages/SeasonForecast.tsx.
// Solo lee la respuesta de GET /api/season-forecast (SeasonForecastResponse): no llama a la API ni calcula nada nuevo.
import { ComboChart } from '@/components/charts/ComboChart'
import { axisNumber, ChartCard, COLOR } from '@/components/charts/kit'
import { count, money } from '@/lib/format'
import { SCENARIOS, type Scenario, type SeasonForecastResponse } from '@/lib/seasonForecast'
import { t } from '@/i18n'

const TOP = 10
const scenarioLabel = (s: Scenario) => (s === 'low' ? t('Bajo') : s === 'base' ? t('Base') : t('Alto'))

export function ForecastCharts({ d, scenario }: { d: SeasonForecastResponse; scenario: Scenario }) {
  const sum = d.summary[scenario]
  const byScenario = SCENARIOS.map((s) => ({ label: scenarioLabel(s), demand: d.summary[s].demand, buy: d.summary[s].buy, cash: Math.round(d.summary[s].cash) }))

  // Efectivo acumulado: cuánto dinero lleva comprometido la compra mes a mes.
  let running = 0
  const cumulative = sum.cash_by_month.map((m) => {
    running += m.amount
    return { label: m.month, monthly: Math.round(m.amount), cumulative: Math.round(running) }
  })

  // Los SKU que más pesan en la compra, con lo que ya hay disponible frente a lo que se espera vender.
  const top = d.rows
    .filter((r) => r.buy[scenario] > 0)
    .sort((a, b) => b.buy[scenario] - a.buy[scenario])
    .slice(0, TOP)
  const skuData = top.map((r) => ({ label: r.sku, demand: r.demand[scenario], available: r.available, buy: r.buy[scenario] }))

  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Los tres escenarios de un vistazo')}
          subtitle={t('Barras: demanda esperada y unidades a comprar. Línea: efectivo necesario (eje derecho).')}
          filename="pronostico-escenarios"
          csv={byScenario.map((x) => ({ escenario: x.label, demanda: x.demand, comprar: x.buy, efectivo: x.cash }))}
        >
          <ComboChart
            data={byScenario}
            xKey="label"
            height={260}
            leftFormat={axisNumber}
            series={[
              { key: 'demand', label: t('Demanda'), type: 'bar', color: COLOR.neutral, format: count },
              { key: 'buy', label: t('Comprar'), type: 'bar', color: COLOR.blue, format: count },
              { key: 'cash', label: t('Efectivo'), type: 'line', axis: 'right', color: COLOR.bad, format: money },
            ]}
          />
        </ChartCard>
        <ChartCard
          title={t('Efectivo acumulado — escenario {{scenario}}', { scenario: scenarioLabel(scenario) })}
          subtitle={t('Barras: lo que se paga cada mes. Línea: lo que llevas comprometido en total.')}
          filename="pronostico-efectivo-acumulado"
          csv={cumulative.map((x) => ({ mes: x.label, pago_del_mes: x.monthly, acumulado: x.cumulative }))}
        >
          <ComboChart
            data={cumulative}
            xKey="label"
            height={260}
            series={[
              { key: 'monthly', label: t('Pago del mes'), type: 'bar', color: COLOR.amber, format: money },
              { key: 'cumulative', label: t('Acumulado'), type: 'line', color: COLOR.bad, format: money },
            ]}
          />
        </ChartCard>
      </div>
      <ChartCard
        title={t('Los {{n}} SKU que más pesan en la compra', { n: top.length })}
        subtitle={t('Gris: demanda esperada. Verde: lo que ya hay disponible (canales, bodega, tránsito y producción). Azul: lo que falta comprar.')}
        filename="pronostico-top-sku"
        csv={skuData.map((x) => ({ sku: x.label, demanda: x.demand, disponible: x.available, comprar: x.buy }))}
      >
        <ComboChart
          data={skuData}
          xKey="label"
          height={280}
          leftFormat={axisNumber}
          series={[
            { key: 'demand', label: t('Demanda'), type: 'bar', color: COLOR.neutral, format: count },
            { key: 'available', label: t('Disponible'), type: 'bar', color: COLOR.good, format: count },
            { key: 'buy', label: t('Comprar'), type: 'bar', color: COLOR.blue, format: count },
          ]}
        />
      </ChartCard>
    </div>
  )
}
