import type { ProfitRow } from '@/lib/api'

/**
 * Vista "antes de publicidad": el servidor ya entrega la utilidad con la publicidad restada (la real); para ver la
 * utilidad sin ella se le devuelve el gasto y se recalculan margen y ROI con las mismas definiciones del backend
 * (margen = utilidad / venta neta, donde venta neta = lista − promociones; ROI = utilidad / costo del producto). TACoS queda en 0 porque ya no hay gasto.
 */
export function beforeAds(r: ProfitRow): ProfitRow {
  if (!r.ad_spend) return r
  const net = r.net_profit + r.ad_spend
  return {
    ...r,
    net_profit: net,
    ad_spend: 0,
    unit_profit: r.units > 0 ? net / r.units : r.unit_profit,
    margin: r.gross_sales - r.promo > 0 ? net / (r.gross_sales - r.promo) : r.margin,
    roi: r.cogs > 0 ? net / r.cogs : r.roi,
    tacos: r.tacos == null ? null : 0,
  }
}
