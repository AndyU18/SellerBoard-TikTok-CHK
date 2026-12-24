// Tipos y llamada de "Cancelaciones" (backend: app/cancellations_api.py y app/cancellations.py).
// Importado por pages/Cancellations. Solo lectura. Evitable = falta de inventario + problemas de operación.
import { authFetch, parse, query } from '@/lib/api'

export type CancelCause = 'stock' | 'fulfillment' | 'payment' | 'buyer' | 'other'

export interface CancelMonth {
  month: string
  orders: number
  cancelled: number
  rate: number | null
  avoidable: number
  avoidable_rate: number | null
  amount: number
  avoidable_amount: number
  stock: number
  fulfillment: number
  payment: number
  buyer: number
  other: number
}

export interface CancelDay {
  day: string
  orders: number
  cancelled: number
  amount: number
  avoidable_amount: number
  stock: number
  fulfillment: number
  payment: number
  buyer: number
  other: number
}

export interface CancelSku {
  sku: string
  name: string | null
  units: number
  ordered_units: number
  rate: number | null
  amount: number
  avoidable_units: number
  stock_units: number
  fulfillment_units: number
  payment_units: number
  buyer_units: number
  other_units: number
  /** Existencias actuales en TikTok (null si el SKU no está publicado). */
  stock_now: number | null
  /** Ya se canceló por falta de inventario y hoy sigue sin existencias. */
  restock: boolean
}

export interface CancellationsResponse {
  summary: {
    orders: number
    cancelled: number
    rate: number | null
    amount: number
    avoidable_orders: number
    avoidable_amount: number
    avoidable_share: number | null
    stock_amount: number
  }
  by_cause: { cause: CancelCause; orders: number; units: number; amount: number; avoidable: boolean }[]
  by_reason: { cause: CancelCause; reason: string; by: string | null; orders: number; units: number; amount: number; avoidable: boolean }[]
  by_month: CancelMonth[]
  /** Una fila por día: la pantalla las agrupa (día · semana · mes · trimestre · año) y calcula la tasa. */
  by_day: CancelDay[]
  by_sku: CancelSku[]
}

export interface CancellationsFilter {
  start?: string
  end?: string
  account?: string
}

export const cancellations = {
  report: (f: CancellationsFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v) params[k] = String(v)
    return authFetch(`/api/cancellations${query(params)}`).then((r) => parse<CancellationsResponse>(r))
  },
}
