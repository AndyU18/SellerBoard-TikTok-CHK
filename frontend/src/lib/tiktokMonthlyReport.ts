import { t } from '@/i18n'
// Reporte mensual de TikTok Shop (backend: app/tiktok_report_api.py).
import { authFetch, parse, query } from '@/lib/api'

export type FamilyId = 'victoria' | 'navidad'
export type ChannelId = 'target' | 'open' | 'shop_ads' | 'other' | 'none'
/** Cuánto aplica un tipo de filtro a una hoja: a todo, solo a algunas tablas, o nada (nivel tienda). */
export type FilterScope = 'full' | 'partial' | 'store'
export type PeriodMode = 'previous_month' | 'current_month' | 'custom'
export type ReportFormat = 'xlsx' | 'csv'

export interface CatalogTable {
  id: string // "S02.glance"
  name: string
}

export interface CatalogSection {
  id: string
  sheet: string
  title: string
  label: string
  /** Filtros de producto (familia y SKU). */
  product_scope: FilterScope
  /** Filtro de canal de atribución. */
  channel_scope: FilterScope
  tables: CatalogTable[]
}

export interface ReportCatalog {
  sections: CatalogSection[]
  metrics: { id: string; label: string; product_filtered: boolean; channel_filtered: boolean }[]
  families: { id: FamilyId; label: string }[]
  channels: { id: ChannelId; label: string }[]
  manual: { slides: string; source: string; missing: string }[]
}

/** Filtros y selección; ausente = todas / sin filtro. Es lo que guarda una plantilla (más el periodo). */
export interface ReportFilters {
  family?: FamilyId
  include_cancelled: boolean
  skus?: string[]
  channels?: ChannelId[]
  sections?: string[]
  tables?: string[]
  metrics?: string[]
}

export interface ReportRequest extends ReportFilters {
  start: string
  end: string
  prev_start?: string
  prev_end?: string
}

export interface TemplateConfig extends ReportFilters {
  period: PeriodMode
  start?: string | null
  end?: string | null
  prev_start?: string | null
  prev_end?: string | null
}

export interface ReportTemplate {
  id: string // "builtin:<clave>" o id numérico
  name: string
  description: string | null
  builtin: boolean
  is_shared: boolean
  owner_email: string | null
  can_edit: boolean
  config: TemplateConfig
  /** Periodo resuelto para hoy por el servidor. */
  window: [string, string]
  updated_at?: string | null
}

export interface TemplateInput {
  name: string
  description?: string | null
  is_shared: boolean
  config: TemplateConfig
}

export interface SkuOption {
  sku: string
  product: string | null
  family: string
  orders: number
  units: number
  gmv: number
}

export type Cell = string | number | boolean | null
export type ReportRow = Record<string, Cell>

export interface ReportTable {
  id: string
  name: string
  rows: ReportRow[]
  total_rows?: number
}

export interface ReportSection {
  id: string
  sheet: string
  title: string
  label: string
  notes: string[]
  tables: ReportTable[]
}

export interface ReportMeta {
  window: [string, string]
  previous_window: [string, string]
  family: string | null
  include_cancelled: boolean
  skus?: string[] | null
  channels?: string[] | null
  filters?: string[]
  generated_at: string
  orders_loaded: number
  snapshot_orders?: number
  first_order_day?: string | null
  last_order_day?: string | null
  last_analytics_day?: string | null
  last_settlement_fee?: string | null
  freshness?: { job_type: string; last_success: string | null }[]
}

export interface Report {
  meta: ReportMeta
  sections: ReportSection[]
}

const BASE = '/api/reports/tiktok-monthly'
const JSON_HEADERS = { 'Content-Type': 'application/json' }

async function noContent(res: Response): Promise<void> {
  if (!res.ok) await parse<never>(res)
}

export const tiktokReportApi = {
  catalog: () => authFetch(`${BASE}/catalog`).then((r) => parse<ReportCatalog>(r)),
  skus: (start: string, end: string) =>
    authFetch(`${BASE}/skus${query({ start, end })}`).then((r) => parse<SkuOption[]>(r)),
  templates: () => authFetch(`${BASE}/templates`).then((r) => parse<ReportTemplate[]>(r)),
  createTemplate: (body: TemplateInput) =>
    authFetch(`${BASE}/templates`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then((r) =>
      parse<ReportTemplate>(r),
    ),
  updateTemplate: (id: string, body: TemplateInput) =>
    authFetch(`${BASE}/templates/${encodeURIComponent(id)}`, {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then((r) => parse<ReportTemplate>(r)),
  deleteTemplate: (id: string) =>
    authFetch(`${BASE}/templates/${encodeURIComponent(id)}`, { method: 'DELETE' }).then(noContent),
  preview: (body: ReportRequest, rows = 25) =>
    authFetch(`${BASE}/preview?rows=${rows}`, { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify(body) }).then(
      (r) => parse<Report>(r),
    ),
}

/** Descarga el reporte completo (Excel o ZIP de CSV). Devuelve el nombre del archivo guardado. */
export async function downloadReport(body: ReportRequest, format: ReportFormat): Promise<string> {
  const res = await authFetch(`${BASE}/export?format=${format}`, {
    method: 'POST',
    headers: JSON_HEADERS,
    body: JSON.stringify(body),
  })
  if (!res.ok) await parse<never>(res) // lanza ApiError con el detalle del backend
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? `tiktok_mensual.${format === 'xlsx' ? 'xlsx' : 'zip'}`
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

/** Primer y último día del mes "YYYY-MM". */
export function monthRange(month: string): { start: string; end: string } {
  const [y, m] = month.split('-').map(Number)
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return { start: `${month}-01`, end: `${month}-${String(last).padStart(2, '0')}` }
}

const PCT_HINTS = ['share', '_pct_of', 'hit_rate', 'ratio']

/** Texto de una celda para la vista previa: miles con coma, 2 decimales y % en columnas de proporción. */
export function formatCell(column: string, value: Cell): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'boolean') return value ? t('sí') : t('no')
  if (typeof value === 'number') {
    const isPct = PCT_HINTS.some((h) => column.toLowerCase().includes(h)) && Math.abs(value) <= 1.5
    if (isPct) return `${(value * 100).toFixed(1)}%`
    return Number.isInteger(value)
      ? value.toLocaleString('en-US')
      : value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  }
  return value
}

/** Columnas de una tabla en el orden en que aparecen (las filas pueden traer claves distintas). */
export function columnsOf(rows: ReportRow[]): string[] {
  const cols: string[] = []
  for (const row of rows) for (const k of Object.keys(row)) if (!cols.includes(k)) cols.push(k)
  return cols
}
