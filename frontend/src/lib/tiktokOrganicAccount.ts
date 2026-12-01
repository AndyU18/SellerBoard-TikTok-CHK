// Cuenta de TikTok orgánico que se está viendo (@creativehomeandkitchen, @victoriacookwareus...).
//
// Es un almacén mínimo fuera de React: `tiktokOrganicData` lo lee en cada petición (no hace falta pasar la
// cuenta pantalla por pantalla) y el hub vuelve a montar la pantalla cuando cambia, así se recargan los datos.
// Vacío = que el servidor elija (la cuenta con más seguidores). Se recuerda en localStorage; si el navegador
// lo bloquea, simplemente no se recuerda.
import { useSyncExternalStore } from 'react'

const STORAGE_KEY = 'chk.tiktokOrganic.account'

function read(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? ''
  } catch {
    return ''
  }
}

let selected = read()
const listeners = new Set<() => void>()

export const selectedOrganicAccount = (): string => selected

export function setSelectedOrganicAccount(account: string): void {
  if (account === selected) return
  selected = account
  try {
    if (account) localStorage.setItem(STORAGE_KEY, account)
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* sin almacenamiento: la elección vale solo para esta sesión */
  }
  listeners.forEach((notify) => notify())
}

const subscribe = (notify: () => void) => {
  listeners.add(notify)
  return () => {
    listeners.delete(notify)
  }
}

export const useSelectedOrganicAccount = (): string => useSyncExternalStore(subscribe, selectedOrganicAccount)
