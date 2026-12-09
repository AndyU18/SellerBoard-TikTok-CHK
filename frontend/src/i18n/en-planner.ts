/** Inglés del Planificador de inventario (pages/Planner.tsx). Glosario: bodega = warehouse · tránsito = in transit · producción = in production. */
const planner: Record<string, string> = {
  'Planificador de inventario': 'Inventory planner',
  Amazon: 'Amazon',
  Alta: 'High',
  'la bodega': 'the warehouse',
  'las órdenes en producción': 'the orders in production',
  'los embarques en tránsito': 'the shipments in transit',
  bodega: 'warehouse',
  producción: 'production',
  tránsito: 'in transit',
  'un canal': 'a channel',
  'Falta cargar {{what}}: el plan no lo considera.': 'Missing data for {{what}}: the plan does not take it into account.',
  'La foto de {{what}} tiene {{days}} días: vuelve a cargar el Excel.': 'The snapshot of {{what}} is {{days}} days old: upload the Excel again.',
  '{{sku}}: la línea de {{kind}} {{reference}} ({{qty}} u.) aparece {{times}} veces; revisa si se cuenta doble.':
    '{{sku}}: the {{kind}} line {{reference}} ({{qty}} units) appears {{times}} times; check whether it is counted twice.',
  '{{sku}}: {{kind}} {{reference}} ({{qty}} u.) debía llegar el {{eta}} (hace {{days}} días).':
    '{{sku}}: {{kind}} {{reference}} ({{qty}} units) was due on {{eta}} ({{days}} days ago).',
  '{{sku}} ({{qty}} u. en {{where}}) no existe como producto: agrégalo o crea un alias.':
    '{{sku}} ({{qty}} units in {{where}}) does not exist as a product: add it or create an alias.',
  '{{sku}}: en bodega hay {{committed}} comprometidas y solo {{on_hand}} en mano.':
    '{{sku}}: the warehouse has {{committed}} committed and only {{on_hand}} on hand.',
  '{{sku}} vendió {{units}} u. en 30 días y no tiene stock ni nada en camino.':
    '{{sku}} sold {{units}} units in 30 days and has no stock and nothing on the way.',
  '{{sku}}: tiene {{units}} u. sin costo cargado; el valor del inventario queda incompleto.':
    '{{sku}}: has {{units}} units with no cost loaded; the inventory value is incomplete.',
  'Peso de la última semana': 'Last-week weight',
  'Plan por SKU': 'Plan by SKU',
  Control: 'Control',
  'Cargar Excel': 'Upload Excel',
  'Todavía no hay datos de bodega, tránsito ni producción: el plan usa solo lo que hay en los canales. Carga el Excel del tracker en «Cargar Excel».':
    'There is no warehouse, in-transit or production data yet: the plan only uses what is in the channels. Upload the tracker Excel in “Upload Excel”.',
  '{{count}} productos se quedarán sin stock antes de que llegue lo que viene en camino.':
    '{{count}} products will run out of stock before what is on the way arrives.',
  'Filtra por «Hueco sin stock» para verlos.': 'Filter by “Stock gap” to see them.',
  'Hueco sin stock': 'Stock gap',
  '{{count}} sin nada en camino y menos días que la entrega': '{{count}} with nothing on the way and fewer days than the lead time',
  'Mover desde bodega': 'Move from warehouse',
  'unidades a repartir entre canales': 'units to split across channels',
  'tránsito + producción · capital en stock {{money}}': 'in transit + production · capital in stock {{money}}',
  'En canales (AMZ / TT / WM)': 'In channels (AMZ / TT / WM)',
  Bodega: 'Warehouse',
  'Se agota': 'Runs out',
  'Próxima llegada': 'Next arrival',
  'Venta diaria = mezcla del ritmo de la última semana y del último mes, por el factor de temporada. Días de inventario = lo que hay en canales y bodega entre la venta diaria. Se pide cuando todo lo disponible (incluido lo que está en camino) dura menos que el tiempo de entrega más el colchón. El reparto de bodega iguala los días de cobertura de cada canal. Solo recomienda: no escribe nada en Amazon, TikTok ni Walmart.':
    'Daily sales = a blend of the last week’s pace and the last month’s, times the season factor. Days of inventory = what is in the channels and warehouse divided by daily sales. An order is due when everything available (including what is on the way) lasts less than the lead time plus the buffer. The warehouse split equalises each channel’s days of cover. It only recommends: nothing is written to Amazon, TikTok or Walmart.',
  'Todo en orden: el control no encontró nada que revisar.': 'All good: the control found nothing to review.',
  Gravedad: 'Severity',
  Hallazgo: 'Finding',
  'Reemplaza la hoja «Control» del tracker: revisa que las fotos estén al día, que no haya órdenes repetidas o atrasadas, que los SKU existan como producto y que nada se venda sin stock.':
    'Replaces the tracker’s “Control” sheet: it checks that the snapshots are up to date, that there are no repeated or late orders, that SKUs exist as products and that nothing sells without stock.',
  '{{days}} d sin stock': '{{days}} d without stock',
  'Nada en camino': 'Nothing on the way',
  'Sube el Excel del tracker de inventario (.xlsx). Se leen las hojas «WH» (descarga de NetSuite), «POs in production» y «POs in transit»; las demás se ignoran. Cada carga reemplaza la foto anterior de lo que trae el archivo.':
    'Upload the inventory tracker Excel (.xlsx). The “WH” (NetSuite download), “POs in production” and “POs in transit” sheets are read; the rest are ignored. Each upload replaces the previous snapshot of what the file contains.',
  'Archivo del tracker': 'Tracker file',
  'Listo: {{wh}} ítems de bodega, {{po}} líneas en producción y {{tr}} en tránsito.':
    'Done: {{wh}} warehouse items, {{po}} lines in production and {{tr}} in transit.',
  'sin cambios': 'unchanged',
  'Última carga': 'Last upload',
  '{{rows}} filas · {{date}}': '{{rows}} rows · {{date}}',
}

export default planner
