// Texto de cada pantalla para el tour guiado: qué es y cómo usarla. Una entrada por página del menú (id de App.tsx).
// Consumido por lib/tour/steps.ts. El texto en español es la clave de traducción (catálogo en i18n/en-inventory-simulator.ts).
import { t } from '@/i18n'

export interface PageGuide {
  what: string // para qué sirve la pantalla
  use: string // cómo leerla y qué hacer con ella
}

export function pageGuide(id: string): PageGuide | null {
  switch (id) {
    case 'dashboard':
      return { what: t('Resumen ejecutivo del negocio: ventas, utilidad y margen del período y canal elegidos, con lo que más cambió.'), use: t('Empieza por las tarjetas de arriba y baja a las tendencias; compara contra el período anterior para saber si vas mejor o peor.') }
    case 'tiktok':
      return { what: t('Espacio de TikTok Shop: todo lo del canal (ventas, creadores, anuncios, LIVE, liquidaciones) filtrado a TikTok.'), use: t('Usa la lista desplegable del menú lateral para cambiar de sección; cada sección ya viene filtrada a TikTok Shop.') }
    case 'tiktokAds':
      return { what: t('Centro de publicidad de TikTok Ads: gasto, resultados y rendimiento de campañas, grupos y anuncios.'), use: t('Revisa gasto contra ventas atribuidas y busca las campañas que gastan sin vender.') }
    case 'walmart':
      return { what: t('Espacio de Walmart: ventas, oportunidades por SKU (stock WFS, Buy Box, precio, calificación), reembolsos y liquidaciones.'), use: t('Cambia de pestaña para ver cada tema; todo viene filtrado a Walmart.') }
    case 'visual':
      return { what: t('Análisis visual: gráficos para entender de dónde viene el dinero y cómo se reparte entre canales, productos y costos.'), use: t('Pasa el cursor sobre los gráficos para ver el detalle y descarga el que necesites como imagen o CSV.') }
    case 'actionOutcomes':
      return { what: t('Resultados de acciones: lo que marcaste como hecho, si se resolvió o reincide, y el dinero ignorado en acciones descartadas.'), use: t('Mira la tasa de resolución por área y abre lo que reincide: ahí la acción no atacó la causa.') }
    case 'actionCenter':
      return { what: t('Centro de acciones: la lista priorizada de lo que conviene hacer hoy, con el dinero en juego de cada punto.'), use: t('Marca cada acción como hecha, pospuesta o descartada: así el sistema mide después si funcionó.') }
    case 'alerts':
      return { what: t('Alertas: avisos automáticos de cosas fuera de lo normal (datos atrasados, márgenes, quiebres, reembolsos, anomalías).'), use: t('Ordena por gravedad, abre el aviso para ver el detalle y corrige la causa en la pantalla que se indica.') }
    case 'assistant':
      return { what: t('Asistente: preguntas en lenguaje natural sobre tus cifras, con respuestas basadas en los datos del sistema.'), use: t('Pregunta por un producto, canal o período concreto; entre más específico, mejor la respuesta.') }
    case 'forecast':
      return { what: t('Pronóstico y metas: hacia dónde va el período y cuánto falta para las metas de ventas y utilidad.'), use: t('Compara el ritmo actual con la meta y ajusta la meta si ya no es realista.') }
    case 'pnl':
      return { what: t('Estado de resultados: de las ventas a la utilidad neta, línea por línea (comisiones, envíos, anuncios, costos).'), use: t('Lee de arriba hacia abajo y fíjate en qué línea se come el margen.') }
    case 'pareto':
      return { what: t('Pareto ABC: qué pocos productos generan la mayor parte de las ventas o de la utilidad.'), use: t('Los A sostienen el negocio: cuídalos primero; los C son candidatos a depurar.') }
    case 'versus':
      return { what: t('Versus: compara dos períodos, canales o productos lado a lado.'), use: t('Elige las dos cosas a comparar arriba y mira qué diferencias explican el cambio.') }
    case 'pricing':
      return { what: t('Precios: cómo se compara el precio de cada producto con su costo, comisiones y márgenes.'), use: t('Busca productos con margen bajo o negativo y revisa si conviene subir precio.') }
    case 'tariffs':
      return { what: t('Aranceles: el impacto de los aranceles de importación en el costo y la utilidad de cada producto.'), use: t('Cambia los supuestos para ver cuánto se mueve la utilidad por producto.') }
    case 'orderProfit':
      return { what: t('Utilidad por orden: cuánto ganó o perdió cada pedido después de todos sus costos.'), use: t('Ordena por utilidad para ver las órdenes que pierden dinero y abre una para ver su desglose.') }
    case 'skuProfit':
      return { what: t('Utilidad por producto: ventas, costos, margen y utilidad de cada SKU en el período.'), use: t('Ordena por utilidad o margen; los productos con mucho volumen y poco margen merecen atención.') }
    case 'cancellations':
      return { what: t('Cancelaciones: pedidos cancelados, su motivo y lo que costaron.'), use: t('Busca patrones por producto o motivo para atacar la causa.') }
    case 'minPrice':
      return { what: t('Precio mínimo real: el precio por debajo del cual cada producto pierde dinero, con todos los costos incluidos.'), use: t('Compara el mínimo con tu precio actual; si están cerca, no hay espacio para descuentos.') }
    case 'costRisk':
      return { what: t('Utilidad en riesgo: dinero que podría no ser real por costos faltantes o dudosos.'), use: t('Carga primero el costo de los productos que más venden sin costo.') }
    case 'simulator':
      return { what: t('Simulador ¿y si…?: prueba cambios de precio, costo, volumen o comisiones y ve cómo cambia la utilidad.'), use: t('Mueve un control a la vez para entender qué pesa más.') }
    case 'ads':
      return { what: t('Publicidad: gasto en anuncios contra las ventas que generan, con ROAS y utilidad después de anuncios.'), use: t('Busca el gasto que no devuelve ventas y recórtalo o ajústalo.') }
    case 'promotions':
      return { what: t('Promociones: las promociones activas y pasadas con su costo.'), use: t('Revisa cuánto descuento diste y si el volumen lo justificó.') }
    case 'promoEffect':
      return { what: t('Efecto de promociones: si una promoción realmente subió las ventas o solo regaló margen.'), use: t('Compara el antes y el durante: si no sube el volumen, la promoción no se paga.') }
    case 'stateDemand':
      return { what: t('Mapa por estado: de dónde vienen las ventas y la utilidad por estado.'), use: t('Los estados con más ventas y menos margen suelen tener envíos caros.') }
    case 'priceElasticity':
      return { what: t('Elasticidad de precio: cuánto cambia la demanda cuando cambia el precio de cada producto.'), use: t('Un producto muy elástico pierde mucho volumen si subes precio; uno inelástico tolera subidas.') }
    case 'inventory':
      return { what: t('Inventario: unidades disponibles por producto y canal, y cuántos días de venta alcanzan.'), use: t('Ordena por días de cobertura: lo que se agota pronto necesita reposición.') }
    case 'reorder':
      return { what: t('Reposición: qué productos conviene reponer, cuánto y cuándo según su ritmo de venta.'), use: t('Atiende primero lo urgente y confirma las cantidades antes de pedir.') }
    case 'planner':
      return { what: t('Planificador de inventario: arma pedidos y planes de abastecimiento con fechas y cantidades.'), use: t('Revisa los supuestos de cada producto antes de confirmar un pedido.') }
    case 'distribution':
      return { what: t('Distribución de inventario: cómo repartir el stock entre canales para vender más sin quedarte sin producto.'), use: t('Mueve unidades hacia el canal que más rápido las vende.') }
    case 'seasonForecast':
      return { what: t('Pronóstico de temporada: cuánto se espera vender en la temporada alta con la forma de años anteriores.'), use: t('Compara lo vendido contra lo esperado semana a semana para detectar si la temporada se adelantó o se retrasó.') }
    case 'inventorySim':
      return { what: t('Simulador de inventario: prueba un lote, precio y anuncios y ve utilidad, riesgo de pérdida y probabilidad de vender todo a tiempo.'), use: t('Usa las pestañas: Simular para el plan, Confiabilidad para saber cuánto creerle y Laboratorio para optimizar.') }
    case 'inventoryWhatIf':
      return { what: t('Stock ilimitado: cuánto habrías vendido en una temporada o rango de fechas sin quedarte sin producto, con los reembolsos y la utilidad que faltaron.'), use: t('Elige la vista (general o un canal), la temporada o las fechas y pulsa Ver qué hubiera pasado; revisa los productos y tramos con más venta perdida.') }
    case 'inventoryPlans':
      return { what: t('Comparador de planes: pon dos o más planes de lote y precio (por ejemplo 10 000 unidades a $X contra 2 000 a $Y) y mira cuál deja más utilidad con menos riesgo.'), use: t('Elige la vista (general o un canal), ajusta lote, precio y anuncios de cada plan y pulsa Comparar planes; lee el veredicto y la tabla: en verde está el mejor de cada fila.') }
    case 'inventoryPeaks':
      return { what: t('Picos de ventas: los días que más se vendió, a qué precio y qué los rodeó, el pico de cada temporada y de cada producto.'), use: t('Elige la vista (general o un canal), un período o una temporada y pulsa Ver picos; revisa si el pico vino con descuento y cuánto se vende según el precio.') }
    case 'inventoryPricePoint':
      return { what: t('Precio z y óptimo: cuánto se hubiera vendido a otro precio y cuál deja más utilidad, sobre lo ocurrido y para el próximo lote.'), use: t('Elige la vista (general o un canal) y un producto, escribe precios z o cambios en % y pulsa Calcular; en Para el próximo lote barre los precios con las simulaciones. Revisa la elasticidad usada y si el óptimo queda en el borde.') }
    case 'inventoryHistory':
      return { what: t('Histórico de ventas: la venta por día, semana o mes, por producto y por canal, contra el período anterior.'), use: t('Elige la vista (general o un canal), un período y el nivel, y pulsa Consultar; pulsa un producto de la tabla para ver solo su historial.') }
    case 'inventoryAds':
      return { what: t('Elasticidad de anuncios: cuánto suben las unidades con el gasto en anuncios, qué rinde cada dólar extra y qué nivel de gasto deja más utilidad.'), use: t('Elige la vista (general o un canal), un período y un producto, y pulsa Consultar; revisa si la elasticidad es medida o típica y compara los niveles de gasto en la tabla.') }
    case 'inventoryJoint':
      return { what: t('Punto óptimo conjunto: la mejor combinación de precio, gasto en anuncios y tamaño del lote a la vez.'), use: t('Elige la vista (general o un canal) y un producto, fija el criterio y los límites de riesgo y pulsa Buscar el punto óptimo; revisa si el mejor punto queda en el borde de lo probado y compara las alternativas.') }
    case 'inventoryExtremes':
      return { what: t('100 casos extremos: tu plan probado contra escenarios límite de demanda, precio, anuncios, costos y retraso de entrega, para ver dónde se rompe.'), use: t('Elige la vista (general o un canal) y un producto, escribe el plan y pulsa Probar los casos; revisa cuántos casos rompen el plan, qué palanca pesa más y qué lote aguanta mejor.') }
    case 'inventoryBase':
      return { what: t('Simulador base: el estado de resultados de un período con el precio, el costo y el volumen cambiados a mano, con cada fórmula a la vista.'), use: t('Elige la vista (general o un canal), un período y un producto, escribe los cambios en % y pulsa Calcular; revisa la utilidad del escenario, el volumen que la mantiene y la tabla de precio por volumen.') }
    case 'inventoryGoals':
      return { what: t('Escenarios con metas: los planes guardados de Punto óptimo conjunto, Casos extremos y Simulador base, con sus cifras y las metas que debe cumplir cada uno.'), use: t('Filtra por herramienta, canal y producto; abre un escenario y pulsa Volver a evaluar para ver si sus metas se siguen cumpliendo con los datos de hoy, cambia las metas o marca de 2 a 6 de la misma herramienta y pulsa Comparar.') }
    case 'inventoryCalibration':
      return { what: t('Calibración del pronóstico: prueba si corregir el sesgo y ensanchar los rangos habría acertado más, y muestra la tasa de devolución por canal.'), use: t('Revisa el veredicto de cada canal y horizonte (solo conviene aplicar lo que ayuda), toca una fila para ver sus cortes y compara la devolución de Amazon, TikTok Shop y Walmart.') }
    case 'inventoryPromoEvents':
      return { what: t('Eventos desde promociones reales: mide el efecto de cada promoción de TikTok Shop y propone eventos para el simulador solo cuando la medición es creíble.'), use: t('Revisa por qué cada promoción se mide o no, elige una propuesta, ponle la fecha en que se repetiría y pulsa Llevar al simulador; luego abre el simulador y ahí estarán tus eventos.') }
    case 'inventoryDeviation':
      return { what: t('Desvío por canal: compara lo que cada canal vendió las últimas semanas con el rango que el simulador esperaba y avisa en Alertas cuando se sale.'), use: t('Revisa el estado de cada canal y sus últimas semanas; dos semanas seguidas fuera del rango en el mismo sentido son una advertencia. Un canal con datos atrasados no se juzga.') }
    case 'logistics':
      return { what: t('Logística: tiempos y costos de envío y entrega.'), use: t('Busca los envíos más lentos o caros y revisa su transportista.') }
    case 'carrierDelivery':
      return { what: t('Entrega por transportista: qué tan rápido y confiable entrega cada transportista.'), use: t('Compara transportistas por tiempo y por incidencias.') }
    case 'returns':
      return { what: t('Devoluciones: cuánto se devuelve, por qué y cuánto cuesta.'), use: t('Los productos con más devoluciones suelen tener un problema de descripción o calidad.') }
    case 'dayparting':
      return { what: t('Horas pico: a qué horas y días se vende más.'), use: t('Concentra anuncios y publicaciones en las horas con más ventas.') }
    case 'cashflow':
      return { what: t('Flujo de caja: cuánto dinero entró, cuánto está por llegar y cuándo.'), use: t('Fíjate en lo pendiente: es dinero ya vendido que aún no cobras.') }
    case 'settlementAging':
      return { what: t('Dinero atorado: liquidaciones que llevan mucho tiempo sin pagarse, por antigüedad.'), use: t('Reclama primero lo más viejo.') }
    case 'settlements':
      return { what: t('Desglose de liquidación: de qué se compone cada pago del canal (ventas, comisiones, reembolsos, ajustes).'), use: t('Compara contra lo que esperabas recibir para detectar cobros raros.') }
    case 'reconciliation':
      return { what: t('Conciliación: cuadra lo vendido contra lo que el canal pagó, por período.'), use: t('Las diferencias distintas de cero son lo que hay que investigar.') }
    case 'orderReconciliation':
      return { what: t('Conciliación por orden: lo mismo, pero orden por orden.'), use: t('Filtra las órdenes con diferencia y abre una para ver dónde se perdió el dinero.') }
    case 'redo':
      return { what: t('Resumen de Redo: el costo de las etiquetas de envío de Redo, por período.'), use: t('Compara el costo por orden contra el esperado.') }
    case 'redoCosts':
      return { what: t('Costo por orden de Redo: lo que costó la etiqueta de cada orden.'), use: t('Busca las órdenes con costo muy por encima del promedio.') }
    case 'redoCorrections':
      return { what: t('Correcciones por SKU: ajustes de peso y medidas que corrigen cobros de etiquetas.'), use: t('Corrige los SKU con más ajustes para dejar de pagar de más.') }
    case 'redoBilling':
      return { what: t('Facturación y saldo de Redo: lo facturado, pagado y el saldo pendiente.'), use: t('Verifica que el saldo coincida con tus pagos.') }
    case 'redoCharges':
      return { what: t('Libro de cargos de Redo: cada cargo individual.'), use: t('Úsalo para rastrear un cobro específico.') }
    case 'sampleStrategy':
      return { what: t('Política de muestras: a qué creadores conviene enviar muestras y cuánto invertir.'), use: t('Prioriza creadores con buen retorno y recorta donde la muestra no vende.') }
    case 'creatorProfit':
      return { what: t('Rentabilidad por creador: cuánta utilidad deja cada creador después de comisiones y muestras.'), use: t('Un creador que vende mucho pero deja poca utilidad puede costar más de lo que aporta.') }
    case 'creatorReturn':
      return { what: t('Retorno por creador: ventas generadas contra lo invertido en cada creador.'), use: t('Compara el retorno entre creadores para decidir con quién seguir.') }
    case 'samples':
      return { what: t('Muestras: las muestras enviadas, su estado y si ya generaron ventas.'), use: t('Busca muestras viejas sin publicar: el producto ya salió y no hay contenido.') }
    case 'creatives':
      return { what: t('Creativos: rendimiento de los videos y anuncios.'), use: t('Replica lo que funciona y pausa lo que no convierte.') }
    case 'funnel':
      return { what: t('Embudo: de las vistas a la compra, dónde se pierde la gente.'), use: t('El paso con mayor caída es el que más conviene mejorar.') }
    case 'productFunnel':
      return { what: t('Embudo por producto: el mismo embudo, producto por producto.'), use: t('Compara productos para ver cuáles convierten peor.') }
    case 'live':
      return { what: t('LIVE: rendimiento de las transmisiones en vivo.'), use: t('Compara transmisiones por ventas por hora y por espectadores.') }
    case 'tiktokReport':
      return { what: t('Reporte mensual de TikTok: el cierre del mes del canal, listo para revisar o exportar.'), use: t('Elige el mes y descarga el reporte para compartirlo.') }
    case 'products':
      return { what: t('Productos: el catálogo con sus datos y a qué canales pertenece.'), use: t('Busca un producto y revisa que sus datos estén completos.') }
    case 'skus':
      return { what: t('Gestor de SKU: une los códigos de un mismo producto entre canales.'), use: t('Los SKU sin vincular parten las cifras del mismo producto: únelos.') }
    case 'dataTrust':
      return { what: t('Confianza en las cifras: qué tan confiables son los números que ves y por qué (atraso, huecos, costos faltantes).'), use: t('Atiende primero lo marcado como grave; esas cifras pueden estar mal.') }
    case 'anomalies':
      return { what: t('Anomalías: días fuera de lo normal por canal y métrica, comparados con el mismo día de la semana.'), use: t('Abre una métrica para ver el día raro contra su rango esperado.') }
    case 'quality':
      return { what: t('Calidad de datos: revisiones automáticas de que la información esté completa y consistente.'), use: t('Corrige lo marcado: los errores de datos se arrastran a todas las pantallas.') }
    case 'notifications':
      return { what: t('Notificaciones: a quién y cuándo se envían los correos de avisos.'), use: t('Activa solo los avisos que alguien va a atender.') }
    case 'costs':
      return { what: t('Costos (COGS): el costo unitario de cada producto, base de toda la utilidad.'), use: t('Un costo faltante hace que la utilidad se vea mejor de lo que es: complétalos.') }
    case 'export':
      return { what: t('Exportar: descarga datos del sistema en archivos.'), use: t('Elige qué datos y período y descarga; el filtro de arriba aplica.') }
    case 'import':
      return { what: t('Importar: carga archivos de ventas, costos u otros datos al sistema.'), use: t('Revisa la vista previa antes de confirmar la carga.') }
    case 'security':
      return { what: t('Seguridad: registro de accesos y configuración de seguridad de las cuentas.'), use: t('Revisa accesos inusuales y activa la verificación en dos pasos.') }
    case 'users':
      return { what: t('Usuarios: quién tiene acceso al sistema y con qué permisos.'), use: t('Da a cada persona solo los permisos que necesita.') }
    default:
      return null
  }
}
