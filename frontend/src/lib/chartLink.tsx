import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'

import { useScope } from '@/lib/scope'

/**
 * Interacción compartida entre gráficas:
 *  - un clic RESALTA (cross-highlight): lo demás se atenúa pero no cambia de escala ni desaparece;
 *  - doble clic FILTRA toda la pantalla (cross-filter): pasa a la barra global como píldora y afecta a todo.
 * Las dimensiones son la familia de producto y el SKU.
 */
export type LinkDim = 'family' | 'sku'
export interface Selection {
  dim: LinkDim
  value: string
}
/** Lo que una gráfica sabe de cada elemento que dibuja (barra, rebanada, punto). */
export interface LinkItem {
  sku?: string
  family?: string
}

const FAMILY_KEY: Record<string, 'victoria' | 'navidad'> = { 'Victoria Cast Iron': 'victoria', 'Navidad (XMAS)': 'navidad' }

interface LinkContext {
  selection: Selection | null
  /** Resalta (o quita el resalte si ya estaba elegido). */
  toggle: (sel: Selection) => void
  clear: () => void
  /** ¿El elemento queda atenuado por el resalte actual? */
  isDimmed: (item: LinkItem) => boolean
  /** ¿El elemento es el resaltado? */
  isSelected: (item: LinkItem) => boolean
  /** Filtro duro en la barra global. Devuelve false si esa familia no se puede filtrar (p. ej. «Otros»). */
  filter: (sel: Selection) => boolean
}

const Ctx = createContext<LinkContext | null>(null)

export function ChartLinkProvider({ children }: { children: ReactNode }) {
  const scope = useScope()
  const [selection, setSelection] = useState<Selection | null>(null)

  const toggle = useCallback((sel: Selection) => {
    setSelection((cur) => (cur && cur.dim === sel.dim && cur.value === sel.value ? null : sel))
  }, [])
  const clear = useCallback(() => setSelection(null), [])

  const filter = useCallback(
    (sel: Selection) => {
      if (sel.dim === 'sku') scope.update({ skus: [sel.value] })
      else {
        const key = FAMILY_KEY[sel.value]
        if (!key) return false
        scope.update({ family: key, skus: [] })
      }
      setSelection(null)
      return true
    },
    [scope],
  )

  const value = useMemo<LinkContext>(() => {
    const matches = (item: LinkItem) =>
      !selection || (selection.dim === 'family' ? item.family === selection.value : item.sku === selection.value)
    return { selection, toggle, clear, filter, isDimmed: (item) => !matches(item), isSelected: (item) => !!selection && matches(item) }
  }, [selection, toggle, clear, filter])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useChartLink(): LinkContext {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useChartLink debe usarse dentro de ChartLinkProvider')
  return ctx
}

/** Todo lo que necesita una gráfica para participar: opacidad por elemento y un manejador clic / doble clic. */
export function useLinked() {
  const link = useChartLink()
  const intent = useClickIntent()
  return {
    selection: link.selection,
    opacity: (item: LinkItem) => (link.isDimmed(item) ? 0.25 : 1),
    selected: link.isSelected,
    /** Un clic resalta; doble clic filtra la pantalla (si la familia no se puede filtrar, solo resalta). */
    click: (sel: Selection) =>
      intent(
        `${sel.dim}:${sel.value}`,
        () => link.toggle(sel),
        () => {
          if (!link.filter(sel)) link.toggle(sel)
        },
      ),
  }
}

/**
 * Distingue clic de doble clic sin disparar el clic dos veces. Devuelve `handle(key, onSingle, onDouble)`:
 * el primer clic sobre `key` espera `delay` ms; si llega un segundo sobre la misma `key`, solo corre `onDouble`.
 * Un solo manejador sirve para todos los elementos de una gráfica (cada uno con su clave).
 */
export function useClickIntent(delay = 240): (key: string, onSingle: () => void, onDouble: () => void) => void {
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>())
  return useCallback(
    (key, onSingle, onDouble) => {
      const pending = timers.current.get(key)
      if (pending) {
        clearTimeout(pending)
        timers.current.delete(key)
        onDouble()
        return
      }
      timers.current.set(
        key,
        setTimeout(() => {
          timers.current.delete(key)
          onSingle()
        }, delay),
      )
    },
    [delay],
  )
}
