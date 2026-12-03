import { t } from '@/i18n'
// Formatos y constantes de estilo del apartado TikTok Ads (sin componentes: así se pueden importar desde cualquier lado).
import type { MetricInfo } from '@/lib/tiktokAds'

export const SELECT = 'h-9 rounded-md border bg-white px-2 text-sm dark:bg-slate-900'
export const CHIP = 'rounded-md border px-3 py-1.5 text-sm hover:bg-slate-100 dark:hover:bg-slate-800'
export const TH = 'px-2 py-1 text-left font-medium whitespace-nowrap'
export const TD = 'px-2 py-1 whitespace-nowrap'

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 })
const integer = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const decimal = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })

/** Texto de una métrica según su tipo; `—` cuando TikTok no la entrega (no es lo mismo que cero). */
export function formatMetric(kind: MetricInfo['kind'] | undefined, value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'string') return value
  switch (kind) {
    case 'money':
      return money.format(value)
    case 'int':
      return integer.format(value)
    case 'pct':
      return `${decimal.format(value)}%`
    default:
      return decimal.format(value)
  }
}

export const formatMoney = (v: number | null | undefined) => formatMetric('money', v)
export const formatInt = (v: number | null | undefined) => formatMetric('int', v)

export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** Últimos `days` días terminando hoy (inclusive). */
export function lastDays(days: number): { start: string; end: string } {
  const end = new Date()
  const start = new Date(end)
  start.setDate(end.getDate() - (days - 1))
  return { start: isoDay(start), end: isoDay(end) }
}

export const OBJECTIVE_LABEL: Record<string, string> = {
  TRAFFIC: t('Tráfico'),
  WEB_CONVERSIONS: t('Conversiones web'),
  REACH: t('Alcance'),
  VIDEO_VIEWS: t('Vistas de video'),
  LEAD_GENERATION: t('Generación de leads'),
  APP_PROMOTION: t('Promoción de app'),
  PRODUCT_SALES: t('Ventas de producto (Shop)'),
  ENGAGEMENT: t('Interacción'),
}

export const BUDGET_MODE_LABEL: Record<string, string> = {
  BUDGET_MODE_DAY: t('Diario'),
  BUDGET_MODE_TOTAL: t('Total de la campaña'),
  BUDGET_MODE_INFINITE: t('Sin límite'),
}

export const ACTION_LABEL: Record<string, string> = {
  set_status: t('Encender / pausar'),
  update_budget: t('Cambiar presupuesto'),
  create_campaign: t('Crear campaña'),
  create_audience: t('Crear audiencia'),
  delete_audience: t('Borrar audiencia'),
  upload_creative: t('Subir creativo'),
  test_event: t('Evento de prueba'),
  download_leads: t('Descargar leads'),
}
