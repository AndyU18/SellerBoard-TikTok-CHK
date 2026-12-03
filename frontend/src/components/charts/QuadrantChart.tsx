import { useMemo } from 'react'
import { CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'

import { axisNumber, EmptyChart, TipBox } from '@/components/charts/kit'
import { useLinked } from '@/lib/chartLink'
import { money, percent } from '@/lib/format'
import type { PortfolioRow } from '@/lib/insights'
import { msg, t } from '@/i18n'

export type Quadrant = 'stars' | 'traffic' | 'niche' | 'dogs'

export const QUADRANT: Record<Quadrant, { label: string; hint: string; color: string }> = {
  stars: { label: msg('Estrellas'), hint: msg('mucho volumen y buen margen: protégelas'), color: '#10b981' },
  traffic: { label: msg('Tráfico'), hint: msg('mucho volumen, margen bajo: revisa precio o costo'), color: '#f59e0b' },
  niche: { label: msg('Nicho'), hint: msg('poco volumen, buen margen: empújalas'), color: '#3b82f6' },
  dogs: { label: msg('Perros'), hint: msg('poco volumen y margen bajo: liquidar o corregir'), color: '#ef4444' },
}

const median = (values: number[]) => {
  if (!values.length) return 0
  const s = [...values].sort((a, b) => a - b)
  const mid = Math.floor(s.length / 2)
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2
}

/** Cuadrante de un producto respecto de las medianas del portafolio (la mediana reparte la mitad a cada lado). */
export function quadrantOf(units: number, margin: number, medUnits: number, medMargin: number): Quadrant {
  const high = units >= medUnits
  const rich = margin >= medMargin
  return high && rich ? 'stars' : high ? 'traffic' : rich ? 'niche' : 'dogs'
}

interface Point extends PortfolioRow {
  q: Quadrant
  m: number
}

interface ShapeProps {
  cx?: number
  cy?: number
  payload?: Point
  size?: number
  linked: ReturnType<typeof useLinked>
}

function Bubble({ cx = 0, cy = 0, payload: p, size = 100, linked }: ShapeProps) {
  if (!p) return <g />
  const chosen = linked.selection?.dim === 'sku' && linked.selected({ sku: p.sku })
  return (
    <circle
      cx={cx}
      cy={cy}
      r={Math.sqrt(size / Math.PI)}
      fill={QUADRANT[p.q].color}
      fillOpacity={0.75 * linked.opacity({ sku: p.sku, family: p.family })}
      stroke={chosen ? '#0f172a' : '#fff'}
      strokeWidth={chosen ? 3 : 1}
      style={{ cursor: 'pointer' }}
      onClick={() => linked.click({ dim: 'sku', value: p.sku })}
    />
  )
}

/**
 * Dispersión estilo matriz BCG: volumen (unidades) contra margen, el tamaño de la burbuja es la venta. Las líneas
 * son las medianas del portafolio y reparten los productos en cuatro cuadrantes. Clic resalta; doble clic filtra.
 */
export function QuadrantChart({ rows, height = 380 }: { rows: PortfolioRow[]; height?: number }) {
  const linked = useLinked()

  const { points, medUnits, medMargin, xMax, yMin, yMax } = useMemo(() => {
    const valid = rows.filter((r) => r.units > 0 && r.margin != null)
    const medUnits = median(valid.map((r) => r.units))
    const medMargin = median(valid.map((r) => r.margin as number))
    const points: Point[] = valid.map((r) => ({ ...r, m: r.margin as number, q: quadrantOf(r.units, r.margin as number, medUnits, medMargin) }))
    const margins = points.map((p) => p.m)
    return {
      points,
      medUnits,
      medMargin,
      xMax: Math.max(1, ...points.map((p) => p.units)) * 1.1,
      yMin: Math.min(0, ...margins) - 0.05,
      yMax: Math.max(0.1, ...margins) + 0.05,
    }
  }, [rows])

  if (points.length < 2) return <EmptyChart>{t('Hacen falta al menos dos productos con ventas para armar la matriz.')}</EmptyChart>

  return (
    <div className="space-y-2">
      <ResponsiveContainer width="100%" height={height}>
        <ScatterChart margin={{ top: 12, right: 16, bottom: 12, left: 4 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis
            type="number"
            dataKey="units"
            name="Unidades"
            domain={[0, xMax]}
            tickFormatter={axisNumber}
            tick={{ fontSize: 11 }}
            label={{ value: 'Volumen (unidades)', position: 'insideBottom', offset: -4, fontSize: 11 }}
          />
          <YAxis type="number" dataKey="m" name="Margen" domain={[yMin, yMax]} tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`} tick={{ fontSize: 11 }} width={48} />
          <ZAxis type="number" dataKey="gross_sales" range={[60, 700]} name="Ventas" />
          <ReferenceArea x1={medUnits} x2={xMax} y1={medMargin} y2={yMax} fill={QUADRANT.stars.color} fillOpacity={0.07} label={{ value: QUADRANT.stars.label, position: 'insideTopRight', fontSize: 12, fill: '#047857' }} />
          <ReferenceArea x1={medUnits} x2={xMax} y1={yMin} y2={medMargin} fill={QUADRANT.traffic.color} fillOpacity={0.07} label={{ value: QUADRANT.traffic.label, position: 'insideBottomRight', fontSize: 12, fill: '#b45309' }} />
          <ReferenceArea x1={0} x2={medUnits} y1={medMargin} y2={yMax} fill={QUADRANT.niche.color} fillOpacity={0.07} label={{ value: QUADRANT.niche.label, position: 'insideTopLeft', fontSize: 12, fill: '#1d4ed8' }} />
          <ReferenceArea x1={0} x2={medUnits} y1={yMin} y2={medMargin} fill={QUADRANT.dogs.color} fillOpacity={0.07} label={{ value: QUADRANT.dogs.label, position: 'insideBottomLeft', fontSize: 12, fill: '#b91c1c' }} />
          <ReferenceLine x={medUnits} stroke="#64748b" strokeDasharray="4 4" />
          <ReferenceLine y={medMargin} stroke="#64748b" strokeDasharray="4 4" />
          <Tooltip
            cursor={{ strokeDasharray: '3 3' }}
            content={({ active, payload }) => {
              const p = (active ? payload?.[0]?.payload : null) as Point | null
              if (!p) return null
              return (
                <TipBox
                  title={`${p.sku}${p.name ? ` · ${p.name}` : ''}`}
                  rows={[
                    { label: t('Cuadrante'), value: QUADRANT[p.q].label, color: QUADRANT[p.q].color },
                    { label: t('Unidades'), value: p.units },
                    { label: t('Margen'), value: percent(p.m) },
                    { label: t('Ventas'), value: money(p.gross_sales) },
                    { label: t('Utilidad'), value: money(p.net_profit) },
                  ]}
                />
              )
            }}
          />
          <Scatter data={points} isAnimationActive={false} shape={(props: unknown) => <Bubble {...(props as Omit<ShapeProps, 'linked'>)} linked={linked} />} />
        </ScatterChart>
      </ResponsiveContainer>
      <ul className="text-muted-foreground grid gap-1 text-xs sm:grid-cols-2">
        {(Object.keys(QUADRANT) as Quadrant[]).map((q) => (
          <li key={q} className="flex items-start gap-2">
            <span className="mt-1 inline-block size-2 shrink-0 rounded-full" style={{ background: QUADRANT[q].color }} />
            <span>
              <strong className="text-foreground">{t(QUADRANT[q].label)}</strong> ({points.filter((p) => p.q === q).length}): {t(QUADRANT[q].hint)}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-muted-foreground text-xs">
        {t('Las líneas son las medianas: {{units}} unidades y {{margin}} de margen.', { units: Math.round(medUnits), margin: percent(medMargin) })}
      </p>
    </div>
  )
}
