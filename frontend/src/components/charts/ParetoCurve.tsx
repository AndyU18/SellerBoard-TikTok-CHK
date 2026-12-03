import { Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { axisMoney, axisPct, EmptyChart, TipBox } from '@/components/charts/kit'
import { useLinked } from '@/lib/chartLink'
import { money, percent } from '@/lib/format'
import type { PortfolioRow } from '@/lib/insights'
import { t } from '@/i18n'

const ABC_COLOR: Record<PortfolioRow['abc'], string> = { A: '#3b82f6', B: '#f59e0b', C: '#94a3b8', loss: '#ef4444' }
const ABC_LABEL: Record<PortfolioRow['abc'], string> = {
  A: t('A · hasta el 80 % de las ventas'),
  B: t('B · del 80 % al 95 %'),
  C: t('C · el resto'),
  loss: t('Con utilidad negativa'),
}
const MAX_BARS = 40

/**
 * Pareto 80/20: barras de venta por producto (de mayor a menor) y la curva del acumulado, con la línea del 80 %.
 * Responde «¿cuántos productos sostienen la mayor parte de la venta?». Clic resalta; doble clic filtra.
 */
export function ParetoCurve({ rows, aProducts }: { rows: PortfolioRow[]; aProducts: number }) {
  const linked = useLinked()
  const sold = rows.filter((r) => r.gross_sales > 0)
  if (sold.length === 0) return <EmptyChart>{t('Sin ventas en este período.')}</EmptyChart>

  const shown = sold.slice(0, MAX_BARS)
  const hidden = sold.length - shown.length
  const pctA = sold.length ? aProducts / sold.length : 0

  return (
    <div className="space-y-2">
      <p className="text-sm">
        {t('{{a}} de {{n}} productos ({{pct}}) generan el 80 % de las ventas.', { a: aProducts, n: sold.length, pct: percent(pctA) })}
        {pctA > 0.4 && <span className="text-muted-foreground"> {t('Un portafolio parejo: no hay un grupo pequeño que concentre la venta.')}</span>}
      </p>
      <ResponsiveContainer width="100%" height={340}>
        <ComposedChart data={shown} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="sku" tick={{ fontSize: 10 }} interval={0} angle={-45} textAnchor="end" height={64} />
          <YAxis yAxisId="left" tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
          <YAxis yAxisId="right" orientation="right" domain={[0, 1]} tickFormatter={axisPct} tick={{ fontSize: 11 }} width={44} />
          <ReferenceLine yAxisId="right" y={0.8} stroke="#ef4444" strokeDasharray="5 4" label={{ value: '80 %', position: 'right', fontSize: 11, fill: '#ef4444' }} />
          <Tooltip
            content={({ active, payload }) => {
              const r = (active ? payload?.[0]?.payload : null) as PortfolioRow | null
              if (!r) return null
              return (
                <TipBox
                  title={`#${r.rank} · ${r.sku}${r.name ? ` · ${r.name}` : ''}`}
                  rows={[
                    { label: t('Ventas'), value: money(r.gross_sales) },
                    { label: t('Peso'), value: percent(r.share) },
                    { label: t('Acumulado'), value: percent(r.cumulative_share) },
                    { label: t('Clase'), value: r.abc === 'loss' ? t('Pérdida') : r.abc, color: ABC_COLOR[r.abc] },
                  ]}
                />
              )
            }}
          />
          <Bar
            yAxisId="left"
            dataKey="gross_sales"
            name="Ventas"
            isAnimationActive={false}
            onClick={(d) => linked.click({ dim: 'sku', value: (d as unknown as PortfolioRow).sku })}
            style={{ cursor: 'pointer' }}
          >
            {shown.map((r) => (
              <Cell key={r.sku} fill={ABC_COLOR[r.abc]} fillOpacity={linked.opacity({ sku: r.sku, family: r.family })} />
            ))}
          </Bar>
          <Line yAxisId="right" dataKey="cumulative_share" name="Acumulado" stroke="#0f172a" strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {(Object.keys(ABC_COLOR) as PortfolioRow['abc'][]).map((k) => (
          <li key={k} className="flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-sm" style={{ background: ABC_COLOR[k] }} />
            {ABC_LABEL[k]}
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4 bg-slate-900" /> {t('Ventas acumuladas')}
        </li>
      </ul>
      {hidden > 0 && <p className="text-muted-foreground text-xs">{t('Se muestran los {{max}} productos con más ventas; otros {{hidden}} suman el resto de la curva.', { max: MAX_BARS, hidden })}</p>}
    </div>
  )
}
