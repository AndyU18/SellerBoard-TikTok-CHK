#!/usr/bin/env node
/**
 * Herramientas de traducción de la interfaz (ver src/i18n/index.ts).
 *
 *   node scripts/i18n.mjs check [--strict]       frases usadas en el código que faltan en src/i18n/en*.ts, y entradas que sobran
 *   node scripts/i18n.mjs rename-t <rutas> [--write]
 *                                                renombra las variables locales llamadas `t` (taparían a la función de traducción),
 *                                                usando el análisis de ámbito de Babel: no toca otras `t` ni textos
 *   node scripts/i18n.mjs wrap <rutas> [--write] envuelve en t('…') / msg('…') los textos de la interfaz:
 *                                                  · texto que es lo único de una etiqueta JSX, y texto mezclado con {expresiones}
 *                                                    (se vuelve «Total: {{n}}» con sus variables)
 *                                                  · atributos de texto (title, placeholder, aria-label…) y plantillas con ${…}
 *                                                  · cadenas de propiedades de texto (label, title, header…) y de condicionales dentro de JSX
 *                                                  · expresiones {x.label}, {x.title}… (se traducen al dibujarlas)
 *                                                Lo que mezcla texto con OTRAS etiquetas (<strong>…</strong>) se lista como MANUAL.
 *                                                Sin --write solo muestra qué haría.
 *
 * Edita el texto por posición con @babel/parser (no reformatea el archivo). Dentro de funciones usa t(...); en constantes
 * de módulo usa msg(...), que solo marca la frase: se traduce cuando se dibuja (por eso las expresiones {x.label}).
 */
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'

import { parse } from '@babel/parser'
import traverseModule from '@babel/traverse'

const traverse = traverseModule.default ?? traverseModule
const ROOT = resolve(import.meta.dirname, '..')
const SRC = join(ROOT, 'src')
const TEXT_ATTRS = new Set(['title', 'placeholder', 'aria-label', 'alt', 'label', 'subtitle', 'description', 'why', 'note', 'confirmLabel', 'hint', 'emptyText'])
const TEXT_KEYS = new Set(['label', 'title', 'header', 'subtitle', 'description', 'hint', 'note', 'text', 'message', 'why', 'empty', 'placeholder', 'tooltip', 'caption', 'help', 'confirmLabel'])
const RENDER_PROPS = new Set(['label', 'title', 'header', 'subtitle', 'description', 'hint', 'note', 'text', 'message'])

const SHADOW = /\b(?:const|let|var)\s+t\b|\(\s*t\s*[,):]|[(,]\s*t\s*=>|\bt\s*=>|\bfunction\s+t\b|\{\s*t\s*[,}]/
/** ¿El archivo declara una variable propia llamada t? (las líneas import no cuentan: ahí t es la función de traducción) */
const shadowsT = (code) => SHADOW.test(code.replace(/^import .*$/gm, '').replace(/^import {[^}]*} from .*$/gm, ''))

function files(path) {
  const abs = resolve(path)
  if (statSync(abs).isFile()) return /\.(tsx?|jsx?)$/.test(abs) ? [abs] : []
  return readdirSync(abs, { withFileTypes: true }).flatMap((e) => (e.name === 'node_modules' ? [] : files(join(abs, e.name))))
}

const ast = (code) => parse(code, { sourceType: 'module', plugins: ['typescript', 'jsx'], errorRecovery: true })

/** Recorre el árbol llamando a `visit(node, ancestors)`. Si `visit` devuelve false no baja a los hijos. */
function walk(node, visit, ancestors = []) {
  if (!node || typeof node.type !== 'string') return
  if (visit(node, ancestors) === false) return
  const next = [...ancestors, node]
  for (const key of Object.keys(node)) {
    if (key === 'loc' || key === 'leadingComments' || key === 'trailingComments') continue
    const v = node[key]
    if (Array.isArray(v)) v.forEach((c) => walk(c, visit, next))
    else if (v && typeof v.type === 'string') walk(v, visit, next)
  }
}

const hasLetters = (s) => /\p{L}/u.test(s)
/** `--deep`: además de los contextos de texto conocidos, envuelve cualquier literal con aspecto de español. */
const DEEP = process.argv.includes('--deep') || process.argv.includes('--words')
const WORDS_MODE = process.argv.includes('--words')
const EXTRA_WORDS = new Set(['Aceptan chats','No aceptan chats','Actualizar vista previa','Generar vista previa','Verde','Amarillo','Rojo','Ausente','Bajo ajuste','Buscar hashtag','Claves configuradas','Faltan claves','Colaboraciones abiertas','Colaboraciones dirigidas','Concedido','No concedido','Confirmar y enviar a TikTok','Correccion promedio','Ordenes enviadas','Cuenta nueva','Cuenta y dinero','Cuenta','Descargado','Descargar PDF','Devoluciones y cancelaciones','Enlace compartido','Esperando contenido','Estado inventario','Exitosa','Imagen','Inactiva','Llega si pides hoy','Manual','Marcar como hecha','No puedes desactivarte a ti mismo','No surtible','No surtida','Opcional','Recomendado','Suscrito','Periodo actual','Periodo anterior','Puede modificar','Reemplazo completo','Responde','Resta','Utilidad generada','Varios canales','Ver WFS','Ver calidad','Ver cargas','Ver pagos','Ver paquetes','canal y producto','ajustes','alertas','canales','colaboraciones','contenido','conversaciones','cupones','destinatarios','elementos','embudo','gasto total','horas','lunes','martes','jueves','viernes','muestras','perdido','productos','puntos','retirado','transmisiones','videos','vistas medias','paquetes','Productos','Paquetes','Devoluciones','Órdenes','Activas','Actuar','Afinidad','Demanda','Disponibilidad','Cancelada','Cancelado','Cerrada','Cocina','Completa','Completada','Completado','Costos','Despublicado','Devuelto','Dirigidas','Dom','Domingo','Durante','Empaque','Entregada','Entregado','Enviada','Hogar','Inactivo','Jue','Jueves','Lun','Lunes','Mar','Martes','Mensual','Otros','Propuesto','Prueba','Queja','Rechazada','Referencia','Retirada','Sistema','Vencida','Vie','Viernes','Vigilar','Mié','Sáb'])
let DICT_KEYS = null
const knownPhrase = (k) => WORDS_MODE && ((DICT_KEYS ??= translatedKeys()).has(k) || EXTRA_WORDS.has(k))
const ES_ACCENT = /[áéíóúñ¿¡ÁÉÍÓÚÑ]/
const ES_WORDS = /\b(de|del|la|las|los|el|en|con|sin|por|para|que|una|un|al|se|su|sus|más|menos|ventas|días|pedidos|órdenes|orden|productos|cobrado|todas|todos|solo|hay|datos|desde|hasta|entre|este|esta|estos|estas|envío|costo|precio)\b/i
const DEEP_SKIP_CALLS = /^(log|warn|error|info|debug|includes|startsWith|endsWith|indexOf|test|match|split|replace|replaceAll|localeCompare|require|querySelector|getItem|setItem|removeItem|addEventListener|createElement|toLocaleString|toLocaleDateString|format|Intl)$/
const DEEP_SKIP_ATTRS = new Set(['className', 'href', 'to', 'key', 'id', 'name', 'type', 'value', 'htmlFor', 'style', 'd', 'fill', 'stroke', 'data-testid', 'role', 'variant', 'size', 'tone', 'csv', 'filename', 'dataKey', 'stroke', 'fill'])
const squash = (s) => s.replace(/\s+/g, ' ').trim()
const literal = (s) => `'${s.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n')}'`
/** Lo que no hace falta traducir: siglas, códigos y símbolos sueltos. */
const skipText = (s) => !hasLetters(s) || /^[A-Z0-9_./:+\-\s]{1,8}$/.test(s)
/** ¿Parece texto para personas y no un identificador o una clase CSS? */
const displayLike = (s) => {
  const v = squash(s)
  if ((v.match(/\p{L}/gu) ?? []).length < 2) return false
  if (/^[\w.\-:/#%@[\]]+$/.test(v)) return /^[A-ZÁÉÍÓÚÑ]/.test(v) && !/[_./:#@[\]]/.test(v) // «Ventas» sí; 'text-red-700', 'day', 'a/b' no
  return !v.split(' ').every((tok) => /^[\w:\-/[\]%.#]+$/.test(tok) && /[-:[\]]/.test(tok)) // «text-sm font-medium» no
}

// ---------------------------------------------------------------------------------------- check
function usedKeys() {
  const used = new Map() // frase -> archivos
  for (const f of files(SRC)) {
    if (/[\\/]i18n[\\/]en[^\\/]*\.ts$/.test(f)) continue
    const code = readFileSync(f, 'utf8')
    if (!/\b(t|msg)\(/.test(code)) continue
    walk(ast(code).program, (n) => {
      if (n.type !== 'CallExpression' || n.callee.type !== 'Identifier' || !['t', 'msg'].includes(n.callee.name)) return
      // La frase puede ir directa o en las dos ramas de un condicional: t(ok ? 'a' : 'b').
      const texts = (arg) =>
        arg?.type === 'StringLiteral' ? [arg.value]
        : arg?.type === 'TemplateLiteral' && arg.expressions.length === 0 ? [arg.quasis[0].value.cooked]
        : arg?.type === 'ConditionalExpression' ? [...texts(arg.consequent), ...texts(arg.alternate)]
        : []
      for (const text of texts(n.arguments[0])) used.set(text, [...(used.get(text) ?? []), relative(ROOT, f)])
    })
  }
  return used
}

function translatedKeys() {
  const keys = new Set()
  // en-templates.ts (moldes del backend para tb()) no es parte del diccionario de t(): no cuenta como «sobran».
  for (const f of readdirSync(join(SRC, 'i18n')).filter((n) => /^en[^.]*\.ts$/.test(n) && n !== 'en-templates.ts')) {
    walk(ast(readFileSync(join(SRC, 'i18n', f), 'utf8')).program, (n) => {
      if (n.type === 'ObjectProperty') keys.add(n.key.type === 'StringLiteral' ? n.key.value : n.key.name)
    })
  }
  return keys
}

/** Claves de en-backend.ts: textos que llegan escritos desde el API y se traducen al dibujarlos, sin t('…') literal. */
function backendOnlyKeys() {
  const keys = new Set()
  walk(ast(readFileSync(join(SRC, 'i18n', 'en-backend.ts'), 'utf8')).program, (n) => {
    if (n.type === 'ObjectProperty') keys.add(n.key.type === 'StringLiteral' ? n.key.value : n.key.name)
  })
  return keys
}

function check(strict) {
  const used = usedKeys()
  const have = translatedKeys()
  const missing = [...used.keys()].filter((k) => !have.has(k) && hasLetters(k) && !skipText(k))
  const backendKeys = backendOnlyKeys()
  const unused = [...have].filter((k) => !used.has(k) && !backendKeys.has(k))
  console.log(`Frases en el código: ${used.size} · traducidas: ${have.size} · faltan: ${missing.length} · sobran: ${unused.length}`)
  for (const k of missing) console.log(`  FALTA  ${JSON.stringify(k)}   (${[...new Set(used.get(k))].slice(0, 2).join(', ')})`)
  for (const k of unused) console.log(`  SOBRA  ${JSON.stringify(k)}`)
  if (strict && missing.length) process.exit(1)
}

// ---------------------------------------------------------------------------------------- rename-t
function renameT(file, write) {
  const code = readFileSync(file, 'utf8')
  const tree = ast(code)
  const spans = new Map() // start -> { start, end, text }
  const pending = []
  const taken = (name) => new RegExp(`\\b${name}\\b`).test(code)
  const fresh = ['tt', 'tx', 'tv', 'tq'].find((n) => !taken(n)) ?? 'tzz'
  const seen = new Set()
  traverse(tree, {
    Scopable(path) {
      const b = path.scope.bindings.t
      if (!b || seen.has(b)) return
      seen.add(b)
      if (b.constantViolations.length) {
        pending.push('reasigna `t`: hazlo a mano')
        return
      }
      const nodes = [b.identifier, ...b.referencePaths.map((p) => p.node)]
      for (const node of nodes) {
        const shorthand = path.scope.getBinding('t') && /* destructuración o propiedad abreviada */ node.loc && false
        void shorthand
        spans.set(node.start, { start: node.start, end: node.start + 1, text: fresh })
      }
      // `{ t }` abreviado (patrón u objeto): conservar el nombre de la propiedad -> `{ t: fresh }`
      path.traverse({
        ObjectProperty(p) {
          if (p.node.shorthand && p.node.value?.name === 't' && spans.has(p.node.value.start)) spans.set(p.node.value.start, { start: p.node.value.start, end: p.node.value.start + 1, text: `t: ${fresh}` })
        },
      })
    },
  })
  if (!spans.size) return { file, count: 0, pending }
  let out = code
  for (const s of [...spans.values()].sort((a, b) => b.start - a.start)) out = out.slice(0, s.start) + s.text + out.slice(s.end)
  if (write) writeFileSync(file, out)
  return { file, count: spans.size, pending, name: fresh }
}

// ---------------------------------------------------------------------------------------- wrap
/** Limpieza de espacios de JSX (la misma regla que aplica React al compilar el texto de una etiqueta). */
function cleanJsxText(raw) {
  const lines = raw.split(/\r\n|\n|\r/)
  let last = 0
  lines.forEach((l, i) => {
    if (/[^ \t]/.test(l)) last = i
  })
  let out = ''
  lines.forEach((line, i) => {
    let s = line.replace(/\t/g, ' ')
    if (i !== 0) s = s.replace(/^ +/, '')
    if (i !== lines.length - 1) s = s.replace(/ +$/, '')
    if (s) out += i === last ? s : `${s} `
  })
  return out
}

const containsJsx = (node) => {
  let found = false
  walk(node, (n) => {
    if (n.type === 'JSXElement' || n.type === 'JSXFragment') found = true
    return !found
  })
  return found
}

/** Nombre de variable para un marcador {{nombre}} a partir de la expresión. */
function varName(expr, used) {
  let base = 'v'
  const e = expr.type === 'TSNonNullExpression' || expr.type === 'TSAsExpression' ? expr.expression : expr
  if (e.type === 'Identifier') base = e.name
  else if (e.type === 'MemberExpression' && !e.computed && e.property.type === 'Identifier') base = e.property.name
  else if (e.type === 'CallExpression' && e.callee.type === 'Identifier') base = e.callee.name
  else if (e.type === 'CallExpression' && e.callee.type === 'MemberExpression' && e.callee.property.type === 'Identifier') base = e.callee.property.name
  base = base.replace(/[^A-Za-z0-9_]/g, '') || 'v'
  let name = base
  for (let i = 2; used.has(name); i++) name = `${base}${i}`
  used.add(name)
  return name
}

/** Construye { key, vars } desde piezas [{ text } | { expr }]; vars es el texto del objeto de variables. */
function fromParts(parts, code) {
  const used = new Set()
  let key = ''
  const vars = []
  for (const p of parts) {
    if (p.text != null) key += p.text
    else {
      const name = varName(p.expr, used)
      key += `{{${name}}}`
      vars.push(name === code.slice(p.expr.start, p.expr.end) ? name : `${name}: ${code.slice(p.expr.start, p.expr.end)}`)
    }
  }
  return { key, vars }
}

const callText = (fn, key, vars) => `${fn}(${literal(key)}${vars.length ? `, { ${vars.join(', ')} }` : ''})`

function wrapFile(file, write) {
  const code = readFileSync(file, 'utf8')
  if (shadowsT(code)) {
    return { file, skipped: 'ya usa un identificador `t` (usa rename-t)', edits: [], manual: [], keys: [], consts: [] }
  }
  const tree = ast(code)
  const edits = []
  const manual = []
  const keys = []
  const consts = []
  let usesMsg = false
  const covered = (start, end) => edits.some((e) => start >= e.start && end <= e.end)
  const add = (start, end, text, key) => {
    if (covered(start, end)) return false
    for (let i = edits.length - 1; i >= 0; i--) if (edits[i].start >= start && edits[i].end <= end) edits.splice(i, 1)
    edits.push({ start, end, text })
    if (key) keys.push(key)
    return true
  }
  const inFunction = (anc) => anc.some((a) => /Function|ClassMethod/.test(a.type))

  /** Literales que el recorrido normal no ve (valores dentro de condicionales, argumentos, retornos…). */
  const deepLiteral = (n, anc, parent) => {
    if (!parent || /[\\/]components[\\/]ui[\\/]/.test(file)) return
    const callee = (c) => (c.type === 'Identifier' ? c.name : c.type === 'MemberExpression' && c.property.type === 'Identifier' ? c.property.name : '')
    if (parent.type === 'CallExpression') {
      const name = callee(parent.callee)
      if ((name === 't' || name === 'msg') && parent.arguments[0] === n) return
      if (DEEP_SKIP_CALLS.test(name)) return
    }
    if (parent.type === 'NewExpression' && n.type === 'StringLiteral' && /debe usarse/.test(n.value)) return
    if (parent.type === 'ObjectProperty' && parent.key === n) return
    if (['ImportDeclaration', 'ExportAllDeclaration', 'ExportNamedDeclaration', 'TSLiteralType', 'TSEnumMember', 'SwitchCase', 'TaggedTemplateExpression', 'TSImportType'].includes(parent.type)) return
    if (parent.type === 'BinaryExpression' && /^[=!]==?$/.test(parent.operator)) return
    if (parent.type === 'JSXAttribute' && DEEP_SKIP_ATTRS.has(parent.name.name)) return
    // arreglos de encabezados de CSV
    if (anc.some((a) => a.type === 'CallExpression' && /csv/i.test(callee(a.callee)))) return

    let key
    let vars = []
    if (n.type === 'StringLiteral') key = squash(n.value)
    else {
      const parts = []
      n.quasis.forEach((q, i) => {
        parts.push({ text: q.value.cooked })
        if (n.expressions[i]) parts.push({ expr: n.expressions[i] })
      })
      ;({ key, vars } = fromParts(parts, code))
    }
    const bare = key.replace(/\{\{\w+\}\}/g, '')
    const known = n.type === 'StringLiteral' && knownPhrase(key)
    if (!known && !(ES_ACCENT.test(bare) || (ES_WORDS.test(bare) && bare.trim().split(/\s+/).length >= 2))) return
    if (!known && !displayLike(bare) && !ES_ACCENT.test(bare)) return
    if (known && parent.type === 'MemberExpression') return
    if (known && parent.type === 'ObjectProperty' && !parent.computed && ['method', 'id', 'key', 'type', 'variant', 'tone', 'kind', 'format', 'currency'].includes(parent.key.name ?? parent.key.value)) return
    if (skipText(bare.trim())) return
    const call = callText('t', key, vars)
    const text = parent.type === 'JSXAttribute' ? `{${call}}` : call
    add(n.start, n.end, text, key)
  }

  walk(tree.program, (n, anc) => {
    const parent = anc[anc.length - 1]

    // ---- modo profundo: cualquier literal con aspecto de español fuera de t()/msg()
    if (DEEP && (n.type === 'StringLiteral' || n.type === 'TemplateLiteral')) deepLiteral(n, anc, parent)

    // ---- texto dentro de una etiqueta
    if ((n.type === 'JSXElement' || n.type === 'JSXFragment') && n.children?.length) {
      const real = n.children.filter((c) => !(c.type === 'JSXText' && !squash(c.value)))
      const texts = real.filter((c) => c.type === 'JSXText' && hasLetters(squash(c.value)) && !skipText(squash(c.value)))
      if (!texts.length) return
      const hasElement = real.some((c) => c.type === 'JSXElement' || c.type === 'JSXFragment' || (c.type === 'JSXExpressionContainer' && containsJsx(c.expression)))
      if (hasElement) {
        for (const c of texts) manual.push(squash(c.value))
        return
      }
      if (real.length === 1) {
        const c = real[0]
        const lead = c.value.match(/^\s*/)[0]
        const trail = c.value.match(/\s*$/)[0]
        add(c.start, c.end, `${lead}{${callText('t', squash(c.value), [])}}${trail}`, squash(c.value))
        return false
      }
      // texto mezclado con {expresiones}: una sola frase con marcadores
      const parts = []
      for (const c of real) {
        if (c.type === 'JSXText') parts.push({ text: cleanJsxText(c.value) })
        else if (c.expression.type === 'StringLiteral') parts.push({ text: c.expression.value })
        else if (c.expression.type === 'JSXEmptyExpression') continue
        else parts.push({ expr: c.expression })
      }
      const { key, vars } = fromParts(parts, code)
      if (!hasLetters(key.replace(/\{\{\w+\}\}/g, '')) || skipText(squash(key))) return
      add(real[0].start, real[real.length - 1].end, `{${callText('t', key, vars)}}`, key)
      return false
    }

    // ---- atributos de texto: "..." o {`...${x}...`} o {cond ? 'a' : 'b'}
    if (n.type === 'JSXAttribute' && n.name.type === 'JSXIdentifier' && TEXT_ATTRS.has(n.name.name) && n.value) {
      if (n.value.type === 'StringLiteral') {
        const key = squash(n.value.value)
        if (!skipText(key)) add(n.value.start, n.value.end, `{${callText('t', key, [])}}`, key)
      } else if (n.value.type === 'JSXExpressionContainer' && n.value.expression.type === 'TemplateLiteral') {
        const tl = n.value.expression
        const parts = []
        tl.quasis.forEach((q, i) => {
          parts.push({ text: q.value.cooked })
          if (tl.expressions[i]) parts.push({ expr: tl.expressions[i] })
        })
        const { key, vars } = fromParts(parts, code)
        if ((key.replace(/\{\{\w+\}\}/g, '').match(/\p{L}{3,}/u) ?? []).length) add(n.value.expression.start, n.value.expression.end, callText('t', key, vars), key)
      }
      return
    }

    // ---- condicionales y «&&» como hijos de una etiqueta: {cond ? 'a' : 'b'}
    if (n.type === 'JSXExpressionContainer' && (parent?.type === 'JSXElement' || parent?.type === 'JSXFragment')) {
      const e = n.expression
      const wrapLit = (lit) => {
        const key = squash(lit.value)
        if (displayLike(key)) add(lit.start, lit.end, callText('t', key, []), key)
      }
      if (e.type === 'ConditionalExpression') {
        for (const b of [e.consequent, e.alternate]) if (b.type === 'StringLiteral') wrapLit(b)
      } else if (e.type === 'LogicalExpression' && e.right.type === 'StringLiteral') wrapLit(e.right)
      else if (e.type === 'TemplateLiteral' && e.expressions.length) {
        const parts = []
        e.quasis.forEach((q, i) => {
          parts.push({ text: q.value.cooked })
          if (e.expressions[i]) parts.push({ expr: e.expressions[i] })
        })
        const { key, vars } = fromParts(parts, code)
        if ((key.replace(/\{\{\w+\}\}/g, '').match(/\p{L}{3,}/u) ?? []).length) add(e.start, e.end, callText('t', key, vars), key)
      } else if (e.type === 'MemberExpression' && !e.computed && e.property.type === 'Identifier' && RENDER_PROPS.has(e.property.name)) {
        // {x.label}: se traduce al dibujarlo; si no hay traducción se ve igual (la frase de origen se marcó con msg()).
        add(e.start, e.end, `t(${code.slice(e.start, e.end)})`, null)
      }
      return
    }

    // ---- propiedades de texto de objetos: { label: 'Ventas' }
    if (n.type === 'ObjectProperty' && !n.computed && (n.key.type === 'Identifier' ? TEXT_KEYS.has(n.key.name) : n.key.type === 'StringLiteral' && TEXT_KEYS.has(n.key.value))) {
      const v = n.value
      const fn = inFunction(anc) ? 't' : 'msg'
      if (v.type === 'StringLiteral' && displayLike(v.value)) {
        const key = squash(v.value)
        if (add(v.start, v.end, callText(fn, key, []), key)) {
          if (fn === 'msg') {
            usesMsg = true
            consts.push(key)
          }
        }
      } else if (v.type === 'TemplateLiteral' && v.expressions.length && fn === 't') {
        const parts = []
        v.quasis.forEach((q, i) => {
          parts.push({ text: q.value.cooked })
          if (v.expressions[i]) parts.push({ expr: v.expressions[i] })
        })
        const { key, vars } = fromParts(parts, code)
        if ((key.replace(/\{\{\w+\}\}/g, '').match(/\p{L}{3,}/u) ?? []).length) add(v.start, v.end, callText('t', key, vars), key)
      }
    }
  })

  if (!edits.length) return { file, edits, manual, keys, consts }
  let out = code
  for (const e of [...edits].sort((a, b) => b.start - a.start)) out = out.slice(0, e.start) + e.text + out.slice(e.end)
  const needsMsg = usesMsg && /\bmsg\(/.test(out)
  const want = needsMsg ? 'msg, t' : 't'
  const existing = out.match(/import \{([^}]*)\} from '@\/i18n'/)
  if (existing) {
    const names = new Set(existing[1].split(',').map((s) => s.trim()).filter(Boolean))
    want.split(', ').forEach((n) => names.add(n))
    out = out.replace(existing[0], `import { ${[...names].sort().join(', ')} } from '@/i18n'`)
  } else {
    const imports = tree.program.body.filter((s) => s.type === 'ImportDeclaration')
    const at = imports.length ? imports[imports.length - 1].end : 0
    const line = `import { ${want} } from '@/i18n'`
    out = out.slice(0, at) + (imports.length ? `\n${line}` : `${line}\n`) + out.slice(at)
  }
  if (write) writeFileSync(file, out)
  return { file, edits, manual, keys, consts }
}

function wrap(paths, write) {
  const all = new Set()
  let changed = 0
  for (const f of paths.flatMap(files)) {
    const r = wrapFile(f, write)
    const rel = relative(ROOT, f)
    if (r.skipped) console.log(`SALTADO  ${rel}: ${r.skipped}`)
    if (r.edits.length) {
      changed++
      console.log(`${write ? 'EDITADO ' : 'EDITARÍA'} ${rel}: ${r.edits.length} texto(s)`)
      r.keys.forEach((k) => all.add(k))
    }
    for (const m of new Set(r.manual)) console.log(`  MANUAL  ${rel}: ${JSON.stringify(m)}`)
  }
  console.log(`\n${changed} archivo(s), ${all.size} frase(s) nuevas. Agrégalas a src/i18n/en*.ts:`)
  for (const k of [...all].sort()) console.log(`  ${JSON.stringify(k)}: '',`)
}

function rename(paths, write) {
  let n = 0
  for (const f of paths.flatMap(files)) {
    if (!shadowsT(readFileSync(f, 'utf8'))) continue
    let r
    try {
      r = renameT(f, write)
    } catch (e) {
      console.log(`  MANUAL  ${relative(ROOT, f)}: no se pudo analizar (${String(e.message).split('\n')[0].slice(0, 90)})`)
      continue
    }
    if (r.count) {
      n++
      console.log(`${write ? 'RENOMBRADO' : 'RENOMBRARÍA'} ${relative(ROOT, f)}: ${r.count} uso(s) de t -> ${r.name}`)
    }
    for (const p of r.pending) console.log(`  MANUAL  ${relative(ROOT, f)}: ${p}`)
  }
  console.log(`${n} archivo(s)`)
}

const [cmd, ...args] = process.argv.slice(2)
const paths = args.filter((a) => !a.startsWith('--'))
if (cmd === 'check') check(args.includes('--strict'))
else if (cmd === 'wrap') wrap(paths, args.includes('--write'))
else if (cmd === 'rename-t') rename(paths, args.includes('--write'))
else console.log('Uso: node scripts/i18n.mjs check [--strict] | rename-t <rutas> [--write] | wrap <rutas> [--write]')
