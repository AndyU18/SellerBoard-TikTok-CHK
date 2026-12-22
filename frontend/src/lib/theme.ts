// Tema de la aplicación: claro, oscuro o el del sistema. La preferencia se guarda en este navegador y se aplica como la clase `dark`
// en <html> (los estilos `dark:` de Tailwind y las variables de index.css la usan). index.html aplica lo mismo antes de pintar,
// para que no haya un destello claro al recargar. Importado por components/ThemeToggle.tsx y main.tsx.

export type ThemePref = 'light' | 'dark' | 'system'
export const THEME_PREFS: ThemePref[] = ['light', 'dark', 'system']

export const THEME_KEY = 'chk.theme'
const QUERY = '(prefers-color-scheme: dark)'

export function getThemePref(storage: Pick<Storage, 'getItem'> = localStorage): ThemePref {
  try {
    const v = storage.getItem(THEME_KEY)
    return v === 'light' || v === 'dark' || v === 'system' ? v : 'system'
  } catch {
    return 'system'
  }
}

/** El tema que se ve: «system» se resuelve con la preferencia del sistema operativo. */
export function resolveTheme(pref: ThemePref, systemDark: boolean): 'light' | 'dark' {
  return pref === 'system' ? (systemDark ? 'dark' : 'light') : pref
}

const systemPrefersDark = () => typeof window !== 'undefined' && window.matchMedia?.(QUERY).matches === true

export function applyTheme(pref: ThemePref = getThemePref()): 'light' | 'dark' {
  const theme = resolveTheme(pref, systemPrefersDark())
  const root = document.documentElement
  root.classList.toggle('dark', theme === 'dark')
  root.style.colorScheme = theme // barras de desplazamiento y controles nativos acordes al tema
  return theme
}

export function setThemePref(pref: ThemePref): 'light' | 'dark' {
  try {
    localStorage.setItem(THEME_KEY, pref)
  } catch {
    // sin almacenamiento: el cambio vale para esta visita
  }
  return applyTheme(pref)
}

/** Con «sistema», si el sistema cambia de tema (p. ej. al atardecer) la aplicación lo sigue. Devuelve cómo dejar de escuchar. */
export function watchSystemTheme(): () => void {
  const mq = window.matchMedia?.(QUERY)
  if (!mq) return () => {}
  const on = () => {
    if (getThemePref() === 'system') applyTheme('system')
  }
  mq.addEventListener('change', on)
  return () => mq.removeEventListener('change', on)
}
