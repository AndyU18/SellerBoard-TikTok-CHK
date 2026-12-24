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

export interface LostDemand {
  units: number
  days: number
  /** Parte de la demanda reconstruida que no se pudo vender. */
  share: number
  runs: { start: string; end: string; days: number; lost: number; channel?: string }[]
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
  elasticity: {
    value: number
    source: ElasticitySource
    /** Lo medido sin mezclar con la elasticidad típica; null si no hubo variación de precio. */
    raw?: number | null
    se?: number | null
    weeks?: number
    weight?: number
    /** "scope" = del propio producto/canal; "family" = prestada de toda la marca. */
    level?: 'scope' | 'family'
  }
  /** Quiebres de stock inferidos de las ventas de la temporada base; sus unidades ya están sumadas a `base_units`. */
  lost_demand: LostDemand
  shape_peaks: { offset: number; share: number }[]
  /** Solo en la suma de canales: la calibración de cada canal. */
  by_channel?: Record<string, { base_units: number; shape_source: ShapeSource; price_ref: number }>
}

/** "own" = la elasticidad sale del dato; "blend" = mezcla con la típica; "typical" = no hubo información suficiente. */
export type ElasticitySource = 'own' | 'blend' | 'typical'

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
  price_elasticity: number
  elasticity_source: ElasticitySource
  shape_source: ShapeSource
}

/** Lo que el usuario fija de un canal en la suma; lo omitido se calibra con el propio canal. */
export interface ChannelInput {
  price?: number
  ads_budget?: number
  fee_rate?: number
  refund_rate?: number
  growth?: number
  price_elasticity?: number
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
  ads_curvature?: number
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

/** Evento propio (promoción, pico…): del `start` al `end`, la demanda se multiplica por `lift` y el precio baja `discount`. */
export interface SimEventIn {
  name: string
  start: string
  end: string
  /** Factor de demanda (1 = sin efecto, 1.5 = +50 %). */
  lift?: number
  /** Descuento de precio (0–0.9); la demanda responde con la elasticidad. */
  discount?: number
}

export const MAX_EVENTS = 8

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
  ads_curvature?: number
  /** Costos puestos en bodega: lo omitido es 0. */
  freight_per_unit?: number
  duty_rate?: number
  lot_fixed_cost?: number
  storage_per_unit_month?: number
  organic_share?: number
  sigma?: number
  leftover_recovery?: number
  season_demand?: number
  price_plan?: PricePoint[]
  events?: SimEventIn[]
  n_sims?: number
}

export interface SimMarker {
  date: string
  key: 'thanksgiving' | 'black_friday' | 'cyber_monday' | 'peak' | 'custom'
  /** Solo los eventos propios (`custom`). */
  name?: string
  end?: string
}

export interface EventImpact {
  name: string
  start: string
  end: string
  in_horizon_days: number
  extra_units: number
  extra_revenue: number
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
  /** Ingreso neto esperado y gasto en anuncios de ese punto del barrido (para el ROAS). */
  revenue_mean: number
  ads_spent_mean: number
  profit_mean: number
  profit_p10: number
  p_loss: number
}

export type SimWarning =
  | { code: 'partial_season'; cutoff: string }
  | { code: 'few_years'; years: number }
  | { code: 'thin_history'; units: number }
  | { code: 'lost_demand'; units: number; days: number; share: number }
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
    ads_curvature?: number
    freight_per_unit?: number
    duty_rate?: number
    lot_fixed_cost?: number
    storage_per_unit_month?: number
    landed_unit_cost?: number
    n_sims: number
  }
  result: SimResult
  checkpoints: { key: CheckpointKey; date: string; p: number }[]
  expected_demand: number
  expected_demand_without_ads: number
  curve: CurvePoint[]
  events: SimMarker[]
  /** Lo que agrega cada evento propio contra el mismo plan sin él (supuesto del usuario, no una medición). */
  event_impact: EventImpact[]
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

// --- Confiabilidad por producto y vigilancia semanal del modelo ---
export type ReliabilityLevel = 'high' | 'medium' | 'low'
export type ReliabilityReason =
  | { code: 'partial_season'; cutoff: string }
  | { code: 'few_years'; years: number }
  | { code: 'thin_history'; units: number }
  | { code: 'family_economics' }
  | { code: 'no_cost' }
  | { code: 'cost_partial'; share: number }
  | { code: 'no_ads_history' }
  | { code: 'ads_prior'; beta: number }
  | { code: 'elasticity_prior'; value: number }
  | { code: 'lost_demand'; units: number; days: number; share: number }
  | { code: 'growth_high'; observed: number }
  | { code: 'missed_band'; ratio: number | null }

export interface ReliabilitySku {
  sku: string
  season_units: number
  score: number
  level: ReliabilityLevel
  reasons: ReliabilityReason[]
  backtest: { in_band: boolean; ratio: number | null } | null
}

export type ModelWarning =
  | { code: 'overconfident' | 'underconfident'; coverage: number }
  | { code: 'biased'; bias: number }
  | { code: 'coverage_dropped' | 'error_rose'; before: number; now: number }

export interface ReliabilityResponse {
  today: string
  levels: Record<ReliabilityLevel, number>
  skus: ReliabilitySku[]
  backtest: { year: number; n: number; coverage_80: number; bias: number | null; wape: number | null; at: string } | null
  warnings: ModelWarning[]
}

// --- Laboratorio: punto óptimo, casos extremos y variables por canal ---
export type Objective = 'mean' | 'p10'

export interface OptimizeBody extends SimulateBody {
  objective?: Objective
  max_p_loss?: number
  min_p_deadline?: number
}

export interface LotCell {
  units: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  p_sold_deadline: number
  leftover_mean: number
  lost_mean: number
  capital: number
  sellout_p50: string | null
}

export interface OptPoint extends LotCell {
  price_factor: number
  ads_factor: number
  price: number
  ads_budget: number
  feasible: boolean
}

export interface PriceCurveRow {
  factor: number
  price: number
  demand: number
  margin: number
  profit: number
  elasticity: number | null
}

export interface AdsCurveRow {
  factor: number
  budget: number
  demand: number
  margin: number
  profit: number
  elasticity: number | null
  marginal_return: number | null
  extra_units_per_dollar: number | null
}

export interface OptimizeResponse {
  objective: Objective
  constraints: { max_p_loss: number; min_p_deadline: number }
  n_sims: number
  scope: string
  channel: string | null
  units: number
  best: OptPoint & { by_channel: { channel: string; price: number; ads_budget: number }[] }
  current: OptPoint
  gain_mean: number
  gain_p10: number
  lot_at_edge: boolean
  price_at_edge: boolean
  ads_at_edge: boolean
  any_feasible: boolean
  top: OptPoint[]
  grid: OptPoint[]
  refined: OptPoint[]
  curves: { price: PriceCurveRow[]; ads: AdsCurveRow[]; best_price_factor: number; best_ads_factor: number }
}

export type StressParam =
  | 'level'
  | 'elasticity'
  | 'ads_beta'
  | 'organic_share'
  | 'sigma'
  | 'dispersion'
  | 'price'
  | 'ads'
  | 'refunds'
  | 'cost'
  | 'corr'

export interface StressCase {
  id: number
  kind: 'baseline' | 'single' | 'collapse' | 'boom' | 'mixed'
  param: StressParam | null
  side: 'low' | 'high' | null
  values: Record<StressParam, number>
  severity: Record<StressParam, number>
  demand: number
  metrics: LotCell
}

export interface StressResponse {
  n_cases: number
  n_sims: number
  units: number
  scope: string
  channel: string | null
  ranges: Partial<Record<StressParam, [number, number]>>
  neutral: Partial<Record<StressParam, number>>
  cases: StressCase[]
  summary: {
    profit: { worst: number; p5: number; p25: number; p50: number; p75: number; p95: number; best: number }
    share_losing: number
    share_sold_by_deadline: number
    worst_case: number
    best_case: number
  }
  drivers: { param: StressParam; corr: number }[]
  by_size: { units: number; profit_mean: number; profit_p10: number; profit_worst: number; share_losing: number; p_sold_deadline: number; current: boolean }[]
  robust: { max_mean_units: number; max_p10_units: number; min_losing_units: number }
}

export type VariableUnit = 'units' | 'usd' | 'pct' | 'per_day' | 'ratio' | 'count' | 'year' | 'date' | 'flag' | 'text'

export interface VariablesResponse {
  scope: string
  columns: string[]
  variables: { key: string; group: 'demand' | 'economics' | 'response' | 'ads' | 'history'; unit: VariableUnit; values: Record<string, string | number | boolean | null> }[]
  today: string
}

/** ¿Qué hubiera pasado con stock ilimitado? (GET /whatif; backend: inventory_simulator_whatif.py) */
export interface WhatIfSummary {
  units: number
  sales: number
  refunds: number
  fees: number
  lost_units: number
  lost_revenue: number
  lost_share: number
  unlimited_units: number
  unlimited_sales: number
  uplift_units: number | null
  extra_returns: number
  unlimited_refunds: number
  refund_rate: number
  extra_fees: number
  extra_profit: number
  lost_days: number
  skus_with_stockout: number
  skus_total: number
}

export interface WhatIfPoint {
  date: string
  units: number
  lost_units: number
  sales: number
  lost_revenue: number
  refunds: number
  lost_returns: number
  in_season: boolean
}

export interface WhatIfSku {
  sku: string
  units: number
  sales: number
  refunds: number
  price: number
  lost_units: number
  lost_revenue: number
  lost_days: number
  lost_share: number
  extra_returns: number
  extra_fees: number
  extra_profit: number
  stockouts: number
}

export interface WhatIfRun {
  sku: string
  start: string
  end: string
  days: number
  lost_units: number
  lost_revenue: number
}

export interface WhatIfResponse {
  params: {
    start: string
    end: string
    end_effective: string
    last_day: string
    sku: string
    channel: string | null
    channels: string[]
    range_days: number
    season_days: number
    seasons: number[]
  }
  summary: WhatIfSummary
  series: WhatIfPoint[]
  skus: WhatIfSku[]
  runs: WhatIfRun[]
}

/** Comparador de planes de lote y precio (POST /compare-plans; backend: inventory_simulator_plans.py) */
export const MAX_PLANS = 6

export interface PlanInput {
  name: string
  units: number
  price?: number
  ads_budget?: number
  price_plan?: { from: string; price: number }[]
}

export interface PlanStat {
  mean: number
  p10: number
  p50: number
  p90: number
}

export interface PlanResult {
  index: number
  name: string
  units: number
  price: number
  price_plan: { from: string; price: number }[]
  ads_budget: number
  landed_unit_cost: number
  capital: number
  profit: PlanStat
  profit_se: number
  roi: number | null
  profit_per_unit: number
  p_loss: number
  p_sold_out: number
  p_sold_deadline: number
  sellout: { p10: string | null; p50: string | null; p90: string | null }
  units_sold: number
  leftover: number
  lost_demand: number
  revenue: number
  ads_spent: number
  net_per_unit_sold: number | null
  vs_first?: { profit_mean: number; profit_p10: number; capital: number; units_sold: number; clear: boolean }
}

export interface ComparePlansResponse {
  params: {
    start: string
    deadline: string
    horizon_end: string
    season_year: number
    n_sims: number
    price_ref: number
    unit_cost: number
    fee_rate: number
    refund_rate: number
  }
  plans: PlanResult[]
  best: { profit_mean: number; profit_p10: number; roi: number | null; p_loss: number | null; p_sold_deadline: number | null }
  verdict: { winner: number; safest: number; agree: boolean; clear: boolean; margin: number }
  curve: { date: string; sold: number[] }[]
  histogram: { edges: number[]; share: number[][] }
  scope: string
  channel: string | null
}

export interface ComparePlansBody {
  sku: string
  channel?: string
  start?: string
  deadline?: string
  unit_cost?: number
  n_sims?: number
  plans: PlanInput[]
}

/** Picos de ventas diarias y su precio (GET /peaks; backend: inventory_simulator_peaks.py) */
export type PeakEvent = 'thanksgiving' | 'black_friday' | 'cyber_monday'

export interface PeakDay {
  date: string
  weekday: number
  units: number
  sales: number
  price: number | null
  price_index: number | null
  units_vs_median: number | null
  refund_rate: number
  event: PeakEvent | null
  season_offset: number | null
  neighbor_units: number | null
  neighbor_price_index: number | null
  top_skus: { sku: string; units: number; price: number | null; price_index: number | null }[]
  channels: { channel: string; units: number; share: number }[]
}

export interface PeakSeason {
  year: number
  entry: PeakDay
  season_units: number
  peak_share: number
  days: number
  coverage: number
}

export interface PeakSku {
  sku: string
  total_units: number
  days: number
  peak_date: string
  peak_units: number
  peak_price: number | null
  peak_price_index: number | null
  peak_vs_median: number | null
  event: PeakEvent | null
}

export interface PeakBucket {
  lo: number | null
  hi: number | null
  rows: number
  units: number
  avg_volume_ratio: number | null
  avg_price_index: number | null
  enough: boolean
}

export interface PeaksResponse {
  params: {
    start: string
    end: string
    end_effective: string
    first_day: string
    last_day: string
    sku: string
    channel: string | null
    channels: string[]
    range_days: number
    days_with_sales: number
    top: number
  }
  summary: {
    units: number
    sales: number
    avg_price: number | null
    price_index: number | null
    median_daily_units: number
    peak_date: string
    peak_units: number
    peak_price: number | null
    peak_price_index: number | null
    peak_multiple: number | null
    top_share: number
  }
  peaks: { units: PeakDay[]; sales: PeakDay[] }
  seasons: PeakSeason[]
  skus: PeakSku[]
  buckets: PeakBucket[]
  weekdays: { weekday: number; days: number; avg_units: number | null }[]
  series: { date: string; units: number; sales: number; price: number | null; price_index: number | null; peak: boolean }[]
}

/** Histórico de ventas por producto, día y canal (GET /sales-history; backend: inventory_simulator_history.py) */
export type HistoryGrain = 'auto' | 'day' | 'week' | 'month' | 'quarter' | 'year'

export interface HistoryTotals {
  units: number
  sales: number
  refunds: number
  profit: number
  avg_price: number | null
  refund_rate: number | null
  margin: number | null
  days: number
}

export interface HistoryPoint {
  start: string
  units: number
  sales: number
  profit: number
  avg_price: number | null
  days: number
  /** Venta por canal (solo en la vista general). */
  channels: Record<string, number>
}

export interface HistoryProduct extends HistoryTotals {
  sku: string
  share: number | null
  change_units: number | null
  best_day: string
  best_day_units: number
  first_day: string | null
  last_day: string | null
  channels: Record<string, number>
}

export interface HistoryChannel extends HistoryTotals {
  channel: string
  share: number | null
  products: number
  change_sales: number | null
}

export interface SalesHistoryResponse {
  params: {
    start: string
    end: string
    end_effective: string
    first_day: string
    last_day: string
    sku: string
    channel: string | null
    channels: string[]
    range_days: number
    grain: Exclude<HistoryGrain, 'auto'>
    top: number
  }
  totals: HistoryTotals
  previous: (HistoryTotals & { start: string; end: string; partial: boolean }) | null
  series: HistoryPoint[]
  products: HistoryProduct[]
  products_total: number
  other: { count: number; units: number; sales: number } | null
  channels: HistoryChannel[]
  weekdays: { weekday: number; days: number; avg_units: number | null; sales: number }[]
}

/** Precio z y precio óptimo (GET /price-point y POST /price-sweep; backend: inventory_simulator_pricing.py) */
export type PriceElasticitySource = 'own' | 'blend' | 'typical' | 'manual'

export interface PriceElasticity {
  value: number
  raw: number | null
  se: number | null
  weeks: number
  weight: number
  source: PriceElasticitySource
  prior: number
  level: 'scope' | 'family' | 'manual'
  /** Más elástica (el precio pesa más) y menos elástica: el rango de los resultados. */
  low: number
  high: number
}

export interface PriceScenario {
  kind: 'price' | 'change'
  /** El precio z o el cambio (0.10 = +10 %). */
  value: number
  change: number
  price: number | null
  units: number
  sales: number
  refunds: number
  fees: number
  cogs: number
  profit: number
  margin: number | null
  d_units: number
  d_sales: number
  d_profit: number
  range: { units: [number, number]; profit: [number, number] }
  extrapolated: boolean
}

export interface PriceCurvePoint {
  change: number
  price: number | null
  units: number
  sales: number
  profit: number
  profit_range: [number, number]
  units_range: [number, number]
}

export interface PriceBest {
  change: number
  at_edge: boolean
  plain: boolean
  price: number | null
  units: number
  sales: number
  profit: number
  d_profit: number
}

export interface PriceGroup {
  name: string
  units: number
  sales: number
  profit: number
  avg_price: number
  best: PriceBest
}

export interface PricePointResponse {
  params: {
    start: string
    end: string
    end_effective: string
    first_day: string
    last_day: string
    sku: string
    channel: string | null
    channels: string[]
    rows_used: number
    rows_skipped: number
  }
  elasticity: PriceElasticity
  actual: { units: number; sales: number; refunds: number; fees: number; cogs: number; profit: number; margin: number; avg_price: number }
  /** Rango de cambios de precio que el historial ya vio (sin los extremos). */
  observed: { low: number; high: number }
  cogs_missing_share: number
  scenarios: PriceScenario[]
  curve: PriceCurvePoint[]
  best: { profit: PriceBest; sales: PriceBest; sensitivity: { strong: number; weak: number } }
  skus: PriceGroup[]
  channels: PriceGroup[]
}

export interface PriceSweepPoint {
  price: number
  mult: number
  custom: boolean
  units_sold: number
  demand: number
  leftover: number
  revenue: number
  profit: PlanStat
  profit_se: number
  roi: number | null
  p_loss: number
  p_sold_out: number
  p_sold_deadline: number
  sellout: { p10: string | null; p50: string | null; p90: string | null }
  capital: number
}

export interface PriceSweepResponse {
  params: {
    units: number
    price: number
    ads_budget: number
    start: string
    deadline: string
    n_sims: number
    unit_cost: number
    fee_rate: number
    refund_rate: number
    price_ref: number
    elasticity: { value: number; source: string }
  }
  points: PriceSweepPoint[]
  /** Índice del precio actual dentro de `points`. */
  reference: number
  best: { profit_mean: number; profit_p10: number; units_sold: number; at_edge: boolean; p10_at_edge: boolean; gain: number; clear: boolean }
  scope: string
  channel: string | null
}

export interface PriceSweepBody {
  sku: string
  channel?: string
  start?: string
  deadline?: string
  unit_cost?: number
  ads_budget?: number
  units: number
  price?: number
  n_sims?: number
  /** Precios z que se agregan a la rejilla. */
  prices: number[]
}

/** Elasticidad de anuncios (GET /ads-elasticity): resumen de campañas, respuesta de las ventas al gasto y curva de gasto. */
export interface AdsMetrics {
  spend: number
  sales: number
  units: number
  impressions: number
  clicks: number
  campaigns: number
  ctr: number | null
  cpc: number | null
  conversion: number | null
  acos: number | null
  roas: number | null
  cost_per_unit: number | null
}

export interface AdsElasticity {
  n: number
  enough: boolean
  beta: number
  beta_raw: number | null
  se: number | null
  t: number | null
  r2: number | null
  ci: [number, number] | null
  source: 'campaigns' | 'prior'
  curvature: number
  curvature_t: number | null
  curvature_source: 'campaigns' | 'prior'
  own_n?: number
}

export interface AdsCurvePoint {
  factor: number
  spend: number
  units: number
  sales: number
  profit: number
  acos: number | null
  marginal: number | null
}

export interface AdsEconomics {
  price: number
  fee_rate: number
  refund_rate: number
  unit_cost: number
  unit_margin: number
  breakeven_acos: number
  cogs_missing_share: number
}

export type AdsNote =
  | 'unattributed_channel'
  | 'campaigns_without_product'
  | 'prior_elasticity'
  | 'brand_elasticity'
  | 'beta_not_saturating'
  | 'no_margin'
  | 'cost_missing'
  | 'no_units_attributed'
  | 'no_attribution'

export interface AdsElasticityResponse {
  range: { start: string; end: string; days: number; grain: 'day' | 'week' | 'month' }
  scope: { sku: string; channel: string | null }
  data: { first_day: string; last_day: string }
  totals: AdsMetrics
  channels: (AdsMetrics & { channel: string })[]
  products: (AdsMetrics & { sku: string })[]
  products_total: number
  series: { start: string; spend: number; sales: number; units: number; acos: number | null }[]
  elasticity: AdsElasticity | null
  fit_scope: 'selection' | 'brand' | 'prior' | null
  economics: AdsEconomics | null
  curve: AdsCurvePoint[]
  best: { factor: number; profit: number; at_edge: boolean; current_profit: number } | null
  notes: AdsNote[]
}

/** Punto óptimo conjunto de precio, anuncios y lote (POST /optimal-point; backend: inventory_simulator_joint.py) */
export type JointObjective = 'mean' | 'p10' | 'roi'

export interface JointCell {
  price_factor: number
  ads_factor: number
  price: number
  ads_budget: number
  units: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  p_sold_deadline: number
  roi: number | null
  capital: number
  leftover: number
  lost: number
  sellout_p50: string | null
}

export interface JointVersus extends JointCell {
  d_profit_mean: number
  d_profit_p10: number
  clear: boolean
}

export interface JointHeat {
  rows: number[]
  lots: number[]
  cells: { profit_mean: number; profit_p10: number; score: number; feasible: boolean }[][]
}

export interface OptimalPointBody {
  sku: string
  channel?: string
  units: number
  start?: string
  deadline?: string
  unit_cost?: number
  price?: number
  ads_budget?: number
  n_sims?: number
  objective?: JointObjective
  max_p_loss?: number
  min_p_deadline?: number
  max_capital?: number
}

export interface OptimalPointResponse {
  objective: JointObjective
  constraints: { max_p_loss: number; min_p_deadline: number; max_capital: number | null }
  params: {
    units: number
    price: number
    ads_budget: number
    start: string
    deadline: string
    n_sims: number
    unit_cost: number
    fee_rate: number
    refund_rate: number
    price_elasticity: number
    ads_beta: number
    ads_curvature: number
    price_ref: number
  }
  n_runs: number
  feasible_found: boolean
  best: JointCell
  current: JointCell
  gain_mean: number
  gain_p10: number
  clear: boolean
  edges: { price: boolean; ads: boolean; lot: boolean }
  alternatives: Record<JointObjective, JointCell | null>
  top: JointVersus[]
  frontier: JointVersus[]
  slices: { price: JointCell[]; ads: JointCell[]; lot: JointCell[] }
  heat: { price_lot: JointHeat; ads_lot: JointHeat }
  notes: ('no_ads_lever' | 'none_feasible')[]
  scope: string
  channel: string | null
}

/** 100 casos extremos (POST /extreme-cases; backend: inventory_simulator_extremes.py) */
export type ExtremeLever = 'level' | 'elasticity' | 'price' | 'ads' | 'ads_beta' | 'refunds' | 'cost' | 'delay'
export type ExtremeBreak = 'loss' | 'stall'

export interface ExtremeCaseMetrics {
  units: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  p_sold_deadline: number
  leftover_mean: number
  lost_mean: number
  capital: number
  sellout_p50: string | null
}

export interface ExtremeCase {
  id: number
  kind: 'baseline' | 'single' | 'collapse' | 'boom' | 'mixed'
  param: string | null
  side: 'low' | 'high' | null
  severity: Record<string, number>
  values: Record<string, number>
  metrics: ExtremeCaseMetrics
  breaks: ExtremeBreak[]
}

export interface ExtremeBreakpoint {
  param: ExtremeLever
  base: number
  min: number
  max: number
  points: { severity: number; value: number; profit_mean: number; profit_p10: number; p_loss: number; p_sold_deadline: number }[]
  already_losing: boolean
  already_stalled: boolean
  loss_low: number | null
  loss_high: number | null
  stall_low: number | null
  stall_high: number | null
}

export interface ExtremeBody {
  sku: string
  channel?: string
  units: number
  start?: string
  deadline?: string
  unit_cost?: number
  price?: number
  ads_budget?: number
  n_sims?: number
  cases?: number
}

export interface ExtremeCasesResponse {
  n_cases: number
  n_sims: number
  units: number
  price: number
  ads_budget: number
  unit_cost: number
  deadline: string
  ranges: Record<string, [number, number]>
  neutral: Record<string, number>
  cases: ExtremeCase[]
  summary: {
    share_losing: number
    share_stalled: number
    share_broken: number
    share_holding: number
    n_losing: number
    n_stalled: number
    n_broken: number
    profit: { worst: number; p5: number; p25: number; p50: number; p75: number; p95: number; best: number }
    worst_case: number
    best_case: number
  }
  drivers: { param: ExtremeLever; corr: number }[]
  breakpoints: ExtremeBreakpoint[]
  by_size: { units: number; profit_mean: number; profit_p10: number; profit_worst: number; share_losing: number; share_broken: number; current: boolean }[]
  robust: { max_p10_units: number; max_mean_units: number; min_broken_units: number }
  scope: string
  channel: string | null
}

/** Estado de resultados de un grupo (un rango, un producto o un canal) en el simulador base. */
export interface BaseLine {
  units: number
  sales: number
  refunds: number
  fees: number
  cogs: number
  profit: number
  price: number | null
  unit_cost: number | null
  margin: number | null
}
export interface BaseGroup {
  sku?: string
  channel?: string
  base: BaseLine
  scenario: BaseLine
  delta_profit: number
  share: number | null
}
export interface BaseGridCell {
  price: number
  volume: number
  profit: number
  delta: number
}
export interface BaseSimulatorResponse {
  start: string
  end: string
  days: number
  last_day: string
  sku: string
  channel: string | null
  inputs: { price: number; volume: number; cost: number; elasticity: number; volume_effective: number }
  base: BaseLine
  scenario: BaseLine
  delta: Record<string, number | null>
  breakeven_volume: number | null
  no_cost_share: number | null
  products: BaseGroup[]
  products_rest: number
  channels: BaseGroup[]
  grid: BaseGridCell[]
  price_grid: number[]
  volume_grid: number[]
}
export interface BaseSimulatorQuery {
  start?: string
  end?: string
  sku?: string
  channel?: string | null
  price?: number
  volume?: number
  cost?: number
  elasticity?: number
  top?: number
}

// Escenarios con metas (backend: inventory_simulator_goals.py y _goals_api.py).
export type GoalTool = 'optimal' | 'extremes' | 'base'
export type GoalStatus = 'none' | 'met' | 'partial' | 'unmet'
export interface GoalDef {
  metric: string
  target: number
}
export interface GoalEval extends GoalDef {
  value: number | null
  met: boolean
  gap: number | null
  near: boolean
  unknown: boolean
}
export interface GoalScenario {
  id: number
  name: string
  tool: GoalTool
  sku: string
  channel: string | null
  metrics: Record<string, number | null>
  goals: GoalDef[]
  evaluation: GoalEval[]
  status: GoalStatus
  cutoff: string | null
  created_by: string | null
  created_at: string | null
  params?: Record<string, unknown>
}
export interface GoalToolMeta {
  goals: { metric: string; higher_is_better: boolean }[]
  info: string[]
}
export interface GoalScenarioList {
  scenarios: GoalScenario[]
  limit: number
  max_goals: number
  tools: Record<GoalTool, GoalToolMeta>
}
export interface GoalRefresh {
  scenario: GoalScenario
  current: { metrics: Record<string, number | null>; evaluation: GoalEval[]; status: GoalStatus }
  change: Record<string, number | null>
}
export interface GoalCompare {
  tool: GoalTool
  scenarios: GoalScenario[]
  metrics: { key: string; values: (number | null)[]; best: number | null; info: boolean }[]
}
export interface GoalScenarioBody {
  name: string
  tool: GoalTool
  params: object
  goals: GoalDef[]
}

// Eventos desde promociones reales de TikTok (backend: inventory_simulator_promo_events.py).
export type PromoVerdict = 'measured' | 'not_started' | 'open_ended' | 'too_short' | 'too_long' | 'no_history' | 'thin_base' | 'overlap'
export interface PromoSuggestion {
  name: string
  /** Fechas reales si la promoción sigue vigente; null en una plantilla (la fecha la elige el usuario). */
  start: string | null
  end: string | null
  /** Factor de demanda ya sin la temporada (1.4 = +40 %). */
  lift: number
  source: 'measured' | 'typical'
  template: boolean
  days: number
  activity_id?: string
}
export interface PromoActivity {
  activity_id: string
  title: string
  type: string
  status: string
  begin: string | null
  end: string | null
  days: number | null
  products: number
  scope: 'shop' | 'products'
  verdict: PromoVerdict
  raw_uplift: number | null
  season_ratio: number | null
  lift: number | null
  season_adjusted: boolean
  base_units: number | null
  units_per_day_before: number | null
  units_per_day_during: number | null
  suggestion: PromoSuggestion | null
}
export interface PromoPool {
  type: string
  n: number
  median: number
  p25: number
  p75: number
  typical: boolean
}
export interface PromoFinding {
  code: 'thin_history' | 'few_measured' | 'season_unadjusted' | 'overlap' | 'no_typical'
  days?: number
  n?: number
  total?: number
}
export interface PromoEventsResponse {
  available: boolean
  today: string
  history: { first_day: string | null; days: number }
  summary: { activities: number; measured: number; by_verdict: Record<PromoVerdict, number> }
  pools: PromoPool[]
  limits: { baseline_days: number; min_base_units: number; min_base_days: number; min_days: number; max_days: number; min_pool: number; max_events: number }
  activities: PromoActivity[]
  suggestions: PromoSuggestion[]
  findings: PromoFinding[]
}

// Desvío del pronóstico por canal (backend: inventory_simulator_deviation.py).
export type DeviationStatus = 'above' | 'below' | 'within' | 'quiet' | 'stale' | 'no_base'
export interface DeviationPoint {
  cutoff: string
  predicted: number
  p10: number
  p50: number
  p90: number
  real: number
  naive: number
  in_band: boolean
  status: 'above' | 'below' | 'within' | 'quiet'
  gap: number
  gap_pct: number | null
}
export interface DeviationFinding {
  code: 'no_base' | 'stale' | 'above' | 'below' | 'persistent' | 'few_weeks'
  days?: number
  weeks?: number
  gap_pct?: number | null
  n?: number
  of?: number
}
export interface DeviationChannel {
  channel: string
  last_day: string
  stale_days: number
  status: DeviationStatus
  direction: 'above' | 'below' | null
  streak: number
  drift: number | null
  severity: 'warning' | 'info' | null
  latest: DeviationPoint | null
  points: DeviationPoint[]
  findings: DeviationFinding[]
}
export interface DeviationResponse {
  today: string
  horizon: number
  weeks: number
  limits: { min_gap_units: number; min_gap_pct: number; persist: number; stale_days: number }
  summary: { channels: number; off_track: number } & Record<DeviationStatus, number>
  channels: DeviationChannel[]
}

// Calibración del pronóstico (backend: inventory_simulator_calibration.py).
export type CalVerdict = 'helps' | 'hurts' | 'neutral' | 'too_few'
export interface CalPoint {
  cutoff: string
  real: number
  predicted: number
  corrected: number
  factor: number
  width: number
  raw_lo: number
  raw_hi: number
  lo: number
  hi: number
  in_raw: boolean
  in_calibrated: boolean
}
export interface CalError {
  wape: number
  bias: number
}
export interface CalChannel {
  channel: string
  horizon: number
  n_records: number
  n: number
  raw: CalError | null
  corrected: CalError | null
  coverage: { raw: number; calibrated: number; nominal: number; width_ratio: number | null } | null
  verdict_bias: CalVerdict
  verdict_band: CalVerdict
  now: { factor: number | null; width: number | null; apply_bias: boolean; apply_band: boolean }
  shifted: boolean
  points: CalPoint[]
}
export interface CalSeason {
  year: number
  n: number
  sigma_used: number | null
  sigma_suggested: number | null
  coverage_80: number | null
  coverage_80_suggested: number | null
  bias: number | null
  wape: number | null
}
export interface CalStep {
  from: number
  to: number
  n: number
  factor: number
  raw: CalError
  corrected: CalError
  verdict: CalVerdict
}
export interface CalRefundChannel {
  channel: string
  sales: number
  refunds: number
  units: number
  rate_year: number | null
  rate_season: number | null
  per_unit: number | null
  estimated_share: number
  source: 'real' | 'mixed' | 'estimated'
  recommended: number | null
  mix_sales: number
  months: { month: string; sales: number; rate: number | null }[]
}
export interface CalFinding {
  code: string
  [key: string]: string | number | undefined
}
export interface CalibrationResponse {
  today: string
  season_from: string | null
  channels: CalChannel[]
  seasons: { seasons: CalSeason[]; steps: CalStep[] }
  refunds: { channels: CalRefundChannel[]; blended: number | null; mix: number | null; findings: CalFinding[] }
  findings: CalFinding[]
}

const BASE = '/api/inventory-simulator'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

export const inventorySimulator = {
  defaults: (sku: string, channel?: string) =>
    authFetch(`${BASE}/defaults?sku=${encodeURIComponent(sku)}${channel ? `&channel=${encodeURIComponent(channel)}` : ''}`).then((r) =>
      parse<DefaultsResponse>(r),
    ),
  backtest: () => authFetch(`${BASE}/backtest`).then((r) => parse<BacktestResponse>(r)),
  reliability: () => authFetch(`${BASE}/reliability`).then((r) => parse<ReliabilityResponse>(r)),
  timeline: (body: StagedBody) =>
    authFetch(`${BASE}/timeline`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<TimelineResponse>(r)),
  cannibalization: () => authFetch(`${BASE}/cannibalization`).then((r) => parse<CannibalizationResponse>(r)),
  peaks: (q: { start?: string; end?: string; sku?: string; channel?: string | null }) => {
    const p = new URLSearchParams({ sku: q.sku ?? 'ALL' })
    if (q.start) p.set('start', q.start)
    if (q.end) p.set('end', q.end)
    if (q.channel) p.set('channel', q.channel)
    return authFetch(`${BASE}/peaks?${p}`).then((r) => parse<PeaksResponse>(r))
  },
  pricePoint: (q: { start?: string; end?: string; sku?: string; channel?: string | null; prices?: number[]; changes?: number[]; elasticity?: number }) => {
    const p = new URLSearchParams({ sku: q.sku ?? 'ALL' })
    if (q.start) p.set('start', q.start)
    if (q.end) p.set('end', q.end)
    if (q.channel) p.set('channel', q.channel)
    if (q.prices?.length) p.set('prices', q.prices.join(','))
    if (q.changes?.length) p.set('changes', q.changes.join(','))
    if (q.elasticity != null) p.set('elasticity', String(q.elasticity))
    return authFetch(`${BASE}/price-point?${p}`).then((r) => parse<PricePointResponse>(r))
  },
  priceSweep: (body: PriceSweepBody) =>
    authFetch(`${BASE}/price-sweep`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<PriceSweepResponse>(r)),
  salesHistory: (q: { start?: string; end?: string; sku?: string; channel?: string | null; grain?: HistoryGrain; top?: number }) => {
    const p = new URLSearchParams({ sku: q.sku ?? 'ALL', grain: q.grain ?? 'auto' })
    if (q.start) p.set('start', q.start)
    if (q.end) p.set('end', q.end)
    if (q.channel) p.set('channel', q.channel)
    if (q.top) p.set('top', String(q.top))
    return authFetch(`${BASE}/sales-history?${p}`).then((r) => parse<SalesHistoryResponse>(r))
  },
  baseSimulator: (q: BaseSimulatorQuery) => {
    const p = new URLSearchParams({ sku: q.sku ?? 'ALL' })
    if (q.start) p.set('start', q.start)
    if (q.end) p.set('end', q.end)
    if (q.channel) p.set('channel', q.channel)
    for (const k of ['price', 'volume', 'cost', 'elasticity', 'top'] as const) if (q[k] != null) p.set(k, String(q[k]))
    return authFetch(`${BASE}/base-simulator?${p}`).then((r) => parse<BaseSimulatorResponse>(r))
  },
  calibration: () => authFetch(`${BASE}/calibration`).then((r) => parse<CalibrationResponse>(r)),
  deviation: (fresh = false) => authFetch(`${BASE}/deviation${fresh ? '?fresh=true' : ''}`).then((r) => parse<DeviationResponse>(r)),
  promoEvents: () => authFetch(`${BASE}/promo-events`).then((r) => parse<PromoEventsResponse>(r)),
  goalScenarios: {
    list: (q: { tool?: GoalTool; sku?: string } = {}) => {
      const p = new URLSearchParams()
      if (q.tool) p.set('tool', q.tool)
      if (q.sku) p.set('sku', q.sku)
      return authFetch(`${BASE}/goal-scenarios?${p}`).then((r) => parse<GoalScenarioList>(r))
    },
    get: (id: number) => authFetch(`${BASE}/goal-scenarios/${id}`).then((r) => parse<GoalScenario>(r)),
    compare: (ids: number[]) => authFetch(`${BASE}/goal-scenarios/compare?${ids.map((i) => `ids=${i}`).join('&')}`).then((r) => parse<GoalCompare>(r)),
    refresh: (id: number) => authFetch(`${BASE}/goal-scenarios/${id}/refresh`, { method: 'POST' }).then((r) => parse<GoalRefresh>(r)),
    save: (body: GoalScenarioBody) =>
      authFetch(`${BASE}/goal-scenarios`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<GoalScenario>(r)),
    setGoals: (id: number, goals: GoalDef[]) =>
      authFetch(`${BASE}/goal-scenarios/${id}/goals`, { method: 'PUT', headers: JSON_HEADERS, body: JSON.stringify({ goals }) }).then((r) => parse<GoalScenario>(r)),
    remove: (id: number) => authFetch(`${BASE}/goal-scenarios/${id}`, { method: 'DELETE' }).then((r) => parse<{ id: number; removed: boolean }>(r)),
  },
  adsElasticity: (q: { start?: string; end?: string; sku?: string; channel?: string | null; grain?: HistoryGrain; top?: number }) => {
    const p = new URLSearchParams({ sku: q.sku ?? 'ALL', grain: q.grain ?? 'auto' })
    if (q.start) p.set('start', q.start)
    if (q.end) p.set('end', q.end)
    if (q.channel) p.set('channel', q.channel)
    if (q.top) p.set('top', String(q.top))
    return authFetch(`${BASE}/ads-elasticity?${p}`).then((r) => parse<AdsElasticityResponse>(r))
  },
  optimalPoint: (body: OptimalPointBody) =>
    authFetch(`${BASE}/optimal-point`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<OptimalPointResponse>(r)),
  extremeCases: (body: ExtremeBody) =>
    authFetch(`${BASE}/extreme-cases`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<ExtremeCasesResponse>(r)),
  comparePlans: (body: ComparePlansBody) =>
    authFetch(`${BASE}/compare-plans`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<ComparePlansResponse>(r)),
  whatif: (q: { start: string; end: string; sku?: string; channel?: string | null }) =>
    authFetch(`${BASE}/whatif?start=${q.start}&end=${q.end}&sku=${encodeURIComponent(q.sku ?? 'ALL')}${q.channel ? `&channel=${encodeURIComponent(q.channel)}` : ''}`).then((r) => parse<WhatIfResponse>(r)),
  channelValidation: () => authFetch(`${BASE}/channel-validation`).then((r) => parse<ChannelValidationResponse>(r)),
  variables: (sku: string) => authFetch(`${BASE}/variables?sku=${encodeURIComponent(sku)}`).then((r) => parse<VariablesResponse>(r)),
  optimize: (body: OptimizeBody) =>
    authFetch(`${BASE}/optimize`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<OptimizeResponse>(r)),
  stress: (body: SimulateBody & { cases?: number }) =>
    authFetch(`${BASE}/stress`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<StressResponse>(r)),
  orderPlan: (body: OrderPlanBody) =>
    authFetch(`${BASE}/order-plan`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<OrderPlanResponse>(r)),
  scenarios: (sku?: string) =>
    authFetch(`${BASE}/scenarios${sku ? `?sku=${encodeURIComponent(sku)}` : ''}`).then((r) => parse<ScenarioList>(r)),
  scenario: (id: number) => authFetch(`${BASE}/scenarios/${id}`).then((r) => parse<ScenarioFull>(r)),
  compareScenarios: (ids: number[]) =>
    authFetch(`${BASE}/scenarios/compare?${ids.map((i) => `ids=${i}`).join('&')}`).then((r) => parse<ScenarioComparison>(r)),
  saveScenario: (body: SimulateBody & { name: string }) =>
    authFetch(`${BASE}/scenarios`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<ScenarioRow>(r)),
  deleteScenario: (id: number) => authFetch(`${BASE}/scenarios/${id}`, { method: 'DELETE' }).then((r) => parse<{ id: number }>(r)),
  run: (body: SimulateBody) =>
    authFetch(`${BASE}/run`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) =>
      parse<SimulationResponse>(r),
    ),
  staged: (body: StagedBody) =>
    authFetch(`${BASE}/staged`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<StagedResponse>(r)),
  suggestRestocks: (body: SuggestRestocksBody) =>
    authFetch(`${BASE}/restocks/suggest`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<SuggestRestocksResponse>(r)),
  budget: (body: BudgetBody) =>
    authFetch(`${BASE}/budget`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<BudgetResponse>(r)),
  goals: (body: GoalsBody) =>
    authFetch(`${BASE}/goals`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) => parse<GoalsResponse>(r)),
}

// ------------------------------------------------------------------------------------------ del lote al pedido
export interface OrderPlanBody extends OptimizeBody {
  /** true = el lote óptimo; false = el lote del plan (`units`). */
  use_optimum: boolean
  lead_time_days: number
}

export type OrderWarning = { code: 'single_channel' } | { code: 'no_planner_data' } | { code: 'pipeline_after_start'; date: string } | { code: 'no_recent_sales' }

export interface OrderPlanResponse {
  scope: string
  channel: string | null
  source: 'optimum' | 'plan'
  lot: number
  plan_lot: number
  landed_unit_cost: number
  /** false = el producto no existe en el planificador (sin existencias ni ventas recientes). */
  found: boolean
  warnings: OrderWarning[]
  planner?: {
    status: string
    sellable: number
    warehouse: number
    transit: number
    production: number
    supply_total: number
    daily_units: number
    network_days: number | null
    stockout_date: string | null
    next_arrival: string | null
    gap_days: number
    order_qty: number
    order_by: string | null
    order_cost: number
  }
  order?: {
    lot: number
    start: string
    days_to_start: number
    stock_at_start: number
    net_to_order: number
    surplus: number
    order_by: string
    late: boolean
    days_late: number
    order_cost: number
  }
}

// ------------------------------------------------------------------------------------------ escenarios guardados
export interface ScenarioRow {
  id: number
  name: string
  sku: string
  channel: string | null
  /** Foto de los resultados al guardar (más el corte de datos de ese día). */
  summary: Record<string, number | string | null>
  created_by: string | null
  created_at: string | null
}

export interface ScenarioList {
  scenarios: ScenarioRow[]
  limit: number
}

export interface ScenarioFull extends ScenarioRow {
  /** El plan tal como se mandó a /run: se vuelve a cargar en el formulario. */
  body: SimulateBody
}

export type ScenarioMetric =
  | 'units'
  | 'price'
  | 'ads_budget'
  | 'landed_unit_cost'
  | 'profit_mean'
  | 'profit_p10'
  | 'profit_p90'
  | 'p_loss'
  | 'p_sold_deadline'
  | 'sellout_p50'
  | 'units_sold_mean'
  | 'leftover_mean'
  | 'lost_mean'
  | 'ads_spent_mean'
  | 'capital'

export interface ScenarioComparison {
  scenarios: ScenarioRow[]
  metrics: { key: ScenarioMetric; values: (number | string | null)[]; /** Posición del mejor; null si no hay un sentido claro o hay empate. */ best: number | null }[]
  /** Cortes de datos distintos entre los escenarios (si hay más de uno, no se calcularon con el mismo historial). */
  cutoffs: string[]
}

/** Descarga un reporte en Excel (`path` cuelga de la API del simulador). Devuelve el nombre del archivo guardado. */
export async function downloadReport(path: string, body: object, fallbackName = 'simulacion.xlsx'): Promise<string> {
  const res = await authFetch(`${BASE}${path}`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) })
  if (!res.ok) await parse<never>(res) // lanza ApiError con el detalle del backend
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? fallbackName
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

/** Descarga la simulación en Excel. */
export const downloadSimulation = (body: SimulateBody) => downloadReport('/export', body)
/** Descarga el punto óptimo en Excel. */
export const downloadOptimization = (body: OptimizeBody) => downloadReport('/optimize/export', body, 'optimo.xlsx')
/** Descarga la prueba de estrés en Excel. */
export const downloadStress = (body: SimulateBody & { cases?: number }) => downloadReport('/stress/export', body, 'estres.xlsx')

// ------------------------------------------------------------------------------------------ reposiciones escalonadas y metas
/** Máximo de reposiciones por plan (el backend rechaza más). */
export const MAX_RESTOCKS = 6

export interface Restock {
  /** Día en que la reposición llega a la bodega (YYYY-MM-DD). */
  day: string
  units: number
}

/** `units` es el lote inicial (llega el día de inicio); `restocks` son las reposiciones durante la temporada. */
export interface StagedBody extends SimulateBody {
  restocks: Restock[]
  /** Días de retraso de cada reposición (riesgo de proveedor). */
  delay_days?: number
  /** Días de retraso del lote inicial. */
  initial_delay_days?: number
}

export interface InventoryPoint {
  date: string
  p10: number
  p50: number
  p90: number
}

export interface StagedEval {
  /** Lotes distintos que llegan (el inicial más las reposiciones). */
  lots: number
  units: number
  /** Probabilidad de quedarse sin inventario en algún día de la temporada. */
  p_stockout: number
  /** Demanda atendida / demanda total. */
  fill_rate: number
  p_clear_deadline: number
  /** Día típico del primer faltante; null si casi nunca ocurre. */
  first_stockout: string | null
  stockout_days: Quantiles
  units_sold: Quantiles
  leftover: Quantiles
  lost_demand: Quantiles
  revenue: Quantiles
  ads_spent: Quantiles
  profit: Quantiles
  p_loss: number
  capital: number
  inventory: InventoryPoint[]
}

export type StagedWarning =
  | { code: 'restock_after_horizon'; date: string }
  | { code: 'restock_before_start'; date: string }
  | { code: 'delayed_past_horizon'; date: string }

export interface StagedResponse {
  scope: string
  channel: string | null
  params: { start: string; deadline: string; initial_units: number; total_units: number; n_sims: number; delay_days: number; initial_delay_days: number }
  /** El lote inicial y las reposiciones que sí caben en el horizonte, en orden de llegada (`planned` = la fecha sin retraso). */
  lots: { date: string; units: number; planned: string }[]
  staged: StagedEval
  /** El mismo total de unidades, todo junto al inicio. */
  single: StagedEval
  delta: { profit_mean: number; profit_p10: number; fill_rate: number; p_stockout: number; leftover_mean: number }
  warnings: StagedWarning[]
  /** Con retraso: el mismo plan a tiempo y lo que cuesta el retraso (negativo = peor). */
  delay: null | {
    on_time: StagedEval
    profit_mean: number
    profit_p10: number
    lost_demand_mean: number
    fill_rate: number
    p_stockout: number
  }
}

export interface SuggestRestocksBody extends SimulateBody {
  max_restocks?: number
  /** Primera fecha en que puede llegar una reposición. */
  earliest?: string
  delay_days?: number
}

export interface SuggestRestocksResponse extends StagedResponse {
  suggested: { date: string; units: number }[]
  search: { evaluations: number; sims: number; gain_estimate: number; step_days: number }
}

export type GoalKey = 'service_level' | 'fill_rate' | 'min_profit' | 'min_profit_p10' | 'max_loss_prob' | 'min_deadline_prob'
export const GOAL_KEYS: GoalKey[] = ['service_level', 'fill_rate', 'min_profit', 'min_profit_p10', 'max_loss_prob', 'min_deadline_prob']

/** Solo las metas con valor cuentan (al menos una). `units` es el lote de referencia. */
export type GoalsBody = SimulateBody & Partial<Record<GoalKey, number>>

export interface GoalRow {
  units: number
  service_level: number
  fill_rate: number
  p_sold_deadline: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  leftover_mean: number
  capital: number
}

export interface GoalsResponse {
  scope: string
  channel: string | null
  params: { reference_units: number; deadline: string; n_sims: number }
  goals: { key: GoalKey; target: number; min_units: number | null; max_units: number | null; met_at_reference: boolean }[]
  /** El lote más chico que cumple todas las metas; null si ninguno las cumple juntas. */
  recommended: GoalRow | null
  /** Sin lote que cumpla todo: el que cumple más metas (y, a igualdad, más utilidad). */
  closest: GoalRow | null
  feasible: { min_units: number; max_units: number } | null
  best_profit: GoalRow
  curve: GoalRow[]
}

// ------------------------------------------------------------------------------------------ plan de compra con tope de efectivo
/** Máximo de SKU por plan de compra (el backend rechaza más). */
export const MAX_BUDGET_SKUS = 30

export interface BudgetBody {
  /** Vacío = los de mayor venta de la última temporada. */
  skus?: string[]
  channel?: string
  channel_corr?: number
  cash_cap: number
  objective?: Objective
  max_p_loss?: number
  start?: string
  deadline?: string
  growth_damping?: number
  n_sims?: number
  seed?: number
}

export interface BudgetRow {
  sku: string
  units: number
  capital: number
  profit_mean: number
  profit_p10: number
  p_loss: number
  p_sold_deadline: number
  leftover_mean: number
  /** Lo que se compraría con efectivo ilimitado. */
  free_units: number
  free_capital: number
  free_profit_mean: number
  /** El tope recortó este SKU. */
  capped: boolean
}

export interface BudgetFrontierPoint {
  cap: number
  capital: number
  profit: number
}

export interface BudgetTotals {
  cap: number
  capital: number
  unspent: number
  profit_mean: number
  profit_p10: number
  free_capital: number
  free_profit: number
  lost_profit: number
  /** True si el tope de efectivo de verdad limita el plan. */
  binding: boolean
  objective: Objective
}

export type BudgetSkipReason = 'unknown_sku' | 'no_sales_in_channel' | 'no_cost' | string

export interface BudgetResponse {
  rows: BudgetRow[]
  totals: BudgetTotals
  frontier: BudgetFrontierPoint[]
  skipped: { sku: string; reason: BudgetSkipReason }[]
  channel: string | null
  params: { max_p_loss: number; skus: number }
}

// ---- Validación del pronóstico por canal (backend: app/inventory_simulator_validation.py) ----
export type ValidationLevel = 'good' | 'fair' | 'poor' | 'unknown'

export interface ValidationRecord {
  cutoff: string
  predicted: number
  p10: number
  p50: number
  p90: number
  real: number
  naive: number
  in_band: boolean
}

export interface ValidationSummary {
  n: number
  real: number
  predicted: number
  bias: number | null
  wape: number | null
  wape_naive: number | null
  skill: number | null
  coverage: number | null
  level: ValidationLevel
  bias_early: number | null
  bias_late: number | null
  correction: number | null
}

export type ValidationFinding =
  | { code: 'too_few'; n: number; min: number }
  | { code: 'season_shifted'; early: number; late: number }
  | { code: 'overforecast'; bias: number }
  | { code: 'underforecast'; bias: number }
  | { code: 'narrow_band'; coverage: number; nominal: number }
  | { code: 'beats_naive' | 'worse_than_naive'; skill: number; wape: number | null; wape_naive: number | null }
  | { code: 'correction'; factor: number }

export interface ChannelValidationBlock {
  summary: ValidationSummary
  findings: ValidationFinding[]
  records: ValidationRecord[]
}

export interface ChannelValidationResponse {
  today: string
  season_from?: string
  horizons: number[]
  channels: { channel: string; last_day: string; horizons: Record<string, ChannelValidationBlock> }[]
}

// --- Línea de tiempo de inventario: día a día cuándo entra stock, cuándo se agota y cuánto se pierde ---
export interface TimelineRow {
  date: string
  /** Unidades que llegan ese día. */
  arrivals: number
  /** Demanda esperada del día. */
  demand: number
  sold_mean: number
  lost_mean: number
  /** Venta neta que se pierde ese día por falta de stock (promedio de las simulaciones). */
  lost_revenue_mean: number
  /** Inventario al cierre del día (rango de las simulaciones). */
  inv_p10: number
  inv_p50: number
  inv_p90: number
  /** Probabilidad de que ese día falte producto. */
  p_out: number
  price: number
}

export interface StockoutWindow {
  start: string
  end: string
  days: number
  lost_units: number
  lost_revenue: number
}

export interface TimelineResponse {
  scope: string
  channel: string | null
  params: { start: string; end: string; deadline: string; initial_units: number; total_units: number; n_sims: number; delay_days: number; initial_delay_days: number }
  lots: { date: string; units: number; planned: string }[]
  warnings: StagedWarning[]
  events: SimMarker[]
  configured_events: SimEventIn[]
  rows: TimelineRow[]
  summary: {
    units: number
    p_stockout: number
    /** Día del primer faltante en el escenario favorable (p10), típico (p50) y desfavorable (p90 de las simulaciones). */
    first_stockout: { p10: string; p50: string; p90: string } | null
    days_out: Quantiles
    lost_units: Quantiles
    lost_revenue: Quantiles
    windows: StockoutWindow[]
    peak_stock: number
    stock_at_deadline: number
  }
}

// --- Canibalización entre SKU: observada en el historial (días con descuento) ---
export type CannibalVerdict = 'cannibal' | 'halo' | 'none' | 'unclear' | 'insufficient'

export interface CannibalPair {
  from: string
  to: string
  /** Días en promoción de `from` que se pudieron comparar. */
  days: number
  /** Unidades por día de `to` frente a lo esperado (negativo = le quita ventas). */
  units_per_day: number
  effect_pct: number
  t: number
  base_per_day: number
  verdict: CannibalVerdict
}

export interface CannibalSku {
  sku: string
  promo_days: number
  discount_mean: number
  own_uplift_pct: number | null
  own_extra_per_day: number
  own_t: number | null
  cannibalized_per_day: number
  halo_per_day: number
  net_per_day: number
  own_significant: boolean
  /** Unidades que quita a otros por cada unidad extra propia; null si el alza propia no se distingue del ruido. */
  rate: number | null
  cannibal_skus: number
}

export interface CannibalizationResponse {
  as_of: string
  params: { discount: number; window_days: number; min_promo_days: number; t_min: number; effect_min: number; history_days: number }
  skus: CannibalSku[]
  pairs: CannibalPair[]
  pairs_tested: number
  skus_total: number
}
