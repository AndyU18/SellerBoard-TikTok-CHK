import { t } from '@/i18n'
// Guía en español de los eventos de webhook documentados por TikTok Shop (mismos nombres que
// DOCUMENTED_WEBHOOK_EVENTS del backend): qué avisa cada uno y si conviene suscribirlo.
export type EventGroup = 'Órdenes' | 'Devoluciones' | 'Paquetes' | 'Productos' | 'Cuenta'

export interface EventGuide {
  title: string
  group: EventGroup
  recommended: boolean
  why: string
}

export const EVENT_GUIDE: Record<string, EventGuide> = {
  ORDER_STATUS_CHANGE: {
    title: t('Cambio de estado de una orden'),
    group: 'Órdenes',
    recommended: true,
    why: t('Avisa al instante de ventas nuevas, pagos y envíos; evita esperar la consulta de cada 6 horas.'),
  },
  CANCELLATION_STATUS_CHANGE: {
    title: t('Cancelación de una orden'),
    group: 'Órdenes',
    recommended: true,
    why: t('Permite detener el envío a tiempo y no contar como venta una orden cancelada.'),
  },
  RECIPIENT_ADDRESS_UPDATE: {
    title: t('Cambio de dirección del comprador'),
    group: 'Órdenes',
    recommended: false,
    why: t('Útil para corregir el envío antes de despachar; en esta app no se guardan direcciones.'),
  },
  RETURN_STATUS_CHANGE: {
    title: t('Cambio de estado de una devolución'),
    group: 'Devoluciones',
    recommended: true,
    why: t('Detecta devoluciones y reembolsos apenas se abren, que es lo que más afecta la utilidad.'),
  },
  REVERSE_ORDER_STATUS_UPDATE: {
    title: t('Cambio en una orden inversa'),
    group: 'Devoluciones',
    recommended: true,
    why: t('Sigue el trayecto de reembolsos y devoluciones hasta que se cierran.'),
  },
  PACKAGE_UPDATE: {
    title: t('Cambio en un paquete'),
    group: 'Paquetes',
    recommended: true,
    why: t('Muestra paquetes que se atascan o se entregan sin esperar a la siguiente sincronización.'),
  },
  PRODUCT_STATUS_CHANGE: {
    title: t('Cambio de estado de un producto'),
    group: 'Productos',
    recommended: true,
    why: t('Avisa cuando TikTok rechaza o suspende un producto y deja de vender.'),
  },
  INVENTORY_UPDATE: {
    title: t('Cambio de inventario'),
    group: 'Productos',
    recommended: true,
    why: t('Alerta de existencias que bajan o se agotan para reponer a tiempo.'),
  },
  PRODUCT_INFORMATION_CHANGE: {
    title: t('Cambio de información de un producto'),
    group: 'Productos',
    recommended: false,
    why: t('Informativo: ediciones de título, precio o imágenes hechas en TikTok.'),
  },
  SELLER_DEAUTHORIZATION: {
    title: t('Se retiró la autorización de la app'),
    group: 'Cuenta',
    recommended: false,
    why: t('Avisa si la conexión se corta; hoy se detecta al fallar la sincronización.'),
  },
  UPCOMING_AUTHORIZATION_EXPIRATION: {
    title: t('La autorización está por vencer'),
    group: 'Cuenta',
    recommended: false,
    why: t('Recordatorio previo para renovar la conexión antes de perder datos.'),
  },
  NEW_MESSAGE: {
    title: t('Mensaje nuevo de un comprador'),
    group: 'Cuenta',
    recommended: false,
    why: t('Solo sirve si se atiende el chat; esta app no lee mensajes.'),
  },
}

export const guideFor = (eventType: string): EventGuide =>
  EVENT_GUIDE[eventType] ?? { title: eventType, group: 'Cuenta', recommended: false, why: t('Evento documentado por TikTok Shop sin descripción local.') }
