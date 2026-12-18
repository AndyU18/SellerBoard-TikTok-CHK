// Tipos y llamada de "Entrega por transportista" (backend: app/carrier_delivery_api.py y app/carrier_delivery.py).
// Importado por pages/CarrierDelivery. Solo lectura. Días = entrega - creación del paquete; sin cancelados.
import { authFetch, parse, query } from '@/lib/api'

export type CarrierFlag = 'slow' | 'stalled'

export interface CarrierRow {
  carrier: string
  packages: number
  delivered: number
  open: number
  open_late: number
  cancelled: number
  delivery_rate: number | null
  avg_days: number | null
  median_days: number | null
  p90_days: number | null
  on_time_rate: number | null
  late_rate: number | null
  return_rate: number | null
  enough_data: boolean
  flags: CarrierFlag[]
}

export interface DeliveryStateRow {
  state: string
  delivered: number
  avg_days: number | null
  median_days: number | null
  p90_days: number | null
}

export interface CarrierDeliveryResponse {
  summary: {
    packages: number
    linked: number
    delivered: number
    open: number
    open_late: number
    on_time_rate: number | null
    avg_days: number | null
    median_days: number | null
    p90_days: number | null
    fastest: string | null
    slowest: string | null
    flagged: number
    on_time_days: number
    late_days: number
    open_late_days: number
    min_delivered: number
    slow_factor: number
  }
  carriers: CarrierRow[]
  states: DeliveryStateRow[]
}

export interface CarrierDeliveryFilter {
  start?: string
  end?: string
  account?: string
}

export const carrierDelivery = {
  report: (f: CarrierDeliveryFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v) params[k] = String(v)
    return authFetch(`/api/carrier-delivery${query(params)}`).then((r) => parse<CarrierDeliveryResponse>(r))
  },
}
