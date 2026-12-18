/** Inglés de Utilidad por producto (pages/SkuProfit.tsx) y Cancelaciones (pages/Cancellations.tsx). Glosario: evitable = avoidable · surtir = fulfill · existencias = stock on hand. */
const productInsights: Record<string, string> = {
  'Utilidad por producto': 'Profit by product',
  'Deja poco': 'Thin margin',
  Rentable: 'Profitable',
  'No hay ventas con estos filtros.': 'No sales match these filters.',
  'Cuánto deja cada SKU después de comisiones, envío, reembolsos y costo del producto, mes por mes. La publicidad no se puede atribuir a un SKU, así que es utilidad antes de publicidad. Un SKU sin costo cargado se marca porque su utilidad está inflada.':
    'How much each SKU leaves after fees, shipping, refunds and product cost, month by month. Ad spend cannot be attributed to a SKU, so this is profit before advertising. A SKU with no cost loaded is flagged because its profit is overstated.',
  '{{count}} dejan poco': '{{count}} with thin margin',
  'Venden pero pierden': 'Selling at a loss',
  'utilidad negativa en el periodo': 'negative profit in the period',
  'Pérdida de esos productos': 'Loss on those products',
  'Utilidad total': 'Total profit',
  '{{count}} SKU sin costo cargado': '{{count}} SKUs with no cost loaded',
  'Utilidad por mes — {{description}}': 'Profit by month — {{description}}',
  'Suma de la utilidad de todos los productos del filtro, antes de publicidad.': 'Sum of the profit of every product in the filter, before advertising.',
  'Ej. XMAS-7702': 'E.g. XMAS-7702',
  'Solo los que pierden': 'Only those losing money',
  'Por unidad': 'Per unit',
  'Sin costo cargado': 'No cost loaded',
  'Se marca "Deja poco" cuando el margen sobre ventas netas es menor a {{pct}}. El envío incluye la etiqueta real de Redo repartida por unidades entre las líneas de la orden.':
    '"Thin margin" is shown when the margin on net sales is below {{pct}}. Shipping includes the real Redo label, split by units across the order lines.',

  'No se pudo surtir o enviar': 'Could not be fulfilled or shipped',
  'El comprador cambió de opinión': 'Buyer changed their mind',
  'No hay cancelaciones en este periodo.': 'No cancellations in this period.',
  'Cancelaciones completadas de TikTok Shop con el motivo que da la plataforma. "Evitable" suma las que dependen de nosotros: sin inventario y órdenes que no se pudieron surtir o enviar a tiempo. La tasa es sobre las órdenes del mes (sin muestras).':
    'Completed TikTok Shop cancellations with the reason given by the platform. "Avoidable" adds up the ones that depend on us: out of stock and orders that could not be fulfilled or shipped on time. The rate is over the month\'s orders (samples excluded).',
  'Tasa de cancelación': 'Cancellation rate',
  '{{a}} de {{b}} órdenes': '{{a}} of {{b}} orders',
  'Ventas perdidas': 'Lost sales',
  'valor de los productos cancelados': 'value of the cancelled products',
  Evitable: 'Avoidable',
  '{{pct}} de lo perdido': '{{pct}} of what was lost',
  'Por falta de inventario': 'Due to lack of inventory',
  '{{count}} SKU siguen sin existencias': '{{count}} SKUs are still out of stock',
  'Cancelaciones por mes — {{description}}': 'Cancellations by month — {{description}}',
  'Órdenes canceladas por causa (barras) y tasa sobre las órdenes del mes (línea).': 'Cancelled orders by cause (bars) and rate over the month\'s orders (line).',
  'Ventas perdidas por causa — {{description}}': 'Lost sales by cause — {{description}}',
  'Valor de lo cancelado según el motivo de la plataforma.': 'Value of what was cancelled, by the platform\'s reason.',
  Motivos: 'Reasons',
  'Motivo de la plataforma': 'Platform reason',
  Causa: 'Cause',
  'Lo inició': 'Started by',
  'Productos más afectados': 'Most affected products',
  'Existencias hoy': 'Stock today',
  Reponer: 'Restock',
  'Las existencias de hoy salen del inventario publicado en TikTok Shop (el mismo que usa Distribución de inventario). "Reponer" marca los SKU que ya se cancelaron por falta de inventario y hoy siguen en cero. La fecha es la de la orden.':
    'Stock today comes from the inventory published on TikTok Shop (the same one Inventory distribution uses). "Restock" flags SKUs that were already cancelled for lack of inventory and are still at zero. The date is the order date.',
}

export default productInsights
