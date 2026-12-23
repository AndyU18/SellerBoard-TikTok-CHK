// Traspaso de eventos a la pantalla del simulador: la pantalla de promociones reales deja aquí los eventos elegidos y el
// simulador los toma al abrirse. Importado por pages/InventoryPromoEvents.tsx (escribe) y pages/InventorySimulator.tsx (lee).
// Va en sessionStorage (dura lo que la pestaña) y no toca el API. Si el navegador lo bloquea, simplemente no hay traspaso.
// Puro (sin React ni i18n).
import { MAX_EVENTS } from '@/lib/inventorySimulator'
import { eventProblem, type EventRow } from '@/lib/simEvents'

const KEY = 'chk.simulator.queuedEvents'

const text = (v: unknown) => (typeof v === 'string' ? v : '')

/** Lee los eventos en espera, descartando lo que no tenga la forma esperada o no sea válido. */
export function peekQueuedEvents(): EventRow[] {
  try {
    const raw: unknown = JSON.parse(sessionStorage.getItem(KEY) ?? '[]')
    if (!Array.isArray(raw)) return []
    return raw
      .filter((x): x is Record<string, unknown> => typeof x === 'object' && x !== null)
      .map((x) => ({ name: text(x.name), start: text(x.start), end: text(x.end), lift: text(x.lift), discount: text(x.discount) }))
      .filter((r) => r.start && r.end && eventProblem(r) === null)
      .slice(0, MAX_EVENTS)
  } catch {
    return []
  }
}

/** Agrega un evento a los que esperan (sin repetir fechas y nombre) y devuelve cuántos esperan en total. */
export function queueEvent(row: EventRow): number {
  const rows = peekQueuedEvents().filter((r) => !(r.name === row.name && r.start === row.start && r.end === row.end))
  const next = [...rows, row].slice(-MAX_EVENTS)
  try {
    sessionStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    return 0
  }
  return next.length
}

export function clearQueuedEvents(): void {
  try {
    sessionStorage.removeItem(KEY)
  } catch {
    /* sin almacenamiento: nada que limpiar */
  }
}
