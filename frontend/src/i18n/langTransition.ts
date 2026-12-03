/**
 * Transición al cambiar de idioma. El cambio recarga la página (las constantes de módulo traducen al cargar), así que
 * para que no parezca un reinicio: se atenúa la pantalla con un velo, se recuerda el scroll, se recarga y, al
 * arrancar, el velo ya está puesto y se desvanece cuando la aplicación pintó. Sin dependencias: se usa antes de React.
 */
const FLAG = 'chk.langSwitch'
const FADE_MS = 180

const MESSAGE: Record<string, string> = { es: 'Cambiando idioma…', en: 'Switching language…' }

function veil(text: string): HTMLDivElement {
  const el = document.createElement('div')
  el.setAttribute('role', 'status')
  el.setAttribute('aria-live', 'polite')
  el.style.cssText =
    'position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;' +
    'background:var(--background,#fff);color:var(--muted-foreground,#64748b);font:500 14px system-ui,sans-serif;' +
    `opacity:0;transition:opacity ${FADE_MS}ms ease`
  el.textContent = text
  return el
}

/** Antes de recargar: muestra el velo, guarda el scroll y llama a `reload` cuando ya se ve. */
export function beginLangTransition(target: string, reload: () => void): void {
  try {
    sessionStorage.setItem(FLAG, JSON.stringify({ y: window.scrollY, lang: target }))
  } catch {
    /* sin almacenamiento: se recarga igual, solo sin recordar el scroll */
  }
  const el = veil(MESSAGE[target] ?? MESSAGE.en)
  document.body.appendChild(el)
  requestAnimationFrame(() => {
    el.style.opacity = '1'
    window.setTimeout(reload, FADE_MS)
  })
}

let pending: HTMLDivElement | null = null

/** Al arrancar: si venimos de un cambio de idioma, pone el velo de inmediato para que no haya parpadeo en blanco. */
export function resumeLangTransition(): void {
  let state: { lang?: string } | null = null
  try {
    state = JSON.parse(sessionStorage.getItem(FLAG) ?? 'null')
  } catch {
    state = null
  }
  if (!state) return
  pending = veil(MESSAGE[state.lang ?? ''] ?? MESSAGE.en)
  pending.style.transition = 'none'
  pending.style.opacity = '1'
  document.body.appendChild(pending)
}

/** Cuando la aplicación ya pintó: devuelve el scroll y desvanece el velo. */
export function finishLangTransition(): void {
  if (!pending) return
  const el = pending
  pending = null
  let y = 0
  try {
    y = Number(JSON.parse(sessionStorage.getItem(FLAG) ?? '{}').y) || 0
    sessionStorage.removeItem(FLAG)
  } catch {
    /* nada que restaurar */
  }
  requestAnimationFrame(() =>
    requestAnimationFrame(() => {
      window.scrollTo(0, y)
      el.style.transition = `opacity ${FADE_MS}ms ease`
      el.style.opacity = '0'
      window.setTimeout(() => el.remove(), FADE_MS + 40)
    }),
  )
}
