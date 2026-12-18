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
