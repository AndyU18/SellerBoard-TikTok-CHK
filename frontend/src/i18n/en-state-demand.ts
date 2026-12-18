// Inglés de "Mapa por estado" (pages/StateDemand.tsx). La clave es el texto en español.
const stateDemand: Record<string, string> = {
  'Mapa por estado': 'State map',
  'Colorear por': 'Color by',
  Ventas: 'Sales',
  Órdenes: 'Orders',
  'Ticket promedio': 'Average ticket',
  '% de cancelación': '% cancelled',
  '% de devolución': '% returned',
  'Cancela mucho': 'High cancellations',
  'Devuelve mucho': 'High returns',
  'Dónde se vende, a qué ticket y dónde se cancela o devuelve más. La venta es el total de la orden sin impuesto, sin canceladas ni muestras. Las tasas solo se pintan en estados con {{min}} órdenes o más, y se alertan cuando superan {{factor}} veces la tasa nacional.':
    'Where you sell, at what ticket, and where more orders are cancelled or returned. Sales is the order total without tax, excluding cancelled orders and samples. Rates are only painted for states with {{min}} orders or more, and are flagged when they exceed {{factor}} times the national rate.',
  '{{count}} estados': '{{count}} states',
  '{{count}} órdenes': '{{count}} orders',
  Concentración: 'Concentration',
  'de la venta en los 3 estados principales': 'of sales in the top 3 states',
  'Cancelación / devolución': 'Cancellation / return',
  '{{count}} estados con alerta': '{{count}} states with alerts',
  '{{state}}: sin órdenes': '{{state}}: no orders',
  '{{state}}: {{sales}} en {{orders}} órdenes · ticket {{ticket}} · cancela {{cancel}} · devuelve {{ret}}':
    '{{state}}: {{sales}} in {{orders}} orders · ticket {{ticket}} · cancels {{cancel}} · returns {{ret}}',
  'Estado seleccionado': 'Selected state',
  'Parte de la venta': 'Share of sales',
  Canceladas: 'Cancelled',
  Devueltas: 'Returned',
  'Muestras enviadas': 'Samples sent',
  'Haz clic en un estado del mapa para ver su detalle.': 'Click a state on the map to see its detail.',
  'Detalle por estado': 'Detail by state',
  Estado: 'State',
  Parte: 'Share',
  Muestras: 'Samples',
  Alertas: 'Alerts',
  'No hay órdenes en este periodo.': 'No orders in this period.',
  'El costo del envío por estado se ve en el análisis de envío. Las devoluciones cuentan solo las ya cerradas con reembolso o cambio.':
    'Shipping cost by state is in the shipping analysis. Returns only count those already closed with a refund or exchange.',
}

export default stateDemand
