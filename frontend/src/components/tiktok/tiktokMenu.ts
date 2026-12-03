/**
 * Secciones del espacio TikTok. Una sola lista alimenta el menú lateral desplegable (App.tsx) y el hub
 * (TikTokHub.tsx): agregar una sección es agregarla aquí y en el mapa de pantallas del hub.
 */
import { msg } from '@/i18n'

export type TikTokTab =
  | 'overview'
  | 'orders'
  | 'returns'
  | 'inventory'
  | 'performance'
  | 'live'
  | 'creatives'
  | 'samples'
  | 'sampleStrategy'
  | 'creatorProfit'
  | 'settlements'
  | 'settlementAging'
  | 'reconciliation'
  | 'productPerformance'
  | 'skuPerformance'
  | 'priceHistory'
  | 'catalog'
  | 'promotions'
  | 'coupons'
  | 'packages'
  | 'payments'
  | 'withdrawals'
  | 'warehouses'
  | 'webhooks'
  | 'organicOverview'
  | 'organicVideos'
  | 'organicPerformance'
  | 'organicTimes'
  | 'organicHashtags'
  | 'organicVsShop'
  | 'organicConnection'
  | 'creatorProfile'
  | 'creatorOpportunities'
  | 'creatorInsights'
  | 'creatorOrders'
  | 'creatorShowcase'
  | 'csOverview'
  | 'csConversations'
  | 'csResponseTimes'
  | 'csCategories'
  | 'csBacklog'
  | 'marketCreators'
  | 'marketCandidates'
  | 'marketCollaborations'
  | 'marketInsights'

export type TikTokMenuItem = {
  id: TikTokTab
  label: string
  group: string
  /** Si la pantalla se ve con la franja de indicadores de ventas arriba. */
  kpis?: boolean
}

/** El orden es el del menú; los grupos se dibujan cuando cambia `group`. */
export const TIKTOK_MENU: TikTokMenuItem[] = [
  { id: 'overview', label: msg('Resumen'), group: msg('Tienda'), kpis: true },
  { id: 'orders', label: msg('Pedidos'), group: msg('Tienda'), kpis: true },
  { id: 'returns', label: msg('Devoluciones'), group: msg('Tienda'), kpis: true },
  { id: 'packages', label: msg('Paquetes'), group: msg('Tienda') },
  { id: 'inventory', label: msg('Listados e inventario'), group: msg('Tienda') },
  { id: 'warehouses', label: msg('Almacenes'), group: msg('Tienda') },

  { id: 'productPerformance', label: msg('Rendimiento por producto'), group: msg('Catálogo y ventas'), kpis: true },
  { id: 'skuPerformance', label: msg('Rendimiento por SKU'), group: msg('Catálogo y ventas'), kpis: true },
  { id: 'priceHistory', label: msg('Historial de precios'), group: msg('Catálogo y ventas') },
  { id: 'catalog', label: msg('Catálogo (imágenes)'), group: msg('Catálogo y ventas') },
  { id: 'promotions', label: msg('Promociones'), group: msg('Catálogo y ventas') },
  { id: 'coupons', label: msg('Cupones'), group: msg('Catálogo y ventas') },
  { id: 'performance', label: msg('Embudo y tráfico'), group: msg('Catálogo y ventas') },

  { id: 'live', label: msg('LIVE'), group: msg('Creadores y contenido') },
  { id: 'creatives', label: msg('Creativos'), group: msg('Creadores y contenido') },
  { id: 'samples', label: msg('Muestras'), group: msg('Creadores y contenido') },
  { id: 'sampleStrategy', label: msg('Política de muestras'), group: msg('Creadores y contenido') },
  { id: 'creatorProfit', label: msg('Rentabilidad por creador'), group: msg('Creadores y contenido') },

  { id: 'settlements', label: msg('Desglose de liquidación'), group: msg('Dinero'), kpis: true },
  { id: 'settlementAging', label: msg('Dinero atorado'), group: msg('Dinero') },
  { id: 'reconciliation', label: msg('Conciliación'), group: msg('Dinero') },
  { id: 'payments', label: msg('Pagos a tu banco'), group: msg('Dinero') },
  { id: 'withdrawals', label: msg('Retiros'), group: msg('Dinero') },
  { id: 'webhooks', label: msg('Webhooks'), group: msg('Dinero') },

  { id: 'organicOverview', label: msg('Resumen'), group: msg('TikTok orgánico') },
  { id: 'organicVideos', label: msg('Videos'), group: msg('TikTok orgánico') },
  { id: 'organicPerformance', label: msg('Rendimiento'), group: msg('TikTok orgánico') },
  { id: 'organicTimes', label: msg('Mejores horarios'), group: msg('TikTok orgánico') },
  { id: 'organicHashtags', label: msg('Hashtags y duración'), group: msg('TikTok orgánico') },
  { id: 'organicVsShop', label: msg('Orgánico vs ventas'), group: msg('TikTok orgánico') },
  { id: 'organicConnection', label: msg('Conexión'), group: msg('TikTok orgánico') },

  { id: 'creatorOpportunities', label: msg('Oportunidades de productos'), group: msg('TikTok Creator') },
  { id: 'creatorInsights', label: msg('Panorama de afiliados'), group: msg('TikTok Creator') },
  { id: 'creatorOrders', label: msg('Pedidos de afiliado'), group: msg('TikTok Creator') },
  { id: 'creatorShowcase', label: msg('Vitrina'), group: msg('TikTok Creator') },
  { id: 'creatorProfile', label: msg('Cuenta de creador'), group: msg('TikTok Creator') },

  { id: 'csOverview', label: msg('Panorama'), group: msg('Servicio al cliente') },
  { id: 'csConversations', label: msg('Conversaciones'), group: msg('Servicio al cliente') },
  { id: 'csResponseTimes', label: msg('Tiempos de respuesta'), group: msg('Servicio al cliente') },
  { id: 'csCategories', label: msg('Categorías'), group: msg('Servicio al cliente') },
  { id: 'csBacklog', label: msg('Pendientes'), group: msg('Servicio al cliente') },

  { id: 'marketInsights', label: msg('Panorama del mercado'), group: msg('Mercado de creadores') },
  { id: 'marketCreators', label: msg('Buscar creadores'), group: msg('Mercado de creadores') },
  { id: 'marketCandidates', label: msg('Candidatos recomendados'), group: msg('Mercado de creadores') },
  { id: 'marketCollaborations', label: msg('Colaboraciones'), group: msg('Mercado de creadores') },
]

export const TIKTOK_DEFAULT_TAB: TikTokTab = 'overview'
const VALID = new Set<string>(TIKTOK_MENU.map((tt) => tt.id))
export const isTikTokTab = (value: string): value is TikTokTab => VALID.has(value)

const STORAGE_KEY = 'chk.tiktok.tab'

/** Última sección abierta (si el navegador no deja guardar, se abre en el resumen). */
export function loadTikTokTab(): TikTokTab {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved && isTikTokTab(saved)) return saved
  } catch {
    /* sin almacenamiento */
  }
  return TIKTOK_DEFAULT_TAB
}

export function saveTikTokTab(tab: TikTokTab): void {
  try {
    localStorage.setItem(STORAGE_KEY, tab)
  } catch {
    /* ignorado */
  }
}
