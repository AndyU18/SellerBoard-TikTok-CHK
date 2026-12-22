// Lo que el simulador de inventario recuerda entre visitas (localStorage): el último producto, si se usa el asistente y los
// costos de llegada (flete, arancel, costo fijo y almacenaje), que se repiten de un producto a otro. NO se recuerda lo
// calibrado (precio, costo, anuncios...): eso se recalcula con el historial de cada producto. Importado por pages/InventorySimulator.
// Si el navegador bloquea el almacenamiento, simplemente no se recuerda.

const STORAGE_KEY = 'chk.inventorySimulator.last'

export interface RememberedLanded {
  freight: string
  duty: string
  lotFixed: string
  storage: string
}

export interface RememberedSimulator {
  sku?: string
  wizard?: boolean
  landed?: Partial<RememberedLanded>
}

const text = (v: unknown): string | undefined => (typeof v === 'string' ? v : undefined)

/** Lee lo guardado, descartando todo lo que no tenga el tipo esperado (el almacenamiento puede venir de otra versión). */
export function readRemembered(): RememberedSimulator {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    if (typeof raw !== 'object' || raw === null) return {}
    const r = raw as Record<string, unknown>
    const landed = typeof r.landed === 'object' && r.landed !== null ? (r.landed as Record<string, unknown>) : {}
    return {
      sku: text(r.sku),
      wizard: typeof r.wizard === 'boolean' ? r.wizard : undefined,
      landed: { freight: text(landed.freight), duty: text(landed.duty), lotFixed: text(landed.lotFixed), storage: text(landed.storage) },
    }
  } catch {
    return {}
  }
}

export function writeRemembered(value: RememberedSimulator): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(value))
  } catch {
    /* sin almacenamiento: vale solo para esta sesión */
  }
}
