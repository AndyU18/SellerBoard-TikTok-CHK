/** Inglés de las compras en el flujo de caja (components/analytics/PurchasesCash.tsx). Glosario: FOB = FOB · arancel y flete = duty and freight. */
const purchases: Record<string, string> = {
  'En producción': 'In production',
  'Pedido sugerido': 'Suggested order',
  'Arancel y flete': 'Duty and freight',
  'Compras: qué sale y cómo queda la caja': 'Purchases: what goes out and where cash ends up',
  'FOB se paga antes de llegar': 'FOB is paid before arrival',
  'Incluir pedidos sugeridos': 'Include suggested orders',
  '{{days}} días': '{{days}} days',
  'Aún no hay órdenes en producción ni embarques en tránsito: carga el Excel del tracker en el Planificador.':
    'There are no orders in production or shipments in transit yet: upload the tracker Excel in the Planner.',
  'Ningún canal informa liquidaciones todavía: las entradas esperadas son cero y el neto solo refleja las compras.':
    'No channel reports settlements yet: expected inflows are zero and the net only reflects purchases.',
  'Sale por compras': 'Going out for purchases',
  '{{fob}} FOB + {{landed}} arancel y flete': '{{fob}} FOB + {{landed}} duty and freight',
  'Entra por liquidaciones': 'Coming in from settlements',
  'proyección de cobros del periodo': 'projected collections for the period',
  'Neto del periodo': 'Net for the period',
  'Punto más bajo de la caja': 'Lowest point of cash',
  'en negativo desde {{date}}': 'negative since {{date}}',
  'no pasa a negativo': 'does not go negative',
  'Hay {{money}} más en pagos que caen después de este horizonte.': 'There is {{money}} more in payments falling after this horizon.',
  '{{lines}} líneas ({{qty}} unidades) no tienen fecha de llegada y no entran a la proyección. ':
    '{{lines}} lines ({{qty}} units) have no arrival date and are left out of the projection. ',
  'Sin costo cargado, no suman dinero: {{skus}}.': 'With no cost loaded they add no money: {{skus}}.',
  'Pagos de compras y saldo acumulado': 'Purchase payments and running balance',
  'Barras hacia abajo: pagos por día (FOB y arancel y flete). Línea: saldo acumulado = cobros esperados menos compras.':
    'Downward bars: payments per day (FOB and duty and freight). Line: running balance = expected collections minus purchases.',
  'Saldo acumulado': 'Running balance',
  'Fecha de pago': 'Payment date',
  Importe: 'Amount',
  'No hay pagos de compras proyectados.': 'There are no projected purchase payments.',
  vencido: 'overdue',
  'Supuestos: en producción el FOB se paga los días indicados antes de llegar a bodega y el arancel y flete al llegar; en tránsito el FOB ya está pagado. Los pedidos sugeridos pagan el FOB el día de pedir. El costo sale de la última recepción de contenedor de cada SKU o, si no hay, del costo vigente. Una fecha vencida se paga mañana. Es una proyección, no un calendario de pagos.':
    'Assumptions: for production the FOB is paid the indicated days before reaching the warehouse and duty and freight on arrival; for in-transit shipments the FOB is already paid. Suggested orders pay the FOB on the day they are placed. The cost comes from the latest container receipt of each SKU or, if there is none, the current cost. An overdue date is paid tomorrow. It is a projection, not a payment calendar.',
}

export default purchases
