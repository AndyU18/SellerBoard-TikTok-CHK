// Tipos y llamadas de la distribución de inventario (backend: app/distribution_api.py y app/stock_distribution.py).
// Importado por pages/Distribution y components/operacion/DistributionEditor. Leer pide profit.view;
// guardar o borrar un plan, inventory.edit (el plan solo se guarda: nada se envía a los marketplaces).
import { authFetch, parse, query } from '@/lib/api'

const BASE = '/api/distribution'

/** Una celda de la matriz: lo que hay, lo que se vende, cuánto dura y lo que se sugiere / planea mandar. */
export interface DistCell {
  stock: number
  /** Unidades por día (ritmo de venta mezclado de 7 y 30 días). */
  daily: number
  /** Días de inventario; null si no hay ventas. */
  days: number | null
  /** Reparto sugerido de la bodega (reglas del Planificador). */
  suggested: number
  /** Unidades del plan guardado; null si el producto no tiene plan. */
  planned: number | null
}

export interface DistRow {
  sku: string
  product_name: string | null
  warehouse: number
  /** Por tienda (clave `canal|tienda`). */
  stores: Record<string, DistCell>
  /** Por canal. */
  channels: Record<string, DistCell>
  /** General: todas las tiendas juntas. */
  total: DistCell
  /** Días de lo que hay en tiendas más la bodega. */
  network_days: number | null
  suggested_total: number
  has_plan: boolean
  planned_total: number | null
  /** Unidades del plan que superan la bodega. */
  planned_over: number
  /** Bodega que el plan aún no asigna. */
  unassigned: number
}

export interface DistStore {
  key: string
  channel: string
  account: string
  stock: number
  daily: number
  days: number | null
  skus: number
}

export interface DistChannel {
  channel: string
  stock: number
  skus: number
  stores: string[]
}

/** De dónde salen las existencias de una fuente; `no_data` = todavía no hay nada que mostrar. */
export type SourceStatus = 'connected' | 'no_data'
export type SourceOrigin = 'listing_stock' | 'fba_inventory' | 'tiktok_catalog' | 'inventory_tracker'

export interface DistSource {
  key: 'walmart' | 'tiktok_shop' | 'amazon' | 'netsuite'
  channel: string | null
  status: SourceStatus
  origin: SourceOrigin | null
  rows: number
  stores: number
  as_of: string | null
}

export interface DistResponse {
  params: { lead_time_days: number; cover_days: number; demand_multiplier: number; recent_weight: number }
  today: string
  sources: DistSource[]
  warehouse: { units: number; imported_at: string | null }
  summary: {
    skus: number
    units_in_channels: number
    units_in_warehouse: number
    units_total: number
    suggested_units: number
    skus_with_plan: number
    planned_units: number
    skus_over_plan: number
    unmatched_skus: number
  }
  channels: DistChannel[]
  stores: DistStore[]
  rows: DistRow[]
}

export interface DistParams {
  lead: number
  cover: number
}

export interface PlanAllocation {
  channel: string
  account: string
  qty: number
}

const json = (method: 'PUT' | 'DELETE', body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
})

export const distribution = {
  get: (p: DistParams) =>
    authFetch(`${BASE}${query({ lead_time_days: String(p.lead), cover_days: String(p.cover) })}`).then((r) => parse<DistResponse>(r)),
  savePlan: (sku: string, allocations: PlanAllocation[]) =>
    authFetch(`${BASE}/plan`, json('PUT', { sku, allocations })).then((r) => parse<{ sku: string; stores: number; units: number }>(r)),
  clearPlan: (sku: string) =>
    authFetch(`${BASE}/plan/${encodeURIComponent(sku)}`, json('DELETE')).then((r) => parse<{ sku: string; removed: number }>(r)),
}
