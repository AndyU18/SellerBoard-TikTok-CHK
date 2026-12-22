import { useMemo, useState } from 'react'
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts'

import { Segmented } from '@/components/analytics/ui'
import { axisMoney, axisNumber, axisPct, blueScale, COLOR, EmptyChart, TipBox } from '@/components/charts/kit'
import { count, isoDate, money, percent } from '@/lib/format'
import type { Granularity } from '@/lib/insights'
import type { PriceChange, PriceHistory, PriceLevel, PricePoint } from '@/lib/priceHistory'
import { t } from '@/i18n'

const DAY_MS = 86_400_000
const parse = (iso: string) => new Date(`${iso}T00:00:00`)

/** Etiqueta corta del eje según la granularidad. */
function label(period: string, g: Granularity): string {
  if (g === 'month') return period.slice(0, 7)
  if (g === 'quarter') return `${period.slice(0, 4)} T${Math.floor((Number(period.slice(5, 7)) - 1) / 3) + 1}`
  return period.slice(5)
}

/** Último día del cubo que empieza en `period` (para convertir un barrido sobre el eje en un rango de fechas). */
function bucketEnd(period: string, g: Granularity): string {
  const d = parse(period)
  if (g === 'week') return isoDate(new Date(d.getTime() + 6 * DAY_MS))
  if (g === 'month') return isoDate(new Date(d.getFullYear(), d.getMonth() + 1, 0))
  if (g === 'quarter') return isoDate(new Date(d.getFullYear(), d.getMonth() + 3, 0))
  return period
}

const levelLabel = (l: Pick<PriceLevel, 'low' | 'high'>) => `$${l.low}–${l.high}`

// ---------------------------------------------------------------------------------------- línea de tiempo
export interface TimelineShow {
  avg: boolean
  list: boolean
  band: boolean
  units: boolean
  changes: boolean
  rolling: boolean
}

interface TimelineRow {
  x: string
  period: string
  avg: number | null
  list: number | null
  band: [number, number] | null
  units: number
  rolling: number | null
  point: PricePoint
}

/** Media móvil de cola del precio medio, solo sobre los períodos con ventas. */
function rollingMean(points: PricePoint[], window: number): (number | null)[] {
  const out: (number | null)[] = []
  const recent: number[] = []
  for (const p of points) {
    if (p.avg_price != null) recent.push(p.avg_price)
    if (recent.length > window) recent.shift()
    out.push(p.avg_price != null && recent.length ? recent.reduce((s, v) => s + v, 0) / recent.length : null)
  }
  return out
}

/** Cubo del eje al que pertenece una fecha (el último que empieza en o antes de ella). */
function bucketOf(rows: { period: string; x: string }[], date: string): string | null {
  let found: string | null = null
  for (const r of rows) if (r.period <= date) found = r.x
  return found
}

/**
 * Línea de tiempo del precio: precio pagado, precio de lista, banda del mínimo al máximo, unidades en barras (eje
 * derecho), media móvil y marcas en cada cambio de precio. Arrastra sobre el eje para acercar un rango.
 */
export function PriceTimeline({ data, show, onZoom }: { data: PriceHistory; show: TimelineShow; onZoom: (start: string, end: string) => void }) {
  const [drag, setDrag] = useState<{ a: string; b: string } | null>(null)
  const g = data.granularity
  const rows = useMemo<TimelineRow[]>(() => {
    const roll = rollingMean(data.series, g === 'day' ? 7 : 3)
    return data.series.map((p, i) => ({
      x: label(p.period, g),
      period: p.period,
      avg: p.avg_price,
      list: p.list_price,
      band: p.min_price != null && p.max_price != null ? [p.min_price, p.max_price] : null,
      units: p.units,
      rolling: roll[i],
      point: p,
    }))
  }, [data.series, g])

  if (data.stats.units === 0) return <EmptyChart>{t('Este producto no tuvo ventas en el período.')}</EmptyChart>

  function finish() {
    if (!drag) return
    const ia = rows.findIndex((r) => r.x === drag.a)
    const ib = rows.findIndex((r) => r.x === drag.b)
    setDrag(null)
    if (ia < 0 || ib < 0 || ia === ib) return // un clic suelto no acerca: hay que arrastrar sobre dos o más puntos
    const [from, to] = ia < ib ? [ia, ib] : [ib, ia]
    onZoom(rows[from].period, bucketEnd(rows[to].period, g))
  }

  return (
    <ResponsiveContainer width="100%" height={380}>
      <ComposedChart
        data={rows}
        margin={{ top: 16, right: 8, bottom: 0, left: 0 }}
        style={{ cursor: 'crosshair', userSelect: 'none' }}
        onMouseDown={(s) => s?.activeLabel != null && setDrag({ a: String(s.activeLabel), b: String(s.activeLabel) })}
        onMouseMove={(s) => drag && s?.activeLabel != null && setDrag({ a: drag.a, b: String(s.activeLabel) })}
        onMouseUp={finish}
        onMouseLeave={() => setDrag(null)}
      >
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="x" tick={{ fontSize: 11 }} minTickGap={18} />
        <YAxis yAxisId="price" tickFormatter={(v: number) => `$${v}`} tick={{ fontSize: 11 }} width={52} domain={['auto', 'auto']} />
        <YAxis yAxisId="units" orientation="right" tickFormatter={axisNumber} tick={{ fontSize: 11 }} width={40} />
        {drag && drag.a !== drag.b && <ReferenceArea yAxisId="price" x1={drag.a} x2={drag.b} fill={COLOR.blue} fillOpacity={0.15} stroke={COLOR.blue} />}
        {show.changes &&
          data.changes.map((c) => {
            const x = bucketOf(rows, c.date)
            return x ? (
              <ReferenceLine
                key={c.date}
                yAxisId="price"
                x={x}
                stroke={c.direction === 'up' ? COLOR.good : COLOR.bad}
                strokeDasharray="4 3"
                label={{
                  value: `${c.direction === 'up' ? '▲' : '▼'} ${(Math.abs(c.change_pct) * 100).toFixed(0)}%`,
                  position: 'top',
                  fontSize: 10,
                  fill: c.direction === 'up' ? '#047857' : '#b91c1c',
                }}
              />
            ) : null
          })}
        <Tooltip
          content={({ active, payload }) => {
            const r = (active && !drag ? payload?.[0]?.payload : null) as TimelineRow | null
            if (!r) return null
            const p = r.point
            return (
              <TipBox
                title={p.period}
                rows={[
                  { label: t('Unidades'), value: count(p.units), color: '#cbd5e1' },
                  ...(p.avg_price != null
                    ? [
                        { label: t('Precio pagado medio'), value: money(p.avg_price), color: COLOR.blue },
                        { label: t('Mínimo – máximo'), value: `${money(p.min_price)} – ${money(p.max_price)}` },
                        ...(p.list_price != null ? [{ label: t('Precio de lista'), value: money(p.list_price), color: COLOR.neutral }] : []),
                        ...(p.discount_pct != null ? [{ label: t('Descuento vs. lista'), value: percent(p.discount_pct) }] : []),
                        { label: t('Ventas'), value: money(p.revenue) },
                      ]
                    : [{ label: t('Sin ventas'), value: '—' }]),
                ]}
              />
            )
          }}
        />
        <Legend />
        {show.units && <Bar yAxisId="units" dataKey="units" name="Unidades" fill="#cbd5e1" radius={[2, 2, 0, 0]} isAnimationActive={false} />}
        {show.band && <Area yAxisId="price" dataKey="band" name="Rango mín–máx" stroke="none" fill={COLOR.blue} fillOpacity={0.14} isAnimationActive={false} />}
        {show.list && <Line yAxisId="price" dataKey="list" name="Precio de lista" stroke={COLOR.neutral} strokeDasharray="5 4" dot={false} strokeWidth={2} isAnimationActive={false} />}
        {show.avg && <Line yAxisId="price" dataKey="avg" name="Precio pagado" stroke={COLOR.blue} strokeWidth={2.5} dot={rows.length <= 45} isAnimationActive={false} />}
        {show.rolling && <Line yAxisId="price" dataKey="rolling" name="Media móvil" stroke={COLOR.amber} strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />}
      </ComposedChart>
    </ResponsiveContainer>
  )
}

// ---------------------------------------------------------------------------------------- dispersión
interface DayPoint {
  price: number
  units: number
  day: string
  t: number
}

/** Recta de mínimos cuadrados (unidades por día contra precio); null si el precio no varía. */
function trend(points: DayPoint[]): { slope: number; intercept: number } | null {
  const n = points.length
  if (n < 3) return null
  const mx = points.reduce((s, p) => s + p.price, 0) / n
  const my = points.reduce((s, p) => s + p.units, 0) / n
  const sxx = points.reduce((s, p) => s + (p.price - mx) ** 2, 0)
  if (sxx === 0) return null
  const slope = points.reduce((s, p) => s + (p.price - mx) * (p.units - my), 0) / sxx
  return { slope, intercept: my - slope * mx }
}

/**
 * Dispersión precio contra unidades por día: cada punto es un día (más oscuro = más reciente) y la línea roja es la
 * tendencia. Muestra una asociación, no una causa: ver la nota debajo.
 */
export function PriceUnitsScatter({ data }: { data: PriceHistory }) {
  const points = useMemo<DayPoint[]>(
    () => data.daily.map((d, i) => ({ price: d.avg_price, units: d.units, day: d.day, t: data.daily.length > 1 ? i / (data.daily.length - 1) : 1 })),
    [data.daily],
  )
  const line = useMemo(() => trend(points), [points])
  if (points.length < 3) return <EmptyChart>{t('Hacen falta al menos 3 días con ventas para ver la relación.')}</EmptyChart>

  const xs = points.map((p) => p.price)
  const lo = Math.min(...xs)
  const hi = Math.max(...xs)
  const fit = line
    ? [
        { price: lo, units: Math.max(0, line.intercept + line.slope * lo) },
        { price: hi, units: Math.max(0, line.intercept + line.slope * hi) },
      ]
    : []
  const r = data.stats.price_units_correlation

  return (
    <div className="space-y-2">
      <ResponsiveContainer width="100%" height={320}>
        <ComposedChart margin={{ top: 8, right: 16, bottom: 16, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis
            type="number"
            dataKey="price"
            name="Precio"
            domain={['auto', 'auto']}
            tickFormatter={(v: number) => `$${v}`}
            tick={{ fontSize: 11 }}
            label={{ value: t('Precio pagado medio del día'), position: 'insideBottom', offset: -8, fontSize: 11 }}
          />
          <YAxis type="number" dataKey="units" name="Unidades" tick={{ fontSize: 11 }} width={40} label={{ value: t('Unidades'), angle: -90, position: 'insideLeft', fontSize: 11 }} />
          <ZAxis range={[60, 60]} />
          <Tooltip
            cursor={{ strokeDasharray: '3 3' }}
            content={({ active, payload }) => {
              const p = (active ? payload?.[0]?.payload : null) as DayPoint | null
              if (!p?.day) return null
              return (
                <TipBox
                  title={p.day}
                  rows={[
                    { label: t('Precio medio'), value: money(p.price) },
                    { label: t('Unidades'), value: count(p.units) },
                  ]}
                />
              )
            }}
          />
          <Scatter data={points} isAnimationActive={false}>
            {points.map((p) => (
              <Cell key={p.day} fill={blueScale(0.25 + p.t * 0.75)} stroke="#1e3a8a" strokeOpacity={0.4} />
            ))}
          </Scatter>
          {fit.length > 0 && (
            <Scatter data={fit} line={{ stroke: COLOR.bad, strokeWidth: 2, strokeDasharray: '6 4' }} shape={() => <g />} legendType="none" isAnimationActive={false} />
          )}
        </ComposedChart>
      </ResponsiveContainer>
      <p className="text-muted-foreground text-xs">
        {r == null
          ? t('El precio casi no cambió, así que no hay relación que medir.')
          : t('Correlación precio–unidades: {{r}} ({{strength}}; {{direction}}).', {
              r: r.toFixed(2),
              strength: t(Math.abs(r) < 0.3 ? t('débil') : Math.abs(r) < 0.6 ? t('moderada') : t('fuerte')),
              direction: t(r < 0 ? t('a más precio, menos unidades') : t('a más precio, más unidades')),
            })}{' '}
        {t('Es una asociación entre días, no una prueba de causa: una promoción de la plataforma o la temporada también mueven las unidades.')}
      </p>
    </div>
  )
}

// ---------------------------------------------------------------------------------------- niveles de precio
type LevelMetric = 'units' | 'units_per_day' | 'revenue' | 'margin_on_cost'

const LEVEL_METRICS: { value: LevelMetric; label: string }[] = [
  { value: 'units', label: t('Unidades') },
  { value: 'units_per_day', label: t('Unid. por día') },
  { value: 'revenue', label: t('Ventas') },
  { value: 'margin_on_cost', label: t('Margen s/ costo') },
]

const fmtLevel = (m: LevelMetric, v: number | null | undefined) =>
  v == null ? '—' : m === 'revenue' ? money(v) : m === 'margin_on_cost' ? percent(v) : m === 'units_per_day' ? v.toFixed(1) : count(v)

/** Qué precio vendió más (o mejor): barras por nivel de precio, con selector de métrica; el mejor nivel va en verde. */
export function PriceLevels({ data }: { data: PriceHistory }) {
  const [metric, setMetric] = useState<LevelMetric>('units')
  const rows = data.levels.rows
  if (rows.length === 0) return <EmptyChart>{t('Sin ventas en el período.')}</EmptyChart>
  const available = LEVEL_METRICS.filter((m) => m.value !== 'margin_on_cost' || data.has_cost).map((m) => ({ ...m, label: t(m.label) }))
  const chosen = available.some((m) => m.value === metric) ? metric : 'units'
  const best = data.levels.best[chosen]

  return (
    <div className="space-y-2">
      <Segmented label={t('Métrica por nivel de precio')} value={chosen} options={available} onChange={setMetric} />
      <ResponsiveContainer width="100%" height={Math.max(220, rows.length * 34 + 40)}>
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 56, bottom: 0, left: 8 }}>
          <CartesianGrid strokeDasharray="3 3" horizontal={false} />
          <XAxis type="number" tick={{ fontSize: 11 }} tickFormatter={chosen === 'revenue' ? axisMoney : chosen === 'margin_on_cost' ? axisPct : axisNumber} />
          <YAxis
            type="category"
            dataKey="low"
            tickFormatter={(v: number) => levelLabel({ low: v, high: Math.round((v + data.levels.step) * 100) / 100 })}
            tick={{ fontSize: 11 }}
            width={84}
            reversed
          />
          <Tooltip
            cursor={{ fill: 'rgba(148,163,184,0.12)' }}
            content={({ active, payload }) => {
              const l = (active ? payload?.[0]?.payload : null) as PriceLevel | null
              if (!l) return null
              return (
                <TipBox
                  title={levelLabel(l)}
                  rows={[
                    { label: t('Unidades'), value: `${count(l.units)} (${percent(l.share)})` },
                    { label: t('Días con ventas a este precio'), value: count(l.days) },
                    { label: t('Unidades por día'), value: l.units_per_day.toFixed(1) },
                    { label: t('Precio medio'), value: money(l.avg_price) },
                    { label: t('Ventas'), value: money(l.revenue) },
                    ...(l.margin_on_cost != null ? [{ label: t('Margen s/ costo'), value: percent(l.margin_on_cost) }] : []),
                  ]}
                />
              )
            }}
          />
          <Bar
            dataKey={chosen}
            isAnimationActive={false}
            radius={[0, 3, 3, 0]}
            label={{ position: 'right', fontSize: 11, formatter: (v: unknown) => fmtLevel(chosen, typeof v === 'number' ? v : null) }}
          >
            {rows.map((l) => (
              <Cell key={l.low} fill={l.low === best ? COLOR.good : COLOR.blue} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <p className="text-muted-foreground text-xs">
        {t('En verde, el nivel con más {{what}}.', { what: (available.find((m) => m.value === chosen)?.label ?? '').toLowerCase() })}
        {chosen === 'margin_on_cost' && ` ${t('El margen es sobre el costo del producto, antes de comisiones, envío y publicidad.')}`}
        {chosen === 'units_per_day' && ` ${t('Un nivel con pocos días de ventas puede verse mejor o peor de lo que es: mira también cuántos días lo respaldan.')}`}
      </p>
    </div>
  )
}

// ---------------------------------------------------------------------------------------- descuento
/** Profundidad del descuento: cuánto por debajo del precio de lista se vendió, y el descuento medio de la plataforma. */
export function DiscountDepth({ data }: { data: PriceHistory }) {
  const g = data.granularity
  const rows = useMemo(
    () => data.series.map((p) => ({ x: label(p.period, g), period: p.period, discount: p.discount_pct, platform: p.platform_discount })),
    [data.series, g],
  )
  if (!rows.some((r) => r.discount != null)) return <EmptyChart>{t('No hay precio de lista para calcular descuentos.')}</EmptyChart>
  return (
    <ResponsiveContainer width="100%" height={260}>
      <ComposedChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="x" tick={{ fontSize: 11 }} minTickGap={18} />
        <YAxis yAxisId="pct" tickFormatter={axisPct} tick={{ fontSize: 11 }} width={44} domain={[0, 'auto']} />
        <YAxis yAxisId="usd" orientation="right" tickFormatter={(v: number) => `$${v}`} tick={{ fontSize: 11 }} width={44} />
        <Tooltip
          content={({ active, payload }) => {
            const r = (active ? payload?.[0]?.payload : null) as (typeof rows)[number] | null
            if (!r) return null
            return (
              <TipBox
                title={r.period}
                rows={[
                  { label: t('Descuento vs. lista'), value: percent(r.discount), color: COLOR.amber },
                  { label: t('Descuento medio de la plataforma'), value: money(r.platform), color: COLOR.blue },
                ]}
              />
            )
          }}
        />
        <Legend />
        <Area yAxisId="pct" dataKey="discount" name="Descuento vs. lista" stroke={COLOR.amber} fill={COLOR.amber} fillOpacity={0.25} strokeWidth={2} isAnimationActive={false} />
        <Line yAxisId="usd" dataKey="platform" name="Descuento de la plataforma ($)" stroke={COLOR.blue} dot={false} strokeWidth={2} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  )
}

// ---------------------------------------------------------------------------------------- mapa de calor
/** Mapa de calor: qué niveles de precio se vendieron en cada período (más oscuro = más unidades). */
export function PriceHeat({ data }: { data: PriceHistory }) {
  const { heat } = data
  const cell = useMemo(() => new Map(heat.cells.map((c) => [`${c.period}|${c.low}`, c.units])), [heat.cells])
  const max = Math.max(1, ...heat.cells.map((c) => c.units))
  if (heat.levels.length === 0) return <EmptyChart>{t('Sin ventas en el período.')}</EmptyChart>
  const levels = [...heat.levels].reverse() // el precio más alto arriba, como en un eje
  const every = Math.max(1, Math.ceil(heat.periods.length / 14))
  const span = (low: number) => levelLabel({ low, high: Math.round((low + data.levels.step) * 100) / 100 })
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-[10px]">
        <thead>
          <tr>
            <th />
            {heat.periods.map((p, i) => (
              <th key={p} className="text-muted-foreground min-w-4 font-normal whitespace-nowrap">
                {i % every === 0 ? label(p, data.granularity) : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {levels.map((low) => (
            <tr key={low}>
              <th className="pr-2 text-right font-medium whitespace-nowrap">{span(low)}</th>
              {heat.periods.map((p) => {
                const u = cell.get(`${p}|${low}`) ?? 0
                return (
                  <td
                    key={p}
                    className="h-5 min-w-4 rounded-sm"
                    style={{ background: u ? blueScale(0.15 + (u / max) * 0.85) : 'transparent', border: u ? undefined : '1px solid rgba(148,163,184,0.2)' }}
                    title={t('{{p}} · {{span}}: {{u}} unidad(es)', { p, span: span(low), u })}
                  />
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ---------------------------------------------------------------------------------------- cambios
/** Cada cambio de precio detectado y cómo se movieron las unidades por día en la semana anterior y la siguiente. */
export function ChangesTable({ changes, threshold }: { changes: PriceChange[]; threshold: number }) {
  if (changes.length === 0) {
    return <p className="text-muted-foreground text-sm">{t('No hubo cambios de precio de {{pct}} % o más que se mantuvieran al menos dos días.', { pct: (threshold * 100).toFixed(0) })}</p>
  }
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-xs dark:bg-slate-800">
            <tr>
              <th className="px-2 py-1.5 text-left font-medium">{t('Fecha')}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t('Precio')}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t('Cambio')}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t('Unid./día antes')}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t('Unid./día después')}</th>
              <th className="px-2 py-1.5 text-right font-medium">{t('Variación')}</th>
            </tr>
          </thead>
          <tbody>
            {[...changes].reverse().map((c) => (
              <tr key={c.date} className="border-t">
                <td className="px-2 py-1">{c.date}</td>
                <td className="px-2 py-1 text-right tabular-nums">
                  {money(c.from_price)} → {money(c.to_price)}
                </td>
                <td className={`px-2 py-1 text-right tabular-nums ${c.direction === 'up' ? 'text-green-700 dark:text-green-300' : 'text-red-700 dark:text-red-300'}`}>
                  {c.direction === 'up' ? '▲' : '▼'} {(Math.abs(c.change_pct) * 100).toFixed(1)}%
                </td>
                <td className="px-2 py-1 text-right tabular-nums">{c.units_per_day_before == null ? '—' : c.units_per_day_before.toFixed(1)}</td>
                <td className="px-2 py-1 text-right tabular-nums">{c.units_per_day_after == null ? '—' : c.units_per_day_after.toFixed(1)}</td>
                <td className="px-2 py-1 text-right tabular-nums">
                  {c.units_change_pct == null ? '—' : `${c.units_change_pct > 0 ? '+' : ''}${(c.units_change_pct * 100).toFixed(0)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground text-xs">
        {t('Se compara la semana anterior con la semana desde el cambio (solo días dentro del período elegido). Que las unidades suban o bajen después de un cambio de precio no prueba que el precio fuera la causa.')}
      </p>
    </div>
  )
}
