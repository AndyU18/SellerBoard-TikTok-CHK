/**
 * Secciones del espacio TikTok. Una sola lista alimenta el menú lateral desplegable (App.tsx) y el hub
 * (TikTokHub.tsx): agregar una sección es agregarla aquí y en el mapa de pantallas del hub.
 */
import { t } from '@/i18n'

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
  | 'contentSales'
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
  | 'creatorPlan'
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
  { id: 'overview', label: t('Resumen'), group: t('Tienda'), kpis: true },
  { id: 'orders', label: t('Pedidos'), group: t('Tienda'), kpis: true },
  { id: 'returns', label: t('Devoluciones'), group: t('Tienda'), kpis: true },
  { id: 'packages', label: t('Paquetes'), group: t('Tienda') },
  { id: 'inventory', label: t('Listados e inventario'), group: t('Tienda') },
  { id: 'warehouses', label: t('Almacenes'), group: t('Tienda') },

  { id: 'productPerformance', label: t('Rendimiento por producto'), group: t('Catálogo y ventas'), kpis: true },
  { id: 'skuPerformance', label: t('Rendimiento por SKU'), group: t('Catálogo y ventas'), kpis: true },
  { id: 'priceHistory', label: t('Historial de precios'), group: t('Catálogo y ventas') },
  { id: 'catalog', label: t('Catálogo (imágenes)'), group: t('Catálogo y ventas') },
  { id: 'promotions', label: t('Promociones'), group: t('Catálogo y ventas') },
  { id: 'coupons', label: t('Cupones'), group: t('Catálogo y ventas') },
  { id: 'performance', label: t('Embudo y tráfico'), group: t('Catálogo y ventas') },

  { id: 'live', label: t('LIVE'), group: t('Creadores y contenido') },
  { id: 'creatives', label: t('Creativos'), group: t('Creadores y contenido') },
  { id: 'samples', label: t('Muestras'), group: t('Creadores y contenido') },
  { id: 'sampleStrategy', label: t('Política de muestras'), group: t('Creadores y contenido') },
  { id: 'creatorProfit', label: t('Rentabilidad por creador'), group: t('Creadores y contenido') },
  { id: 'contentSales', label: t('Contenido → ventas'), group: t('Creadores y contenido') },

  { id: 'settlements', label: t('Desglose de liquidación'), group: t('Dinero'), kpis: true },
  { id: 'settlementAging', label: t('Dinero atorado'), group: t('Dinero') },
  { id: 'reconciliation', label: t('Conciliación'), group: t('Dinero') },
  { id: 'payments', label: t('Pagos a tu banco'), group: t('Dinero') },
  { id: 'withdrawals', label: t('Retiros'), group: t('Dinero') },
  { id: 'webhooks', label: t('Webhooks'), group: t('Dinero') },

  { id: 'organicOverview', label: t('Resumen'), group: t('TikTok orgánico') },
  { id: 'organicVideos', label: t('Videos'), group: t('TikTok orgánico') },
  { id: 'organicPerformance', label: t('Rendimiento'), group: t('TikTok orgánico') },
  { id: 'organicTimes', label: t('Mejores horarios'), group: t('TikTok orgánico') },
  { id: 'organicHashtags', label: t('Hashtags y duración'), group: t('TikTok orgánico') },
  { id: 'organicVsShop', label: t('Orgánico vs ventas'), group: t('TikTok orgánico') },
  { id: 'organicConnection', label: t('Conexión'), group: t('TikTok orgánico') },

  { id: 'creatorOpportunities', label: t('Oportunidades de productos'), group: t('TikTok Creator') },
  { id: 'creatorPlan', label: t('Plan de afiliados'), group: t('TikTok Creator') },
  { id: 'creatorInsights', label: t('Panorama de afiliados'), group: t('TikTok Creator') },
  { id: 'creatorOrders', label: t('Pedidos de afiliado'), group: t('TikTok Creator') },
  { id: 'creatorShowcase', label: t('Vitrina'), group: t('TikTok Creator') },
  { id: 'creatorProfile', label: t('Cuenta de creador'), group: t('TikTok Creator') },

  { id: 'csOverview', label: t('Panorama'), group: t('Servicio al cliente') },
  { id: 'csConversations', label: t('Conversaciones'), group: t('Servicio al cliente') },
  { id: 'csResponseTimes', label: t('Tiempos de respuesta'), group: t('Servicio al cliente') },
  { id: 'csCategories', label: t('Categorías'), group: t('Servicio al cliente') },
  { id: 'csBacklog', label: t('Pendientes'), group: t('Servicio al cliente') },

  { id: 'marketInsights', label: t('Panorama del mercado'), group: t('Mercado de creadores') },
  { id: 'marketCreators', label: t('Buscar creadores'), group: t('Mercado de creadores') },
  { id: 'marketCandidates', label: t('Candidatos recomendados'), group: t('Mercado de creadores') },
  { id: 'marketCollaborations', label: t('Colaboraciones'), group: t('Mercado de creadores') },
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
