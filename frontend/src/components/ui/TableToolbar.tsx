// Barra de búsqueda de las tablas: aparece sobre cualquier <Table> con suficientes filas, filtra las filas sin tocar a cada pantalla
// y permite guardar búsquedas con nombre (por usuario y por tabla). La lógica vive en lib/tableSearch.ts y lib/savedTableFilters.ts.
// Renderizada por components/ui/table.tsx; el contexto de pantalla lo provee App.tsx.
import { BookmarkPlus, Search, Trash2, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type RefObject } from 'react'
import { deleteFilter, listFilters, NAME_MAX, saveFilter, type SavedFilter } from '@/lib/savedTableFilters'
import { matchRow, parseQuery } from '@/lib/tableSearch'
import { t } from '@/i18n'

/** Pantalla abierta: separa las búsquedas guardadas de tablas con el mismo título en pantallas distintas. */
export const TablePageContext = createContext('app')

const MIN_ROWS = 10 // con menos filas la barra estorba más de lo que ayuda
const inputCls =
  'border-input bg-background text-foreground placeholder:text-muted-foreground h-7 rounded-md border px-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/50 dark:bg-slate-900'
const btnCls =
  'text-muted-foreground hover:text-foreground hover:bg-muted inline-flex h-7 items-center gap-1 rounded-md px-1.5 text-xs disabled:pointer-events-none disabled:opacity-40'

const clean = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim()

export function TableToolbar({ tableRef }: { tableRef: RefObject<HTMLTableElement | null> }) {
  const page = useContext(TablePageContext)
  const [query, setQuery] = useState('')
  const [counts, setCounts] = useState({ shown: 0, total: 0 })
  const [title, setTitle] = useState('')
  const [saved, setSaved] = useState<SavedFilter[]>([])
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const queryRef = useRef('')
  const frame = useRef(0)

  const tableKey = `${page}:${title || 'tabla'}`

  const apply = useCallback(() => {
    const table = tableRef.current
    if (!table) return
    const headRow = table.tHead?.rows[table.tHead.rows.length - 1]
    const headers = headRow ? [...headRow.cells].map((c) => clean(c.textContent)) : []
    const terms = parseQuery(queryRef.current)
    let shown = 0
    let total = 0
    for (const body of table.tBodies) {
      for (const row of body.rows) {
        const cells = [...row.cells]
        if (cells.length === 1 && cells[0].colSpan > 1) {
          row.hidden = false // fila de «sin datos»: no cuenta
          continue
        }
        total++
        const ok = matchRow(cells.map((c) => clean(c.textContent)), headers, terms)
        row.hidden = !ok
        if (ok) shown++
      }
    }
    setCounts((c) => (c.shown === shown && c.total === total ? c : { shown, total }))
  }, [tableRef])

  // Cuando la pantalla cambia las filas (carga, orden, paginación), se vuelve a filtrar.
  useEffect(() => {
    const table = tableRef.current
    if (!table) return
    setTitle(clean(table.closest('[data-slot=card]')?.querySelector('[data-slot=card-title]')?.textContent))
    const schedule = () => {
      cancelAnimationFrame(frame.current)
      frame.current = requestAnimationFrame(apply)
    }
    const observer = new MutationObserver(schedule)
    observer.observe(table, { childList: true, subtree: true, characterData: true })
    apply()
    return () => {
      observer.disconnect()
      cancelAnimationFrame(frame.current)
    }
  }, [apply, tableRef])

  useEffect(() => {
    queryRef.current = query
    apply()
  }, [query, apply])

  useEffect(() => {
    setSaved(listFilters(tableKey))
  }, [tableKey])

  if (counts.total < MIN_ROWS && query === '') return null

  const current = saved.find((f) => f.query === query.trim())
  const commit = () => {
    setSaved(saveFilter(tableKey, name, query))
    setNaming(false)
    setName('')
  }

  return (
    <div role="search" className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
      <div className="relative">
        <Search aria-hidden className="text-muted-foreground pointer-events-none absolute top-1.5 left-2 size-3.5" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && setQuery('')}
          aria-label={t('Buscar en la tabla')}
          placeholder={t('Buscar en la tabla…')}
          title={t('Palabras sueltas (todas deben aparecer), "frase exacta", -excluir, columna:valor o columna:>100. No distingue mayúsculas ni acentos.')}
          className={`${inputCls} w-56 pl-7`}
        />
      </div>
      {query !== '' && (
        <>
          <span className="text-muted-foreground text-xs tabular-nums" aria-live="polite">
            {t('{{shown}} de {{total}} filas', { shown: counts.shown, total: counts.total })}
          </span>
          <button type="button" className={btnCls} onClick={() => setQuery('')} aria-label={t('Limpiar búsqueda')}>
            <X className="size-3.5" />
          </button>
        </>
      )}

      {saved.length > 0 && (
        <select
          aria-label={t('Búsquedas guardadas')}
          value={current?.name ?? ''}
          onChange={(e) => setQuery(saved.find((f) => f.name === e.target.value)?.query ?? '')}
          className={`${inputCls} max-w-48`}
        >
          <option value="">{t('Búsquedas guardadas')}</option>
          {saved.map((f) => (
            <option key={f.name} value={f.name}>
              {f.name}
            </option>
          ))}
        </select>
      )}

      {naming ? (
        <span className="flex items-center gap-1">
          <input
            autoFocus
            value={name}
            maxLength={NAME_MAX}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') commit()
              if (e.key === 'Escape') setNaming(false)
            }}
            aria-label={t('Nombre de la búsqueda')}
            placeholder={t('Nombre de la búsqueda')}
            className={`${inputCls} w-40`}
          />
          <button type="button" className={btnCls} disabled={!name.trim()} onClick={commit}>
            {t('Guardar')}
          </button>
          <button type="button" className={btnCls} onClick={() => setNaming(false)}>
            {t('Cancelar')}
          </button>
        </span>
      ) : (
        <button type="button" className={btnCls} disabled={query.trim() === '' || !!current} onClick={() => setNaming(true)}>
          <BookmarkPlus className="size-3.5" />
          {t('Guardar búsqueda')}
        </button>
      )}
      {current && (
        <button type="button" className={btnCls} onClick={() => setSaved(deleteFilter(tableKey, current.name))}>
          <Trash2 className="size-3.5" />
          {t('Eliminar «{{name}}»', { name: current.name })}
        </button>
      )}
    </div>
  )
}
