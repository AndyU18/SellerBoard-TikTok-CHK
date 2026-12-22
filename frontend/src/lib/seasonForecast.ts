// Tipos y llamada de "Pronóstico de temporada" (backend: app/season_forecast_api.py y app/season_forecast.py).
// Importado por pages/SeasonForecast. Solo lectura. Es una proyección con los supuestos de `assumptions`.
import { authFetch, parse, query } from '@/lib/api'

export type Scenario = 'low' | 'base' | 'high'
export const SCENARIOS: Scenario[] = ['low', 'base', 'high']

export interface ScenarioNumbers {
  low: number
  base: number
  high: number
}

export interface ForecastRow {
  sku: string
  name: string | null
  /** Unidades vendidas por año en el historial (todos los canales). */
  history: Record<string, number>
  base_units: number
  /** Unidades reales de la temporada anterior en el canal nuevo (TikTok Shop). */
  new_channel_units: number
  /** Canales + bodega + tránsito + producción. */
  available: number
  demand: ScenarioNumbers
  buy: ScenarioNumbers
  unit_cost: number
  fob_unit: number
  landed_unit: number
  cost_basis: string
  no_cost: boolean
  cash: ScenarioNumbers
}

export interface ForecastScenarioSummary {
  demand: number
  buy: number
  skus_to_buy: number
  cash_fob: number
  cash_landed: number
  cash: number
  cash_by_month: { month: string; amount: number }[]
}

export interface SeasonForecastResponse {
  target_year: number
  assumptions: {
    growth: { observed: number; years: number[]; low: number; base: number; high: number }
    season_share: number
    safety_pct: number
    new_channel: string
    new_channel_factor: ScenarioNumbers
    /** La temporada anterior del canal nuevo aún no termina: sus unidades son parciales. */
    new_channel_partial: boolean
    lead_days: number
    safety_days: number
    fob_days_before: number
    history_years: number[]
  }
  dates: {
    season_start: string
    arrive_by: string
    order_by: string
    pay_fob: string
    late: boolean
    days_to_order: number
  }
  summary: Record<Scenario, ForecastScenarioSummary>
  totals: { skus: number; no_cost_skus: number; history_units: Record<string, number> }
  curve: ({ month: number; history: Record<string, number> } & ScenarioNumbers)[]
  rows: ForecastRow[]
}

export interface SeasonForecastFilter {
  target_year?: number
  lead_days?: number
  safety_days?: number
  fob_days_before?: number
}

export const seasonForecast = {
  report: (f: SeasonForecastFilter) => {
    const params: Record<string, string | undefined> = {}
    for (const [k, v] of Object.entries(f)) if (v !== undefined && !Number.isNaN(v)) params[k] = String(v)
    return authFetch(`/api/season-forecast${query(params)}`).then((r) => parse<SeasonForecastResponse>(r))
  },
}

// --- Seguimiento contra lo real (backend: app/season_tracking.py, GET /api/season-forecast/tracking) ---

export type TrackingStatus = 'below' | 'within' | 'above' | 'unforecast'
export type TrackingVerdict = 'accurate' | 'fair' | 'off' | 'no_forecast'

export interface TrackingRow {
  sku: string
  name: string | null
  /** Unidades vendidas del 1 de octubre a ayer (todos los canales). */
  actual: number
  /** Lo esperado a la fecha en cada escenario. */
  expected: ScenarioNumbers
  /** Demanda de la temporada completa en cada escenario. */
  season_demand: ScenarioNumbers
  gap: number
  /** (real − esperado) / esperado; null si no había pronóstico. */
  deviation: number | null
  status: TrackingStatus
}

export interface TrackingAlert {
  sku: string
  name: string | null
  kind: 'above' | 'below' | 'unforecast'
  severity: 'danger' | 'warning'
  actual: number
  expected: number
  gap: number
  deviation: number | null
}

export interface TrackingMonth {
  month: number
  forecast: ScenarioNumbers
  expected_to_date: number
  actual: number
  /** Fracción del mes que ya pasó (0 a 1). */
  elapsed: number
}

export interface TrackingResponse {
  target_year: number
  method: string
  season_start: string
  /** `not_started`: la temporada aún no empieza; `no_history`: no hay años anteriores para pronosticar. */
  status: 'ok' | 'not_started' | 'no_history'
  as_of?: string
  complete?: boolean
  share_elapsed?: ScenarioNumbers
  summary?: {
    actual: number
    expected: ScenarioNumbers
    season_forecast: ScenarioNumbers
    /** Real / esperado a la fecha; null si no había nada esperado. */
    pace: number | null
    direction: 'above' | 'below' | null
    verdict: TrackingVerdict
    projected_total: number | null
  }
  accuracy?: {
    wape: number | null
    bias: number | null
    skus: number
    within_band: number
    above: number
    below: number
    unforecast: number
  }
  monthly?: TrackingMonth[]
  rows?: TrackingRow[]
  alerts?: TrackingAlert[]
}

/** Descarga el Excel del pronóstico con su seguimiento y alertas. Devuelve el nombre del archivo guardado. */
async function downloadExcel(f: SeasonForecastFilter, trackingYear?: number): Promise<string> {
  const params: Record<string, string | undefined> = { tracking_year: trackingYear === undefined ? undefined : String(trackingYear) }
  for (const [k, v] of Object.entries(f)) if (v !== undefined && !Number.isNaN(v)) params[k] = String(v)
  const res = await authFetch(`/api/season-forecast/export${query(params)}`)
  if (!res.ok) await parse<never>(res) // lanza ApiError con el detalle del backend
  const filename = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? 'pronostico-temporada.xlsx'
  const url = URL.createObjectURL(await res.blob())
  try {
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
  } finally {
    URL.revokeObjectURL(url)
  }
  return filename
}

export const seasonTracking = {
  report: (targetYear?: number) =>
    authFetch(`/api/season-forecast/tracking${query({ target_year: targetYear === undefined ? undefined : String(targetYear) })}`).then((r) => parse<TrackingResponse>(r)),
  downloadExcel,
}
