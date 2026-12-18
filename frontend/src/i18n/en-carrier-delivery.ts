// Inglés de "Entrega por transportista" (pages/CarrierDelivery.tsx). La clave es el texto en español.
const carrierDelivery: Record<string, string> = {
  'Entrega por transportista': 'Delivery by carrier',
  'Cuántos días tarda cada transportista desde que se crea el paquete hasta que se entrega. A tiempo = {{ok}} días o menos; tardío = más de {{late}}. Un paquete sin entregar tras {{open}} días se marca como demorado. Solo se alerta a transportistas con {{min}} entregas o más; "Lento" es una mediana {{factor}} veces mayor que la global.':
    'How many days each carrier takes from package creation to delivery. On time = {{ok}} days or fewer; late = more than {{late}}. A package still undelivered after {{open}} days is flagged as delayed. Only carriers with {{min}} or more deliveries are flagged; "Slow" means a median {{factor}} times the overall one.',
  Lento: 'Slow',
  'Paquetes demorados': 'Delayed packages',
  '{{n}} d': '{{n}} d',
  'Mediana de entrega': 'Median delivery time',
  'p90 {{p90}} · {{count}} entregas': 'p90 {{p90}} · {{count}} deliveries',
  'Entregas a tiempo': 'On-time deliveries',
  'en {{n}} días o menos': 'in {{n}} days or fewer',
  'de {{count}} sin entregar': 'of {{count}} undelivered',
  'Más rápido / más lento': 'Fastest / slowest',
  '{{count}} transportistas con alerta': '{{count}} carriers flagged',
  'Por transportista': 'By carrier',
  Transportista: 'Carrier',
  Paquetes: 'Packages',
  Entregados: 'Delivered',
  'Mediana · p90': 'Median · p90',
  'A tiempo': 'On time',
  Tardíos: 'Late',
  'Sin entregar': 'Undelivered',
  demorados: 'delayed',
  'pocos datos': 'little data',
  'No hay paquetes en este periodo.': 'No packages in this period.',
  'Los paquetes cancelados no cuentan. "Sin transportista" son paquetes cuya orden no trae el dato. La devolución cuenta solo las ya cerradas con reembolso o cambio.':
    'Cancelled packages are not counted. "(sin transportista)" are packages whose order has no carrier data. Returns count only those already closed with a refund or exchange.',
  'Estados más lentos': 'Slowest states',
  Mediana: 'Median',
  Promedio: 'Average',
  'Se muestran los 15 estados más lentos con 10 entregas o más.': 'Shows the 15 slowest states with 10 or more deliveries.',
}

export default carrierDelivery
