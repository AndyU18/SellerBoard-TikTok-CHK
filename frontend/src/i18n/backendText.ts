import { getLang, t } from '@/i18n'
import templates from '@/i18n/en-templates'

/**
 * Traduce un texto que el backend ya armó en español (alertas, acciones del Centro, notas del asistente…).
 *
 * El backend escribe frases con un formato fijo y valores incrustados («{{sku}} agotado y se estaba vendiendo»);
 * `en-templates.ts` guarda cada molde con huecos `{{v1}}`, `{{v2}}`… y su versión en inglés. Aquí se reconoce el
 * molde por su forma, se traduce cada valor capturado (puede ser otra frase del backend) y se rearma. Si nada
 * coincide, se prueba por oraciones y, al final, se deja el texto tal cual (nunca se rompe la pantalla).
 */
const HOLE = /\{\{v(\d+)\}\}/g

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

const compiled = Object.entries(templates)
  .map(([esRaw, enRaw]) => {
    // Los espacios de los extremos no cuentan: el backend arma frases pegando trozos (« SKU más afectado: …»).
    const es = esRaw.trim()
    const en = enRaw.trim()
    const order = [...es.matchAll(HOLE)].map((m) => Number(m[1]))
    return {
      en,
      order,
      literal: es.replace(HOLE, '').length,
      re: new RegExp('^' + es.split(/\{\{v\d+\}\}/).map(escapeRe).join('(.*?)') + '$', 's'),
    }
  })
  // Los moldes con más texto fijo van primero: son los más específicos.
  .sort((a, b) => b.literal - a.literal || a.order.length - b.order.length)

const memo = new Map<string, string>()

function translate(text: string, depth: number): string {
  if (!text) return text
  const exact = t(text)
  if (exact !== text) return exact
  const trimmed = text.trim()
  if (trimmed !== text) return text.replace(trimmed, translate(trimmed, depth))
  if (depth > 4) return text

  for (const tpl of compiled) {
    const m = tpl.re.exec(text)
    if (!m) continue
    const values = new Map<number, string>()
    tpl.order.forEach((n, i) => values.set(n, translate(m[i + 1], depth + 1)))
    return tpl.en.replace(HOLE, (_, n) => values.get(Number(n)) ?? '')
  }

  // El punto final no siempre está en el molde: «… tras 14 días.» ≈ «… tras 14 días».
  if (text.endsWith('.')) {
    const body = text.slice(0, -1)
    const out = translate(body, depth + 1)
    if (out !== body) return out + '.'
  }

  // Varias oraciones juntas: «Pasaron… Revisa su estado…».
  const sentences = text.split(/(?<=[.!?])\s+/)
  if (sentences.length > 1) {
    const out = sentences.map((s) => translate(s, depth + 1))
    if (out.some((s, i) => s !== sentences[i])) return out.join(' ')
  }
  // Partes separadas por «; » o « · ».
  for (const sep of ['; ', ' · ']) {
    const parts = text.split(sep)
    if (parts.length > 1) {
      const out = parts.map((s) => translate(s, depth + 1))
      if (out.some((s, i) => s !== parts[i])) return out.join(sep)
    }
  }
  return text
}

/** Texto del backend en el idioma de la interfaz (en español, tal cual). */
export function tb(text: string | null | undefined): string {
  if (!text) return ''
  if (getLang() === 'es') return text
  const hit = memo.get(text)
  if (hit !== undefined) return hit
  const out = translate(text, 0)
  memo.set(text, out)
  return out
}
