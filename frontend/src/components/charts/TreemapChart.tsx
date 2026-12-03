import { useMemo, useState } from 'react'
import { ResponsiveContainer, Tooltip, Treemap } from 'recharts'

import { EmptyChart, heatColor, TipBox } from '@/components/charts/kit'
import { useLinked } from '@/lib/chartLink'
import { money, percent } from '@/lib/format'
import type { PortfolioRow } from '@/lib/insights'
import { t } from '@/i18n'

export type TreemapColor = 'margin' | 'growth'
type Linked = ReturnType<typeof useLinked>

// `type` y no `interface`: recharts pide nodos con firma de índice, que las interfaces no tienen.
type Leaf = {
  name: string
  size: number
  sku: string
  family: string
  product: string | null
  margin: number | null
  growth: number | null
  profit: number
  share: number
}
type Node = {
  name: string
  family: string
  children: Leaf[]
}

/** Margen (−10 % a 40 %) o crecimiento (−50 % a +50 %) llevados a la escala rojo → verde de las gráficas. */
function colorOf(margin: number | null, growth: number | null, by: TreemapColor): string {
  const v = by === 'margin' ? margin : growth
  if (v == null) return '#cbd5e1' // sin dato (p. ej. producto nuevo, sin período con qué comparar)
  const ratio = by === 'margin' ? (v + 0.1) / 0.5 : (v + 0.5) / 1
  return heatColor(Math.max(0, Math.min(1, ratio)))
}

/** Lo que recharts entrega a cada celda (geometría + los campos del nodo) más lo que le inyectamos. */
interface CellProps {
  x?: number
  y?: number
  width?: number
  height?: number
  depth?: number
  name?: string
  family?: string
  sku?: string
  share?: number
  margin?: number | null
  growth?: number | null
  linked: Linked
  colorBy: TreemapColor
  hover: string | null
  onHover: (sku: string | null) => void
}

function TreemapCell(p: CellProps) {
  const { x = 0, y = 0, width = 0, height = 0, depth = 0, name = '', linked } = p
  if (depth === 0) return <g />
  if (depth === 1) {
    return (
      <g onClick={() => linked.click({ dim: 'family', value: name })} style={{ cursor: 'pointer' }} opacity={linked.opacity({ family: name }) < 1 ? 0.35 : 1}>
        <rect x={x} y={y} width={width} height={height} fill="none" stroke="#0f172a" strokeWidth={2} />
        {width > 90 && height > 24 && (
          <text x={x + 6} y={y + 15} fontSize={11} fontWeight={700} fill="#0f172a" stroke="#fff" strokeWidth={3} paintOrder="stroke">
            {name}
          </text>
        )}
      </g>
    )
  }
  const sku = p.sku ?? name
  const family = p.family ?? ''
  const chosen = linked.selection?.dim === 'sku' && linked.selected({ sku })
  const maxChars = Math.max(3, Math.floor(width / 7) - 1)
  return (
    <g
      onClick={() => linked.click({ dim: 'sku', value: sku })}
      onMouseEnter={() => p.onHover(sku)}
      onMouseLeave={() => p.onHover(null)}
      style={{ cursor: 'pointer' }}
      opacity={linked.opacity({ sku, family })}
    >
      <rect
        x={x}
        y={y}
        width={width}
        height={height}
        fill={colorOf(p.margin ?? null, p.growth ?? null, p.colorBy)}
        stroke={chosen || p.hover === sku ? '#0f172a' : '#fff'}
        strokeWidth={chosen ? 3 : 1.5}
      />
      {width > 54 && height > 30 && (
        <>
          <text x={x + 5} y={y + 28} fontSize={11} fontWeight={600} fill="#0f172a">
            {sku.length > maxChars ? `${sku.slice(0, maxChars)}…` : sku}
          </text>
          {height > 46 && (
            <text x={x + 5} y={y + 42} fontSize={10} fill="#334155">
              {percent(p.share ?? 0)}
            </text>
          )}
        </>
      )}
    </g>
  )
}

/**
 * Mapa de árbol del portafolio: el tamaño es la venta, el color el margen (o el crecimiento contra el otro período).
 * Un clic resalta una familia o un producto en todas las gráficas; el doble clic filtra la pantalla.
 */
export function TreemapChart({ rows, colorBy, height = 360 }: { rows: PortfolioRow[]; colorBy: TreemapColor; height?: number }) {
  const linked = useLinked()
  const [hover, setHover] = useState<string | null>(null)

  const data = useMemo<Node[]>(() => {
    const total = rows.reduce((s, r) => s + Math.max(r.gross_sales, 0), 0)
    const byFamily = new Map<string, Leaf[]>()
    for (const r of rows) {
      if (r.gross_sales <= 0) continue // el área es la venta: lo que no vendió no ocupa espacio
      const leaf: Leaf = {
        name: r.sku,
        size: r.gross_sales,
        sku: r.sku,
        family: r.family,
        product: r.name,
        margin: r.margin,
        growth: r.growth,
        profit: r.net_profit,
        share: total > 0 ? r.gross_sales / total : 0,
      }
      byFamily.set(r.family, [...(byFamily.get(r.family) ?? []), leaf])
    }
    return [...byFamily.entries()].map(([family, children]) => ({ name: family, family, children }))
  }, [rows])

  if (data.length === 0) return <EmptyChart>{t('Sin ventas en este período.')}</EmptyChart>

  return (
    <ResponsiveContainer width="100%" height={height}>
      <Treemap
        data={data}
        dataKey="size"
        nameKey="name"
        isAnimationActive={false}
        content={<TreemapCell linked={linked} colorBy={colorBy} hover={hover} onHover={setHover} />}
      >
        <Tooltip
          content={({ active, payload }) => {
            const n = active ? (payload?.[0]?.payload as Partial<Leaf> | undefined) : undefined
            if (!n?.sku) return null
            return (
              <TipBox
                title={`${n.sku}${n.product ? ` · ${n.product}` : ''}`}
                rows={[
                  { label: t('Familia'), value: n.family },
                  { label: t('Ventas'), value: money(n.size) },
                  { label: t('Peso del total'), value: percent(n.share) },
                  { label: t('Utilidad'), value: money(n.profit) },
                  { label: t('Margen'), value: percent(n.margin) },
                  ...(n.growth != null ? [{ label: t('Crecimiento'), value: `${n.growth > 0 ? '+' : ''}${(n.growth * 100).toFixed(1)}%` }] : []),
                ]}
              />
            )
          }}
        />
      </Treemap>
    </ResponsiveContainer>
  )
}
