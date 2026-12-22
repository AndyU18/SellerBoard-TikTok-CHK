// Tipos y llamada de "Anomalías" (backend: app/anomalies_api.py y app/anomalies.py). Solo lectura.
// Importado por pages/Anomalies.tsx.
import { authFetch, parse, query } from '@/lib/api'

export type AnomalyMetric =
  | 'sales'
  | 'orders'
  | 'units'
  | 'profit'
  | 'margin'
  | 'refund_rate'
  | 'fee_rate'
  | 'shipping_rate'
  | 'ad_rate'
  | 'cogs_rate'

export type Severity = 'critical' | 'warning'

/** Un día de una serie: `expected`/`low`/`high` solo existen si hubo línea base suficiente. */
export interface SeriesPoint {
  day: string
  value: number | null
  expected?: number
  low?: number
  high?: number
  z?: number
  flagged?: boolean
  severity?: Severity | null
  direction?: 'up' | 'down'
  /** `true` si el desvío favorece al negocio (más ventas, menos reembolsos...). */
  good?: boolean
}

export interface Anomaly extends SeriesPoint {
  channel: string
  metric: AnomalyMetric
  value: number
  expected: number
  z: number
  direction: 'up' | 'down'
  good: boolean
}

export interface AnomalyChannel {
  channel: string
  first_day: string
  last_day: string
  stale_days: number
  series: Record<AnomalyMetric, SeriesPoint[]>
}

export interface CostDrift {
  sku: string
  before: number
  now: number
  change: number
  units: number
}

export interface AnomaliesResponse {
  today: string
  days: number
  channels: AnomalyChannel[]
  anomalies: Anomaly[]
  cost_drift: CostDrift[]
  summary: {
    anomalies: number
    critical: number
    bad: number
    stale_channels: string[]
    cost_drift: number
  }
}

export const anomaliesApi = {
  report: (days: number) =>
    authFetch(`/api/anomalies${query({ days: String(days) })}`).then((r) => parse<AnomaliesResponse>(r)),
}
