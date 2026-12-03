import type { TreeRow } from '@/components/charts/ExpandableTable'
import { CHANNEL_LABEL, type ProfitRow } from '@/lib/api'
import { count, money, neg, percent } from '@/lib/format'
import { t } from '@/i18n'

export const grossProfit = (tt: ProfitRow) => tt.gross_sales - tt.promo - tt.refund_amount - tt.platform_fees - tt.shipping_cost - tt.cogs

/** Filas del estado de resultados (un monto y su % de las ventas) para un total y su desglose por canal. */
export function buildRows(tt: ProfitRow, channels: ProfitRow[]): TreeRow[] {
  const sales = tt.gross_sales
  const pct = (v: number) => (sales > 0 ? percent(v / sales) : '—')
  const line = (id: string, label: string, value: number, opts: { cost?: boolean; bold?: boolean } = {}): TreeRow => {
    const shown = opts.cost ? neg(value) : value
    return {
      id,
      label,
      cells: [money(shown), pct(shown)],
      negative: [shown < 0, false],
      bold: opts.bold,
    }
  }
  const ratio = (id: string, label: string, v: number | null): TreeRow => ({
    id,
    label,
    cells: [percent(v), ''],
    shaded: true,
  })
  return [
    {
      ...line('sales', t('Ventas'), tt.gross_sales, { bold: true }),
      children: channels
        .filter((c) => c.channel)
        .map((c) => ({
          id: `sales-${c.channel}`,
          label: CHANNEL_LABEL[c.channel!],
          cells: [money(c.gross_sales), pct(c.gross_sales)],
        })),
    },
    { id: 'units', label: t('Unidades'), cells: [count(tt.units), ''] },
    line('refunds', t('Reembolsos'), tt.refund_amount, { cost: true }),
    line('promo', t('Promo'), tt.promo, { cost: true }),
    line('ads', t('Publicidad'), tt.ad_spend, { cost: true }),
    line('shipping', t('Envío'), tt.shipping_cost, { cost: true }),
    line('fees', t('Tarifas de plataforma'), tt.platform_fees, { cost: true }),
    line('cogs', t('Costo de los bienes'), tt.cogs, { cost: true }),
    line('gross', t('Ganancia bruta'), grossProfit(tt), { bold: true }),
    line('indirect', t('Gastos indirectos'), tt.allocated_expenses, { cost: true }),
    line('net', t('Ganancia neta'), tt.net_profit, { bold: true }),
    ratio('tacos', 'TACOS', tt.tacos),
    ratio('refund-rate', t('Tasa de reembolso'), sales > 0 ? tt.refund_amount / sales : null),
    ratio('margin', t('Margen'), tt.margin),
    ratio('roi', 'ROI', tt.roi),
  ]
}
