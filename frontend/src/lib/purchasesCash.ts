// Tipos y llamada de las compras en el flujo de caja (backend: app/purchases_cashflow_api.py). Solo lectura.
import { authFetch, parse, query } from '@/lib/api'

export type PurchaseSource = 'production' | 'transit' | 'suggested'

export interface PurchaseEvent {
  date: string
  sku: string
  kind: 'fob' | 'landed'
  source: PurchaseSource
  amount: number
  reference: string
  qty: number
  basis: 'receipt' | 'cost'
  overdue: boolean
}

export interface PurchasesCashResponse {
  params: { horizon_days: number; fob_days_before: number; transit_fob_paid: boolean; include_suggested: boolean }
  has_supply_data: boolean
  channels_covered: string[]
  series: { date: string; fob: number; landed: number; outflow: number; inflow: number; cumulative: number }[]
  summary: {
    outflow_total: number
    outflow_fob: number
    outflow_landed: number
    outflow_by_source: Record<PurchaseSource, number>
    outflow_beyond_horizon: number
    inflow_expected: number
    net: number
    lowest_point: { date: string; cumulative: number } | null
    first_negative_date: string | null
  }
  undated: { lines: number; qty: number }
  without_cost: string[]
  events: PurchaseEvent[]
}

export interface PurchasesCashOptions {
  horizonDays: number
  fobDaysBefore: number
  includeSuggested: boolean
}

export const purchasesCash = {
  get: (o: PurchasesCashOptions) =>
    authFetch(
      `/api/cashflow/purchases${query({
        horizon_days: String(o.horizonDays),
        fob_days_before: String(o.fobDaysBefore),
        include_suggested: String(o.includeSuggested),
      })}`,
    ).then((r) => parse<PurchasesCashResponse>(r)),
}
