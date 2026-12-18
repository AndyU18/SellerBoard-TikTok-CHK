// Tipos y llamada de "Embudo por producto" (backend: app/product_funnel_api.py y app/product_funnel.py).
// Importado por pages/ProductFunnel. Solo lectura. Las tasas vienen recalculadas: CTR = visitas / impresiones,
// conversión = órdenes / visitas (no se usa el conversion_rate de TikTok, que divide entre "visitantes").
import { authFetch, parse, query } from '@/lib/api'

export type FunnelFlag = 'low_conversion' | 'low_ctr' | 'no_sales' | 'poor_listing' | 'scale'

export interface FunnelProduct {
  product_id: string
  title: string
  tier: string | null
  status: string | null
  gmv: number
  orders: number
  units: number
  impressions: number
  views: number
  ctr: number | null
  conversion: number | null
  gmv_per_view: number | null
  gmv_video: number
  gmv_live: number
  gmv_card: number
  flags: FunnelFlag[]
}

export interface FunnelHistoryPoint {
  snapshot: string
  gmv: number
  orders: number
  impressions: number
  views: number
  ctr: number | null
  conversion: number | null
}

export interface ProductFunnelResponse {
  summary: {
    snapshot: string | null
    window_start: string | null
    window_end: string | null
    products: number
    with_traffic: number
    flagged: number
    gmv: number
    impressions: number
    views: number
    orders: number
    ctr: number | null
    conversion: number | null
    gmv_per_view: number | null
    min_views: number
    min_impressions: number
  }
  mix: { source: 'video' | 'live' | 'card'; gmv: number; share: number }[]
  by_flag: { flag: FunnelFlag; products: number; gmv: number; impressions: number }[]
  products: FunnelProduct[]
  history: FunnelHistoryPoint[]
}

export const productFunnel = {
  report: (snapshot?: string) => authFetch(`/api/product-funnel${query({ snapshot })}`).then((r) => parse<ProductFunnelResponse>(r)),
}
