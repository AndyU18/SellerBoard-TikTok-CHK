// Tipos y llamada de "Conciliación por orden" (backend: app/order_reconciliation_api.py y app/order_reconciliation.py).
// Importado por pages/OrderReconciliation. Solo lectura. Reclamable = no liquidado + comisión de más + reembolso sin caso.
import { authFetch, parse, query } from '@/lib/api'

export type ReconType =
  | 'unpaid'
  | 'stalled'
  | 'fee_rate'
  | 'gross_mismatch'
  | 'discount_mismatch'
  | 'refund_no_case'
  | 'adjustment'
  | 'statement_gap'

export interface ReconFinding {
  type: Exclude<ReconType, 'adjustment' | 'statement_gap'>
  order: string
  date: string
  status: string
  amount: number
  expected?: number
  actual?: number
  rate?: number
  age_days?: number
}

export interface ReconAdjustment {
  settlement: string
  date: string | null
  status: string | null
  amount: number
}

export interface ReconStatementGap {
  settlement: string
  date: string | null
  status: string | null
  expected: number
  actual: number
  amount: number
  diff: number
}

export interface OrderReconciliationResponse {
  summary: {
    orders: number
    settled_orders: number
    findings: number
    claimable: number
    at_stake: number
    paid_net: number
    pending_settlements: number
    pending_net: number
    adjustments_total: number
    grace_days: number
  }
  by_type: { type: ReconType; count: number; amount: number; claimable: boolean }[]
  findings: ReconFinding[]
  adjustments: ReconAdjustment[]
  statement_gaps: ReconStatementGap[]
}

export interface OrderReconciliationFilter {
  start?: string
  end?: string
  account?: string
  grace_days?: number
}

export const orderReconciliation = {
  report: (f: OrderReconciliationFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v) params[k] = String(v)
    return authFetch(`/api/order-reconciliation${query(params)}`).then((r) => parse<OrderReconciliationResponse>(r))
  },
}
