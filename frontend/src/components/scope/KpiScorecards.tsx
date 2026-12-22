import { useMemo } from 'react'
import { Area, AreaChart, ResponsiveContainer } from 'recharts'

import { ErrorAlert } from '@/components/analytics/ui'
import { COLOR } from '@/components/charts/kit'
import { useCompareParams } from '@/components/scope/useCompareParams'
import { analytics, type GoalProgress } from '@/lib/analytics'
import { count, isoDate, money, percent } from '@/lib/format'
import { insights, type Comparison, type SeriesPoint, type Totals } from '@/lib/insights'
import { t } from '@/i18n'
import { useAsync } from '@/lib/useAsync'

type Kind = 'money' | 'count' | 'percent'
interface Card {
  key: keyof Totals
  label: string
  kind: Kind
  /** En costos, que suba es malo. */
  costLike?: boolean
  goal?: GoalProgress['metric']
}

const CARDS: Card[] = [
  { key: 'net_profit', label: t('Utilidad neta'), kind: 'money', goal: 'net_profit' },
  { key: 'gross_sales', label: t('Ventas'), kind: 'money', goal: 'gross_sales' },
  { key: 'units', label: t('Unidades'), kind: 'count', goal: 'units' },
  { key: 'margin', label: t('Margen'), kind: 'percent' },
  { key: 'ad_spend', label: t('Publicidad'), kind: 'money', costLike: true },
  { key: 'refund_amount', label: t('Reembolsos'), kind: 'money', costLike: true },
]

// Fuera del render: el mes en curso no cambia mientras la pantalla está abierta.
const THIS_MONTH = isoDate(new Date(new Date().getFullYear(), new Date().getMonth(), 1))

const show = (kind: Kind, v: number | null | undefined) => (kind === 'money' ? money(v) : kind === 'count' ? count(v) : percent(v))

/** Variación de una razón (margen) en puntos porcentuales; de un monto, en %. */
function variation(card: Card, data: Comparison): { text: string; good: boolean } | null {
  if (!data.comparison) return null
  const cur = data.current.totals[card.key]
  const prev = data.comparison.totals[card.key]
  if (cur == null || prev == null) return null
  if (card.kind === 'percent') {
    const pts = (cur - prev) * 100
    return { text: `${pts > 0 ? '▲' : pts < 0 ? '▼' : '●'} ${Math.abs(pts).toFixed(1)} pp`, good: pts >= 0 }
  }
  const d = data.normalized ? (data.deltas[card.key] ?? null) : prev === 0 ? null : (cur - prev) / Math.abs(prev)
  if (d == null) return null
  return { text: `${d > 0 ? '▲' : d < 0 ? '▼' : '●'} ${(Math.abs(d) * 100).toFixed(1)}%`, good: card.costLike ? d <= 0 : d >= 0 }
}

function Spark({ series, field }: { series: SeriesPoint[]; field: keyof Totals }) {
  const data = series.map((p) => ({ v: Number(p[field] ?? 0) }))
  if (data.length < 2) return <div className="h-10" />
  return (
    <div className="h-10" aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
          <Area dataKey="v" stroke={COLOR.blue} fill={COLOR.blue} fillOpacity={0.15} strokeWidth={1.5} dot={false} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

/**
 * Tarjetas de indicadores: valor, variación contra el período de comparación (verde mejora, rojo empeora; en costos
 * es al revés), avance de la meta del mes y minigráfico de tendencia. Sin comparación elegida en la barra, se compara
 * contra el período anterior de la misma duración para que siempre haya variación.
 */
export function KpiScorecards() {
  const { params } = useCompareParams()
  const effective = useMemo(
    () => ({ ...params, compare: params.compare && params.compare !== 'none' ? params.compare : ('previous' as const), rolling: undefined }),
    [params],
  )
  const data = useAsync(() => insights.compare(effective), [effective])
  const goals = useAsync(() => analytics.goals(THIS_MONTH, 1).catch(() => null), [])
  const d = data.data

  return (
    <div className="space-y-2">
      <ErrorAlert message={data.error} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {CARDS.map((c) => {
          const v = d?.current.totals[c.key] as number | null | undefined
          const delta = d ? variation(c, d) : null
          // La meta es del mes en curso y solo existe para ventas, utilidad y unidades (todos los canales).
          const goal = c.goal ? goals.data?.goals.find((g) => g.metric === c.goal && !g.channel) : undefined
          const pct = goal && goal.target > 0 ? goal.actual / goal.target : null
          return (
            <div key={c.key} className="rounded-lg border bg-white p-3 dark:bg-slate-900">
              <div className="text-muted-foreground flex items-center justify-between text-xs">
                <span>{t(c.label)}</span>
                {delta && <span className={delta.good ? 'font-medium text-green-700 dark:text-green-300' : 'font-medium text-red-700 dark:text-red-300'}>{t(delta.text)}</span>}
              </div>
              <div className={`text-2xl font-semibold tabular-nums ${v != null && v < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{show(c.kind, v)}</div>
              {d && c.kind !== 'percent' && d.per_day && <div className="text-muted-foreground text-xs">{t('{{value}} / día', { value: show(c.kind, d.per_day.current[c.key]) })}</div>}
              {goal && pct != null && (
                <div className="mt-1" title={t('Meta del mes: {{goal}} · proyección {{projected}}', { goal: show(c.kind, goal.target), projected: show(c.kind, goal.projected) })}>
                  <div className="h-1.5 overflow-hidden rounded bg-slate-200 dark:bg-slate-700">
                    <div
                      className={`h-full ${goal.status === 'behind' ? 'bg-red-500' : goal.status === 'at_risk' ? 'bg-amber-500' : 'bg-green-500'}`}
                      style={{ width: `${Math.min(100, pct * 100)}%` }}
                    />
                  </div>
                  <div className="text-muted-foreground mt-0.5 text-[11px]">{t('{{pct}}% de la meta del mes', { pct: (pct * 100).toFixed(0) })}</div>
                </div>
              )}
              {d && <Spark series={d.current.series} field={c.key} />}
            </div>
          )
        })}
      </div>
      {d?.comparison && (
        <p className="text-muted-foreground text-xs">
          {t('Variación contra {{start}} a {{end}}{{note}}.', {
            start: d.comparison.start,
            end: d.comparison.end,
            note: d.normalized ? t(' (promedio diario, porque los períodos duran distinto)') : '',
          })}
        </p>
      )}
    </div>
  )
}
