// Reporte mensual de TikTok Shop (backend: app/tiktok_report_api.py).
import { authFetch, parse } from '@/lib/api'

export type FamilyId = 'victoria' | 'navidad'
export type FamilyScope = 'full' | 'partial' | 'store'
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
  /** Si el filtro de familia aplica: a todo, solo a las tablas con SKU, o no aplica (nivel tienda). */
  family_scope: FamilyScope
  tables: CatalogTable[]
}

export interface ReportCatalog {
  sections: CatalogSection[]
  metrics: { id: string; label: string; family_filtered: boolean }[]
  families: { id: FamilyId; label: string }[]
  manual: { slides: string; source: string; missing: string }[]
}

export interface ReportRequest {
  start: string
  end: string
  prev_start?: string
  prev_end?: string
  family?: FamilyId
  include_cancelled: boolean
  /** Ausente = todas. */
  sections?: string[]
  tables?: string[]
  metrics?: string[]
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

export const tiktokReportApi = {
  catalog: () => authFetch(`${BASE}/catalog`).then((r) => parse<ReportCatalog>(r)),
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
  if (typeof value === 'boolean') return value ? 'sí' : 'no'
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
