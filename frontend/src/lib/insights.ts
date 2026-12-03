// Motor de períodos y filtros del tablero (backend: app/insights_api.py y app/time_intel.py). Solo lectura salvo las
// vistas guardadas. Importado por lib/scope.tsx, components/scope/* y la tarjeta de evolución del Resumen.
import { msg } from '@/i18n'
import { authFetch, parse, query } from '@/lib/api'

export type Granularity = 'day' | 'week' | 'month' | 'quarter'
export type GranularityChoice = Granularity | 'auto'
export type CompareMode = 'none' | 'previous' | 'like_for_like' | 'yoy_weekday' | 'yoy_calendar' | 'custom' | 'event'
export type Family = 'victoria' | 'navidad'
export type Rolling = 0 | 7 | 28 | 90

export const COMPARE_LABEL: Record<CompareMode, string> = {
  none: msg('Sin comparar'),
  previous: msg('Período anterior (misma duración)'),
  like_for_like: msg('Mes anterior, mismo tramo (like-for-like)'),
  yoy_weekday: msg('Año anterior, mismo día de la semana'),
  yoy_calendar: msg('Año anterior, mismas fechas'),
  custom: msg('Otro rango a elegir…'),
  event: msg('Evento (día 0 contra año anterior)…'),
}

export const GRANULARITY_LABEL: Record<Granularity, string> = { day: 'D', week: 'S', month: 'M', quarter: 'T' }
export const GRANULARITY_NAME: Record<Granularity, string> = { day: msg('Día'), week: msg('Semana'), month: msg('Mes'), quarter: msg('Trimestre') }

export interface SeriesPoint {
  period: string
  units: number
  gross_sales: number
  promo: number
  platform_fees: number
  shipping_cost: number
  refund_amount: number
  ad_spend: number
  cogs: number
  allocated_expenses: number
  net_profit: number
  unit_profit: number | null
  margin: number | null
  roi: number | null
  tacos: number | null
}

export type Totals = Omit<SeriesPoint, 'period'>

export interface PeriodBlock {
  start: string
  end: string
  days: number
  totals: Totals
  series: SeriesPoint[]
}

export interface Comparison {
  granularity: Granularity
  auto_granularity: Granularity
  mode: CompareMode
  note: string
  open_period: boolean
  normalized: boolean
  current: PeriodBlock
  comparison: PeriodBlock | null
  /** Variación relativa por métrica (null = sin base de comparación). */
  deltas: Record<string, number | null>
  per_day: { current: Record<string, number>; comparison: Record<string, number> } | null
  run_rate: { elapsed_days: number; period_days: number; end: string; gross_sales: number | null; units: number | null; net_profit: number | null } | null
  rolling: { window: number; series: { period: string; gross_sales: number | null; net_profit: number | null }[] } | null
}

export interface ScopeConfig {
  preset: string
  start: string | null
  end: string | null
  channel: string | null
  account: string | null
  family: Family | null
  skus: string[]
  granularity: GranularityChoice
  compare: CompareMode
  cmp_start: string | null
  cmp_end: string | null
  event: string | null
  rolling: 7 | 28 | 90 | null
}

export interface SavedView {
  id: string
  name: string
  description: string | null
  is_shared: boolean
  owner_email: string | null
  can_edit: boolean
  config: ScopeConfig
  updated_at: string | null
}

export interface ViewInput {
  name: string
  description?: string | null
  is_shared: boolean
  config: ScopeConfig
}

export interface FilterOptions {
  families: { key: Family; label: string }[]
  skus: { sku: string; name: string | null; family: string }[]
  granularities: Granularity[]
  compare_modes: CompareMode[]
  rolling_windows: number[]
}

export interface EventsResponse {
  year: number
  events: { key: string; label: string; date: string }[]
  previous: { key: string; label: string; date: string }[]
}

export interface CompareParams {
  start: string
  end: string
  channel?: string
  account?: string
  skus?: string
  family?: Family | ''
  granularity?: GranularityChoice
  compare?: CompareMode
  cmpStart?: string
  cmpEnd?: string
  event?: string
  eventYear?: number
  rolling?: Rolling
}

export type TopMetric = 'gross_sales' | 'net_profit' | 'units' | 'ad_spend'

export interface TopProduct {
  sku: string
  name: string | null
  value: number
}

export interface TopProducts {
  granularity: Granularity
  metric: TopMetric
  /** Por primer día del cubo (YYYY-MM-DD): los productos que más pesan ese día, semana, mes o trimestre. */
  buckets: Record<string, TopProduct[]>
}

export interface PortfolioRow {
  sku: string
  name: string | null
  family: string
  units: number
  gross_sales: number
  net_profit: number
  margin: number | null
  /** Peso de las ventas del producto y acumulado en orden descendente (curva 80/20). */
  share: number
  cumulative_share: number
  abc: 'A' | 'B' | 'C' | 'loss'
  rank: number
  rank_prev: number | null
  prev_gross_sales: number | null
  prev_net_profit: number | null
  prev_units: number | null
  growth: number | null
}

export interface PortfolioFamily {
  family: string
  products: number
  units: number
  gross_sales: number
  net_profit: number
  margin: number | null
  prev_gross_sales: number | null
  growth: number | null
}

export interface Portfolio {
  current: { start: string; end: string }
  comparison: { start: string; end: string } | null
  rows: PortfolioRow[]
  families: PortfolioFamily[]
  pareto: { a_products: number; products: number }
}

export interface OrderStatusRow {
  key: 'delivered' | 'in_transit' | 'to_ship' | 'unpaid' | 'cancelled' | 'sample' | 'other'
  label: string
  orders: number
  gmv: number
  share: number
  /** Estado crudo de TikTok -> número de órdenes (para el detalle). */
  statuses: Record<string, number>
}

export interface OrderStatus {
  start: string
  end: string
  rows: OrderStatusRow[]
  total_orders: number
  /** GMV que sigue vivo: no cancelado ni muestra. */
  live_gmv: number
  /** Canceladas sobre las órdenes reales (sin contar muestras); null si no hay órdenes. */
  cancel_rate: number | null
}

const send = <T>(path: string, method: 'POST' | 'PUT' | 'DELETE', body?: unknown) =>
  authFetch(`/api/insights${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).then((r) => (r.status === 204 ? (undefined as T) : parse<T>(r)))

const periodQuery = (p: CompareParams, extra: Record<string, string | undefined> = {}) =>
  query({
    start: p.start,
    end: p.end,
    channel: p.channel,
    account: p.account,
    skus: p.skus,
    family: p.family,
    granularity: p.granularity,
    compare: p.compare,
    cmp_start: p.cmpStart,
    cmp_end: p.cmpEnd,
    event: p.event,
    event_year: p.eventYear ? String(p.eventYear) : undefined,
    rolling: p.rolling ? String(p.rolling) : undefined,
    ...extra,
  })

export const insights = {
  compare: (p: CompareParams) => authFetch(`/api/insights/compare${periodQuery(p)}`).then((r) => parse<Comparison>(r)),
  portfolio: (p: CompareParams) => authFetch(`/api/insights/portfolio${periodQuery(p)}`).then((r) => parse<Portfolio>(r)),
  topProducts: (p: CompareParams, metric: TopMetric, n = 3) =>
    authFetch(`/api/insights/top-products${periodQuery(p, { metric, n: String(n) })}`).then((r) => parse<TopProducts>(r)),
  orderStatus: (start: string, end: string, account?: string) =>
    authFetch(`/api/insights/order-status${query({ start, end, account })}`).then((r) => parse<OrderStatus>(r)),
  filterOptions: () => authFetch('/api/insights/filter-options').then((r) => parse<FilterOptions>(r)),
  events: (year?: number) =>
    authFetch(`/api/insights/events${query({ year: year ? String(year) : undefined })}`).then((r) => parse<EventsResponse>(r)),
  views: () => authFetch('/api/insights/views').then((r) => parse<SavedView[]>(r)),
  createView: (body: ViewInput) => send<SavedView>('/views', 'POST', body),
  updateView: (id: string, body: ViewInput) => send<SavedView>(`/views/${id}`, 'PUT', body),
  deleteView: (id: string) => send<void>(`/views/${id}`, 'DELETE'),
}
