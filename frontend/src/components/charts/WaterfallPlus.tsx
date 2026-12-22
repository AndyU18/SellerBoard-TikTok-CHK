import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { axisMoney, COLOR, EmptyChart, TipBox } from '@/components/charts/kit'
import { money, percent } from '@/lib/format'
import type { Totals } from '@/lib/insights'
import { t } from '@/i18n'

type Key = 'gross_sales' | 'promo' | 'platform_fees' | 'shipping_cost' | 'refund_amount' | 'ad_spend' | 'cogs' | 'allocated_expenses' | 'net_profit'

const STEPS: { key: Key; label: string; cost: boolean }[] = [
  { key: 'gross_sales', label: t('Ventas'), cost: false },
  { key: 'promo', label: t('Promociones'), cost: true },
  { key: 'platform_fees', label: t('Comisiones'), cost: true },
  { key: 'shipping_cost', label: t('Envío'), cost: true },
  { key: 'refund_amount', label: t('Reembolsos'), cost: true },
  { key: 'ad_spend', label: t('Publicidad'), cost: true },
  { key: 'cogs', label: t('Costo del producto'), cost: true },
  { key: 'allocated_expenses', label: t('Gastos asignados'), cost: true },
  { key: 'net_profit', label: t('Utilidad neta'), cost: false },
]

interface Step {
  key: Key
  label: string
  cost: boolean
  /** Cuánto vale el concepto (positivo; los costos se muestran restando). */
  value: number
  /** Dónde empieza la barra flotante y cuánto mide. */
  base: number
  span: number
  /** Parte de la venta que se lleva este concepto. */
  ofSales: number | null
  prev: number | null
  change: number | null
  /** Para costos, subir es malo; para ventas y utilidad, subir es bueno. */
  good: boolean | null
}

function build(cur: Totals, prev: Totals | null): Step[] {
  const sales = cur.gross_sales
  let running = 0
  const out: Step[] = []
  for (const s of STEPS) {
    if (s.key === 'allocated_expenses' && cur.allocated_expenses === 0 && (prev?.allocated_expenses ?? 0) === 0) continue
    const value = cur[s.key]
    const before = prev ? prev[s.key] : null
    const change = before != null && before !== 0 ? (value - before) / Math.abs(before) : null
    let base: number
    if (!s.cost) {
      // Ventas y utilidad parten del cero (la utilidad también si es negativa).
      base = Math.min(0, value)
      if (s.key === 'gross_sales') running = value
    } else {
      running -= value
      base = Math.min(running, running + value)
    }
    out.push({
      key: s.key,
      label: s.label,
      cost: s.cost,
      value,
      base,
      span: Math.abs(value),
      ofSales: sales > 0 ? value / sales : null,
      prev: before,
      change,
      good: change == null ? null : s.cost ? change <= 0 : change >= 0,
    })
  }
  return out
}

/**
 * Cascada mejorada: de la venta a la utilidad, cada barra con su monto y qué parte de la venta se lleva. Con un
 * período de comparación muestra cuánto cambió cada concepto (en verde lo que mejoró, en rojo lo que empeoró).
 * Un clic en una barra abre su detalle debajo.
 */
export function WaterfallPlus({ current, previous }: { current: Totals | null; previous: Totals | null }) {
  const [picked, setPicked] = useState<Key | null>(null)
  const steps = useMemo(() => (current ? build(current, previous) : []), [current, previous])
  if (!current || current.gross_sales === 0) return <EmptyChart>{t('Sin ventas en este período.')}</EmptyChart>
  const detail = steps.find((s) => s.key === picked) ?? null
  const pick = (d: unknown) => {
    const key = (d as Step).key
    setPicked((cur) => (cur === key ? null : key))
  }

  return (
    <div className="space-y-2">
      <ResponsiveContainer width="100%" height={340}>
        <BarChart data={steps} margin={{ top: 22, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} />
          <YAxis tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
          <ReferenceLine y={0} stroke="#64748b" />
          <Tooltip
            cursor={{ fill: 'rgba(148,163,184,0.12)' }}
            content={({ active, payload }) => {
              const s = (active ? payload?.[0]?.payload : null) as Step | null
              if (!s) return null
              return (
                <TipBox
                  title={s.label}
                  rows={[
                    { label: s.cost ? t('Resta') : t('Total'), value: money(s.value) },
                    { label: t('De la venta'), value: percent(s.ofSales) },
                    ...(s.prev != null ? [{ label: t('Período anterior'), value: money(s.prev) }] : []),
                    ...(s.change != null ? [{ label: t('Variación'), value: `${s.change > 0 ? '+' : ''}${(s.change * 100).toFixed(1)}%` }] : []),
                  ]}
                />
              )
            }}
          />
          <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="span" stackId="w" isAnimationActive={false} onClick={pick} style={{ cursor: 'pointer' }}>
            {steps.map((s) => (
              <Cell
                key={s.key}
                fill={s.cost ? COLOR.bad : s.key === 'net_profit' ? (s.value >= 0 ? COLOR.good : COLOR.bad) : COLOR.blue}
                stroke={s.key === picked ? '#0f172a' : undefined}
                strokeWidth={s.key === picked ? 2 : 0}
              />
            ))}
            <LabelList
              dataKey="span"
              position="top"
              content={(props) => {
                const { x = 0, y = 0, width = 0, index = 0 } = props as { x?: number; y?: number; width?: number; index?: number }
                const s = steps[index]
                if (!s) return null
                return (
                  <text x={Number(x) + Number(width) / 2} y={Number(y) - 6} textAnchor="middle" fontSize={10} fill="#334155">
                    {s.cost ? '−' : ''}
                    {axisMoney(Math.abs(s.value))}
                    {s.ofSales != null && s.key !== 'gross_sales' ? ` · ${(s.ofSales * 100).toFixed(0)}%` : ''}
                  </text>
                )
              }}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      {previous && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {steps
            .filter((s) => s.change != null && s.key !== 'gross_sales')
            .map((s) => (
              <span key={s.key} className={s.good ? 'text-green-700 dark:text-green-300' : 'text-red-700 dark:text-red-300'}>
                {t(s.label)}: {(s.change ?? 0) > 0 ? '▲' : '▼'} {(Math.abs(s.change ?? 0) * 100).toFixed(0)}%
              </span>
            ))}
        </div>
      )}
      {detail ? (
        <div className="rounded-md border bg-slate-50 p-2 text-sm dark:bg-slate-800">
          <strong>{t(detail.label)}</strong>: {money(detail.value)}
          {detail.ofSales != null && t(' ({{percent}} de la venta)', { percent: percent(detail.ofSales) })}
          {detail.prev != null && ` · antes ${money(detail.prev)}`}
          {detail.change != null && ` · ${detail.change > 0 ? '+' : ''}${(detail.change * 100).toFixed(1)}%`}
          <button type="button" className="ml-3 text-xs underline" onClick={() => setPicked(null)}>
            {t('Cerrar')}
          </button>
        </div>
      ) : (
        <p className="text-muted-foreground text-xs">{t('Haz clic en una barra para ver su detalle.')}</p>
      )}
    </div>
  )
}
