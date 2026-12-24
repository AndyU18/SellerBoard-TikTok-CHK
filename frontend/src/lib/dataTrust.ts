// Tipos y llamada de "Confianza en las cifras" (backend: app/data_trust_api.py y app/data_trust.py). Solo lectura.
// Importado por components/DataTrustBadge.tsx, components/PageHeader.tsx y pages/DataTrust.tsx.
import { authFetch, parse, query, type Filters } from '@/lib/api'

export type TrustLevel = 'ok' | 'info' | 'warning' | 'danger'
export type TrustKpi =
  | 'net_sales'
  | 'units'
  | 'refunds'
  | 'ads'
  | 'net_profit'
  | 'shipping'
  | 'fees'
  | 'cogs'
  | 'contribution'

export type TrustIssue =
  | { code: 'stale'; level: TrustLevel; channels: { channel: string; last_day: string | null; days: number }[] }
  | { code: 'gaps'; level: TrustLevel; channels: { channel: string; days: number; dates: string[] }[] }
  | { code: 'today_partial'; level: TrustLevel; day: string }
  | {
      code: 'missing_cost'
      level: TrustLevel
      share: number
      units: number
      sales: number
      sku_count: number
      skus: { sku: string; units: number; sales: number }[]
    }
  | { code: 'zero_fees'; level: TrustLevel; share: number; sales: number; channels: { channel: string; sales: number }[] }
  | { code: 'ads_missing'; level: TrustLevel; channels: string[] }
  | { code: 'refunds_open'; level: TrustLevel; days: number }

export type TrustCode = TrustIssue['code']

export interface TrustChannel {
  channel: string
  last_day: string | null
  stale_days: number | null
  days_with_data: number
  gap_days: number
  gaps: string[]
  span_days: number
}

export interface DataTrustResponse {
  start: string
  end: string
  today: string
  kpis: Record<TrustKpi, { level: TrustLevel; issues: TrustCode[] }>
  issues: TrustIssue[]
  channels: TrustChannel[]
  summary: { level: TrustLevel; kpis_affected: number; kpis_total: number; danger: number; warning: number; info: number }
}

export const dataTrust = {
  report: (f: Filters) =>
    authFetch(
      `/api/data-trust${query({ start: f.start, end: f.end, channel: f.channel, account: f.account, skus: f.skus, family: f.family })}`,
    ).then((r) => parse<DataTrustResponse>(r)),
}
