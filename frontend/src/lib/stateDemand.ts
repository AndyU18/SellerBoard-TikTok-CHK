// Tipos y llamada de "Mapa por estado" (backend: app/state_demand_api.py y app/state_demand.py).
// Importado por pages/StateDemand. Solo lectura. Venta sin impuesto y sin muestras; tasas con piso de volumen.
import { authFetch, parse, query } from '@/lib/api'

export type StateFlag = 'high_cancel' | 'high_return'

export interface StateRow {
  state: string
  orders: number
  samples: number
  cancelled: number
  delivered: number
  returned: number
  sales: number
  share: number
  ticket: number | null
  cancel_rate: number | null
  return_rate: number | null
  flags: StateFlag[]
}

export interface StateDemandResponse {
  summary: {
    states: number
    orders: number
    samples: number
    sales: number
    ticket: number | null
    cancel_rate: number | null
    return_rate: number | null
    top3_share: number
    flagged: number
    min_orders: number
    alert_factor: number
  }
  states: StateRow[]
}

export interface StateDemandFilter {
  start?: string
  end?: string
  account?: string
}

export const stateDemand = {
  report: (f: StateDemandFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v) params[k] = String(v)
    return authFetch(`/api/state-demand${query(params)}`).then((r) => parse<StateDemandResponse>(r))
  },
}
