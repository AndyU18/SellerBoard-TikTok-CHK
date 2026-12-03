import { useState } from 'react'

import { ErrorAlert, Segmented } from '@/components/analytics/ui'
import { BulletChart } from '@/components/charts/BulletChart'
import { ChartCard, type CsvRow } from '@/components/charts/kit'
import { ParetoCurve } from '@/components/charts/ParetoCurve'
import { QuadrantChart } from '@/components/charts/QuadrantChart'
import { TreemapChart, type TreemapColor } from '@/components/charts/TreemapChart'
import { WaterfallPlus } from '@/components/charts/WaterfallPlus'
import { EvolutionCard } from '@/components/scope/EvolutionCard'
import { OrderStatusCard } from '@/components/scope/OrderStatusCard'
import { SkuMatrix } from '@/components/scope/SkuMatrix'
import { useCompareParams } from '@/components/scope/useCompareParams'
import { analytics, type GoalProgress } from '@/lib/analytics'
import { CHANNEL_LABEL } from '@/lib/api'
import { ChartLinkProvider, useChartLink } from '@/lib/chartLink'
import { count, isoDate, money } from '@/lib/format'
import { insights } from '@/lib/insights'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const METRIC_LABEL: Record<GoalProgress['metric'], string> = { gross_sales: t('Ventas'), net_profit: t('Utilidad neta'), units: t('Unidades') }
// Las metas son mensuales: siempre las del mes en curso, sin importar el período que se esté analizando.
const THIS_MONTH = isoDate(new Date(new Date().getFullYear(), new Date().getMonth(), 1))

/** Franja que recuerda qué está resaltado y cómo quitarlo. */
function HighlightBar() {
  const link = useChartLink()
  const sel = link.selection
  if (!sel) {
    return <p className="text-muted-foreground text-xs">{t('Clic en una familia o producto de cualquier gráfica lo resalta en todas; doble clic filtra toda la pantalla.')}</p>
  }
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border bg-slate-50 px-3 py-1.5 text-sm dark:bg-slate-800">
      <span>
        {t('Resaltado:')}{' '}
        <strong>
          {sel.dim === 'family' ? t('Familia') : t('Producto')} {sel.value}
        </strong>
      </span>
      <button type="button" className="text-xs underline" onClick={() => link.filter(sel)}>
        {t('Filtrar solo a este')}
      </button>
      <button type="button" className="text-xs underline" onClick={link.clear}>
        {t('Quitar resalte')}
      </button>
    </div>
  )
}

function Goals() {
  const goals = useAsync(() => analytics.goals(THIS_MONTH, 1), [])
  const list = goals.data?.goals ?? []
  return (
    <ChartCard title={t('Metas del mes')} subtitle={t('Cumplimiento y proyección al cierre · faltan {{v}} días', { v: goals.data?.days_left ?? '…' })}>
      <div className="space-y-4">
        <ErrorAlert message={goals.error} />
        {list.length === 0 && !goals.loading && (
          <p className="text-muted-foreground text-sm">{t('Aún no hay metas este mes. Defínelas en «Pronóstico y metas» y aparecerán aquí.')}</p>
        )}
        {list.map((g) => (
          <BulletChart
            key={g.id}
            label={METRIC_LABEL[g.metric]}
            sublabel={g.channel ? CHANNEL_LABEL[g.channel] : t('Todos los canales')}
            actual={g.actual}
            projected={g.projected}
            target={g.target}
            status={g.status}
            format={g.metric === 'units' ? (v) => count(Math.round(v)) : money}
          />
        ))}
        {list.length > 0 && (
          <p className="text-muted-foreground text-xs">
            {t('Barra oscura: lo logrado · marca ámbar: proyección al cierre · línea negra: la meta · fondo: hasta 90 %, 90–100 % y más de la meta.')}
          </p>
        )}
      </div>
    </ChartCard>
  )
}

function Panels() {
  const { params } = useCompareParams()
  const [colorBy, setColorBy] = useState<TreemapColor>('margin')

  const portfolio = useAsync(() => insights.portfolio(params), [params])
  const totals = useAsync(() => insights.compare({ ...params, rolling: undefined }), [params])

  const p = portfolio.data
  const hasComparison = !!p?.comparison
  const rows = p?.rows ?? []
  const csv: CsvRow[] = rows.map((r) => ({
    sku: r.sku,
    producto: r.name,
    familia: r.family,
    unidades: r.units,
    ventas: r.gross_sales,
    utilidad: r.net_profit,
    margen: r.margin,
    peso: r.share,
    acumulado: r.cumulative_share,
    clase: r.abc,
    crecimiento: r.growth,
  }))

  return (
    <>
      <ErrorAlert message={portfolio.error ?? totals.error} />
      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Mapa del portafolio')}
          subtitle={t('Tamaño = ventas · color = margen o crecimiento · el borde grueso agrupa cada familia')}
          csv={csv}
          filename="portafolio"
          actions={
            <Segmented
              label={t('Color del mapa')}
              value={hasComparison ? colorBy : 'margin'}
              options={[
                { value: 'margin', label: t('Margen') },
                ...(hasComparison ? [{ value: 'growth' as const, label: t('Crecimiento') }] : []),
              ]}
              onChange={setColorBy}
            />
          }
        >
          <TreemapChart rows={rows} colorBy={hasComparison ? colorBy : 'margin'} />
          {!hasComparison && <p className="text-muted-foreground mt-2 text-xs">{t('Activa «Comparar» en la barra de filtros para colorear por crecimiento.')}</p>}
        </ChartCard>

        <ChartCard title={t('Matriz volumen / margen')} subtitle={t('Estrellas, tráfico, nicho y perros según las medianas del portafolio')}>
          <QuadrantChart rows={rows} />
        </ChartCard>

        <ChartCard title={t('Pareto 80/20')} subtitle={t('Qué productos sostienen la venta')}>
          <ParetoCurve rows={rows} aProducts={p?.pareto.a_products ?? 0} />
        </ChartCard>

        <ChartCard title={t('De la venta a la utilidad')} subtitle={t('Cascada por concepto, contra el período de comparación si lo activas')}>
          <WaterfallPlus current={totals.data?.current.totals ?? null} previous={totals.data?.comparison?.totals ?? null} />
        </ChartCard>
      </div>
      <SkuMatrix rows={rows} hasComparison={hasComparison} />
    </>
  )
}

/**
 * Análisis visual: gráficas interactivas del portafolio que comparten los filtros de la barra global y se resaltan
 * entre sí. Un clic resalta (lo demás se atenúa sin cambiar de escala) y un doble clic filtra toda la pantalla.
 */
export function VisualAnalysis() {
  return (
    <ChartLinkProvider>
      <div className="space-y-4">
        <HighlightBar />
        <EvolutionCard />
        <Panels />
        <div className="grid gap-4 xl:grid-cols-2">
          <Goals />
          <OrderStatusCard />
        </div>
      </div>
    </ChartLinkProvider>
  )
}
