// Tipos y llamada de "Contenido → ventas" (backend: app/content_sales_api.py y app/content_sales.py). Solo lectura.
// Importado por pages/ContentSales.tsx.
import { authFetch, parse, query } from '@/lib/api'

export type ContentType = 'VIDEO' | 'LIVE'
export type LagKind = 'video' | 'live'

export interface SourceDay {
  day: string
  video: number
  live: number
  product_card: number
  other: number
  total: number
}

export type SourceKey = 'video' | 'live' | 'product_card' | 'other'

export interface SourcesBlock {
  days: SourceDay[]
  totals: Record<SourceKey, number>
  shares: Record<SourceKey, number>
  total: number
}

export interface LagBucket {
  bucket: string
  units: number
  share: number
  cumulative: number
}

export interface LagBlock {
  units: number
  median_days: number | null
  buckets: LagBucket[]
}

export interface ContentRow {
  type: ContentType
  id: string
  creator: string | null
  title: string | null
  started_at: string | null
  views: number | null
  units: number
  orders: number
  sales: number
  sales_per_1k_views: number | null
  median_lag_days: number | null
  skus: { sku: string; units: number }[]
}

export interface ContentSkuRow {
  sku: string
  video_units: number
  live_units: number
  units: number
  sales: number
  contents: number
  creators: number
  top_content_share: number | null
  median_lag_days: number | null
}

export type ContentFinding =
  | { code: 'content_share'; share: number; video: number; live: number }
  | { code: 'concentrated'; share: number; top_n: number; contents: number }
  | { code: 'fast_decay'; kind: LagKind; share: number }
  | { code: 'slow_burn'; kind: LagKind; median_days: number }
  | { code: 'unlinked'; share: number }

export interface ContentSalesResponse {
  start: string
  end: string
  summary: {
    orders: number
    linked_orders: number
    unlinked_share: number
    units: number
    sales: number
    contents: number
    video_units: number
    live_units: number
    top_share: number | null
    top_n: number
    median_lag_video: number | null
    median_lag_live: number | null
  }
  sources: SourcesBlock
  lag: Record<LagKind, LagBlock>
  contents: ContentRow[]
  skus: ContentSkuRow[]
  findings: ContentFinding[]
}

export const contentSales = {
  report: (p: { start?: string; end?: string }) =>
    authFetch(`/api/content-sales${query({ start: p.start, end: p.end })}`).then((r) => parse<ContentSalesResponse>(r)),
}
