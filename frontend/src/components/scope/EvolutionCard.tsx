import { useMemo, useState } from 'react'
import { Area, Bar, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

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
  type TopProduct,
} from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { useCompareParams } from './useCompareParams'
import { t } from '@/i18n'

type MetricKey = 'gross_sales' | 'net_profit' | 'units' | 'ad_spend'
type Kind = 'bar' | 'line' | 'area'
const METRICS: { key: MetricKey; label: string; money: boolean; costLike?: boolean }[] = [
  { key: 'gross_sales', label: t('Ventas'), money: true },
  { key: 'net_profit', label: t('Utilidad neta'), money: true },
  { key: 'units', label: t('Unidades'), money: false },
  { key: 'ad_spend', label: t('Publicidad'), money: true, costLike: true },
]
const KINDS: { key: Kind; label: string }[] = [
  { key: 'bar', label: t('Barras') },
  { key: 'line', label: t('Línea') },
  { key: 'area', label: t('Área') },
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

/** Último día del cubo que empieza en `period` (para convertir un barrido sobre el eje en un rango de fechas). */
function bucketEnd(period: string, g: Granularity): string {
  const d = parse(period)
  if (g === 'week') return isoDate(new Date(d.getTime() + 6 * DAY_MS))
  if (g === 'month') return isoDate(new Date(d.getFullYear(), d.getMonth() + 1, 0))
  if (g === 'quarter') return isoDate(new Date(d.getFullYear(), d.getMonth() + 3, 0))
  return period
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
 * (botones D | S | M | T para forzarla). Es interactiva:
 *  - arrastra sobre la gráfica para acercar un rango: todo el tablero se recalcula para esas fechas;
 *  - elige la métrica (tarjetas) y el tipo de gráfica (barras, línea, área);
 *  - al pasar el cursor, el tooltip muestra los 3 productos que más pesan en ese período.
 */
export function EvolutionCard() {
  const scope = useScope()
  const [metric, setMetric] = useState<MetricKey>('gross_sales')
  const [kind, setKind] = useState<Kind>('bar')
  const [drag, setDrag] = useState<{ a: string; b: string } | null>(null)

  const { params, incomplete } = useCompareParams()

  const data = useAsync(() => insights.compare(params), [params])
  // Los 3 productos de cada cubo para el tooltip; si falla, la gráfica sigue sin esa parte.
  const top = useAsync(() => insights.topProducts({ ...params, rolling: undefined, compare: 'none' }, metric, 3).catch(() => null), [params, metric])

  const d = data.data
  const rows = useMemo(() => (d ? buildRows(d, metric) : []), [d, metric])
  const meta = METRICS.find((m) => m.key === metric) ?? METRICS[0]
  const csv: CsvRow[] = rows.map((r) => ({ periodo: r.period, [t(meta.label)]: r.cur, comparacion_periodo: r.cmpPeriod, comparacion: r.cmp, media_movil: r.rolling }))

  function finishDrag() {
    if (!drag || !d) return setDrag(null)
    const ia = rows.findIndex((r) => r.x === drag.a)
    const ib = rows.findIndex((r) => r.x === drag.b)
    setDrag(null)
    if (ia < 0 || ib < 0 || ia === ib) return // un clic suelto no hace zoom: hay que arrastrar sobre dos o más puntos
    const [from, to] = ia < ib ? [ia, ib] : [ib, ia]
    scope.update({ preset: 'custom', start: rows[from].period, end: bucketEnd(rows[to].period, d.granularity) })
  }

  const granButtons = (
    <div role="group" aria-label={t('Granularidad')} className="flex items-center gap-1">
      {(['auto', ...GRAN_ORDER] as GranularityChoice[]).map((g) => {
        const active = scope.granularity === g
        return (
          <button
            key={g}
            type="button"
            aria-pressed={active}
            title={g === 'auto' ? t('Automática (hoy: {{v}})', { v: d ? t(GRANULARITY_NAME[d.auto_granularity]) : '…' }) : t(GRANULARITY_NAME[g])}
            onClick={() => scope.update({ granularity: g })}
            className={`rounded border px-2 py-0.5 text-xs ${active ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
          >
            {g === 'auto' ? t('Auto') : GRANULARITY_LABEL[g]}
          </button>
        )
      })}
    </div>
  )

  const weekendBands = rows.filter((r) => r.weekend)
  const zoomed = scope.preset === 'custom'

  return (
    <ChartCard
      title={t('Evolución')}
      subtitle={
        d
          ? t('{{start}} a {{end}} · por {{g}}{{cmp}}', {
              start: d.current.start,
              end: d.current.end,
              g: t(GRANULARITY_NAME[d.granularity]).toLowerCase(),
              cmp: d.comparison ? t(' · contra {{start}} a {{end}}', { start: d.comparison.start, end: d.comparison.end }) : '',
            })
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
            {scope.compare === 'custom' ? t('Elige las dos fechas del rango de comparación.') : t('Elige el evento con el que quieres comparar.')}
          </Callout>
        )}
        {d?.comparison && <p className="text-muted-foreground text-xs">{t(d.note)}</p>}
        {d?.normalized && (
          <Callout tone="info">
            {t('Los períodos duran distinto ({{a}} contra {{b}} días): las variaciones se calculan sobre el promedio diario, no sobre los totales.', {
              a: d.current.days,
              b: d.comparison?.days ?? 0,
            })}
          </Callout>
        )}
        {d?.open_period && d.run_rate && (
          <p className="text-xs">
            {t('Período aún abierto ({{done}} de {{total}} días). Al ritmo actual cerrarías con {{sales}} en ventas y {{profit}} de utilidad.', {
              done: d.run_rate.elapsed_days,
              total: d.run_rate.period_days,
              sales: money(d.run_rate.gross_sales),
              profit: money(d.run_rate.net_profit),
            })}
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
                <div className="text-muted-foreground text-xs">{t(m.label)}</div>
                <div className="text-lg font-semibold tabular-nums">{fmt(m.key, total)}</div>
                <div className="flex items-center gap-2 text-xs">
                  {delta != null && (
                    <span className={good ? 'text-green-700 dark:text-green-300' : 'text-red-700 dark:text-red-300'}>
                      {delta > 0 ? '▲' : delta < 0 ? '▼' : '●'} {(Math.abs(delta) * 100).toFixed(1)}%
                    </span>
                  )}
                  {perDay != null && <span className="text-muted-foreground">{t('{{value}}/día', { value: fmt(m.key, perDay) })}</span>}
                </div>
              </button>
            )
          })}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div role="group" aria-label={t('Tipo de gráfica')} className="flex items-center gap-1">
            <span className="text-muted-foreground mr-1">{t('Tipo')}</span>
            {KINDS.map((k) => (
              <button
                key={k.key}
                type="button"
                aria-pressed={kind === k.key}
                onClick={() => setKind(k.key)}
                className={`rounded border px-2 py-0.5 ${kind === k.key ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
              >
                {t(k.label)}
              </button>
            ))}
          </div>
          <span className="text-muted-foreground flex items-center gap-2">
            {t('Arrastra sobre la gráfica para acercar un rango; todo el tablero se recalcula para esas fechas.')}
            {zoomed && (
              <button type="button" className="text-foreground underline" onClick={() => scope.setPreset('all')}>
                {t('Quitar zoom')}
              </button>
            )}
          </span>
        </div>

        {data.loading && !d ? (
          <EmptyChart>{t('Cargando…')}</EmptyChart>
        ) : rows.length === 0 ? (
          <EmptyChart />
        ) : (
          <ResponsiveContainer width="100%" height={320}>
            <ComposedChart
              data={rows}
              margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
              style={{ cursor: 'crosshair', userSelect: 'none' }}
              onMouseDown={(s) => s?.activeLabel != null && setDrag({ a: String(s.activeLabel), b: String(s.activeLabel) })}
              onMouseMove={(s) => drag && s?.activeLabel != null && setDrag({ a: drag.a, b: String(s.activeLabel) })}
              onMouseUp={finishDrag}
              onMouseLeave={() => setDrag(null)}
            >
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="x" tick={{ fontSize: 11 }} minTickGap={16} />
              <YAxis tickFormatter={meta.money ? axisMoney : axisNumber} tick={{ fontSize: 11 }} width={56} />
              {weekendBands.map((r) => (
                <ReferenceArea key={r.period} x1={r.x} x2={r.x} fill="#94a3b8" fillOpacity={0.12} ifOverflow="extendDomain" />
              ))}
              {drag && drag.a !== drag.b && <ReferenceArea x1={drag.a} x2={drag.b} fill={COLOR.blue} fillOpacity={0.18} stroke={COLOR.blue} />}
              <Tooltip
                content={({ active, payload }) => {
                  const r = (active && !drag ? payload?.[0]?.payload : null) as Row | null
                  if (!r) return null
                  const leaders: TopProduct[] = top.data?.buckets[r.period] ?? []
                  return (
                    <TipBox
                      title={`${r.period}${r.weekend ? t('(fin de semana)') : ''}`}
                      rows={[
                        { label: t(meta.label), value: fmt(metric, r.cur), color: COLOR.blue },
                        ...(r.cmp != null ? [{ label: t('Comparación ({{cmpPeriod}})', { cmpPeriod: r.cmpPeriod }), value: fmt(metric, r.cmp), color: COLOR.neutral }] : []),
                        ...(r.rolling != null ? [{ label: `${t('Media móvil')} ${d?.rolling?.window} d`, value: fmt(metric, r.rolling), color: COLOR.amber }] : []),
                        ...(leaders.length ? [{ label: <span className="font-medium">{t('Top {{n}} del período', { n: leaders.length })}</span>, value: '' }] : []),
                        ...leaders.map((p, i) => ({ label: `${i + 1}. ${p.sku}`, value: fmt(metric, p.value) })),
                      ]}
                    />
                  )
                }}
              />
              <Legend />
              {kind === 'bar' && <Bar dataKey="cur" name={t(meta.label)} fill={COLOR.blue} radius={[3, 3, 0, 0]} isAnimationActive={false} />}
              {kind === 'line' && <Line dataKey="cur" name={t(meta.label)} stroke={COLOR.blue} strokeWidth={2.5} dot={rows.length <= 45} isAnimationActive={false} />}
              {kind === 'area' && <Area dataKey="cur" name={t(meta.label)} stroke={COLOR.blue} fill={COLOR.blue} fillOpacity={0.25} strokeWidth={2} isAnimationActive={false} />}
              {d?.comparison && <Line dataKey="cmp" name="Comparación" stroke={COLOR.neutral} strokeDasharray="5 4" dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />}
              {d?.rolling && (metric === 'gross_sales' || metric === 'net_profit') && d.granularity === 'day' && (
                <Line dataKey="rolling" name={t('Media móvil {{window}} d', { window: d.rolling.window })} stroke={COLOR.amber} dot={false} strokeWidth={2} connectNulls isAnimationActive={false} />
              )}
            </ComposedChart>
          </ResponsiveContainer>
        )}
        {d?.rolling && d.granularity !== 'day' && <p className="text-muted-foreground text-xs">{t('La media móvil se dibuja solo con granularidad diaria (botón D).')}</p>}
      </div>
    </ChartCard>
  )
}
