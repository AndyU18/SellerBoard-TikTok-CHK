// Búsquedas guardadas de las tablas, por usuario y por tabla. Se guardan en este navegador (localStorage), separadas por el
// usuario que inició sesión: dos personas que comparten el equipo no ven las búsquedas de la otra. Sin API ni migración.
// Importado por components/ui/TableToolbar.tsx; el dueño lo fija App.tsx con setFilterOwner.

export interface SavedFilter {
  name: string
  query: string
}

export const MAX_SAVED_PER_TABLE = 20
export const NAME_MAX = 40

const STORAGE_KEY = 'chk.tableFilters.v1'

type Store = Record<string, Record<string, SavedFilter[]>> // usuario → tabla → búsquedas

let owner = 'anon'

export function setFilterOwner(id: string | null | undefined) {
  owner = id || 'anon'
}

function read(storage: Pick<Storage, 'getItem'>): Store {
  try {
    const raw: unknown = JSON.parse(storage.getItem(STORAGE_KEY) ?? '{}')
    return raw && typeof raw === 'object' ? (raw as Store) : {}
  } catch {
    return {}
  }
}

function write(storage: Pick<Storage, 'setItem'>, store: Store) {
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(store))
  } catch {
    // almacenamiento lleno o bloqueado: la búsqueda sigue funcionando, solo no se recuerda
  }
}

const valid = (f: unknown): f is SavedFilter =>
  typeof f === 'object' && f !== null && typeof (f as SavedFilter).name === 'string' && typeof (f as SavedFilter).query === 'string'

export function listFilters(tableKey: string, storage: Pick<Storage, 'getItem'> = localStorage): SavedFilter[] {
  const list = read(storage)[owner]?.[tableKey]
  return Array.isArray(list) ? list.filter(valid) : []
}

/** Guarda (o reemplaza si ya hay una con ese nombre) y devuelve la lista nueva. Nombre y búsqueda vacíos no se guardan. */
export function saveFilter(
  tableKey: string,
  name: string,
  query: string,
  storage: Pick<Storage, 'getItem' | 'setItem'> = localStorage,
): SavedFilter[] {
  const cleanName = name.trim().slice(0, NAME_MAX)
  const cleanQuery = query.trim()
  const current = listFilters(tableKey, storage)
  if (!cleanName || !cleanQuery) return current
  const same = (f: SavedFilter) => f.name.toLowerCase() === cleanName.toLowerCase()
  const next = [...current.filter((f) => !same(f)), { name: cleanName, query: cleanQuery }].slice(-MAX_SAVED_PER_TABLE)
  const store = read(storage)
  store[owner] = { ...store[owner], [tableKey]: next }
  write(storage, store)
  return next
}

export function deleteFilter(tableKey: string, name: string, storage: Pick<Storage, 'getItem' | 'setItem'> = localStorage): SavedFilter[] {
  const next = listFilters(tableKey, storage).filter((f) => f.name !== name)
  const store = read(storage)
  store[owner] = { ...store[owner], [tableKey]: next }
  write(storage, store)
  return next
}
