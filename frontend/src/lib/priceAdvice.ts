// Tipos y llamada de las recomendaciones de precio (backend: app/price_advice_api.py). Solo lectura.
import { authFetch, parse, query, type Channel } from '@/lib/api'

export type AdviceAction = 'raise_to_floor' | 'raise' | 'lower' | 'hold_at_floor'

export interface AdviceRow {
  channel: Channel
  sku: string
  product_name: string | null
  action: AdviceAction
  list_price: number
  realized_price: number | null
  suggested_list_price: number
  change_pct: number
  break_even_price: number | null
  target_price: number | null
  price_status: string
  units: number
  network_days: number | null
  total_days: number | null
  projected: { unit_profit: number | null; margin: number | null }
  current: { unit_profit: number | null; margin: number | null }
}

export interface AdviceResponse {
  params: { margin_floor: number; low_days: number; high_days: number; step: number }
  has_plan_data: boolean
  summary: { rows: number; skipped: number } & Record<AdviceAction, number>
  rows: AdviceRow[]
}

export const priceAdvice = {
  get: (o: { days: number; marginFloor: number }) =>
    authFetch(`/api/pricing/advice${query({ days: String(o.days), margin_floor: String(o.marginFloor) })}`).then((r) =>
      parse<AdviceResponse>(r),
    ),
}
