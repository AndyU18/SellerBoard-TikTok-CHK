// Nombres, unidades y formato de las cifras que admiten meta en los escenarios con metas (punto óptimo, casos extremos y
// simulador base). Importado por GoalsEditor, SaveGoalScenario e InventoryGoals. El servidor decide qué cifra admite meta y
// en qué sentido (inventory_simulator_goals.py); aquí solo se nombran y se dan formato en español o inglés.
import { count, money } from '@/lib/format'
import type { GoalStatus, GoalTool } from '@/lib/inventorySimulator'
import { t } from '@/i18n'

export type MetricKind = 'money' | 'pct' | 'count'

const KIND: Record<string, MetricKind> = {
  profit_mean: 'money',
  profit_p10: 'money',
  gain_mean: 'money',
  p_loss: 'pct',
  p_sold_deadline: 'pct',
  capital: 'money',
  units: 'count',
  price: 'money',
  ads_budget: 'money',
  base_profit_mean: 'money',
  profit_worst: 'money',
  profit_p50: 'money',
  share_broken: 'pct',
  share_losing: 'pct',
  share_stalled: 'pct',
  n_cases: 'count',
  robust_units: 'count',
  profit: 'money',
  profit_delta: 'money',
  margin: 'pct',
  sales: 'money',
  breakeven_volume: 'pct',
  price_change: 'pct',
  volume_change: 'pct',
  cost_change: 'pct',
}

export const metricKind = (key: string): MetricKind => KIND[key] ?? 'count'

export function metricName(key: string): string {
  switch (key) {
    case 'profit_mean':
      return t('Utilidad promedio')
    case 'profit_p10':
      return t('Utilidad en el escenario malo (10 %)')
    case 'gain_mean':
      return t('Ganancia contra el plan actual')
    case 'p_loss':
      return t('Probabilidad de perder')
    case 'p_sold_deadline':
      return t('Probabilidad de agotarse a tiempo')
    case 'capital':
      return t('Capital invertido')
    case 'units':
      return t('Lote (unidades)')
    case 'price':
      return t('Precio')
    case 'ads_budget':
      return t('Presupuesto de anuncios')
    case 'base_profit_mean':
      return t('Utilidad del caso base')
    case 'profit_worst':
      return t('Peor utilidad de los casos')
    case 'profit_p50':
      return t('Utilidad típica de los casos')
    case 'share_broken':
      return t('Casos que rompen el plan')
    case 'share_losing':
      return t('Casos con pérdida')
    case 'share_stalled':
      return t('Casos sin agotarse')
    case 'n_cases':
      return t('Casos probados')
    case 'robust_units':
      return t('Lote más robusto (unidades)')
    case 'profit':
      return t('Utilidad del escenario')
    case 'profit_delta':
      return t('Cambio de utilidad')
    case 'margin':
      return t('Margen')
    case 'sales':
      return t('Ventas del escenario')
    case 'breakeven_volume':
      return t('Volumen que mantiene la utilidad')
    case 'price_change':
      return t('Cambio de precio')
    case 'volume_change':
      return t('Cambio de volumen')
    case 'cost_change':
      return t('Cambio de costo')
    default:
      return key
  }
}

export function toolName(tool: GoalTool): string {
  return tool === 'optimal' ? t('Punto óptimo conjunto') : tool === 'extremes' ? t('Casos extremos') : t('Simulador base')
}

/** La pantalla de cada herramienta (id de página de App.tsx), para volver a abrirla. */
export const TOOL_PAGE: Record<GoalTool, string> = { optimal: 'inventoryJoint', extremes: 'inventoryExtremes', base: 'inventoryBase' }

export function statusName(s: GoalStatus): string {
  return s === 'met' ? t('Metas cumplidas') : s === 'partial' ? t('Metas a medias') : s === 'unmet' ? t('Metas sin cumplir') : t('Sin metas')
}

/** Una cifra con su formato: dinero, porcentaje de una fracción o conteo. */
export function fmtMetric(key: string, v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  switch (metricKind(key)) {
    case 'money':
      return money(v)
    case 'pct':
      return `${(v * 100).toFixed(1)} %`
    default:
      return count(v)
  }
}

/** Un cambio con signo (ahora menos lo guardado), en la unidad de la cifra. */
export function fmtChange(key: string, v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  if (v === 0) return '0'
  const sign = v > 0 ? '+' : '-'
  const a = Math.abs(v)
  return `${sign}${metricKind(key) === 'money' ? money(a) : metricKind(key) === 'pct' ? `${(a * 100).toFixed(1)} pts` : count(a)}`
}

/** La meta tal como se escribe en el campo: los porcentajes en % ("8"), lo demás tal cual. */
export const toInput = (key: string, v: number): string => String(metricKind(key) === 'pct' ? Math.round(v * 10000) / 100 : v)

/** Lo escrito en el campo como número de la cifra (% a fracción); null si no es un número. */
export function fromInput(key: string, s: string): number | null {
  const v = Number(s.trim().replace(',', '.'))
  if (s.trim() === '' || !Number.isFinite(v)) return null
  return metricKind(key) === 'pct' ? v / 100 : v
}

/** La unidad que acompaña al campo de la meta. */
export const metricUnit = (key: string): string => (metricKind(key) === 'pct' ? '%' : metricKind(key) === 'money' ? '$' : '')
