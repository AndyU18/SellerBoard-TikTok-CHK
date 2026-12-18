/** Inglés de Conciliación por orden (pages/OrderReconciliation.tsx). Glosario: liquidación/estado de cuenta = settlement/statement · reclamable = claimable · comisión de referido = referral fee. */
const orderReconciliation: Record<string, string> = {
  'Conciliación por orden': 'Order reconciliation',
  'Entregada y sin liquidar': 'Delivered but not settled',
  'Atascada sin entregar': 'Stuck, not delivered',
  'Comisión de más': 'Overcharged fee',
  'Venta bruta distinta': 'Gross sales differ',
  'Descuento distinto': 'Discount differs',
  'Reembolso sin caso': 'Refund without a case',
  'Ajuste de TikTok': 'TikTok adjustment',
  'Estado de cuenta que no cuadra': 'Statement that does not add up',
  'La orden se entregó o completó y TikTok no la ha liquidado. Se muestra lo que debería llegar (neto de comisión).':
    'The order was delivered or completed and TikTok has not settled it. Shown is what should arrive (net of the fee).',
  'Sigue en tránsito o sin recolectar pasado el plazo: mientras no se entregue, TikTok no la paga.':
    'Still in transit or uncollected past the deadline: TikTok does not pay it until it is delivered.',
  'TikTok cobró más del 6 % de comisión de referido sobre la venta neta de descuento.':
    'TikTok charged more than the 6% referral fee on sales net of discount.',
  'La venta bruta liquidada no coincide con el valor de lista de la orden.':
    'The settled gross sales do not match the order list value.',
  'El descuento del vendedor liquidado no coincide con el de la orden.':
    'The settled seller discount does not match the order discount.',
  'TikTok descontó un reembolso y no hay devolución ni cancelación registrada para esa orden.':
    'TikTok deducted a refund and there is no return or cancellation recorded for that order.',
  'Cargos o abonos manuales de la plataforma que no pertenecen a una orden. Los negativos son dinero que salió.':
    'Manual platform charges or credits that do not belong to an order. Negative amounts are money that left.',
  'El neto del estado de cuenta no cuadra con bruto − tarifas − envío + ajustes.':
    'The statement net does not match gross − fees − shipping + adjustments.',
  '{{days}} días desde la orden': '{{days}} days since the order',
  'Cobró {{actual}} ({{rate}} %) en vez de {{expected}}': 'Charged {{actual}} ({{rate}}%) instead of {{expected}}',
  'Reembolsó {{actual}} sin caso de devolución': 'Refunded {{actual}} with no return case',
  'Liquidó {{actual}}, la orden dice {{expected}}': 'Settled {{actual}}, the order says {{expected}}',
  'No hay diferencias en este periodo.': 'No differences in this period.',
  'Esperar antes de reclamar': 'Wait before claiming',
  '{{days}} días': '{{days}} days',
  'Compara, orden por orden, lo que TikTok liquidó contra lo que vendimos: órdenes entregadas que nunca se pagaron, comisiones por encima del 6 %, reembolsos sin respaldo, ajustes manuales y estados de cuenta que no cuadran. "Reclamable" es lo que se puede pedir a TikTok; el resto es para revisar. Las muestras no cuentan.':
    'Compares, order by order, what TikTok settled against what we sold: delivered orders that were never paid, fees above 6%, refunds with no backing, manual adjustments and statements that do not add up. "Claimable" is what can be asked of TikTok; the rest is for review. Samples are excluded.',
  'Reclamable a TikTok': 'Claimable from TikTok',
  'no liquidado, comisión de más y reembolsos sin caso': 'unsettled, overcharged fees and refunds without a case',
  'Total a revisar': 'Total to review',
  '{{count}} hallazgos en {{orders}} órdenes': '{{count}} findings across {{orders}} orders',
  'Pendiente de pago': 'Pending payment',
  '{{count}} estados de cuenta en proceso': '{{count}} statements in process',
  'Ajustes netos de TikTok': 'Net TikTok adjustments',
  'cargos y abonos sin orden': 'charges and credits with no order',
  'Resumen por revisión': 'Summary by check',
  Revisión: 'Check',
  'Qué significa': 'What it means',
  Casos: 'Cases',
  Importe: 'Amount',
  Reclamable: 'Claimable',
  'Órdenes con diferencias': 'Orders with differences',
  'Todas las revisiones': 'All checks',
  Orden: 'Order',
  Fecha: 'Date',
  'Estado de la orden': 'Order status',
  Detalle: 'Detail',
  'Se muestran las 200 de mayor importe.': 'The 200 largest amounts are shown.',
  'Ajustes de TikTok sin orden': 'TikTok adjustments with no order',
  'Estado de cuenta': 'Statement',
  Esperado: 'Expected',
  Pagado: 'Paid',
  Diferencia: 'Difference',
  'Estados de cuenta que no cuadran': 'Statements that do not add up',
  'El plazo para reclamar cuenta desde la fecha de la orden. Las órdenes aún sin entregar no se reclaman: TikTok las paga al entregarlas. El cuadre de cada pago contra sus estados de cuenta está en Pagos.':
    'The claim deadline counts from the order date. Orders not yet delivered are not claimed: TikTok pays them on delivery. Each payment is checked against its statements in Payments.',
}

export default orderReconciliation
