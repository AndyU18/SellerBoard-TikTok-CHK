// Gráficas de crecimiento de TikTok orgánico (seguidores y vistas), compartidas por Resumen y Rendimiento.
// Cada una tiene su rango de fechas y su agrupación por día, semana o mes (`usePeriodSeries`).
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { axisNumber, ChartCard } from '@/components/charts/kit'
import { count } from '@/lib/format'
import type { FollowersPoint, ViewsPoint } from '@/lib/tiktokOrganicData'
import type { AggregateSpec } from '@/lib/timeSeries'
import { t } from '@/i18n'

const FOLLOWERS_SERIES: ComboSeries[] = [{ key: 'followers', label: t('Seguidores'), type: 'line', color: '#ec4899', format: count }]
const VIEWS_SERIES: ComboSeries[] = [
  { key: 'views_gained', label: t('Vistas ganadas'), type: 'bar', color: '#3b82f6', format: count },
  { key: 'views_total', label: t('Vistas acumuladas'), type: 'line', axis: 'right', color: '#10b981', format: count },
]

// Los seguidores y las vistas acumuladas son saldos (se queda el último valor del cubo); las vistas ganadas se suman.
const FOLLOWERS_SPEC: AggregateSpec<FollowersPoint> = { dateKey: 'date', last: ['followers'] }
const VIEWS_SPEC: AggregateSpec<ViewsPoint> = { dateKey: 'date', sum: ['views_gained'], last: ['views_total'] }

export function OrganicGrowthCharts({
  followers,
  views,
  filenamePrefix,
  viewsSubtitle,
}: {
  followers: FollowersPoint[]
  views: ViewsPoint[]
  filenamePrefix: string
  viewsSubtitle: string
}) {
  const f = usePeriodSeries(followers, FOLLOWERS_SPEC)
  const v = usePeriodSeries(views, VIEWS_SPEC)
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <ChartCard
        title={t('Seguidores')}
        subtitle={t('Una foto por día desde la conexión')}
        actions={f.controls}
        filename={`${filenamePrefix}-seguidores`}
        csv={f.data.map((p) => ({ Fecha: p.date, Seguidores: p.followers }))}
      >
        <ComboChart data={f.data.map((p) => ({ ...p }))} xKey="date" series={FOLLOWERS_SERIES} height={260} xFormat={f.xFormat} leftFormat={axisNumber} />
      </ChartCard>
      <ChartCard
        title={t('Vistas')}
        subtitle={viewsSubtitle}
        actions={v.controls}
        filename={`${filenamePrefix}-vistas`}
        csv={v.data.map((p) => ({ Fecha: p.date, 'Vistas totales': p.views_total, 'Vistas ganadas': p.views_gained }))}
      >
        <ComboChart data={v.data.map((p) => ({ ...p }))} xKey="date" series={VIEWS_SERIES} height={260} xFormat={v.xFormat} leftFormat={axisNumber} rightFormat={axisNumber} />
      </ChartCard>
    </div>
  )
}
