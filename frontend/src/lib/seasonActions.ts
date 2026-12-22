// "Qué hacer esta semana": de lo que ya calculan el pronóstico, el seguimiento, la vista semanal y la exactitud salen pocas
// acciones ordenadas por urgencia. Función pura: devuelve códigos y números; el texto en ES/EN lo arma ForecastActions.tsx.
import type { AccuracyResponse, SeasonForecastResponse, TrackingResponse, WeeklyResponse } from '@/lib/seasonForecast'

export type ActionTone = 'danger' | 'warning' | 'info'

export type SeasonAction =
  | { code: 'order_late'; tone: 'danger'; days: number; date: string }
  | { code: 'order_soon'; tone: 'warning'; days: number; date: string }
  | { code: 'reorder'; tone: 'danger' | 'warning'; units: number; cash: number; pace: number; skus: number }
  | { code: 'reorder_too_late'; tone: 'warning'; pace: number; date: string }
  | { code: 'sku_deviation'; tone: 'warning'; count: number; skus: string[] }
  | { code: 'week_off'; tone: 'info'; ratio: number; first: string; last: string }
  | { code: 'no_cost'; tone: 'warning'; count: number }
  | { code: 'forecast_error'; tone: 'info'; year: number; wape: number }
  | { code: 'all_clear'; tone: 'info' }

export const MAX_ACTIONS = 5
/** Pedido "pronto": faltan esta cantidad de días o menos para la fecha límite. */
export const ORDER_SOON_DAYS = 14
/** Una semana completa se señala si se vendió esta fracción por encima o por debajo de lo esperado. */
export const WEEK_OFF_BAND = 0.25
/** Error de la última temporada cerrada a partir del cual conviene desconfiar del pronóstico. */
export const FORECAST_ERROR_LIMIT = 0.35
const LISTED_SKUS = 3

const TONE_ORDER: Record<ActionTone, number> = { danger: 0, warning: 1, info: 2 }

export interface SeasonActionInputs {
  forecast: SeasonForecastResponse | null
  tracking: TrackingResponse | null
  weekly: WeeklyResponse | null
  accuracy: AccuracyResponse | null
}

/** La última semana completa (7 días con venta cerrada) con algo esperado, o null. */
function lastFullWeek(weekly: WeeklyResponse | null) {
  if (!weekly || weekly.status !== 'ok') return null
  const done = weekly.weeks.filter((w) => w.days === 7 && w.covered_days === 7 && w.actual != null && w.expected_to_date >= 20)
  return done.at(-1) ?? null
}

export function seasonActions({ forecast, tracking, weekly, accuracy }: SeasonActionInputs): SeasonAction[] {
  const out: SeasonAction[] = []

  if (forecast && forecast.summary.base.buy > 0) {
    const { late, days_to_order, order_by } = forecast.dates
    if (late) out.push({ code: 'order_late', tone: 'danger', days: Math.abs(days_to_order), date: order_by })
    else if (days_to_order <= ORDER_SOON_DAYS) out.push({ code: 'order_soon', tone: 'warning', days: days_to_order, date: order_by })
  }

  const re = tracking?.reorder
  if (re?.status === 'triggered') {
    if (re.too_late) out.push({ code: 'reorder_too_late', tone: 'warning', pace: re.pace ?? 1, date: re.arrives ?? '' })
    else if ((re.total_suggest ?? 0) > 0) {
      out.push({
        code: 'reorder',
        tone: (re.pace ?? 1) >= 1.5 ? 'danger' : 'warning',
        units: re.total_suggest ?? 0,
        cash: re.total_cash ?? 0,
        pace: re.pace ?? 1,
        skus: re.rows.filter((r) => r.suggest > 0).length,
      })
    }
  }

  const strong = (tracking?.alerts ?? []).filter((a) => a.severity === 'danger')
  if (strong.length > 0) out.push({ code: 'sku_deviation', tone: 'warning', count: strong.length, skus: strong.slice(0, LISTED_SKUS).map((a) => a.sku) })

  if (forecast && forecast.totals.no_cost_skus > 0) out.push({ code: 'no_cost', tone: 'warning', count: forecast.totals.no_cost_skus })

  const week = lastFullWeek(weekly)
  if (week && week.actual != null) {
    const ratio = week.actual / week.expected_to_date
    if (Math.abs(ratio - 1) >= WEEK_OFF_BAND) out.push({ code: 'week_off', tone: 'info', ratio, first: week.first, last: week.last })
  }

  const last = accuracy?.seasons.at(-1)
  if (last?.wape != null && last.wape >= FORECAST_ERROR_LIMIT) out.push({ code: 'forecast_error', tone: 'info', year: last.year, wape: last.wape })

  out.sort((a, b) => TONE_ORDER[a.tone] - TONE_ORDER[b.tone]) // estable: dentro de cada urgencia se conserva el orden de arriba
  return out.length > 0 ? out.slice(0, MAX_ACTIONS) : [{ code: 'all_clear', tone: 'info' }]
}
