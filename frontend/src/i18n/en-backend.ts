/**
 * Textos que llegan ya escritos desde el backend (nombres de conceptos de liquidación, permisos del creador…).
 * No aparecen como `t('…')` en el código —se traducen al dibujarlos con `t(valor)`—, por eso el verificador
 * no los cuenta como «sobran».
 */
const backend: Record<string, string> = {
  // backend/app/settlement_fees.py — CONCEPTS
  Reembolsos: 'Refunds',
  'Descuentos del vendedor': 'Seller discounts',
  'Comisión de referencia': 'Referral fee',
  'Comisión de plataforma': 'Platform commission',
  'Comisión de pago': 'Payment fee',
  'Comisión de afiliado': 'Affiliate commission',
  'Comisión de afiliado (anuncios)': 'Affiliate commission (ads)',
  'Comisión de socio afiliado': 'Affiliate partner commission',
  'Cargo administrativo de reembolso': 'Refund administration fee',
  'Promoción y campañas (otras comisiones)': 'Promotions and campaigns (other fees)',
  Envío: 'Shipping',
  Ajustes: 'Adjustments',
  'Impuesto de venta (informativo)': 'Sales tax (informational)',
  'Descuento de plataforma (subsidio, informativo)': 'Platform discount (subsidy, informational)',
  // backend/app/tiktok_creator_analytics.py
  'Transmisiones en vivo': 'Live streams',
  'La cuenta puede hacer LIVE en TikTok y mostrar productos durante la transmisión.': 'The account can go LIVE on TikTok and showcase products during the stream.',
  Autoventa: 'Self-sale',
  'La cuenta puede promocionar y vender productos de su propia tienda como creador.': 'The account can promote and sell products from its own shop as a creator.',
  'Descripciones interpretadas del nombre del permiso; TikTok no las devuelve en el perfil.': "Descriptions inferred from the permission name; TikTok doesn't return them in the profile.",
  'Conectado.': 'Connected.',
  'sin categoría ni palabras de nuestro negocio': 'no category or keywords from our business',
  'hogar': 'home',
  'cocina': 'kitchen',
  'decoración navideña': 'Christmas decor',
  'empaque': 'packaging',
  'Seguir enviando': 'Keep sending',
  'Enviar con tope': 'Send with a cap',
  'Pausar': 'Pause',
  'Cortar': 'Stop',
  // order_profit.py — causas de pérdida (en minúsculas dentro de frases)
  'costo del producto': 'product cost',
  comisiones: 'fees',
  envío: 'shipping',
  reembolsos: 'refunds',
  promociones: 'promotions',
  'Costo del producto': 'Product cost',
  Comisiones: 'Fees',
  Promociones: 'Promotions',
  // walmart_analytics.py — componentes de la calidad de listados
  Oferta: 'Offer',
  'Calificaciones y reseñas': 'Ratings and reviews',
  Contenido: 'Content',
  'Precio competitivo': 'Competitive price',
  Transaccionabilidad: 'Transactability',
  desconocido: 'unknown',
}

export default backend
