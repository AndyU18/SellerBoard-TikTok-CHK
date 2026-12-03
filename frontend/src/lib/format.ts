import { msg } from '@/i18n'

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const int = new Intl.NumberFormat('en-US')

export const money = (v: number | null | undefined) => (v == null ? '—' : usd.format(v))
export const count = (v: number | null | undefined) => (v == null ? '—' : int.format(v))
export const percent = (v: number | null | undefined) =>
  v == null ? '—' : `${(v * 100).toFixed(2)}%`

/** Niega un costo para mostrarlo como gasto, evitando el cero negativo (-$0.00). */
export const neg = (v: number) => (v === 0 ? 0 : -v)

/** Clase de color: rojo si es negativo. */
export const tone = (v: number | null | undefined) =>
  v != null && v < 0 ? 'text-red-600 dark:text-red-400' : ''

export function isoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export type Preset = '7d' | '30d' | '90d' | 'mtd' | 'last_month' | 'qtd' | 'ytd' | 'all' | 'custom'
export const PRESETS: { value: Preset; label: string }[] = [
  { value: '7d', label: msg('Últimos 7 días') },
  { value: '30d', label: msg('Últimos 30 días') },
  { value: '90d', label: msg('Últimos 90 días') },
  { value: 'mtd', label: msg('Mes en curso (MTD)') },
  { value: 'last_month', label: msg('Mes anterior') },
  { value: 'qtd', label: msg('Trimestre en curso (QTD)') },
  { value: 'ytd', label: msg('Este año (YTD)') },
  { value: 'all', label: msg('Todo') },
  { value: 'custom', label: msg('Fechas a elegir…') },
]

const DAY_MS = 86_400_000
const parseIso = (s: string) => new Date(`${s}T00:00:00`)

/** Periodo inmediatamente anterior y de la misma duración (null para "Todo"). */
export function previousRange(p: Preset): { start: string; end: string } | null {
  const cur = presetRange(p)
  if (!cur.start || !cur.end) return null
  const start = parseIso(cur.start)
  const days = Math.round((parseIso(cur.end).getTime() - start.getTime()) / DAY_MS) + 1
  const prevEnd = new Date(start.getTime() - DAY_MS)
  const prevStart = new Date(prevEnd.getTime() - (days - 1) * DAY_MS)
  return { start: isoDate(prevStart), end: isoDate(prevEnd) }
}

/** Variación relativa (cur vs prev) o null si no hay base de comparación. */
export const change = (cur: number, prev: number | null | undefined) =>
  prev == null || prev === 0 ? null : (cur - prev) / Math.abs(prev)

export function presetRange(p: Preset): { start?: string; end?: string } {
  const today = new Date()
  const back = (days: number) => {
    const d = new Date(today)
    d.setDate(d.getDate() - days)
    return isoDate(d)
  }
  switch (p) {
    case '7d':
      return { start: back(6), end: isoDate(today) } // hoy y los 6 días anteriores = 7 días
    case '30d':
      return { start: back(30), end: isoDate(today) }
    case '90d':
      return { start: back(90), end: isoDate(today) }
    case 'mtd':
      return { start: isoDate(new Date(today.getFullYear(), today.getMonth(), 1)), end: isoDate(today) }
    case 'last_month':
      return {
        start: isoDate(new Date(today.getFullYear(), today.getMonth() - 1, 1)),
        end: isoDate(new Date(today.getFullYear(), today.getMonth(), 0)),
      }
    case 'qtd':
      return { start: isoDate(new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1)), end: isoDate(today) }
    case 'ytd':
      return { start: `${today.getFullYear()}-01-01`, end: isoDate(today) }
    default:
      return {} // 'all' no limita fechas; 'custom' lo resuelve el alcance con las fechas elegidas
  }
}
