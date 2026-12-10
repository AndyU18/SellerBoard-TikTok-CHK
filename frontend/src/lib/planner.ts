// Tipos y llamadas del planificador de inventario (backend: app/planner_api.py).
import { authFetch, parse, query } from '@/lib/api'

export type PlannerStatus = 'late' | 'order_now' | 'ok' | 'overstock' | 'dead' | 'no_demand'
export type PlannerChannel = 'amazon' | 'tiktok_shop' | 'walmart'
export type SnapshotKind = 'warehouse' | 'production' | 'transit'

export interface PlannerRow {
  sku: string
  product_name: string | null
  status: PlannerStatus
  stock: Record<PlannerChannel, number>
  sellable: number
  warehouse: number
  transit: number
  production: number
  supply_total: number
  daily_by_channel: Record<PlannerChannel, number>
  daily_units: number
  sellable_days: number | null
  network_days: number | null
  stockout_date: string | null
  next_arrival: string | null
  gap_days: number
  uncovered: boolean
  order_qty: number
  order_by: string | null
  days_late: number
  moves: Partial<Record<PlannerChannel, number>>
  units_to_move: number
  unit_cost: number
  has_cost: boolean
  stock_value: number
  order_cost: number
  excess_value: number
}

export interface PlannerResponse {
  params: {
    lead_time_days: number
    safety_days: number
    cover_days: number
    demand_multiplier: number
    recent_weight: number
  }
  summary: {
    skus: number
    with_gap: number
    uncovered: number
    units_to_order: number
    order_cost: number
    units_to_move: number
    capital_in_stock: number
    capital_excess: number
    units_in_pipeline: number
    without_cost: number
  } & Record<PlannerStatus, number>
  snapshots: Partial<Record<SnapshotKind, { rows: number; imported_at: string }>>
  unmatched: number
  rows: PlannerRow[]
}

export type ControlSeverity = 'high' | 'medium' | 'low'
export type ControlCode =
  | 'missing_snapshot'
  | 'stale_snapshot'
  | 'duplicate_supply'
  | 'overdue_supply'
  | 'unmatched_sku'
  | 'committed_over_on_hand'
  | 'sales_without_stock'
  | 'stock_without_cost'

export interface ControlIssue {
  code: ControlCode
  severity: ControlSeverity
  sku: string | null
  data: Record<string, string | number>
}

export interface ControlResponse {
  summary: { total: number } & Record<ControlSeverity, number>
  issues: ControlIssue[]
}

export type SeasonStatus = 'liquidate_now' | 'leftover' | 'markdown_soon' | 'no_sales' | 'on_track' | 'sells_out' | 'sold_out'

export interface SeasonRow {
  sku: string
  product_name: string | null
  status: SeasonStatus
  units_sold: number
  revenue: number
  stock: number
  inbound_in_time: number
  inbound_late: number
  daily_units: number
  unit_cost: number
  has_cost: boolean
  sell_through: number | null
  projected_sales: number
  leftover_units: number
  coverage: number | null
  capital_stuck: number
  stock_value: number
  markdown_from: string | null
}

export interface SeasonResponse {
  window: { start: string; end: string; days_left: number; closed: boolean }
  params: { markdown_days: number; match: string[] }
  summary: {
    skus: number
    units_sold: number
    revenue: number
    sell_through: number | null
    leftover_units: number
    capital_stuck: number
    stock_value: number
    without_cost: number
  } & Record<SeasonStatus, number>
  rows: SeasonRow[]
}

export interface PlannerImportResult {
  warehouse?: number
  production?: number
  transit?: number
  skipped: Record<string, number>
}

export interface PlannerParams {
  lead: number
  safety: number
  cover: number
  multiplier: number
  recentWeight: number
}

async function get<T>(path: string, params: Record<string, string | number> = {}): Promise<T> {
  const q: Record<string, string> = {}
  for (const [k, v] of Object.entries(params)) q[k] = String(v)
  return authFetch(`${path}${query(q)}`).then((r) => parse<T>(r))
}

export const planner = {
  plan: (p: PlannerParams) =>
    get<PlannerResponse>('/api/planner', {
      lead_time_days: p.lead,
      safety_days: p.safety,
      cover_days: p.cover,
      demand_multiplier: p.multiplier,
      recent_weight: p.recentWeight,
    }),
  control: () => get<ControlResponse>('/api/planner/control'),
  season: (o: { markdownDays: number; match: string; start?: string; end?: string }) =>
    get<SeasonResponse>('/api/planner/season', {
      markdown_days: o.markdownDays,
      ...(o.match.trim() ? { match: o.match.trim() } : {}),
      ...(o.start ? { start: o.start } : {}),
      ...(o.end ? { end: o.end } : {}),
    }),
  importFile: (file: File) => {
    const body = new FormData()
    body.append('file', file)
    return authFetch('/api/import/planner', { method: 'POST', body }).then((r) => parse<PlannerImportResult>(r))
  },
}
