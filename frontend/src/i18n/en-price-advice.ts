/** Inglés de las recomendaciones de precio (components/analytics/PriceAdvicePanel.tsx). Glosario: piso = price floor · lista = list price. */
const priceAdvice: Record<string, string> = {
  Recomendaciones: 'Recommendations',
  'Subir al piso': 'Raise to the floor',
  'Subir por poco stock': 'Raise for low stock',
  'Bajar por exceso': 'Lower for excess stock',
  Bajar: 'Lower',
  'Sin espacio para bajar': 'No room to lower',
  'Sin recomendación': 'No recommendation',
  'cobran menos de lo necesario': 'charging less than needed',
  'menos de {{days}} días': 'under {{days}} days',
  'más de {{days}} días': 'over {{days}} days',
  'sin costo o con pocas ventas': 'no cost loaded or few sales',
  'No hay recomendaciones con estos filtros.': 'No recommendations with these filters.',
  'El precio cobrado ({{price}}) está bajo el piso con margen mínimo ({{floor}}).':
    'The price charged ({{price}}) is below the floor with the minimum margin ({{floor}}).',
  'Quedan {{days}} días de stock entre canales y bodega: conviene vender más caro lo que se agota.':
    '{{days}} days of stock left across channels and warehouse: it pays to sell what is running out at a higher price.',
  'Hay {{days}} días de inventario en total: bajar un poco ayuda a rotarlo sin pasar del piso.':
    'There are {{days}} days of inventory in total: lowering a little helps move it without going below the floor.',
  'Sobra inventario ({{days}} días) pero el precio ya está en el piso con margen mínimo: no hay de dónde bajar.':
    'There is excess inventory ({{days}} days) but the price is already at the floor with the minimum margin: there is no room to lower.',
  'Solo recomienda: no cambia ningún precio. Nunca baja del piso con el margen mínimo, y no estima cuántas ventas se pierden o se ganan al mover el precio: prueba un paso y mide.':
    'Recommendations only: it does not change any price. It never goes below the floor with the minimum margin, and it does not estimate how many sales are lost or gained by moving the price: try one step and measure.',
  'Aún no hay datos de inventario (Excel del tracker o stock de los canales): sin ellos solo se puede subir al piso.':
    'There is no inventory data yet (tracker Excel or channel stock): without it you can only raise prices to the floor.',
  'El piso usa comisión, reembolsos, envío, costo y publicidad reales del periodo. Los días de stock salen del Planificador (canales + bodega para subir; todo el inventario para bajar). El paso de ajuste es de {{step}}.':
    'The floor uses the real commission, refunds, shipping, cost and advertising of the period. Days of stock come from the Planner (channels + warehouse to raise; all inventory to lower). The adjustment step is {{step}}.',
}

export default priceAdvice
