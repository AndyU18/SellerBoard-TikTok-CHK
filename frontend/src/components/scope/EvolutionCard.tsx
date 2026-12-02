import { useMemo, useState } from 'react'
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { axisMoney, axisNumber, ChartCard, COLOR, EmptyChart, TipBox, type CsvRow } from '@/components/charts/kit'
import { count, isoDate, money } from '@/lib/format'
import {
  GRANULARITY_LABEL,
  GRANULARITY_NAME,
  insights,
  type Comparison,
  type Granularity,
  type GranularityChoice,
  type SeriesPoint,
} from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'

type MetricKey = 'gross_sales' | 'net_profit' | 'units' | 'ad_spend'
const METRICS: { key: MetricKey; label: string; money: boolean; costLike?: boolean }[] = [
  { key: 'gross_sales', label: 'Ventas', money: true },
  { key: 'net_profit', label: 'Utilidad neta', money: true },
  { key: 'units', label: 'Unidades', money: false },
  { key: 'ad_spend', label: 'Publicidad', money: true, costLike: true },
]
const GRAN_ORDER: Granularity[] = ['day', 'week', 'month', 'quarter']
const DAY_MS = 86_400_000

const fmt = (key: MetricKey, v: number | null | undefined) => (METRICS.find((m) => m.key === key)?.money ? money(v) : count(v))
const parse = (iso: string) => new Date(`${iso}T00:00:00`)

function label(period: string, g: Granularity): string {
  if (g === 'month') return period.slice(0, 7)
  if (g === 'quarter') return `${period.slice(0, 4)} T${Math.floor((Number(period.slice(5, 7)) - 1) / 3) + 1}`
  return period.slice(5) // MM-DD (el día o el lunes de la semana)
}

interface Row {
  x: string
  period: string
  cur: number
  cmp: number | null
  cmpPeriod: string | null
  rolling: number | null
  weekend: boolean
}

function buildRows(data: Comparison, metric: MetricKey): Row[] {
  const cur = data.current.series
  const cmp = data.comparison?.series ?? []
  const rolling = data.rolling && (metric === 'gross_sales' || metric === 'net_profit') ? data.rolling.series : null
  const rollingByPeriod = new Map(rolling?.map((p) => [p.period, p[metric as 'gross_sales' | 'net_profit']]) ?? [])
  return cur.map((p: SeriesPoint, i) => {
    const day = parse(p.period).getDay()
    return {
      x: label(p.period, data.granularity),
      period: p.period,
      cur: Number(p[metric] ?? 0),
      cmp: cmp[i] ? Number(cmp[i][metric] ?? 0) : null,
      cmpPeriod: cmp[i]?.period ?? null,
      rolling: data.granularity === 'day' ? (rollingByPeriod.get(p.period) ?? null) : null,
      weekend: data.granularity === 'day' && (day === 0 || day === 6),
    }
  })
}

/**
 * Evolución del negocio con el motor de períodos: compara contra un período justo (por día de la semana, mismo
 * tramo del mes, rango libre o evento), con media móvil, proyección de cierre y granularidad automática
 * (botones D | S | M | T para forzarla). Usa los filtros de la barra global.
 */
export function EvolutionCard() {
  const scope = useScope()
  const [metric, setMetric] = useState<MetricKey>('gross_sales')

  const incomplete = (scope.compare === 'custom' && !(scope.cmpStart && scope.cmpEnd)) || (scope.compare === 'event' && !scope.event)
  const compare = incomplete ? 'none' : scope.compare

  const data = useAsync(async () => {
    const end = scope.range.end ?? isoDate(new Date())
    // "Todo" no tiene fecha de inicio: se muestran los últimos 12 meses para que el eje siga legible.
    const start = scope.range.start ?? isoDate(new Date(parse(end).getTime() - 364 * DAY_MS))
    return insights.compare({
      start,
      end,
      channel: scope.channelParam || undefined,
      account: scope.account || undefined,
      skus: scope.filters.skus,
      family: scope.family,
      granularity: scope.granularity,
      compare,
      cmpStart: scope.cmpStart || undefined,
      cmpEnd: scope.cmpEnd || undefined,
      event: scope.event || undefined,
      eventYear: Number(end.slice(0, 4)),
      rolling: scope.rolling || undefined,
    })
  }, [
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
    scope.filters.skus,
    scope.family,
    scope.granularity,
    compare,
    scope.cmpStart,
    scope.cmpEnd,
    scope.event,
    scope.rolling,
  ])

  const d = data.data
  const rows = useMemo(() => (d ? buildRows(d, metric) : []), [d, metric])
  const meta = METRICS.find((m) => m.key === metric) ?? METRICS[0]
  const csv: CsvRow[] = rows.map((r) => ({ periodo: r.period, [meta.label]: r.cur, comparacion_periodo: r.cmpPeriod, comparacion: r.cmp, media_movil: r.rolling }))

  const granButtons = (
    <div role="group" aria-label="Granularidad" className="flex items-center gap-1">
      {(['auto', ...GRAN_ORDER] as GranularityChoice[]).map((g) => {
        const active = scope.granularity === g
        return (
          <button
            key={g}
            type="button"
            aria-pressed={active}
            title={g === 'auto' ? `Automática (hoy: ${d ? GRANULARITY_NAME[d.auto_granularity] : '…'})` : GRANULARITY_NAME[g]}
            onClick={() => scope.update({ granularity: g })}
            className={`rounded border px-2 py-0.5 text-xs ${active ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
          >
            {g === 'auto' ? 'Auto' : GRANULARITY_LABEL[g]}
          </button>
        )
      })}
    </div>
  )

  const weekendBands = rows.filter((r) => r.weekend)

  return (
    <ChartCard
      title="Evolución"
      subtitle={
        d
          ? `${d.current.start} a ${d.current.end} · por ${GRANULARITY_NAME[d.granularity].toLowerCase()}${d.comparison ? ` · contra ${d.comparison.start} a ${d.comparison.end}` : ''}`
          : undefined
      }
      csv={csv}
      filename="evolucion"
      actions={granButtons}
    >
      <div className="space-y-3">
        <ErrorAlert message={data.error} />
        {incomplete && (
          <Callout tone="info">
            {scope.compare === 'custom' ? 'Elige las dos fechas del rango de comparación.' : 'Elige el evento con el que quieres comparar.'}
          </Callout>
        )}
        {d?.comparison && <p className="text-muted-foreground text-xs">{d.note}</p>}
        {d?.normalized && (
          <Callout tone="info">
            Los períodos duran distinto ({d.current.days} contra {d.comparison?.days} días): las variaciones se calculan sobre el{' '}
            <strong>promedio diario</strong>, no sobre los totales.
          </Callout>
        )}
        {d?.open_period && d.run_rate && (
          <p className="text-xs">
            Período aún abierto ({d.run_rate.elapsed_days} de {d.run_rate.period_days} días). Al ritmo actual cerrarías con{' '}
            <strong>{money(d.run_rate.gross_sales)}</strong> en ventas y <strong>{money(d.run_rate.net_profit)}</strong> de utilidad.
          </p>
        )}

        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {METRICS.map((m) => {
            const total = d?.current.totals[m.key] ?? 0
            const delta = d?.deltas[m.key] ?? null
            const good = delta == null ? null : m.costLike ? delta <= 0 : delta >= 0
            const perDay = d?.per_day?.current[m.key]
            return (
              <button
                key={m.key}
                type="button"
                aria-pressed={metric === m.key}
                onClick={() => setMetric(m.key)}
                className={`rounded-md border p-2 text-left ${metric === m.key ? 'border-slate-800 bg-slate-50 dark:bg-slate-800' : 'hover:bg-slate-50 dark:hover:bg-slate-800'}`}
              >
                <div className="text-muted-foreground text-xs">{m.label}</div>
                <div className="text-lg font-semibold tabular-nums">{fmt(m.key, total)}</div>
                <div className="flex items-center gap-2 text-xs">
                  {delta != null && (
                    <span className={good ? 'text-green-700' : 'text-red-700'}>
                      {delta > 0 ? '▲' : delta < 0 ? '▼' : '●'} {(Math.abs(delta) * 100).toFixed(1)}%
                    </span>
                  )}
                  {perDay != null && <span className="text-muted-foreground">{fmt(m.key, perDay)}/día</span>}
                </div>
              </button>
            )
          })}
        </div>

        {data.loading && !d ? (
          <EmptyChart>Cargando…</EmptyChart>
        ) : rows.length === 0 ? (
          <EmptyChart />
        ) : (
          <ResponsiveContainer width="100%" height={320}>
            <ComposedChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="x" tick={{ fontSize: 11 }} minTickGap={16} />
              <YAxis tickFormatter={meta.money ? axisMoney : axisNumber} tick={{ fontSize: 11 }} width={56} />
              {weekendBands.map((r) => (
                <ReferenceArea key={r.period} x1={r.x} x2={r.x} fill="#94a3b8" fillOpacity={0.12} ifOverflow="extendDomain" />
              ))}
              <Tooltip
                content={({ active, payload }) => {
                  const r = (active ? payload?.[0]?.payload : null) as Row | null
                  if (!r) return null
                  return (
                    <TipBox
                      title={`${r.period}${r.weekend ? ' (fin de semana)' : ''}`}
                      rows={[
                        { label: meta.label, value: fmt(metric, r.cur), color: COLOR.blue },
                        ...(r.cmp != null ? [{ label: `Comparación (${r.cmpPeriod})`, value: fmt(metric, r.cmp), color: COLOR.neutral }] : []),
                        ...(r.rolling != null ? [{ label: `Media móvil ${d?.rolling?.window} d`, value: fmt(metric, r.rolling), color: COLOR.amber }] : []),
                      ]}
                    />
                  )
                }}
              />
              <Legend />
              <Bar dataKey="cur" name={meta.label} fill={COLOR.blue} radius={[3, 3, 0, 0]} />
              {d?.comparison && <Line dataKey="cmp" name="Comparación" stroke={COLOR.neutral} strokeDasharray="5 4" dot={false} strokeWidth={2} connectNulls />}
              {d?.rolling && (metric === 'gross_sales' || metric === 'net_profit') && d.granularity === 'day' && (
                <Line dataKey="rolling" name={`Media móvil ${d.rolling.window} d`} stroke={COLOR.amber} dot={false} strokeWidth={2} connectNulls />
              )}
            </ComposedChart>
          </ResponsiveContainer>
        )}
        {d?.rolling && d.granularity !== 'day' && <p className="text-muted-foreground text-xs">La media móvil se dibuja solo con granularidad diaria (botón D).</p>}
      </div>
    </ChartCard>
  )
}
