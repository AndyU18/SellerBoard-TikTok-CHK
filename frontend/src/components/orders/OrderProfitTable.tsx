import { pct1 } from '@/components/analytics/ui'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { money } from '@/lib/format'
import type { OrderDriverKey, OrderProfitRow } from '@/lib/orderProfit'
import { t } from '@/i18n'

const DRIVER_STYLE: Record<OrderDriverKey, string> = {
  cogs: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  fees: 'bg-violet-100 dark:bg-violet-950 text-violet-800 dark:text-violet-300',
  shipping: 'bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-300',
  refunds: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
  promo: 'bg-pink-100 dark:bg-pink-950 text-pink-800 dark:text-pink-300',
}

const COLUMN_COUNT = 12
const num = 'text-right whitespace-nowrap tabular-nums'

/** Tabla de órdenes de un solo canal con su utilidad y la causa principal de la pérdida. */
export function OrderProfitTable({
  rows,
  loading,
  emptyText,
}: {
  rows: OrderProfitRow[]
  loading: boolean
  emptyText: string
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Fecha')}</TableHead>
          <TableHead>{t('Orden')}</TableHead>
          <TableHead>{t('Estado')}</TableHead>
          <TableHead className="text-right">{t('Un.')}</TableHead>
          <TableHead className="text-right">{t('Ventas')}</TableHead>
          <TableHead className="text-right">{t('Comisiones')}</TableHead>
          <TableHead className="text-right">{t('Envío')}</TableHead>
          <TableHead className="text-right">{t('Reembolsos')}</TableHead>
          <TableHead className="text-right">COGS</TableHead>
          <TableHead className="text-right">{t('Utilidad')}</TableHead>
          <TableHead className="text-right">{t('Margen')}</TableHead>
          <TableHead>{t('Causa principal')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={COLUMN_COUNT} className="text-muted-foreground py-10 text-center">
              {loading ? t('Cargando…') : emptyText}
            </TableCell>
          </TableRow>
        )}
        {rows.map((r) => (
          <TableRow key={`${r.account}:${r.order}`}>
            <TableCell className="whitespace-nowrap">{r.date}</TableCell>
            <TableCell className="font-mono text-xs">{r.order}</TableCell>
            <TableCell>{r.state ?? '—'}</TableCell>
            <TableCell className="text-right tabular-nums">{r.units}</TableCell>
            <TableCell className={num}>{money(r.net_sales)}</TableCell>
            <TableCell className={num}>{money(r.fees)}</TableCell>
            <TableCell className={num} title={r.label_cost ? `Incluye etiqueta Redo ${money(r.label_cost)}` : undefined}>
              {money(r.shipping)}
            </TableCell>
            <TableCell className={num}>{money(r.refunds)}</TableCell>
            <TableCell className={num}>{money(r.cogs)}</TableCell>
            <TableCell className={`${num} font-semibold ${r.profit < 0 ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400'}`}>
              {money(r.profit)}
            </TableCell>
            <TableCell className="text-right tabular-nums">{pct1(r.margin)}</TableCell>
            <TableCell>
              {r.driver ? (
                <span
                  title={r.driver_label ?? undefined}
                  className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${DRIVER_STYLE[r.driver]}`}
                >
                  {r.driver_short}
                </span>
              ) : (
                <span className="text-muted-foreground">—</span>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
