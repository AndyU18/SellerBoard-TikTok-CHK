import { useMemo, useState } from 'react'

import { ChartCard, type CsvRow } from '@/components/charts/kit'
import { Input } from '@/components/ui/input'
import { useLinked } from '@/lib/chartLink'
import { money, percent } from '@/lib/format'
import type { PortfolioRow } from '@/lib/insights'
import { t } from '@/i18n'

type SortKey = 'rank' | 'sku' | 'family' | 'units' | 'gross_sales' | 'net_profit' | 'margin' | 'share' | 'growth'

const ABC_PILL: Record<PortfolioRow['abc'], string> = {
  A: 'bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-300',
  B: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  C: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200',
  loss: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
}

/** Verde con buen margen, rojo con pérdida: formato condicional para leer la columna de un vistazo. */
function marginClass(m: number | null): string {
  if (m == null) return ''
  if (m < 0) return 'bg-red-50 dark:bg-red-950/60 font-medium text-red-700 dark:text-red-300'
  if (m < 0.1) return 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300'
  if (m >= 0.25) return 'bg-green-50 dark:bg-green-950/60 text-green-800 dark:text-green-300'
  return ''
}

const COLUMNS: { key: SortKey; label: string; numeric: boolean }[] = [
  { key: 'rank', label: '#', numeric: true },
  { key: 'sku', label: t('SKU'), numeric: false },
  { key: 'family', label: t('Familia'), numeric: false },
  { key: 'units', label: t('Unidades'), numeric: true },
  { key: 'gross_sales', label: t('Ventas'), numeric: true },
  { key: 'net_profit', label: t('Utilidad'), numeric: true },
  { key: 'margin', label: t('Margen'), numeric: true },
  { key: 'share', label: t('% del total'), numeric: true },
  { key: 'growth', label: t('Variación'), numeric: true },
]

/**
 * Tabla de productos exportable: unidades, ventas, utilidad, margen con color, peso en el total, clase ABC y
 * variación contra el período de comparación. Se ordena por cualquier columna, se busca por texto y se baja a CSV
 * (Excel lo abre). Clic en una fila resalta ese producto en las gráficas; doble clic filtra la pantalla.
 */
export function SkuMatrix({ rows, hasComparison }: { rows: PortfolioRow[]; hasComparison: boolean }) {
  const linked = useLinked()
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'rank', dir: 1 })

  const shown = useMemo(() => {
    const term = search.trim().toLowerCase()
    const list = rows.filter(
      (r) => !term || r.sku.toLowerCase().includes(term) || (r.name ?? '').toLowerCase().includes(term) || r.family.toLowerCase().includes(term),
    )
    return [...list].sort((a, b) => {
      const x = a[sort.key]
      const y = b[sort.key]
      if (x == null && y == null) return 0
      if (x == null) return 1 // lo que no tiene dato va siempre al final, ascendente o descendente
      if (y == null) return -1
      return (typeof x === 'string' ? x.localeCompare(String(y)) : Number(x) - Number(y)) * sort.dir
    })
  }, [rows, search, sort])

  const csv: CsvRow[] = shown.map((r) => ({
    posicion: r.rank,
    sku: r.sku,
    producto: r.name,
    familia: r.family,
    unidades: r.units,
    ventas: r.gross_sales,
    utilidad: r.net_profit,
    margen: r.margin,
    peso_ventas: r.share,
    acumulado: r.cumulative_share,
    clase_abc: r.abc,
    ventas_periodo_anterior: r.prev_gross_sales,
    variacion_ventas: r.growth,
  }))

  const columns = COLUMNS.filter((c) => c.key !== 'growth' || hasComparison)
  const toggle = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'sku' || key === 'family' || key === 'rank' ? 1 : -1 }))

  return (
    <ChartCard
      title={t('Matriz de productos')}
      subtitle={t('{{length}} de {{length2}} producto(s) · ordena con los encabezados · descarga con el ícono', { length: shown.length, length2: rows.length })}
      csv={csv}
      filename="matriz-productos"
      actions={<Input className="w-48" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Buscar SKU, nombre o familia')} aria-label={t('Buscar en la matriz')} />}
    >
      {rows.length === 0 ? (
        <p className="text-muted-foreground text-sm">{t('Sin productos con ventas en este período.')}</p>
      ) : (
        <div className="max-h-[32rem] overflow-auto rounded-md border">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-slate-50 text-xs dark:bg-slate-800">
              <tr>
                {columns.map((c) => (
                  <th
                    key={c.key}
                    className={`px-2 py-1.5 font-medium ${c.numeric ? 'text-right' : 'text-left'}`}
                    aria-sort={sort.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'}
                  >
                    <button type="button" onClick={() => toggle(c.key)} className="hover:underline">
                      {t(c.label)}
                      {sort.key === c.key ? (sort.dir === 1 ? ' ▲' : ' ▼') : ''}
                    </button>
                  </th>
                ))}
                <th className="px-2 py-1.5 text-center text-xs font-medium">{t('Clase')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr
                  key={r.sku}
                  onClick={() => linked.click({ dim: 'sku', value: r.sku })}
                  style={{ opacity: linked.opacity({ sku: r.sku, family: r.family }), cursor: 'pointer' }}
                  className={`border-t hover:bg-slate-50 dark:hover:bg-slate-800 ${linked.selection?.dim === 'sku' && linked.selected({ sku: r.sku }) ? 'bg-blue-50 dark:bg-slate-800' : ''}`}
                >
                  <td className="px-2 py-1 text-right tabular-nums">{r.rank}</td>
                  <td className="px-2 py-1" title={r.name ?? undefined}>
                    <div className="font-medium">{r.sku}</div>
                    {r.name && <div className="text-muted-foreground max-w-56 truncate text-xs">{r.name}</div>}
                  </td>
                  <td className="px-2 py-1 text-xs">{r.family}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{r.units}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{money(r.gross_sales)}</td>
                  <td className={`px-2 py-1 text-right tabular-nums ${r.net_profit < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{money(r.net_profit)}</td>
                  <td className={`px-2 py-1 text-right tabular-nums ${marginClass(r.margin)}`}>{percent(r.margin)}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{percent(r.share)}</td>
                  {hasComparison && (
                    <td className={`px-2 py-1 text-right tabular-nums ${r.growth == null ? 'text-muted-foreground' : r.growth >= 0 ? 'text-green-700 dark:text-green-300' : 'text-red-700 dark:text-red-300'}`}>
                      {r.growth == null ? t('nuevo') : `${r.growth > 0 ? '+' : ''}${(r.growth * 100).toFixed(1)}%`}
                    </td>
                  )}
                  <td className="px-2 py-1 text-center">
                    <span className={`rounded px-1.5 py-0.5 text-xs ${ABC_PILL[r.abc]}`}>{r.abc === 'loss' ? t('Pérdida') : r.abc}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ChartCard>
  )
}
