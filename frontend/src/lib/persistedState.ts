import { useCallback, useState } from 'react'

/**
 * Estado de navegación que sobrevive a una recarga de la pestaña (por ejemplo al cambiar de idioma) pero no a
 * cerrarla: vive en `sessionStorage`. Siempre se valida contra los valores permitidos, así que un dato viejo o
 * dañado nunca deja la pantalla en un estado imposible.
 */
const PREFIX = 'chk.nav.'

export function loadSession<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const raw = sessionStorage.getItem(PREFIX + key)
    return allowed.includes(raw as T) ? (raw as T) : fallback
  } catch {
    return fallback // sin almacenamiento (modo privado estricto): se usa el valor por defecto
  }
}

export function saveSession(key: string, value: string): void {
  try {
    sessionStorage.setItem(PREFIX + key, value)
  } catch {
    /* sin almacenamiento: la navegación solo vale hasta recargar */
  }
}

/** `useState` cuyo valor se recuerda entre recargas. `allowed` limita lo que se acepta al leer. */
export function usePersistedState<T extends string>(key: string, allowed: readonly T[], fallback: T): [T, (next: T) => void] {
  const [value, setValue] = useState<T>(() => loadSession(key, allowed, fallback))
  const update = useCallback(
    (next: T) => {
      setValue(next)
      saveSession(key, next)
    },
    [key],
  )
  return [value, update]
}
