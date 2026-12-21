import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { axisNumber, EmptyChart, TipBox } from './kit'
import { t } from '@/i18n'

export type FanPoint = { date: string; p10: number; p50: number; p90: number }
export type FanMark = { date: string; label: string }

/**
 * Banda de incertidumbre: la línea es el caso típico (50 %) y la zona sombreada va del caso lento (10 %) al rápido (90 %).
 * `limit` dibuja una línea horizontal (el lote: al tocarla, el inventario se agotó); `marks` son fechas clave verticales.
 */
export function FanChart({
  data,
  limit,
  limitLabel,
  marks = [],
  height = 340,
  xFormat,
  yFormat = axisNumber,
}: {
  data: FanPoint[]
  limit?: number
  limitLabel?: string
  marks?: FanMark[]
  height?: number
  xFormat: (iso: string) => string
  yFormat?: (v: number) => string
}) {
  if (!data.length) return <EmptyChart />
  const rows = data.map((d) => ({ ...d, base: d.p10, band: Math.max(d.p90 - d.p10, 0) }))
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 12, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="date" tickFormatter={xFormat} tick={{ fontSize: 11 }} minTickGap={36} />
        <YAxis tickFormatter={yFormat} tick={{ fontSize: 11 }} width={52} />
        <Tooltip
          content={({ active, payload, label }) => {
            const row = payload?.[0]?.payload as (FanPoint & { band: number }) | undefined
            return active && row ? (
              <TipBox
                title={xFormat(String(label))}
                rows={[
                  { label: t('Rápido (90 %)'), value: yFormat(row.p90), color: '#10b981' },
                  { label: t('Típico (50 %)'), value: yFormat(row.p50), color: '#3b82f6' },
                  { label: t('Lento (10 %)'), value: yFormat(row.p10), color: '#f59e0b' },
                ]}
              />
            ) : null
          }}
        />
        <Area dataKey="base" stackId="fan" stroke="none" fill="transparent" isAnimationActive={false} />
        <Area dataKey="band" stackId="fan" stroke="none" fill="#3b82f6" fillOpacity={0.18} isAnimationActive={false} />
        <Line dataKey="p50" stroke="#3b82f6" strokeWidth={2.5} dot={false} isAnimationActive={false} />
        {limit != null && (
          <ReferenceLine y={limit} stroke="#ef4444" strokeDasharray="5 4" label={{ value: limitLabel, position: 'insideTopLeft', fontSize: 11, fill: '#ef4444' }} />
        )}
        {marks.map((m) => (
          <ReferenceLine key={`${m.date}-${m.label}`} x={m.date} stroke="#94a3b8" strokeDasharray="3 3" label={{ value: m.label, position: 'insideTop', fontSize: 10, fill: '#64748b' }} />
        ))}
      </ComposedChart>
    </ResponsiveContainer>
  )
}
