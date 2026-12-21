// Inglés del "Simulador de inventario" (pages/InventorySimulator.tsx y components/charts/FanChart.tsx).
// La clave es el texto en español.
const inventorySimulator: Record<string, string> = {
  'Simulador de inventario': 'Inventory simulator',
  'Rápido (90 %)': 'Fast (90%)',
  'Típico (50 %)': 'Typical (50%)',
  'Lento (10 %)': 'Slow (10%)',
  'No se agota': 'Does not sell out',
  'Fin de octubre': 'End of October',
  'Black Friday': 'Black Friday',
  'Cyber Monday': 'Cyber Monday',
  'Fin de noviembre': 'End of November',
  '15 de diciembre': 'December 15',
  '24 de diciembre': 'December 24',
  '31 de diciembre': 'December 31',
  'Fin del horizonte': 'End of horizon',
  Thanksgiving: 'Thanksgiving',
  'Pico histórico': 'Historical peak',
  'Sin crecimiento': 'No growth',
  'Crecimiento frenado': 'Dampened growth',
  'Crecimiento observado completo': 'Full observed growth',
  'La temporada de {{cutoff}} aún no cierra: se completó con la forma de los años completos.':
    'The season as of {{cutoff}} is not over yet: it was completed using the shape of the full years.',
  'Solo hay {{years}} años de historia: el nivel y el crecimiento son lo más incierto.':
    'There are only {{years}} years of history: the level and the growth are the most uncertain parts.',
  'El producto vendió solo {{units}} unidades la última temporada: usa la demanda manual de temporada.':
    'The product sold only {{units}} units last season: use the manual season demand.',
  'Poco historial propio: precio, comisiones y costo salen de toda la marca.':
    'Little history of its own: price, fees and cost come from the whole brand.',
  'Sin costo por unidad: la utilidad está sobrestimada. Captúralo.': 'No unit cost: profit is overstated. Enter it.',
  'El {{share}} de las ventas base no tiene costo cargado: el costo por unidad puede estar subestimado.':
    '{{share}} of base sales have no cost loaded: the unit cost may be understated.',
  'Sin historial de anuncios del producto: el presupuesto no cambia la demanda.':
    'No ads history for the product: the budget does not change demand.',
  'La respuesta a anuncios no es estable en las campañas: se usa un valor típico ({{beta}}).':
    'The response to ads is not stable across campaigns: a typical value is used ({{beta}}).',
  'La elasticidad de precio ({{value}}) es la medida en TikTok y es frágil: revisa el barrido de precios.':
    'The price elasticity ({{value}}) is the one measured on TikTok and is fragile: check the price sweep.',
  'El crecimiento observado ({{observed}}) es muy alto: no se repite, por eso se frena.':
    'The observed growth ({{observed}}) is very high: it does not repeat, so it is dampened.',
  'Prob. de agotarse a tiempo': 'Prob. of selling out in time',
  'Fecha típica': 'Typical date',
  'Utilidad promedio': 'Average profit',
  'Escenario malo (10 %)': 'Bad scenario (10%)',
  'Pon cuántas unidades traerías, cuándo empiezas a venderlas, el precio y el presupuesto de anuncios: el simulador corre miles de temporadas posibles con el historial diario de Amazon, TikTok y Walmart (incluye Black Friday, Cyber Monday y los picos de diciembre) y te dice con qué probabilidad se agota, cuándo y con qué utilidad. Es un pronóstico: da probabilidades, no una fecha segura. Lo que no captures se calibra solo con el historial.':
    'Enter how many units you would bring, when you start selling, the price and the ads budget: the simulator runs thousands of possible seasons using the daily history from Amazon, TikTok and Walmart (including Black Friday, Cyber Monday and the December peaks) and tells you how likely it is to sell out, when, and with what profit. It is a forecast: it gives probabilities, not a sure date. Anything you leave blank is calibrated from the history.',
  '{{sku}} · {{units}} u. la última temporada': '{{sku}} · {{units}} units last season',
  'Toda la marca': 'Whole brand',
  'Unidades a traer': 'Units to bring',
  'Inicio de venta': 'Sales start',
  'Precio por unidad ($)': 'Price per unit ($)',
  'Referencia {{price}}': 'Reference {{price}}',
  'Presupuesto de anuncios ($)': 'Ads budget ($)',
  'Costo por unidad ($)': 'Cost per unit ($)',
  'Fecha límite para agotar': 'Sell-out deadline',
  'Vacío = 31 de diciembre': 'Empty = December 31',
  'Precios por temporada': 'Prices by season',
  Agregar: 'Add',
  'Opcional: cambia el precio desde una fecha (por ejemplo, el Black Friday) y mira cómo cambia el resultado.':
    'Optional: change the price from a date on (for example, Black Friday) and see how the result changes.',
  'Supuestos (opcional)': 'Assumptions (optional)',
  'Crecimiento (%)': 'Growth (%)',
  'Observado {{a}}→{{b}}: {{g}}; se frena a la mitad': 'Observed {{a}}→{{b}}: {{g}}; cut in half',
  'Negativa: más precio, menos unidades': 'Negative: higher price, fewer units',
  'Comisiones (% de la venta)': 'Fees (% of sales)',
  'Devoluciones (% de la venta)': 'Refunds (% of sales)',
  'Demanda sin anuncios (%)': 'Demand without ads (%)',
  'Parte de las ventas que no depende de anuncios': 'Share of sales that does not depend on ads',
  'Incertidumbre (%)': 'Uncertainty (%)',
  'Qué tanto puede variar el nivel de la temporada': 'How much the season level can vary',
  'Valor del sobrante (% del costo)': 'Leftover value (% of cost)',
  '0 = el sobrante no se recupera': '0 = leftover is not recovered',
  'Demanda manual de temporada (u.)': 'Manual season demand (units)',
  'Para un producto nuevo sin historial': 'For a new product with no history',
  'Simulando…': 'Simulating…',
  Simular: 'Simulate',
  'Ajusta los datos y pulsa Simular.': 'Adjust the inputs and press Simulate.',
  'Corriendo miles de temporadas posibles…': 'Running thousands of possible seasons…',
  'Prob. de agotarse antes del {{date}}': 'Prob. of selling out before {{date}}',
  'Se agota en el horizonte: {{p}}': 'Sells out within the horizon: {{p}}',
  'Agotamiento típico': 'Typical sell-out',
  'Rápido (10 %) {{a}} · lento (90 %) {{b}}': 'Fast (10%) {{a}} · slow (90%) {{b}}',
  'Escenario malo {{a}} · bueno {{b}}': 'Bad scenario {{a}} · good {{b}}',
  'Sobrante esperado': 'Expected leftover',
  '{{n}} u.': '{{n}} units',
  'Capital invertido en el lote: {{c}}': 'Capital invested in the lot: {{c}}',
  'Prob. de pérdida': 'Prob. of loss',
  'Utilidad = ingreso neto − lote completo − anuncios': 'Profit = net revenue − whole lot − ads',
  'Demanda esperada de la temporada': 'Expected season demand',
  'Sin anuncios: {{n}} u. · demanda perdida por faltante: {{lost}} u.':
    'Without ads: {{n}} units · demand lost to stockouts: {{lost}} units',
  'Unidades vendidas acumuladas': 'Cumulative units sold',
  'La línea es el caso típico y la zona sombreada va del caso lento (10 %) al rápido (90 %). Cuando toca la línea roja del lote, el inventario se agotó.':
    'The line is the typical case and the shaded area goes from the slow case (10%) to the fast one (90%). When it reaches the red lot line, the inventory has sold out.',
  'Lote: {{n}} u.': 'Lot: {{n}} units',
  'Probabilidad de ya estar agotado': 'Probability of being sold out by then',
  '¿Cuántas unidades traer?': 'How many units to bring?',
  'Mismo precio y anuncios, distinto tamaño de lote. Comprar de más cuesta: todo el lote se paga y lo que no se vende queda como capital atrapado.':
    'Same price and ads, different lot size. Overbuying costs: the whole lot is paid for and what does not sell stays as tied-up capital.',
  'Sobrante prom.': 'Avg. leftover',
  'Tu lote': 'Your lot',
  'Máx. utilidad': 'Max. profit',
  'Seguro (≥ {{p}})': 'Safe (≥ {{p}})',
  '¿Y si cambio el precio, los anuncios o el crecimiento?': 'What if I change the price, the ads or the growth?',
  'Cada fila repite la simulación con ese único cambio; la fila resaltada es la actual.':
    'Each row repeats the simulation with that single change; the highlighted row is the current one.',
  'Precio por unidad': 'Price per unit',
  actual: 'current',
  'Presupuesto de anuncios': 'Ads budget',
  'Con qué se calibró': 'What it was calibrated with',
  'Temporada base {{year}}: {{units}} unidades estimadas para este producto (datos hasta {{cutoff}}).':
    'Base season {{year}}: {{units}} estimated units for this product (data up to {{cutoff}}).',
  'Crecimiento observado de {{a}} a {{b}}: {{g}}. Se aplica {{applied}} (frenado), porque el salto reciente incluye canales nuevos que no se repiten.':
    'Observed growth from {{a}} to {{b}}: {{g}}. {{applied}} is applied (dampened), because the recent jump includes new channels that do not repeat.',
  'Forma de la temporada: días relativos al Thanksgiving, mezclando años con más peso al reciente; los picos históricos más altos son {{peaks}}.':
    'Season shape: days relative to Thanksgiving, blending years with more weight on the recent one; the highest historical peaks are {{peaks}}.',
  'Anuncios: {{rho}} por unidad en la temporada base; respuesta de las ventas al gasto (beta) {{beta}}, {{source}}.':
    'Ads: {{rho}} per unit in the base season; sales response to spend (beta) {{beta}}, {{source}}.',
  'medida en {{n}} campañas de Amazon': 'measured on {{n}} Amazon campaigns',
  'valor típico': 'typical value',
  'Precio de referencia {{price}}, comisiones {{fee}} y devoluciones {{refund}} de la venta, tomados de las liquidaciones reales.':
    'Reference price {{price}}, fees {{fee}} and refunds {{refund}} of sales, taken from the actual settlements.',
  '{{n}} simulaciones. Con otra semilla el resultado cambia un poco: los porcentajes tienen un margen de error de pocos puntos.':
    '{{n}} simulations. With another seed the result changes slightly: the percentages have a margin of error of a few points.',

  // --- Confiabilidad del modelo (components/inventory/SimulatorBacktest.tsx) ---
  'Confiabilidad del modelo': 'Model reliability',
  'Probando el modelo con las temporadas pasadas…': 'Testing the model on past seasons…',
  'Para cada temporada pasada, el modelo se calibra solo con lo que se sabía antes de que empezara, pronostica por producto y se compara con lo que de verdad se vendió. Así se ve cuánto creerle a las probabilidades del simulador. No se pueden probar anuncios ni precio: no hay anuncios antes de 2026 ni precios históricos por producto.':
    'For each past season, the model is calibrated only with what was known before it started, forecasts each product and is compared with what actually sold. This shows how much to trust the simulator’s probabilities. Ads and price cannot be tested: there are no ads before 2026 and no historical prices per product.',
  'Temporada {{year}}': 'Season {{year}}',
  'Entrenado con {{train}} y evaluado en {{year}} hasta el {{cutoff}} (solo {{channels}}, los canales que ya vendían).':
    'Trained on {{train}} and tested on {{year}} up to {{cutoff}} (only {{channels}}, the channels that already sold).',
  'Solo {{n}} productos con historial suficiente: las cifras son orientativas.':
    'Only {{n}} products have enough history: the figures are indicative.',
  'El rango de 10 % a 90 % contuvo lo real solo en {{coverage}} de los productos (debería ser 80 %): el simulador está demasiado seguro de sí mismo.':
    'The 10%–90% range contained the actual value for only {{coverage}} of the products (it should be 80%): the simulator is overconfident.',
  'El rango de 10 % a 90 % contuvo lo real en {{coverage}} de los productos (debería ser 80 %): el rango sobra.':
    'The 10%–90% range contained the actual value for {{coverage}} of the products (it should be 80%): the range is wider than needed.',
  'El rango de 10 % a 90 % contuvo lo real en {{coverage}} de los productos (esperado 80 %): la incertidumbre está bien calibrada.':
    'The 10%–90% range contained the actual value for {{coverage}} of the products (expected 80%): the uncertainty is well calibrated.',
  'El modelo se quedó corto: lo real fue {{bias}} mayor que lo esperado (mediana por producto).':
    'The model fell short: actual sales were {{bias}} higher than expected (median per product).',
  'El modelo se pasó: lo real fue {{bias}} menor que lo esperado (mediana por producto).':
    'The model overshot: actual sales were {{bias}} lower than expected (median per product).',
  'El crecimiento aplicado ({{applied}}) fue mucho menor que el que se dio ({{implied}}).':
    'The growth applied ({{applied}}) was much lower than the growth that happened ({{implied}}).',
  'Los canales nuevos aportaron {{share}} de las unidades y no se pueden pronosticar con historial propio.':
    'New channels contributed {{share}} of the units and cannot be forecast from their own history.',
  'Productos sin historial previo vendieron {{share}} de lo real: el modelo no puede anticiparlos (usa la demanda manual).':
    'Products with no prior history sold {{share}} of the actual units: the model cannot anticipate them (use the manual demand).',
  'Los productos evaluados cubren solo {{share}} de las unidades.': 'The products tested cover only {{share}} of the units.',
  'Rango que acertó': 'Range hit rate',
  'Esperado: 80 % de los productos': 'Expected: 80% of products',
  Sesgo: 'Bias',
  'Real frente a esperado (mediana por producto)': 'Actual vs expected (median per product)',
  'Error de volumen': 'Volume error',
  'Diferencia absoluta entre lo esperado y lo real, sobre las unidades reales':
    'Absolute difference between expected and actual, over the actual units',
  '{{real}} u. reales': '{{real}} actual units',
  'Esperado {{mean}} (rango {{lo}}–{{hi}})': 'Expected {{mean}} (range {{lo}}–{{hi}})',
  'Producto por producto': 'Product by product',
  'La franja azul es el rango esperado (10 % a 90 %), la raya es el caso típico y el punto es lo que de verdad se vendió: verde si cayó dentro, rojo si no.':
    'The blue band is the expected range (10% to 90%), the line is the typical case and the dot is what actually sold: green if it fell inside, red if not.',
  Entrenamiento: 'Training',
  'Rango 10–90 %': 'Range 10–90%',
  'Real / esperado': 'Actual / expected',
  '¿Cuánto frenar el crecimiento?': 'How much should growth be dampened?',
  'Entre {{a}} y {{b}} las unidades crecieron {{o}}; en {{year}} el crecimiento que habría acertado fue {{i}}. Cada fila aplica una parte del crecimiento observado.':
    'Between {{a}} and {{b}} units grew {{o}}; in {{year}} the growth that would have been right was {{i}}. Each row applies a share of the observed growth.',
  'Con una sola temporada de entrenamiento no hay crecimiento que probar.':
    'With a single training season there is no growth to test.',
  Freno: 'Dampening',
  'Crecimiento aplicado': 'Growth applied',
  'Error por producto': 'Error per product',
  'Error en la marca': 'Brand-level error',
  Mejor: 'Best',
  'Canales nuevos (sin historial propio)': 'New channels (no history of their own)',
  'No hay con qué pronosticarlos: se comparan con lo que el modelo esperaba de los canales que ya existían.':
    'There is nothing to forecast them with: they are compared with what the model expected from the channels that already existed.',
  'Por día': 'Per day',
  'Frente a lo esperado': 'Vs expected',
  'Peso en el total': 'Share of total',
  'Qué sugiere la prueba': 'What the test suggests',
  'No hay productos suficientes para estimar la incertidumbre.': 'There are not enough products to estimate the uncertainty.',
  'Incertidumbre del nivel de la temporada: {{sigma}} (el simulador usa {{used}} por defecto).':
    'Season-level uncertainty: {{sigma}} (the simulator uses {{used}} by default).',
  'No se pudo probar el freno al crecimiento.': 'The growth dampening could not be tested.',
  'Freno al crecimiento: {{d}} del observado (el simulador usa {{used}}).':
    'Growth dampening: {{d}} of the observed growth (the simulator uses {{used}}).',
  'Con solo {{n}} temporadas probadas es una guía, no una garantía; un cambio de régimen (canales o productos nuevos, más anuncios) no se corrige con estos ajustes.':
    'With only {{n}} seasons tested this is a guide, not a guarantee; a change of regime (new channels or products, more ads) is not fixed by these adjustments.',
  'Usar en el simulador': 'Use in the simulator',
  "Cada canal se calibra y se simula aparte; el inventario es un solo lote que se vende con la demanda de todos juntos.": "Each channel is calibrated and simulated separately; the inventory is a single lot sold against the combined demand of all channels.",
  "Demanda esperada": "Expected demand",
  "Parte del total": "Share of total",
  "Rango (10 % – 90 %)": "Range (10 % – 90 %)",
  "Forma de temporada": "Season shape",
  "Propia": "Own",
  "De toda la marca": "From the whole brand",
  "Demanda acumulada por canal": "Cumulative demand by channel",
  "Caso típico (50 %) de lo que pediría cada canal si hubiera inventario de sobra.": "Typical case (50 %) of what each channel would ask for if there were plenty of stock.",
  "{{channel}} tiene poca historia: su forma de temporada sale de toda la marca.": "{{channel}} has little history: its season shape comes from the whole brand.",
  "Todos los canales suma los canales simulados por separado; también puedes ver uno solo.": "All channels adds up channels simulated separately; you can also view a single one.",
  "Todos los canales (suma)": "All channels (sum)",
  "Mezcla de canales": "Channel mix",
  "Supuestos por canal": "Assumptions by channel",
  "Precio ($)": "Price ($)",
  "Anuncios ($)": "Ads ($)",
  "Comisiones (%)": "Fees (%)",
  "Devoluciones (%)": "Returns (%)",
  "Correlación entre canales (%)": "Correlation between channels (%)",
  "Qué tanto se mueven juntos: 0 = independientes, 100 = suben y bajan a la vez": "How much they move together: 0 = independent, 100 = rise and fall together",
}

export default inventorySimulator
