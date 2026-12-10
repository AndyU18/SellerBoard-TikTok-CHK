// Plan de afiliados: qué productos del catálogo de Creator promover, vigilar o descartar, y qué revisar en la vitrina
// (backend: app/affiliate_plan.py, ruta GET /api/tiktok-creator/plan). Importado por pages/tiktok/TikTokCreatorPlan.
// Solo lectura (permiso profit.view).
import { authFetch, parse, query } from '@/lib/api'

export type PlanAction = 'promote' | 'watch' | 'skip'

/** Por qué un producto no se promueve (primer motivo = el decisivo). */
export type PlanReason = 'no_inventory' | 'overlap' | 'low_commission' | 'low_score' | 'no_fit' | 'unproven_demand'

/** Qué falla en un producto que ya está en la vitrina. */
export type ShowcaseIssue = 'out_of_stock' | 'rejected' | 'hidden' | 'commission_drop'

export interface PlanParams {
  /** Parte de las ventas del producto que podríamos lograr (0.02 = 2 %). */
  share: number
  min_score: number
  /** Comisión mínima por unidad, en dólares. */
  min_commission: number
  /** Unidades vendidas mínimas para considerar probada la demanda. */
  min_units: number
}

export interface PlanItem {
  product_id: string
  title: string | null
  image_url: string | null
  detail_link: string | null
  category_leaf: string | null
  price: number | null
  /** Fracción de 0 a 1. */
  commission_rate: number | null
  commission_per_unit: number | null
  units_sold: number
  monthly_units: number
  estimated_monthly_commission: number
  score: number
  affinity_groups: string[]
  is_new: boolean
  action: PlanAction
  reasons: PlanReason[]
  equivalent: { title: string; price_difference_pct: number | null } | null
}

export interface ShowcaseReviewRow {
  product_id: string
  title: string | null
  image_url: string | null
  issues: ShowcaseIssue[]
  review_status: string | null
  inventory_status: string | null
  is_hidden: boolean
  /** Fracción de 0 a 1. */
  commission_rate: number | null
  /** Caída de la comisión entre las dos últimas fotos semanales, en porcentaje. */
  commission_drop_pct: number | null
}

export interface PlanSummary {
  products: number
  promote: number
  watch: number
  skip: number
  promote_monthly_estimate: number
  skip_reasons: Partial<Record<PlanReason, number>>
  showcase_products: number
  showcase_issues: number
  earned_days: number
  earned_commission: number
  earned_orders: number
}

export interface PlanResponse {
  params: PlanParams
  summary: PlanSummary
  action: PlanAction
  total: number
  limit: number
  offset: number
  items: PlanItem[]
  showcase_review: ShowcaseReviewRow[]
}

export interface PlanQuery {
  action: PlanAction
  /** Porcentaje (2 = 2 %), como se escribe en pantalla. */
  sharePct: number
  minScore: number
  minCommission: number
  minUnits: number
  limit: number
  offset: number
}

/** Valores de partida: los mismos que usa el backend (affiliate_plan.py). */
export const DEFAULT_PLAN_QUERY = { sharePct: 2, minScore: 40, minCommission: 1, minUnits: 10 } as const

export const affiliatePlan = {
  get: (p: PlanQuery) =>
    authFetch(
      `/api/tiktok-creator/plan${query({
        action: p.action,
        share: String(p.sharePct / 100),
        min_score: String(p.minScore),
        min_commission: String(p.minCommission),
        min_units: String(p.minUnits),
        limit: String(p.limit),
        offset: String(p.offset),
      })}`,
    ).then((r) => parse<PlanResponse>(r)),
}
