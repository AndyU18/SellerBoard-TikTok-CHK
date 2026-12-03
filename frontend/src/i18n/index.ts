import i18next from 'i18next'

import en from '@/i18n/en'
import { beginLangTransition, resumeLangTransition } from '@/i18n/langTransition'

/**
 * Idiomas de la interfaz. El español es el idioma de origen: el TEXTO en español es la clave, así que una frase que
 * todavía no tenga traducción se ve en español (nunca una clave rara ni un hueco). El inglés vive en `en.ts`.
 *
 *   import { t } from '@/i18n'            t('Resumen ejecutivo')   t('Faltan {{n}} días', { n })
 *   import { msg } from '@/i18n'          msg('Ventas')  // marca un texto de una constante; se traduce al mostrarlo con t(...)
 *
 * Al cambiar de idioma la página se recarga (ver `setLang`), así que `t` puede usarse en cualquier lugar, incluso en
 * constantes de módulo: se evalúan una sola vez, ya con el idioma elegido. `msg('…')` sigue sirviendo para marcar un
 * texto que se traduce después con `t(...)` donde se dibuja.
 */
export type Lang = 'es' | 'en'
export const LANGS: { code: Lang; label: string; name: string }[] = [
  { code: 'es', label: 'ES', name: 'Español' },
  { code: 'en', label: 'EN', name: 'English' },
]

const STORAGE_KEY = 'chk.lang'

function stored(): Lang {
  try {
    const v = localStorage.getItem(STORAGE_KEY)
    if (v === 'es' || v === 'en') return v
    // Primera visita: el idioma del navegador si es inglés; si no, español (el idioma de origen).
    return navigator.language?.toLowerCase().startsWith('en') ? 'en' : 'es'
  } catch {
    return 'es' // sin almacenamiento: español
  }
}

void i18next.init({
  lng: stored(),
  fallbackLng: false,
  resources: { en: { translation: en } },
  keySeparator: false, // las claves son frases: pueden llevar puntos
  nsSeparator: false, // ...y dos puntos
  interpolation: { escapeValue: false }, // React ya escapa
  returnEmptyString: false,
  initAsync: false,
})

export const getLang = (): Lang => (i18next.language === 'en' ? 'en' : 'es')
/** Configuración regional para fechas y horas: la del idioma elegido (en inglés siempre en-US). */
export const dl = (es: string): string => (getLang() === 'en' ? 'en-US' : es)

const listeners = new Set<() => void>()
/** Avisa cuando cambia el idioma (para `useSyncExternalStore`): la raíz de la app se vuelve a montar. */
export function subscribeLang(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Cambia el idioma, lo recuerda y actualiza <html lang>. Devuelve el nuevo idioma. */
export function setLang(lang: Lang): Lang {
  void i18next.changeLanguage(lang)
  try {
    localStorage.setItem(STORAGE_KEY, lang)
  } catch {
    /* sin almacenamiento: el idioma vale solo para esta sesión */
  }
  document.documentElement.lang = lang
  listeners.forEach((fn) => fn())
  // Recarga: las constantes de módulo evalúan `t(...)` al cargar, así que solo un arranque nuevo las deja en el idioma elegido.
  // Con un velo que se atenúa y se retira al arrancar, para que no se sienta como un reinicio (ver `langTransition`).
  beginLangTransition(lang, () => window.location.reload())
  return lang
}

document.documentElement.lang = getLang()
resumeLangTransition()

/** Traduce una frase en español. En español (o sin traducción) devuelve el mismo texto, con las variables aplicadas. */
export function t(text: string, vars?: Record<string, string | number | null | undefined>): string {
  // Una variable sin valor se muestra vacía (nunca "undefined" en pantalla).
  const clean = vars ? Object.fromEntries(Object.entries(vars).map(([k, v]) => [k, v ?? ''])) : undefined
  return i18next.t(text, { defaultValue: text, ...clean })
}

/** Marca un texto que vive en una constante (menús, etiquetas): no lo traduce, solo lo registra para `t(...)`. */
export const msg = (text: string): string => text
