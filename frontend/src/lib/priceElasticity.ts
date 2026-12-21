// Tipos y llamada de "Elasticidad de precio" (backend: app/price_elasticity_api.py y app/price_elasticity.py).
// Importado por pages/PriceElasticity. Solo lectura. Estimación observacional: ver el aviso de la pantalla.
import { authFetch, parse, query } from '@/lib/api'

export type ElasticityEffect = 'responds' | 'no_response' | 'inverse'
export type ElasticityDecision = 'pays' | 'loses' | 'no_cost'
export type ElasticityReason = 'few_weeks' | 'few_units' | 'no_variation' | 'singular'

export interface ElasticityRow {
  sku: string
  name: string | null
  cost: number | null
  weeks: number
  units: number
  seller_depth: number | null
  platform_depth: number | null
  depth_std: number | null
  uplift_per_point: number | null
  t: number | null
  r2: number | null
  elasticity: number | null
  breakeven: number | null
  status: 'ok' | 'insufficient'
  reason: ElasticityReason | null
  effect: ElasticityEffect | null
  decision: ElasticityDecision | null
}

export interface DepthBucket {
  lo: number
  hi: number | null
  weeks: number
  index: number | null
}

export interface ElasticityResponse {
  summary: {
    skus: number
    measured: number
    responds: number
    no_response: number
    inverse: number
    pays: number
    loses: number
    weeks: number
    first: string
    last: string
    fee_rate: number
    min_weeks: number
    min_units: number
    min_std: number
    t_reliable: number
  }
  pooled: {
    skus: number
    observations: number
    uplift_per_point: number | null
    t: number | null
    r2: number | null
    elasticity: number | null
    reliable: boolean
    seller_depth: number | null
    curve: DepthBucket[]
  }
  skus: ElasticityRow[]
}

export interface ElasticityFilter {
  start?: string
  end?: string
  account?: string
  fee_rate?: number
}

export const priceElasticity = {
  report: (f: ElasticityFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== '') params[k] = String(v)
    return authFetch(`/api/price-elasticity${query(params)}`).then((r) => parse<ElasticityResponse>(r))
  },
}
