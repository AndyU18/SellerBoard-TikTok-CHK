// Historial de precios de TikTok Shop (backend: app/price_history.py y app/insights_api.py). Solo lectura.
// Importado por pages/tiktok/TikTokPriceHistory.tsx y components/tiktok/price/PriceCharts.tsx.
import { authFetch, parse, query } from '@/lib/api'
import type { Granularity } from '@/lib/insights'

export interface PricePoint {
  period: string
  units: number
  /** Precio pagado medio del período (null si no hubo ventas). */
  avg_price: number | null
  median_price: number | null
  min_price: number | null
  max_price: number | null
  /** Precio de lista medio (sin descuentos). */
  list_price: number | null
  /** Cuánto se descontó respecto del precio de lista (0.25 = 25 %). */
  discount_pct: number | null
  /** Descuento medio que puso la plataforma por unidad, en dólares. */
  platform_discount: number | null
  revenue: number
}

export interface PriceLevel {
  low: number
  high: number
  units: number
  days: number
  units_per_day: number
  avg_price: number
  revenue: number
  share: number
  /** Margen sobre el costo del producto, ANTES de comisiones, envío y publicidad. */
  margin_on_cost: number | null
}

export interface PriceChange {
  date: string
  from_price: number
  to_price: number
  change_pct: number
  direction: 'up' | 'down'
  units_per_day_before: number | null
  units_per_day_after: number | null
  days_before: number
  days_after: number
  units_change_pct: number | null
}

export interface DayExtreme {
  day: string
  units: number
  avg_price: number
}

export interface PriceStats {
  units: number
  free_units: number
  revenue?: number
  days_with_sales?: number
  avg_price?: number
  median_price?: number
  min_price?: number
  max_price?: number
  volatility?: number | null
  highest_day?: DayExtreme
  lowest_day?: DayExtreme
  best_day?: DayExtreme
  price_units_correlation?: number | null
  avg_discount_pct?: number | null
}

/** paid = neto de todo descuento (lo registrado); own = tu precio, antes del descuento de TikTok. */
export type PriceBasis = 'paid' | 'own'
/** Qué unidades con promoción se dejan fuera: ninguna, las con descuento de TikTok o las con cualquier descuento. */
export type PromoFilter = 'all' | 'no_platform' | 'none'

export interface PromoInfo {
  filter: PromoFilter
  excluded_units: number
  platform_promo_units: number
  seller_promo_units: number
  units_before_filter: number
  /** Impuesto sobre el subtotal de las órdenes del producto. Es informativo: el impuesto nunca está en el precio. */
  tax_rate: number | null
}

export interface PriceHistory {
  sku: string
  name: string | null
  basis: PriceBasis
  promo: PromoInfo
  start: string
  end: string
  granularity: Granularity
  has_cost: boolean
  stats: PriceStats
  series: PricePoint[]
  levels: {
    step: number
    rows: PriceLevel[]
    best: { units: number | null; units_per_day: number | null; revenue: number | null; margin_on_cost: number | null }
  }
  heat: { levels: number[]; periods: string[]; cells: { period: string; low: number; units: number }[] }
  daily: DayExtreme[]
  changes: PriceChange[]
  threshold: number
}

export interface PriceSku {
  sku: string
  name: string | null
  units: number
  avg_price: number
  min_price: number
  max_price: number
}

export interface PriceHistoryParams {
  sku: string
  start: string
  end: string
  account?: string
  granularity?: 'auto' | Granularity
  step?: number
  threshold?: number
  basis?: PriceBasis
  promo?: PromoFilter
}

export const priceHistory = {
  skus: (start: string, end: string, account?: string) =>
    authFetch(`/api/insights/price-history/skus${query({ start, end, account })}`).then((r) => parse<PriceSku[]>(r)),
  get: (p: PriceHistoryParams) =>
    authFetch(
      `/api/insights/price-history${query({
        sku: p.sku,
        start: p.start,
        end: p.end,
        account: p.account,
        granularity: p.granularity,
        step: p.step ? String(p.step) : undefined,
        threshold: p.threshold ? String(p.threshold) : undefined,
        basis: p.basis,
        promo: p.promo,
      })}`,
    ).then((r) => parse<PriceHistory>(r)),
}
