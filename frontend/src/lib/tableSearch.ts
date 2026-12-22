// Búsqueda dentro de una tabla: lógica pura (sin React ni DOM) para poder probarla aparte.
// Sintaxis: palabras sueltas (todas deben aparecer), "frase exacta", -excluir, columna:valor y columna:>número (>, >=, <, <=).
// Ignora mayúsculas y acentos. Usada por components/ui/TableToolbar.tsx.

export interface SearchTerm {
  text: string
  negate: boolean
  column: string | null // texto (normalizado) del encabezado al que se limita; null = toda la fila
}

export type CompareOp = '>' | '>=' | '<' | '<='

/** Minúsculas, sin acentos y con espacios colapsados. */
export function normalize(s: string): string {
  return s
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim()
}

/** Parte la consulta en palabras respetando las comillas. */
function tokenize(query: string): string[] {
  const tokens: string[] = []
  const re = /(-?)(?:([^\s"':]+):)?(?:"([^"]*)"|(\S+))/g
  let m: RegExpExecArray | null
  while ((m = re.exec(query)) !== null) {
    const [, neg, col, quoted, bare] = m
    const value = quoted ?? bare ?? ''
    if (value === '') continue
    tokens.push(`${neg}${col ? `${col}:` : ''}${value}`)
  }
  return tokens
}

export function parseQuery(query: string): SearchTerm[] {
  return tokenize(query).map((tok) => {
    let negate = false
    let rest = tok
    if (rest.startsWith('-') && rest.length > 1) {
      negate = true
      rest = rest.slice(1)
    }
    const colon = rest.indexOf(':')
    if (colon > 0 && colon < rest.length - 1) return { negate, column: normalize(rest.slice(0, colon)), text: rest.slice(colon + 1) }
    return { negate, column: null, text: rest }
  })
}

/** "$1,234.50", "12 %", "-3" → número; si no es numérico, null. */
export function parseNumber(s: string): number | null {
  const cleaned = s.replace(/[^\d.,-]/g, '').replace(/,/g, '')
  if (cleaned === '' || cleaned === '-' || cleaned === '.') return null
  const n = Number(cleaned)
  return Number.isFinite(n) ? n : null
}

function compare(cell: string, expr: string): boolean | null {
  const m = /^(>=|<=|>|<)\s*(-?[\d.,]+)$/.exec(expr.trim())
  if (!m) return null
  const limit = parseNumber(m[2])
  const value = parseNumber(cell)
  if (limit === null || value === null) return false
  const op = m[1] as CompareOp
  return op === '>' ? value > limit : op === '>=' ? value >= limit : op === '<' ? value < limit : value <= limit
}

/** Índice del encabezado que corresponde a lo escrito (coincidencia exacta primero, luego por prefijo y por contenido). */
export function columnIndex(headers: string[], name: string): number {
  const norm = headers.map(normalize)
  const exact = norm.indexOf(name)
  if (exact >= 0) return exact
  const starts = norm.findIndex((h) => h.startsWith(name))
  if (starts >= 0) return starts
  return norm.findIndex((h) => h.includes(name))
}

/** ¿La fila cumple todos los términos? Un `columna:` que no existe se busca como texto normal (así "10:30" sigue funcionando). */
export function matchRow(cells: string[], headers: string[], terms: SearchTerm[]): boolean {
  if (terms.length === 0) return true
  const whole = normalize(cells.join(' '))
  return terms.every((term) => {
    let hit: boolean
    const col = term.column !== null ? columnIndex(headers, term.column) : -1
    if (term.column !== null && col >= 0) {
      const cell = cells[col] ?? ''
      const cmp = compare(cell, term.text)
      hit = cmp !== null ? cmp : normalize(cell).includes(normalize(term.text))
    } else {
      const text = term.column !== null ? `${term.column}:${term.text}` : term.text
      hit = whole.includes(normalize(text))
    }
    return term.negate ? !hit : hit
  })
}
