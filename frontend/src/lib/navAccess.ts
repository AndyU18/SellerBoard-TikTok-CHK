/**
 * Qué opciones del menú ve cada usuario.
 *
 * Cada opción tiene un permiso `nav.<id>` (las pantallas de TikTok, `nav.tiktok.<pestaña>`). Mientras ningún rol
 * del usuario tenga permisos `nav.*` (matriz sin personalizar) se usa el permiso clásico de la opción
 * (profit.view, catalog.view…), así que activar la matriz no cambia nada hasta que el Dueño la guarda.
 * El Dueño ve todo siempre. Ocultar una opción no reemplaza la seguridad del backend: las llamadas a la API
 * siguen exigiendo sus permisos de acción.
 */

export const NAV_PREFIX = 'nav.'
export const navCode = (id: string): string => `${NAV_PREFIX}${id}`
export const tiktokNavCode = (tab: string): string => `${NAV_PREFIX}tiktok.${tab}`
export const OWNER_ROLE = 'owner'

export interface NavAccess {
  /** ¿Hay una matriz personalizada para este usuario? */
  matrix: boolean
  /** ¿Puede ver la opción `code`? `legacy` es el permiso clásico que se usa sin matriz. */
  visible: (code: string, legacy: string) => boolean
}

export function makeNavAccess(me: { roles: string[]; permissions: string[] }): NavAccess {
  const perms = new Set(me.permissions)
  const all = perms.has('*') || me.roles.includes(OWNER_ROLE)
  const matrix = me.permissions.some((p) => p.startsWith(NAV_PREFIX))
  return { matrix, visible: (code, legacy) => all || (matrix ? perms.has(code) : perms.has(legacy)) }
}

// --- catálogo para la matriz de permisos --------------------------------------------------------------------

export interface CatalogItem {
  code: string
  label: string
  /** Permiso clásico que necesita el backend para que la pantalla funcione. */
  legacy: string
}
export interface CatalogSection {
  label: string | null
  items: CatalogItem[]
}
export interface CatalogGroup {
  label: string
  sections: CatalogSection[]
}

type NavInput = { id: string; label: string; group: string; permission: string }
type TikTokInput = { id: string; label: string; group: string }

/** Grupos del menú → secciones → opciones. TikTok aparece como un grupo aparte con una sección por subgrupo. */
export function buildNavCatalog(nav: NavInput[], tiktok: TikTokInput[]): CatalogGroup[] {
  const groups: CatalogGroup[] = []
  let tiktokAfter = -1
  for (const n of nav) {
    let g = groups.find((x) => x.label === n.group)
    if (!g) {
      g = { label: n.group, sections: [{ label: null, items: [] }] }
      groups.push(g)
    }
    if (n.id === 'tiktok') {
      tiktokAfter = groups.indexOf(g)
      continue // el espacio TikTok se detalla por pestañas
    }
    g.sections[0].items.push({ code: navCode(n.id), label: n.label, legacy: n.permission })
  }
  const sections: CatalogSection[] = []
  for (const item of tiktok) {
    let s = sections.find((x) => x.label === item.group)
    if (!s) {
      s = { label: item.group, items: [] }
      sections.push(s)
    }
    s.items.push({ code: tiktokNavCode(item.id), label: item.label, legacy: 'profit.view' })
  }
  groups.splice(tiktokAfter + 1, 0, { label: 'TikTok', sections })
  return groups.filter((g) => g.sections.some((s) => s.items.length > 0))
}

export const catalogItems = (catalog: CatalogGroup[]): CatalogItem[] =>
  catalog.flatMap((g) => g.sections.flatMap((s) => s.items))

/** Permisos clásicos que hacen falta para las opciones marcadas (se agregan solos al guardar). */
export function requiredLegacy(catalog: CatalogGroup[], checked: Set<string>): Set<string> {
  return new Set(catalogItems(catalog).filter((i) => checked.has(i.code)).map((i) => i.legacy))
}
