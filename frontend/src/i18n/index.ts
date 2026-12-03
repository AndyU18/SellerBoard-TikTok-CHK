import i18next from 'i18next'

import en from '@/i18n/en'

/**
 * Idiomas de la interfaz. El español es el idioma de origen: el TEXTO en español es la clave, así que una frase que
 * todavía no tenga traducción se ve en español (nunca una clave rara ni un hueco). El inglés vive en `en.ts`.
 *
 *   import { t } from '@/i18n'            t('Resumen ejecutivo')   t('Faltan {{n}} días', { n })
 *   import { msg } from '@/i18n'          msg('Ventas')  // marca un texto de una constante; se traduce al mostrarlo con t(...)
 *
 * Al cambiar de idioma la aplicación se vuelve a montar (ver `main.tsx`), así que `t` puede usarse en cualquier lugar
 * del render sin suscribirse a nada. Las constantes de módulo no se vuelven a evaluar: guardan `msg('…')` y se traducen
 * con `t(...)` donde se dibujan.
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
  return lang
}

document.documentElement.lang = getLang()

/** Traduce una frase en español. En español (o sin traducción) devuelve el mismo texto, con las variables aplicadas. */
export function t(text: string, vars?: Record<string, string | number | null | undefined>): string {
  // Una variable sin valor se muestra vacía (nunca "undefined" en pantalla).
  const clean = vars ? Object.fromEntries(Object.entries(vars).map(([k, v]) => [k, v ?? ''])) : undefined
  return i18next.t(text, { defaultValue: text, ...clean })
}

/** Marca un texto que vive en una constante (menús, etiquetas): no lo traduce, solo lo registra para `t(...)`. */
export const msg = (text: string): string => text
