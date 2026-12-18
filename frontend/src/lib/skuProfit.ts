// Tipos y llamada de "Utilidad por producto" (backend: app/sku_profit_api.py y app/sku_profit.py).
// Importado por pages/SkuProfit. Solo lectura. La utilidad es antes de publicidad (no se atribuye a un SKU).
import { authFetch, parse, query } from '@/lib/api'

export type SkuVerdict = 'loss' | 'thin' | 'ok'
export type SkuCostKey = 'cogs' | 'fees' | 'shipping' | 'refunds' | 'promo'

export interface SkuMonthCell {
  units: number
  profit: number
  margin: number | null
}

export interface SkuProfitRow {
  sku: string
  name: string | null
  units: number
  gross_sales: number
  promo: number
  net_sales: number
  fees: number
  shipping: number
  refunds: number
  cogs: number
  profit: number
  margin: number | null
  unit_profit: number | null
  verdict: SkuVerdict
  /** Costo que más pesó cuando el SKU pierde dinero. */
  driver: SkuCostKey | null
  /** Sin costo cargado: la utilidad está inflada porque el COGS es 0. */
  no_cost: boolean
  months: Record<string, SkuMonthCell>
}

export interface SkuProfitResponse {
  months: string[]
  summary: {
    skus: number
    loss_skus: number
    thin_skus: number
    no_cost_skus: number
    loss_total: number
    profit_total: number
    net_sales: number
    /** Margen por debajo del cual el SKU se marca "deja poco". */
    thin_margin: number
  }
  by_month: { month: string; units: number; net_sales: number; profit: number; margin: number | null }[]
  rows: SkuProfitRow[]
}

export interface SkuProfitFilter {
  start?: string
  end?: string
  channel?: string
  account?: string
  q?: string
  only_loss?: boolean
}

export const skuProfit = {
  report: (f: SkuProfitFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) {
      if (v === undefined || v === null || v === '' || v === false) continue
      params[k] = String(v)
    }
    return authFetch(`/api/sku-profit${query(params)}`).then((r) => parse<SkuProfitResponse>(r))
  },
}
