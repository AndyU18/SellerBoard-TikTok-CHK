import { useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, pct1 } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { planner, type SeasonRow, type SeasonStatus } from '@/lib/planner'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS: Record<SeasonStatus, { label: string; pill: string }> = {
  liquidate_now: { label: t('Liquidar ya'), pill: PILL.red },
  leftover: { label: t('Sobrante'), pill: PILL.red },
  markdown_soon: { label: t('Rebajar pronto'), pill: PILL.amber },
  no_sales: { label: t('Sin ventas'), pill: PILL.orange },
  on_track: { label: t('En ritmo'), pill: PILL.green },
  sells_out: { label: t('Se agota antes'), pill: PILL.blue },
  sold_out: { label: t('Agotado'), pill: PILL.slate },
}

function advice(r: SeasonRow): string {
  switch (r.status) {
    case 'liquidate_now':
      return t('Al ritmo actual sobrarían {{units}} unidades: liquidar desde hoy.', { units: count(Math.round(r.leftover_units)) })
    case 'markdown_soon':
      return t('Sobrarían {{units}} unidades: empezar a rebajar el {{date}}.', { units: count(Math.round(r.leftover_units)), date: r.markdown_from ?? '—' })
    case 'leftover':
      return t('Terminó la temporada con {{units}} unidades sin vender.', { units: count(Math.round(r.leftover_units)) })
    case 'no_sales':
      return t('Hay existencias pero no se está vendiendo.')
    case 'sells_out':
      return t('Se agota antes del cierre: no hace falta reponer para esta temporada.')
    case 'sold_out':
      return t('Sin existencias.')
    default:
      return t('El inventario alcanza justo para lo que se espera vender.')
  }
}

/**
 * Cierre de temporada (XMAS): qué se vendió por SKU, cuáles hay que rebajar o liquidar y cuánto capital queda parado.
 * Por defecto 1-oct a 25-dic; el filtro de texto deja solo los productos de la temporada (SKU o nombre).
 */
export function SeasonClose() {
  const [match, setMatch] = useState('')
  const [markdownDays, setMarkdownDays] = useState(14)
  const data = useAsync(() => planner.season({ markdownDays, match }), [markdownDays, match])
  const d = data.data
  const sm = d?.summary
  const urgent = (sm?.liquidate_now ?? 0) + (sm?.leftover ?? 0)

  return (
    <>
      <div className="flex flex-wrap items-end gap-4">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Productos de la temporada (palabras del SKU o nombre, separadas por coma)')}</span>
          <Input
            key={match}
            className="h-9 w-80"
            defaultValue={match}
            placeholder={t('nutcracker, santa, xmas — vacío = todos')}
            onBlur={(e) => e.target.value !== match && setMatch(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && setMatch((e.target as HTMLInputElement).value)}
          />
        </label>
        <NumberField label={t('Rebajar antes del cierre')} value={markdownDays} min={0} max={60} suffix={t('días')} onCommit={setMarkdownDays} />
      </div>
      <ErrorAlert message={data.error} />
      {d && (
        <Callout tone="info">
          {d.window.closed
            ? t('Temporada del {{start}} al {{end}}: ya cerró.', { start: d.window.start, end: d.window.end })
            : t('Temporada del {{start}} al {{end}}: faltan {{days}} días.', { start: d.window.start, end: d.window.end, days: d.window.days_left })}
        </Callout>
      )}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Vendido de lo disponible')} value={pct1(sm?.sell_through)} hint={t('{{units}} unidades · {{money}}', { units: count(sm?.units_sold ?? 0), money: money(sm?.revenue ?? 0) })} />
        <Kpi title={t('Capital que quedaría parado')} value={money(sm?.capital_stuck ?? 0)} hint={t('{{units}} unidades sobrantes a costo', { units: count(Math.round(sm?.leftover_units ?? 0)) })} className={(sm?.capital_stuck ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Para liquidar ya')} value={count(urgent)} hint={t('{{n}} más para rebajar pronto', { n: count(sm?.markdown_soon ?? 0) })} className={urgent > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Valor del inventario')} value={money(sm?.stock_value ?? 0)} hint={t('existencias y lo que viene en camino')} />
      </div>
      {(sm?.without_cost ?? 0) > 0 && (
        <Callout tone="warning">{t('{{n}} productos con sobrante no tienen costo cargado: su capital parado sale en cero.', { n: count(sm?.without_cost ?? 0) })}</Callout>
      )}
      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead className="text-right">{t('Vendido')}</TableHead>
                <TableHead className="text-right">{t('% vendido')}</TableHead>
                <TableHead className="text-right">{t('Existencias')}</TableHead>
                <TableHead className="text-right">{t('Por llegar')}</TableHead>
                <TableHead className="text-right">{t('Venta diaria')}</TableHead>
                <TableHead className="text-right">{t('Sobrante')}</TableHead>
                <TableHead className="text-right">{t('Capital parado')}</TableHead>
                <TableHead>{t('Qué hacer')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.rows.length ?? 0) === 0 && (
                <TableRow>
                  <TableCell colSpan={10} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Ningún producto con ventas o existencias en la temporada.')}
                  </TableCell>
                </TableRow>
              )}
              {(d?.rows ?? []).map((r) => (
                <TableRow key={r.sku}>
                  <TableCell>
                    <div className="flex min-w-44 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground text-xs">{r.sku}</span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <Pill label={STATUS[r.status].label} className={STATUS[r.status].pill} />
                  </TableCell>
                  <TableCell className="text-right">{count(r.units_sold)}</TableCell>
                  <TableCell className="text-right">{pct1(r.sell_through)}</TableCell>
                  <TableCell className="text-right">{count(r.stock)}</TableCell>
                  <TableCell className="text-right">
                    {count(r.inbound_in_time + r.inbound_late)}
                    {r.inbound_late > 0 && <span className="ml-1 text-xs text-amber-700 dark:text-amber-300">{t('({{n}} tarde)', { n: count(r.inbound_late) })}</span>}
                  </TableCell>
                  <TableCell className="text-right">{r.daily_units.toFixed(1)}</TableCell>
                  <TableCell className="text-right">{count(Math.round(r.leftover_units))}</TableCell>
                  <TableCell className="text-right">{r.has_cost || r.leftover_units === 0 ? money(r.capital_stuck) : '—'}</TableCell>
                  <TableCell className="text-muted-foreground max-w-xs text-xs">{advice(r)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      <Hint>
        {t('Proyección al ritmo actual (mezcla de los últimos 7 y 30 días) hasta el cierre. Lo que llega después del cierre cuenta como sobrante. No estima cuánto sube la venta al rebajar: para el precio usa Precios → Recomendaciones.')}
      </Hint>
    </>
  )
}
