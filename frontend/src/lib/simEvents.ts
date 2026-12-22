// Eventos propios del simulador (promociones, picos): conversión entre el formulario y el cuerpo de /run, y validación.
// Puro (sin React ni i18n): los textos de los problemas los arma el componente con el código. Importado por
// components/inventory/SimulatorEvents.tsx y pages/InventorySimulator.tsx. Los límites repiten los del backend
// (inventory_simulator_events.py): demanda ×0.1 a ×5, descuento hasta 90 %, nombre hasta 60 letras, 8 eventos.
import { MAX_EVENTS, type SimEventIn } from '@/lib/inventorySimulator'

/** Lo que se captura: el efecto en demanda y el descuento van en %, como el resto del formulario. */
export type EventRow = { name: string; start: string; end: string; lift: string; discount: string }

export const LIFT_PCT_MIN = -90
export const LIFT_PCT_MAX = 400
export const DISCOUNT_PCT_MAX = 90
export const NAME_MAX = 60

export type EventProblem = 'dates' | 'lift' | 'discount' | 'name'

export const emptyEvent = (start = ''): EventRow => ({ name: '', start, end: start, lift: '', discount: '' })

const pct = (s: string): number | null => {
  if (s.trim() === '') return null
  const v = Number(s)
  return Number.isFinite(v) ? v : NaN
}

/** El primer problema de una fila, o null si es válida. Una fila sin fechas aún no cuenta como evento (no es un error). */
export function eventProblem(r: EventRow): EventProblem | null {
  if (!r.start && !r.end) return null
  if (!r.start || !r.end || r.end < r.start) return 'dates'
  if (r.name.length > NAME_MAX) return 'name'
  const lift = pct(r.lift)
  if (lift !== null && !(lift >= LIFT_PCT_MIN && lift <= LIFT_PCT_MAX)) return 'lift'
  const discount = pct(r.discount)
  if (discount !== null && !(discount >= 0 && discount <= DISCOUNT_PCT_MAX)) return 'discount'
  return null
}

/** Las filas válidas con fechas, como las espera el backend (demanda en factor, descuento en fracción). */
export function eventsToBody(rows: EventRow[]): SimEventIn[] {
  return rows
    .filter((r) => r.start && r.end && eventProblem(r) === null)
    .slice(0, MAX_EVENTS)
    .map((r) => {
      const lift = pct(r.lift)
      const discount = pct(r.discount)
      return {
        name: r.name.trim(),
        start: r.start,
        end: r.end,
        ...(lift !== null ? { lift: 1 + lift / 100 } : {}),
        ...(discount !== null ? { discount: discount / 100 } : {}),
      }
    })
}

const round = (v: number, digits = 1) => String(Number(v.toFixed(digits)))

/** Un plan guardado vuelve al formulario. */
export function eventsToRows(events: SimEventIn[] | undefined): EventRow[] {
  return (events ?? []).slice(0, MAX_EVENTS).map((e) => ({
    name: e.name,
    start: e.start,
    end: e.end,
    lift: e.lift != null && e.lift !== 1 ? round((e.lift - 1) * 100) : '',
    discount: e.discount ? round(e.discount * 100) : '',
  }))
}

/** Cuántos días dura el evento (ambos extremos incluidos). */
export function eventDays(r: Pick<EventRow, 'start' | 'end'>): number {
  if (!r.start || !r.end) return 0
  const ms = new Date(`${r.end}T00:00:00Z`).getTime() - new Date(`${r.start}T00:00:00Z`).getTime()
  return Number.isFinite(ms) && ms >= 0 ? Math.round(ms / 86_400_000) + 1 : 0
}
