#!/usr/bin/env node
/**
 * Herramientas de traducción de la interfaz (ver src/i18n/index.ts).
 *
 *   node scripts/i18n.mjs check [--strict]      frases usadas en el código que faltan en en.ts, y entradas de en.ts que sobran
 *   node scripts/i18n.mjs wrap <archivos|carpetas> [--write]
 *                                                envuelve en t('…') los textos que son lo ÚNICO que contiene una etiqueta JSX y los
 *                                                atributos de texto (title, placeholder, aria-label…). Sin --write solo muestra qué haría.
 *
 * `wrap` es deliberadamente conservador: NO toca texto mezclado con expresiones ("Total: {n}"), cadenas dentro de
 * funciones ni nada que no pueda traducir sin cambiar el sentido; eso se lista como «manual» para hacerlo a mano.
 * Usa @babel/parser y edita el texto por posición, así que no reformatea el archivo.
 */
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'

import { parse } from '@babel/parser'

const ROOT = resolve(import.meta.dirname, '..')
const SRC = join(ROOT, 'src')
const TEXT_ATTRS = new Set(['title', 'placeholder', 'aria-label', 'alt', 'label', 'subtitle', 'description', 'why', 'note', 'confirmLabel', 'hint'])

function files(path) {
  const abs = resolve(path)
  if (statSync(abs).isFile()) return /\.(tsx?|jsx?)$/.test(abs) ? [abs] : []
  return readdirSync(abs, { withFileTypes: true }).flatMap((e) => (e.name === 'node_modules' ? [] : files(join(abs, e.name))))
}

const ast = (code) => parse(code, { sourceType: 'module', plugins: ['typescript', 'jsx'], errorRecovery: true })

/** Recorre cualquier nodo del árbol llamando a `visit(node, parent)`. */
function walk(node, visit, parent = null) {
  if (!node || typeof node.type !== 'string') return
  visit(node, parent)
  for (const key of Object.keys(node)) {
    if (key === 'loc' || key === 'leadingComments' || key === 'trailingComments') continue
    const v = node[key]
    if (Array.isArray(v)) v.forEach((c) => walk(c, visit, node))
    else if (v && typeof v.type === 'string') walk(v, visit, node)
  }
}

const hasLetters = (s) => /\p{L}/u.test(s)
const squash = (s) => s.replace(/\s+/g, ' ').trim()
const literal = (s) => `'${s.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`
/** Lo que no hace falta traducir: siglas, códigos y símbolos sueltos. */
const skipText = (s) => !hasLetters(s) || /^[A-Z0-9_./:+\-\s]{1,8}$/.test(s)

// ---------------------------------------------------------------------------------------- check
function usedKeys() {
  const used = new Map() // frase -> archivos
  for (const f of files(SRC)) {
    if (f.endsWith(join('i18n', 'en.ts'))) continue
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
  const code = readFileSync(join(SRC, 'i18n', 'en.ts'), 'utf8')
  const keys = new Set()
  walk(ast(code).program, (n) => {
    if (n.type === 'ObjectProperty') {
      const k = n.key
      keys.add(k.type === 'StringLiteral' ? k.value : k.name)
    }
  })
  return keys
}

function check(strict) {
  const used = usedKeys()
  const have = translatedKeys()
  const missing = [...used.keys()].filter((k) => !have.has(k) && hasLetters(k) && !skipText(k))
  const unused = [...have].filter((k) => !used.has(k))
  console.log(`Frases en el código: ${used.size} · traducidas: ${have.size} · faltan: ${missing.length} · sobran: ${unused.length}`)
  for (const k of missing) console.log(`  FALTA  ${JSON.stringify(k)}   (${[...new Set(used.get(k))].slice(0, 2).join(', ')})`)
  for (const k of unused) console.log(`  SOBRA  ${JSON.stringify(k)}`)
  if (strict && missing.length) process.exit(1)
}

// ---------------------------------------------------------------------------------------- wrap
function wrapFile(file, write) {
  const code = readFileSync(file, 'utf8')
  // Un identificador `t` propio (parámetro, variable) taparía a la función de traducción: se deja para hacerlo a mano.
  if (/\b(?:const|let|var)\s+t\b|\(\s*t\s*[,):]|[(,]\s*t\s*=>|\bt\s*=>|\bfunction\s+t\b/.test(code)) {
    return { file, skipped: 'ya usa un identificador `t`', edits: [], manual: [], keys: [] }
  }
  const tree = ast(code)
  const edits = [] // { start, end, text }
  const manual = []
  const keys = []

  walk(tree.program, (n) => {
    if ((n.type === 'JSXElement' || n.type === 'JSXFragment') && n.children?.length) {
      const texts = n.children.filter((c) => c.type === 'JSXText' && squash(c.value))
      const others = n.children.filter((c) => c.type !== 'JSXText')
      for (const c of texts) {
        const key = squash(c.value)
        if (skipText(key)) continue
        if (others.length || texts.length > 1) {
          manual.push(key) // texto mezclado con otras etiquetas o expresiones: la frase se parte y no se puede traducir sola
          continue
        }
        const lead = c.value.match(/^\s*/)[0]
        const trail = c.value.match(/\s*$/)[0]
        edits.push({ start: c.start, end: c.end, text: `${lead}{t(${literal(key)})}${trail}` })
        keys.push(key)
      }
    }
    if (n.type === 'JSXAttribute' && n.name.type === 'JSXIdentifier' && TEXT_ATTRS.has(n.name.name) && n.value?.type === 'StringLiteral') {
      const key = squash(n.value.value)
      if (skipText(key)) return
      edits.push({ start: n.value.start, end: n.value.end, text: `{t(${literal(key)})}` })
      keys.push(key)
    }
  })

  if (!edits.length) return { file, edits, manual, keys }
  let out = code
  for (const e of edits.sort((a, b) => b.start - a.start)) out = out.slice(0, e.start) + e.text + out.slice(e.end)
  if (!/from ['"]@\/i18n['"]/.test(out)) {
    const imports = tree.program.body.filter((s) => s.type === 'ImportDeclaration')
    const at = imports.length ? imports[imports.length - 1].end : 0
    out = out.slice(0, at) + (imports.length ? `\nimport { t } from '@/i18n'` : `import { t } from '@/i18n'\n`) + out.slice(at)
  }
  if (write) writeFileSync(file, out)
  return { file, edits, manual, keys }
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
  console.log(`\n${changed} archivo(s), ${all.size} frase(s) nuevas. Agrégalas a src/i18n/en.ts:`)
  for (const k of [...all].sort()) console.log(`  ${JSON.stringify(k)}: '',`)
}

const [cmd, ...args] = process.argv.slice(2)
if (cmd === 'check') check(args.includes('--strict'))
else if (cmd === 'wrap') wrap(args.filter((a) => !a.startsWith('--')), args.includes('--write'))
else console.log('Uso: node scripts/i18n.mjs check [--strict] | wrap <rutas> [--write]')
