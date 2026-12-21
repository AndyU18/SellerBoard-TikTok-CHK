// Tipos y llamada de "Retorno por creador" (backend: app/creator_return_api.py y app/creator_return.py).
// Importado por pages/CreatorReturn. Solo lectura. El embudo es de la ventana de videos; el dinero, del rango.
import { authFetch, parse, query } from '@/lib/api'

export type CreatorFlag = 'no_conversion' | 'low_ctr' | 'low_conversion' | 'expensive' | 'loses_money' | 'scale'

export interface CreatorReturnRow {
  creator: string
  orders: number
  units: number
  sales: number
  commission: number
  commission_rate: number | null
  sales_per_dollar: number | null
  sample_cost: number
  profit: number
  roi: number | null
  videos: number
  views: number
  clicks: number
  video_orders: number
  video_gmv: number
  ctr: number | null
  click_to_order: number | null
  gmv_per_1k_views: number | null
  flags: CreatorFlag[]
}

export interface CreatorReturnResponse {
  summary: {
    creators: number
    paid_creators: number
    sales: number
    commission: number
    commission_rate: number | null
    sales_per_dollar: number | null
    sample_cost: number
    profit: number
    roi: number | null
    profitable: number
    losing: number
    top5_commission_share: number | null
    videos: number
    views: number
    clicks: number
    video_orders: number
    ctr: number | null
    click_to_order: number | null
    median_ctr: number | null
    median_click_to_order: number | null
    flagged: number
    min_views: number
    min_clicks: number
    min_orders: number
    low_factor: number
    expensive_factor: number
    affiliate_sales: number
    affiliate_share_of_sales: number | null
  }
  creators: CreatorReturnRow[]
}

export interface CreatorReturnFilter {
  start?: string
  end?: string
}

export const creatorReturn = {
  report: (f: CreatorReturnFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v) params[k] = String(v)
    return authFetch(`/api/creator-return${query(params)}`).then((r) => parse<CreatorReturnResponse>(r))
  },
}
