// Motor del tour guiado (driver.js). Dos recorridos: el de la aplicación (menú, filtros, indicadores, idioma) y el de cada pantalla.
// El de pantalla combina lo escrito a mano (lib/tour/guides.ts: para qué sirve y cómo leerla) con lo que se descubre en la propia
// pantalla (pestañas, filtros, indicadores, gráficos, tablas, avisos y botones de exportar), así cubre todas las vistas con el
// texto del idioma activo. Importado por components/TourButton.tsx.
import { driver, type DriveStep } from 'driver.js'
import 'driver.js/dist/driver.css'
import { t } from '@/i18n'
import { pageGuide } from './guides'

const SEEN_KEY = 'chk.tour.seen'
const MAX_DISCOVERED = 12

const escapeHtml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
const clean = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim()
const clip = (s: string, n = 160) => (s.length > n ? `${s.slice(0, n - 1)}…` : s)
const visible = (el: Element) => (el as HTMLElement).getClientRects().length > 0

function readSeen(): string[] {
  try {
    return JSON.parse(localStorage.getItem(SEEN_KEY) ?? '[]') as string[]
  } catch {
    return []
  }
}

export const tourSeen = (id: string) => readSeen().includes(id)

function markSeen(id: string) {
  try {
    const seen = readSeen()
    if (!seen.includes(id)) localStorage.setItem(SEEN_KEY, JSON.stringify([...seen, id]))
    window.dispatchEvent(new Event('chk-tour-seen'))
  } catch {
    // sin almacenamiento disponible: el tour igual funciona, solo no recuerda qué pantallas ya se vieron
  }
}

const step = (element: Element | string | null, title: string, body: string, side: 'top' | 'bottom' | 'left' | 'right' = 'bottom'): DriveStep => ({
  ...(element ? { element: element as Element } : {}),
  popover: { title: escapeHtml(title), description: escapeHtml(body), side, align: 'start' },
})

/** Título de la tarjeta que contiene un elemento (para nombrar tablas y gráficos). */
function cardTitle(el: Element): string {
  const card = el.closest('[data-slot=card]')
  return clean(card?.querySelector('[data-slot=card-title]')?.textContent) || clean(card?.querySelector('h2,h3,h4')?.textContent)
}

function run(steps: DriveStep[], onEnd?: () => void) {
  const d = driver({
    showProgress: true,
    allowClose: true,
    overlayOpacity: 0.55,
    stagePadding: 6,
    nextBtnText: t('Siguiente'),
    prevBtnText: t('Anterior'),
    doneBtnText: t('Terminar'),
    progressText: t('{{current}} de {{total}}', { current: '{{current}}', total: '{{total}}' }),
    popoverClass: 'chk-tour',
    steps,
    onDestroyed: () => onEnd?.(),
  })
  d.drive()
}

/** Lo que hay en la pantalla visible, en orden de aparición, con una explicación de cada cosa. */
function discover(root: Element): { el: Element; step: DriveStep }[] {
  const found: { el: Element; step: DriveStep }[] = []
  const taken = new Set<Element>()
  const add = (el: Element, s: DriveStep) => {
    if (taken.has(el) || !visible(el)) return
    for (const other of taken) if (other.contains(el) || el.contains(other)) return
    taken.add(el)
    found.push({ el, step: s })
  }

  root.querySelectorAll('[role=tablist]').forEach((el) => {
    const names = [...el.querySelectorAll('[role=tab]')].map((b) => clean(b.textContent)).filter(Boolean).slice(0, 6)
    if (names.length)
      add(el, step(el, t('Pestañas'), t('Esta pantalla tiene varias vistas: {{names}}. Cambia de una a otra con estos botones.', { names: names.join(', ') })))
  })

  root.querySelectorAll('[role=search]').forEach((el) =>
    add(
      el,
      step(
        el,
        t('Búsqueda en la tabla'),
        t('Escribe para filtrar las filas. Puedes combinar palabras, usar "frases exactas", excluir con -palabra, limitar a una columna (canal:walmart) o comparar números (ventas:>100). Guarda una búsqueda con nombre para repetirla después.'),
      ),
    ),
  )

  root.querySelectorAll('[role=group][aria-label]').forEach((el) => {
    const name = clean(el.getAttribute('aria-label'))
    if (name && !/language|idioma/i.test(name))
      add(el, step(el, t('Filtro: {{name}}', { name }), t('Elige una opción y los datos de esta pantalla se recalculan.')))
  })
  root.querySelectorAll('[role=combobox], input[type=search], input[type=date], select').forEach((el) => {
    if (el.closest('[role=search]')) return // la barra de tablas tiene su propio paso
    const name = clean(el.getAttribute('aria-label') || (el as HTMLInputElement).placeholder)
    add(el, step(el, name ? t('Filtro: {{name}}', { name }) : t('Filtro'), t('Cambia este valor para acotar lo que ves; la pantalla se actualiza sola.')))
  })

  const cards = [...root.querySelectorAll('[data-slot=card]')].filter(visible)
  const kpis = cards.filter((c) => c.querySelector('[data-slot=card-title]') && !c.querySelector('svg.recharts-surface, [data-slot=table-container]') && clean(c.textContent).length < 140)
  if (kpis.length >= 2 && kpis[0].parentElement) {
    const names = kpis.map((c) => clean(c.querySelector('[data-slot=card-title]')?.textContent)).filter(Boolean).slice(0, 8)
    add(kpis[0].parentElement, step(kpis[0].parentElement, t('Indicadores clave'), t('Cada tarjeta resume una cifra del período: {{names}}. El texto pequeño de abajo aclara cómo se calculó o con qué se compara.', { names: names.join(', ') })))
  }

  cards.forEach((c) => {
    if (c.querySelector('svg.recharts-surface')) {
      const title = cardTitle(c) || t('Gráfico')
      add(c, step(c, t('Gráfico: {{title}}', { title }), t('Pasa el cursor sobre las barras o puntos para ver el valor exacto de cada día; si el gráfico tiene botón de descarga, lo guarda como imagen o CSV.')))
    }
  })

  root.querySelectorAll('[data-slot=table-container]').forEach((el) => {
    const cols = [...el.querySelectorAll('[data-slot=table-head]')].map((h) => clean(h.textContent)).filter(Boolean)
    if (!cols.length) return
    const title = cardTitle(el) || t('Tabla')
    add(el, step(el, t('Tabla: {{title}}', { title }), t('Cada fila es un elemento y las columnas son: {{cols}}. Desliza hacia los lados si no caben todas.', { cols: clip(cols.slice(0, 8).join(', ')) })))
  })

  root.querySelectorAll('[role=status], [role=alert]').forEach((el) => {
    const text = clean(el.textContent)
    if (text.length > 20) add(el, step(el, t('Aviso'), clip(text, 220)))
  })

  root.querySelectorAll('button, a').forEach((el) => {
    if (/export|descarg|csv|pdf|download/i.test(clean(el.textContent) + (el.getAttribute('aria-label') ?? '')))
      add(el, step(el, t('Exportar'), t('Descarga lo que estás viendo en un archivo para trabajarlo fuera del sistema.')))
  })

  return found.sort((a, b) => (a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1)).slice(0, MAX_DISCOVERED)
}

/** Tour de la pantalla abierta: para qué sirve, filtros globales, indicadores y todo lo que contiene. */
export function startPageTour(pageId: string, pageTitle: string) {
  const root = document.querySelector('[data-tour=content]')
  const guide = pageGuide(pageId)
  const steps: DriveStep[] = []

  steps.push(
    step(
      root,
      pageTitle,
      guide ? `${guide.what} ${guide.use}` : t('Esta pantalla forma parte de CHK Profit. En los siguientes pasos verás lo que contiene.'),
      'top',
    ),
  )
  const scope = document.querySelector('[data-tour=scope]')
  if (scope && visible(scope))
    steps.push(step(scope, t('Filtros globales'), t('Elige el canal, el período y, si hace falta, el producto o la familia. Todo lo de esta pantalla se recalcula con tu elección y se conserva al cambiar de pantalla.')))
  const kpis = document.querySelector('[data-tour=kpis]')
  if (kpis && visible(kpis))
    steps.push(step(kpis, t('Cifras del encabezado'), t('Resumen del período elegido contra el anterior. Una insignia de color en una cifra avisa que el dato es parcial, está atrasado o le falta costo: toca la insignia para ver por qué.')))

  if (root) discover(root).forEach((f) => steps.push(f.step))

  steps.push(step(null, t('Listo'), t('Puedes repetir este recorrido con el botón «Tour» del menú. El «Tour de la aplicación» explica el menú, los filtros y el idioma.')))
  run(steps, () => markSeen(pageId))
}

// Los nombres de grupo del menú ya vienen traducidos al idioma activo, por eso las claves también pasan por t().
const groupText = (): Record<string, string> => ({
  [t('Resumen')]: t('Lo primero que conviene mirar cada día: el resumen ejecutivo, las alertas, el centro de acciones, el pronóstico y el estado de resultados.'),
  [t('Canales')]: t('Un espacio propio por canal (TikTok, TikTok Ads, Walmart) con todo ya filtrado a ese canal.'),
  [t('Rentabilidad')]: t('Dónde se gana y dónde se pierde dinero: por producto, orden, precio, promoción, arancel y publicidad, además del simulador ¿y si…?.'),
  [t('Operación')]: t('Inventario, reposición, planificación, simulador de inventario, logística y devoluciones.'),
  [t('Dinero')]: t('Cuánto dinero entró, cuánto falta por cobrar y si lo cobrado cuadra con lo vendido.'),
  [t('Redo (etiquetas)')]: t('El costo de las etiquetas de envío de Redo: resumen, costo por orden, correcciones, facturación y libro de cargos.'),
  [t('Creadores y tráfico')]: t('Creadores, muestras, creativos, embudo y transmisiones LIVE: qué contenido y qué personas traen ventas rentables.'),
  [t('Reportes')]: t('Reportes ya armados para revisar o compartir.'),
  [t('Catálogo y datos')]: t('Productos, costos, calidad y confianza de los datos, anomalías, notificaciones, importar y exportar.'),
  [t('Administración')]: t('Usuarios, permisos y seguridad de las cuentas.'),
})

/** Tour de la aplicación: el menú por grupos, los filtros, las cifras, el idioma y la cuenta. */
export function startAppTour() {
  const steps: DriveStep[] = [step(null, t('Bienvenido a CHK Profit'), t('Este recorrido explica cómo está organizada la aplicación. Puedes salir cuando quieras y volver desde el botón «Tour» del menú.'))]

  const leads = groupText()
  const nav = document.querySelector('[data-tour=nav]')
  if (nav && visible(nav)) {
    steps.push(step(nav, t('Menú de secciones'), t('Todas las pantallas están en este menú, agrupadas por tema. Cada grupo se explica en los siguientes pasos.'), 'right'))
    document.querySelectorAll('[data-tour-group]').forEach((h) => {
      const group = h.getAttribute('data-tour-group') ?? ''
      const screens = [...document.querySelectorAll('[data-nav-group]')]
        .filter((b) => b.getAttribute('data-nav-group') === group)
        .map((b) => clean(b.textContent))
        .filter(Boolean)
      const lead = leads[group] ?? ''
      steps.push(step(h, group, `${lead} ${t('Pantallas: {{names}}.', { names: screens.join(', ') })}`.trim(), 'right'))
    })
  }

  const scope = document.querySelector('[data-tour=scope]')
  if (scope && visible(scope))
    steps.push(step(scope, t('Filtros globales'), t('Canal, período, producto y familia. Se aplican a casi todas las pantallas y se conservan al navegar.')))
  const kpis = document.querySelector('[data-tour=kpis]')
  if (kpis && visible(kpis))
    steps.push(step(kpis, t('Cifras del encabezado'), t('Ventas, utilidad y margen del período contra el anterior. Las insignias de color avisan cuando una cifra es parcial, está atrasada o le falta costo.')))

  const syncMenu = document.querySelector('[data-tour=sync-menu]')
  if (syncMenu && visible(syncMenu))
    steps.push(step(syncMenu, t('Actualizar datos'), t('Los datos se actualizan solos cada pocas horas. Con este botón eliges qué plataformas leer ahora (TikTok Shop, Walmart, Amazon…) y ves el avance.'), 'right'))
  const language = document.querySelector('[data-tour=language]')
  if (language && visible(language)) steps.push(step(language, t('Idioma'), t('Cambia entre español e inglés. Se conservan tus filtros y la pantalla abierta.'), 'right'))
  const account = document.querySelector('[data-tour=account]')
  if (account && visible(account)) steps.push(step(account, t('Tu cuenta'), t('Aquí ves con qué usuario y rol entraste, y puedes cerrar sesión. Tus permisos definen qué pantallas aparecen en el menú.'), 'right'))
  const button = document.querySelector('[data-tour=tour-button]')
  if (button && visible(button)) steps.push(step(button, t('Tour de cada pantalla'), t('Abre cualquier pantalla y toca «Tour de esta pantalla»: explica para qué sirve, cómo leerla y cada filtro, gráfico y tabla que contiene.'), 'right'))

  steps.push(step(null, t('Listo'), t('Ya conoces la aplicación. Abre una pantalla y usa su tour para ver el detalle.')))
  run(steps, () => markSeen('app'))
}
