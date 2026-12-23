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

/**
 * Preferencia de interfaz que sobrevive a cerrar la pestaña (p. ej. el menú lateral contraído): vive en `localStorage`.
 * Un valor ausente o dañado vuelve al `fallback`.
 */
const PREF_PREFIX = 'chk.pref.'

export function loadFlag(key: string, fallback: boolean): boolean {
  try {
    const raw = localStorage.getItem(PREF_PREFIX + key)
    return raw === '1' ? true : raw === '0' ? false : fallback
  } catch {
    return fallback
  }
}

export function saveFlag(key: string, value: boolean): void {
  try {
    localStorage.setItem(PREF_PREFIX + key, value ? '1' : '0')
  } catch {
    /* sin almacenamiento: la preferencia vale solo hasta recargar */
  }
}
