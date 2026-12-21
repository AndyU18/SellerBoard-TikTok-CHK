// Tipos y llamadas del "Simulador de inventario" (backend: app/inventory_simulator_api.py y app/inventory_simulator.py).
// Importado por pages/InventorySimulator. Solo lectura: no guarda nada en la base.
import { authFetch, parse } from '@/lib/api'

export interface SimulatorSku {
  sku: string
  season_units: number
  total_units: number
}

export interface AdsCalibration {
  rho_ref: number
  beta: number
  beta_raw: number | null
  beta_t: number | null
  beta_r2: number | null
  beta_source: 'campaigns' | 'prior'
  campaigns: number
  spend_total: number
  roas: number | null
  cost_per_unit: number | null
}

export interface Calibration {
  scope: string
  base_year: number
  target_year: number
  base_units: number
  base_units_observed: number
  partial: boolean
  cutoff: string
  history_years: Record<string, number>
  year_weights: Record<string, number>
  growth: { observed: number; pair: number[] | null; damping: number; applied: number }
  price_ref: number
  fee_rate: number
  refund_rate: number
  unit_cost: number
  cogs_missing_share: number
  own_economics: boolean
  off_rate: number
  ads: AdsCalibration
  elasticity: { value: number; source: string }
  shape_peaks: { offset: number; share: number }[]
  /** Solo en la suma de canales: la calibración de cada canal. */
  by_channel?: Record<string, { base_units: number; shape_source: ShapeSource; price_ref: number }>
}

/** "own" = la forma de temporada sale del propio canal; "brand" = prestada de toda la marca (poca historia). */
export type ShapeSource = 'own' | 'brand'

/** Vistas: suma de canales, un canal o la mezcla de siempre (sin separar). */
export const ALL_CHANNELS = 'ALL'
export const MIX = 'MIX'

export interface ChannelInfo {
  channel: string
  season_units: number
  share: number
  shape_source: ShapeSource
}

export interface ChannelDefaults {
  units: number
  price: number
  ads_budget: number
  fee_rate: number
  refund_rate: number
  growth: number
  shape_source: ShapeSource
}

/** Lo que el usuario fija de un canal en la suma; lo omitido se calibra con el propio canal. */
export interface ChannelInput {
  price?: number
  ads_budget?: number
  fee_rate?: number
  refund_rate?: number
  growth?: number
}

export interface SimulatorDefaults {
  start: string
  units: number
  price: number
  unit_cost: number
  fee_rate: number
  refund_rate: number
  ads_budget: number
  growth: number
  price_elasticity: number
  ads_beta: number
  organic_share: number
  sigma: number
  leftover_recovery: number
}

export interface DefaultsResponse {
  calibration: Calibration
  defaults: SimulatorDefaults
  skus: SimulatorSku[]
  today: string
  channels: ChannelInfo[]
  channel: string | null
  channel_defaults?: Record<string, ChannelDefaults>
}

export interface PricePoint {
  from: string
  price: number
}

/** Lo que el usuario fija; lo omitido se calibra con el historial. */
export interface SimulateBody {
  sku: string
  /** Omitido = mezcla de siempre; "ALL" = suma de canales; o un canal. */
  channel?: string
  channels?: Record<string, ChannelInput>
  channel_corr?: number
  units: number
  start?: string
  deadline?: string
  price?: number
  ads_budget?: number
  unit_cost?: number
  fee_rate?: number
  refund_rate?: number
  growth?: number
  price_elasticity?: number
  ads_beta?: number
  organic_share?: number
  sigma?: number
  leftover_recovery?: number
  season_demand?: number
  price_plan?: PricePoint[]
  n_sims?: number
}

export interface Quantiles {
  mean: number
  p10: number
  p50: number
  p90: number
}

export interface SimResult {
  units: number
  p_sold_out: number
  p_sold_deadline: number
  units_sold: Quantiles
  leftover: Quantiles
  lost_demand: Quantiles
  revenue: Quantiles
  ads_spent: Quantiles
  margin: Quantiles
  profit: Quantiles
  p_loss: number
  capital: number
  sellout: { p10: string | null; p50: string | null; p90: string | null }
  deadline: string
}

export type CheckpointKey = 'oct_end' | 'black_friday' | 'cyber_monday' | 'nov_end' | 'dec_15' | 'dec_24' | 'dec_31' | 'horizon_end'

export interface CurvePoint {
  date: string
  sold_p10: number
  sold_p50: number
  sold_p90: number
  demand: number
  price: number
  event: 'thanksgiving' | 'black_friday' | 'cyber_monday' | null
}

export interface RiskRow {
  units: number
  p_sold_deadline: number
  p_sold_out: number
  sellout_p50: string | null
  leftover_mean: number
  lost_mean: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  capital: number
  current: boolean
}

export interface SweepRow {
  p_sold_deadline: number
  sellout_p50: string | null
  units_sold_mean: number
  profit_mean: number
  profit_p10: number
  p_loss: number
}

export type SimWarning =
  | { code: 'partial_season'; cutoff: string }
  | { code: 'few_years'; years: number }
  | { code: 'thin_history'; units: number }
  | { code: 'family_economics' }
  | { code: 'no_cost' }
  | { code: 'cost_partial'; share: number }
  | { code: 'no_ads_history' }
  | { code: 'ads_prior'; beta: number }
  | { code: 'elasticity_prior'; value: number }
  | { code: 'growth_high'; observed: number }
  | { code: 'channel_shape_borrowed'; channel: string }

export interface ChannelResult {
  channel: string
  shape_source: ShapeSource
  base_units: number
  expected_demand: number
  share: number
  demand_p10: number
  demand_p50: number
  demand_p90: number
  price: number
  ads_budget: number
  fee_rate: number
  refund_rate: number
  growth: number
}

export interface SimulationResponse {
  scope: string
  channel: string | null
  channels: ChannelInfo[]
  /** Solo en la suma de canales. */
  by_channel?: ChannelResult[]
  curve_by_channel?: { date: string; values: Record<string, number> }[]
  params: {
    units: number
    start: string
    season_year: number
    horizon_end: string
    deadline: string
    price: number
    ads_budget: number
    unit_cost: number
    growth: number
    price_elasticity: number
    n_sims: number
  }
  result: SimResult
  checkpoints: { key: CheckpointKey; date: string; p: number }[]
  expected_demand: number
  expected_demand_without_ads: number
  curve: CurvePoint[]
  events: { date: string; key: 'thanksgiving' | 'black_friday' | 'cyber_monday' | 'peak' }[]
  risk_by_units: RiskRow[]
  best: { max_profit_units: number; safe_units: number | null; safe_probability: number }
  price_sweep: (SweepRow & { factor: number; price: number })[]
  ads_sweep: (SweepRow & { factor: number; budget: number })[]
  growth_sweep: (SweepRow & { scenario: 'none' | 'damped' | 'observed'; growth: number })[]
  calibration: Calibration
  warnings: SimWarning[]
}

// --- Backtest: el modelo pronostica a ciegas las temporadas pasadas y se compara con lo vendido ---
export interface BacktestQuantiles {
  mean: number
  p10: number
  p25: number
  p50: number
  p75: number
  p90: number
}

export interface BacktestScope {
  scope: string
  base_units: number
  predicted: BacktestQuantiles
  realized: number
  ratio: number | null
  in_band: boolean
  in_band_50: boolean
  pit: number
}

export interface BacktestSummary {
  n: number
  sigma_used: number
  coverage_80?: number
  coverage_50?: number
  coverage_80_suggested?: number
  bias?: number
  wape?: number
}

export type BacktestFinding =
  | { code: 'few_skus'; n: number }
  | { code: 'overconfident' | 'underconfident' | 'calibrated'; coverage: number }
  | { code: 'underpredicts' | 'overpredicts'; bias: number }
  | { code: 'growth_underestimated'; applied: number; implied: number }
  | { code: 'new_channels' | 'new_products' | 'low_coverage_of_units'; share: number }

export interface DampingRow {
  damping: number
  applied_growth: number
  wape: number
  bias: number
  brand_error: number | null
}

export interface NewChannel {
  channel: string
  units: number
  first_day: string
  days: number
  units_per_day: number
  vs_model: number | null
  share_of_total: number
}

export interface BacktestYear {
  year: number
  train_year: number
  cutoff: string
  cutoff_offset: number
  channels: string[]
  brand: BacktestScope
  skus: BacktestScope[]
  summary: BacktestSummary
  sigma: { total: number | null; centered: number | null; robust: number | null; suggested: number | null }
  growth: { testable: boolean; pair: number[] | null; observed: number; applied: number; implied: number }
  damping_sweep: DampingRow[]
  best_damping: number | null
  new_channels: NewChannel[]
  new_products_units: number
  coverage_of_units: number
  findings: BacktestFinding[]
}

export interface BacktestResponse {
  sigma: number
  damping: number
  n_sims: number
  holdouts: BacktestYear[]
  headline_year: number
  recommended: { sigma: number | null; damping: number | null }
  today: string
}

const BASE = '/api/inventory-simulator'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

export const inventorySimulator = {
  defaults: (sku: string, channel?: string) =>
    authFetch(`${BASE}/defaults?sku=${encodeURIComponent(sku)}${channel ? `&channel=${encodeURIComponent(channel)}` : ''}`).then((r) =>
      parse<DefaultsResponse>(r),
    ),
  backtest: () => authFetch(`${BASE}/backtest`).then((r) => parse<BacktestResponse>(r)),
  run: (body: SimulateBody) =>
    authFetch(`${BASE}/run`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) =>
      parse<SimulationResponse>(r),
    ),
}

/** Descarga la simulación en Excel. Devuelve el nombre del archivo guardado. */
export async function downloadSimulation(body: SimulateBody): Promise<string> {
  const res = await authFetch(`${BASE}/export`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) })
  if (!res.ok) await parse<never>(res) // lanza ApiError con el detalle del backend
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? 'simulacion.xlsx'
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
