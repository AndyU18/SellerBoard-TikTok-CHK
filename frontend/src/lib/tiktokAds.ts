// Apartado TikTok Ads (backend: app/tiktok_ads_api.py). Lectura con profit.view; escritura con ads.manage y
// `confirm: true` en cada petición (la pantalla lo manda desde su cuadro de confirmación).
import { authFetch, parse, query } from '@/lib/api'

const BASE = '/api/tiktok-ads'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

export type Level = 'campaign' | 'adgroup' | 'ad'
export type ReportLevel = Level | 'advertiser'
export type AdStatus = 'ENABLE' | 'DISABLE'

export interface MetricInfo {
  id: string
  label: string
  kind: 'money' | 'int' | 'pct' | 'num'
  higher_is_better: boolean | null
  additive: boolean
}

export interface AdvertiserInfo {
  id: string
  name: string | null
  status: string | null
  currency: string | null
  timezone: string | null
  error: string | null
}

export interface AdsStatus {
  configured: boolean
  can_manage: boolean
  read_only: boolean
  budget_cap: number | null
  levels: Level[]
  metrics: MetricInfo[]
  default_metrics: string[]
  objectives: string[]
  budget_modes: string[]
  audience_kinds: string[]
  events: string[]
  advertisers: AdvertiserInfo[]
}

/** Lo que reciben todas las pestañas: el anunciante elegido y la configuración del servidor. */
export interface AdsContext {
  advertiserId: string
  status: AdsStatus
  /** Escribir está permitido: hay permiso `ads.manage` y el servidor no está congelado. */
  canWrite: boolean
}

export interface HealthRow {
  module: string
  endpoint: string
  ok: boolean
  error: string | null
  count: number | null
}

export type Metrics = Record<string, number | null>

export interface OverviewResponse {
  advertiser: Record<string, string | number | null> | null
  window: { start: string; end: string; days: number }
  counts: Record<'campaigns' | 'adgroups' | 'ads', { total: number; enabled: number; paused: number }>
  assets: { pixels: number; audiences: number; videos: number }
  totals: Metrics
  series: ({ stat_time_day: string } & Metrics)[]
  problems: string[]
}

export interface Entity {
  level: Level
  id: string
  name: string | null
  status: string | null
  secondary_status: string | null
  objective: string | null
  budget: number | null
  budget_mode: string | null
  campaign_id: string | null
  adgroup_id: string | null
  optimization_goal: string | null
  created_at: string | null
  video_id: string | null
  metrics: Metrics
}

export interface StructureResponse {
  level: Level
  window: { start: string; end: string; days: number }
  metrics: string[]
  items: Entity[]
  totals: Metrics
  problems: string[]
}

export interface ReportDefinition {
  level: ReportLevel
  metrics: string[]
  daily: boolean
  start: string
  end: string
}

export interface ReportResponse {
  columns: { key: string; label: string }[]
  rows: Record<string, string | number | null>[]
  totals: Metrics
  level: ReportLevel
  daily: boolean
  window: { start: string; end: string }
}

export interface SavedReport {
  id: number
  name: string
  definition: { level: ReportLevel; metrics: string[]; daily: boolean; days: number }
  is_shared: boolean
  owner_email: string | null
  can_edit: boolean
  updated_at: string | null
}

export interface CustomAudience {
  id: string
  name: string | null
  type: string | null
  size: number | null
  valid: boolean | null
  expiring: boolean | null
  expires_at: string | null
  shared: boolean | null
  created_at: string | null
}

export interface AudiencesResponse {
  custom: CustomAudience[]
  saved: { id: string; name: string | null; created_at: string | null; targeting: string[] }[]
  problems: string[]
}

export interface PixelInfo {
  id: string
  code: string | null
  name: string | null
  status: string | null
  category: string | null
  mode: string | null
  created_at: string | null
  events: string[]
}

export interface PixelsResponse {
  pixels: PixelInfo[]
  custom_conversions: Record<string, unknown>[]
  problems: string[]
}

export interface VideoAsset {
  id: string
  name: string | null
  duration: number | null
  size: number | null
  width: number | null
  height: number | null
  preview_url: string | null
  cover_url: string | null
  format: string | null
  created_at: string | null
}

export interface ImageAsset {
  id: string
  name: string | null
  width: number | null
  height: number | null
  size: number | null
  url: string | null
  created_at: string | null
}

export interface LibraryResponse {
  videos: VideoAsset[]
  images: ImageAsset[]
  portfolios: { id: string; name: string | null; type: string | null; created_at: string | null }[]
  problems: string[]
}

export type FatigueState = 'fatigado' | 'en_riesgo' | 'estable' | 'sin_datos'

export interface FatigueRow {
  ad_id: string
  name: string | null
  ad_status: string | null
  video_id: string | null
  status: FatigueState
  days: number
  ctr_drop: number | null
  ctr_early: number | null
  ctr_recent: number | null
  cpm_change: number | null
  impressions: number
  spend: number | null
  clicks: number | null
  ctr: number | null
  conversion: number | null
}

export interface FatigueResponse {
  window: { start: string; end: string; days: number }
  items: FatigueRow[]
  summary: Record<FatigueState, number>
  problems: string[]
}

export interface LeadForm {
  id: string
  name: string | null
  status: string | null
  type: string | null
  created_at: string | null
}

export interface RuleCondition {
  metric: string
  op: '>' | '>=' | '<' | '<=' | '=='
  value: number
}

export type RuleAction = 'pause' | 'enable' | 'budget_pct' | 'notify'

export interface RuleInput {
  name: string
  description?: string | null
  level: Level
  lookback_days: number
  min_spend: number
  conditions: RuleCondition[]
  action: RuleAction
  action_value?: number | null
  max_budget?: number | null
  enabled: boolean
}

export interface Rule extends RuleInput {
  id: number
  owner_email: string | null
  updated_at: string | null
}

export interface Proposal {
  rule_id: number
  rule_name: string
  level: Level
  entity_id: string
  entity_name: string | null
  action: RuleAction
  from: string | number | null
  to: string | number | null
  reason: string
  metrics: Metrics
}

export interface EvaluateResponse {
  rules_evaluated: number
  proposals: Proposal[]
  budget_cap: number
  read_only: boolean
  problems: string[]
}

export interface ApplyResult {
  rule_id: number
  entity_id: string
  status: 'applied' | 'skipped' | 'failed'
  message?: string
  action?: RuleAction
  from?: string | number | null
  to?: string | number | null
}

export interface ActionLogRow {
  id: number
  at: string
  user: string | null
  advertiser_id: string
  action: string
  target_type: string | null
  target_ids: string[]
  request: Record<string, unknown>
  before: unknown
  status: 'ok' | 'error' | 'blocked'
  error: string | null
  source: 'manual' | 'rule'
}

/** Producto de una campaña GMV Max: `selected` = está elegido hoy en la campaña (los que ya no lo están solo muestran su gasto pasado). */
export interface CampaignProduct {
  product_id: string
  title: string | null
  thumb: string | null
  spend: number
  orders: number
  revenue: number
  selected: boolean
}

/** Hecho de la vida de una campaña; el texto lo arma el front según `kind` (y `field` en los cambios). */
export interface CampaignEvent {
  at: string
  kind: 'created' | 'first_spend' | 'last_spend' | 'modified' | 'tracking_started' | 'change' | 'app_action'
  status?: string | null
  field?: string
  old?: string | number | boolean | null
  new?: string | number | boolean | null
  added?: string[]
  removed?: string[]
  action?: string
  user?: string | null
  source?: string
  request?: Record<string, unknown>
}

export interface CampaignHistoryRow {
  campaign_id: string
  name: string | null
  kind: 'product' | 'live'
  status: string | null
  created: string | null
  modified: string | null
  start: string | null
  end: string | null
  active_days: number
  spend: number
  orders: number
  revenue: number
  roas: number | null
  cpa: number | null
  budget: number | null
  roas_target: number | null
  bid_type: string | null
  product_scope: string | null
  schedule_start: string | null
  schedule_end: string | null
  products: CampaignProduct[]
  daily: [string, number, number, number][] // [día, gasto, pedidos, ingresos]
  events: CampaignEvent[]
}

export interface CampaignHistoryResponse {
  advertiser_id: string
  campaigns: CampaignHistoryRow[]
  totals: { campaigns: number; active: number; spend: number; orders: number; revenue: number; roas: number | null; first_day: string | null }
  tracking_since: string | null
  problems: string[]
}

/** Cifras de un periodo (hoy o toda la vida) de una campaña o producto GMV Max. */
export interface LiveStats {
  spend: number
  net_cost: number
  orders: number
  revenue: number
  roas: number | null
  cpa: number | null
  live_views: number
  live_follows: number
  live_views_10s: number
}

export interface LiveProduct {
  product_id: string
  title: string | null
  thumb: string | null
  selected: boolean
  today: LiveStats
  life: LiveStats
}

export interface LiveCampaign {
  campaign_id: string
  name: string | null
  kind: 'product' | 'live'
  status: string | null
  secondary_status: string | null
  running: boolean
  created: string | null
  modified: string | null
  budget: number | null
  budget_used: number | null
  roas_target: number | null
  bid_type: string | null
  product_scope: string | null
  schedule_start: string | null
  schedule_end: string | null
  today: LiveStats
  life: LiveStats
  hourly: [string, number, number, number][] // [YYYY-MM-DDTHH, gasto, pedidos, ingresos]
  recent: [string, number, number, number][] // [día, gasto, pedidos, ingresos]
  products: LiveProduct[]
  settings: Record<string, unknown>
}

export interface CampaignLiveResponse {
  advertiser_id: string
  campaigns: LiveCampaign[]
  totals: {
    running: number
    spent_today: number
    spend: number
    orders: number
    revenue: number
    roas: number | null
    budget: number
    budget_used: number | null
  }
  day: string
  timezone: string
  as_of: string
  problems: string[]
}

const get = <T>(path: string, params: Record<string, string | undefined> = {}) =>
  authFetch(`${BASE}${path}${query(params)}`).then((r) => parse<T>(r))

const send = <T>(method: string, path: string, body?: unknown, params: Record<string, string | undefined> = {}) =>
  authFetch(`${BASE}${path}${query(params)}`, {
    method,
    headers: body === undefined ? undefined : JSON_HEADERS,
    body: body === undefined ? undefined : JSON.stringify(body),
  }).then((r) => (r.status === 204 ? (undefined as T) : parse<T>(r)))

/** Guarda en el navegador la respuesta binaria de una descarga y devuelve el nombre del archivo. */
async function download(res: Response, fallback: string): Promise<{ filename: string; headers: Headers }> {
  if (!res.ok) await parse<never>(res) // lanza ApiError con el detalle del backend
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? fallback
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
  return { filename, headers: res.headers }
}

const adv = (advertiserId: string) => ({ advertiser_id: advertiserId })

export const tiktokAds = {
  status: () => get<AdsStatus>('/status'),
  health: (a: string) => get<HealthRow[]>('/health', adv(a)),
  campaignLive: (a: string, refresh = false) =>
    get<CampaignLiveResponse>('/campaign-live', { ...adv(a), refresh: refresh ? 'true' : undefined }),
  campaignHistory: (a: string, refresh = false) =>
    get<CampaignHistoryResponse>('/campaign-history', { ...adv(a), refresh: refresh ? 'true' : undefined }),
  overview: (a: string, days: number) => get<OverviewResponse>('/overview', { ...adv(a), days: String(days) }),
  structure: (a: string, level: Level, days: number, status?: AdStatus) =>
    get<StructureResponse>('/structure', { ...adv(a), level, days: String(days), status }),
  runReport: (a: string, def: ReportDefinition) => send<ReportResponse>('POST', '/reports/run', def, adv(a)),
  exportReport: async (a: string, def: ReportDefinition, format: 'csv' | 'xlsx') => {
    const res = await authFetch(`${BASE}/reports/export${query({ ...adv(a), format })}`, {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(def),
    })
    return (await download(res, `tiktok_ads.${format}`)).filename
  },
  savedReports: () => get<SavedReport[]>('/saved-reports'),
  saveReport: (body: { name: string; is_shared: boolean; definition: SavedReport['definition'] }) =>
    send<SavedReport>('POST', '/saved-reports', body),
  deleteSavedReport: (id: number) => send<void>('DELETE', `/saved-reports/${id}`),
  audiences: (a: string) => get<AudiencesResponse>('/audiences', adv(a)),
  pixels: (a: string) => get<PixelsResponse>('/pixels', adv(a)),
  library: (a: string) => get<LibraryResponse>('/creatives/library', adv(a)),
  fatigue: (a: string, days: number) => get<FatigueResponse>('/creatives/performance', { ...adv(a), days: String(days) }),
  leadForms: (a: string) => get<{ forms: LeadForm[]; problems: string[] }>('/leads/forms', adv(a)),
  rules: () => get<Rule[]>('/rules'),
  evaluate: (a: string) => send<EvaluateResponse>('POST', '/rules/evaluate', undefined, adv(a)),
  actions: (a: string, limit = 100) => get<ActionLogRow[]>('/actions', { ...adv(a), limit: String(limit) }),

  // --- escritura (todas exigen confirm: true) ---
  setStatus: (a: string, level: Level, ids: string[], operation: AdStatus) =>
    send<{ changed: string[] }>('POST', '/status/update', { advertiser_id: a, level, ids, operation, confirm: true }),
  updateBudget: (a: string, level: 'campaign' | 'adgroup', entityId: string, budget: number) =>
    send<{ budget: number; before: number | null }>('POST', '/budget', {
      advertiser_id: a,
      level,
      entity_id: entityId,
      budget,
      confirm: true,
    }),
  createCampaign: (a: string, body: { name: string; objective: string; budget_mode: string; budget: number | null }) =>
    send<{ created: Record<string, unknown>; status: string; note: string }>('POST', '/campaigns', {
      advertiser_id: a,
      ...body,
      confirm: true,
    }),
  createAudience: (a: string, body: { name: string; kind: string; identifiers: string[]; hashed: boolean }) =>
    send<{ submitted: number; rejected: number }>('POST', '/audiences', { advertiser_id: a, ...body, confirm: true }),
  deleteAudiences: (a: string, ids: string[]) =>
    send<{ deleted: string[] }>('POST', '/audiences/delete', { advertiser_id: a, ids, confirm: true }),
  uploadByUrl: (a: string, body: { kind: 'video' | 'image'; url: string; file_name: string }) =>
    send<{ uploaded: unknown }>('POST', '/creatives/upload-url', { advertiser_id: a, ...body, confirm: true }),
  uploadFile: async (a: string, kind: 'video' | 'image', file: File) => {
    const form = new FormData()
    form.set('advertiser_id', a)
    form.set('kind', kind)
    form.set('confirm', 'true')
    form.set('file', file)
    return parse<{ uploaded: unknown }>(await authFetch(`${BASE}/creatives/upload-file`, { method: 'POST', body: form }))
  },
  sendTestEvent: (
    a: string,
    body: {
      pixel_code: string
      test_event_code: string
      event: string
      value?: number | null
      currency?: string | null
      email?: string | null
      phone?: string | null
      page_url?: string | null
    },
  ) => send<{ note: string }>('POST', '/events/test', { advertiser_id: a, ...body, confirm: true }),
  downloadLeads: async (a: string, pageId: string) => {
    const res = await authFetch(`${BASE}/leads/download${query({ advertiser_id: a, page_id: pageId })}`, { method: 'POST' })
    const out = await download(res, `leads_${pageId}.csv`)
    return { filename: out.filename, count: Number(out.headers.get('X-Lead-Count') ?? 0) }
  },
  createRule: (body: RuleInput) => send<Rule>('POST', '/rules', body),
  updateRule: (id: number, body: RuleInput) => send<Rule>('PUT', `/rules/${id}`, body),
  deleteRule: (id: number) => send<void>('DELETE', `/rules/${id}`),
  applyRules: (a: string, items: { rule_id: number; entity_id: string }[]) =>
    send<{ results: ApplyResult[]; applied: number }>('POST', '/rules/apply', { advertiser_id: a, items, confirm: true }),
}
