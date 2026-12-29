"""Catálogo español -> inglés de los textos que escribe el servidor (ver `app.lang`).

La clave es el texto en español tal como está en el código; los `{marcadores}` deben ser los mismos en ambos
idiomas (lo verifica `tests/test_lang.py`, que también exige que no falte ninguna clave usada).
Un texto sin entrada se entrega en español: es el idioma de origen, así que nunca se rompe nada.
"""

from __future__ import annotations

# --------------------------------------------------------------------------------------- exportaciones CSV
_CSV: dict[str, str] = {
    "Sí": "Yes",
    "No": "No",
    "SKU": "SKU",
    "Canal": "Channel",
    "Cuenta": "Account",
    "Producto": "Product",
    "Estado": "Status",
    "Unidades": "Units",
    "Ventas brutas": "Gross sales",
    "Promociones": "Promotions",
    "Comisiones de plataforma": "Platform fees",
    "Costo de envío": "Shipping cost",
    "Reembolsos": "Refunds",
    "Publicidad": "Advertising",
    "Costo de producto": "Product cost",
    "Gastos asignados": "Allocated expenses",
    "Utilidad neta": "Net profit",
    "Utilidad por unidad": "Profit per unit",
    "Margen (%)": "Margin (%)",
    "ROI (%)": "ROI (%)",
    "TACoS (%)": "TACoS (%)",
    "Precio de lista": "List price",
    "Precio realizado": "Realized price",
    "Costo unitario": "Unit cost",
    "Envío por unidad": "Shipping per unit",
    "Comisión (%)": "Fee (%)",
    "Precio de equilibrio": "Break-even price",
    "Precio meta": "Target price",
    "Precio de lista sugerido": "Suggested list price",
    "Utilidad no ganada vs. meta": "Profit missed vs. target",
    "Disponible": "Available",
    "Unidades por día": "Units per day",
    "Días de cobertura": "Days of cover",
    "Punto de reorden": "Reorder point",
    "Cantidad a pedir": "Quantity to order",
    "Pedir antes de": "Order by",
    "Valor del inventario": "Inventory value",
    "Costo del pedido": "Order cost",
    "Valor en exceso": "Excess value",
    "Unidades devueltas": "Returned units",
    "Unidades vendidas": "Units sold",
    "Tasa de devolución (%)": "Return rate (%)",
    "Reembolsado": "Refunded",
    "Envío perdido": "Shipping lost",
    "Producto perdido": "Product lost",
    "Costo real": "Real cost",
    "Costo por devolución": "Cost per return",
    "Unidades por culpa del vendedor": "Seller-fault units",
    "Precio": "Price",
    "Publicación": "Listing",
    "Reservado": "Reserved",
    "Ventas": "Sales",
    "Orden": "Order",
    "Tipo": "Type",
    "Monto": "Amount",
    "Fecha del cargo": "Charge date",
    "Origen": "Source",
    "Estado de cuenta": "Statement",
    "Fecha del estado": "Statement date",
    "Fecha de pago": "Payout date",
    "Comisiones": "Fees",
    "Envíos": "Shipping",
    "Ajustes": "Adjustments",
    "Pago neto": "Net payout",
    "Severidad": "Severity",
    "Categoría": "Category",
    "Alerta": "Alert",
    "Detalle": "Detail",
    "Mes": "Month",
    "Ventas netas": "Net sales",
    "Utilidad bruta": "Gross profit",
    "Contribución": "Contribution",
    "Gastos indirectos": "Overhead expenses",
}

# --------------------------------------------------------------------------------------- catálogo de exportaciones
_CATALOG: dict[str, str] = {
    "Utilidad por producto": "Profit by product",
    "Ventas, costos y utilidad neta por SKU en el rango (capa oro, sin gastos indirectos).": (
        "Sales, costs and net profit per SKU in the range (gold layer, excluding overhead expenses)."
    ),
    "Utilidad por canal": "Profit by channel",
    "Ventas, costos y utilidad neta por canal de venta en el rango.": (
        "Sales, costs and net profit per sales channel in the range."
    ),
    "Estado de resultados mensual": "Monthly income statement",
    "Una fila por mes y canal, con total mensual. Incluye los gastos indirectos.": (
        "One row per month and channel, with a monthly total. Includes overhead expenses."
    ),
    "Precios mínimos": "Minimum prices",
    "Precio de equilibrio, precio meta y precio de lista sugerido por SKU y canal.": (
        "Break-even price, target price and suggested list price per SKU and channel."
    ),
    "Plan de reposición": "Reorder plan",
    "Cuánto pedir y cuándo, por SKU, según el ritmo de venta y el inventario.": (
        "How much to order and when, per SKU, based on sales pace and inventory."
    ),
    "Costo de devoluciones": "Returns cost",
    "Costo real de las devoluciones por SKU (reembolso, envío y producto perdidos).": (
        "Real cost of returns per SKU (refund, shipping and product lost)."
    ),
    "Inventario": "Inventory",
    "Existencias por SKU contra el ritmo de venta.": "Stock per SKU against sales pace.",
    "Etiquetas sin conciliar": "Unreconciled labels",
    "Cargos de etiquetas de envío que no corresponden a ninguna orden.": (
        "Shipping label charges that do not match any order."
    ),
    "Liquidaciones": "Settlements",
    "Estados de cuenta de las plataformas: ventas, comisiones, ajustes y pago neto.": (
        "Platform statements: sales, fees, adjustments and net payout."
    ),
    "Alertas activas": "Active alerts",
    "Alertas de utilidad, inventario, desempeño, operación y sincronización.": (
        "Profit, inventory, performance, operations and sync alerts."
    ),
    "Estado de resultados (PDF)": "Income statement (PDF)",
    "Estado de resultados mensual por canal, listo para imprimir o enviar al contador.": (
        "Monthly income statement by channel, ready to print or send to your accountant."
    ),
    "Resumen del periodo para el contador (PDF)": "Period summary for your accountant (PDF)",
    "Ventas, costos, utilidad por canal, devoluciones y revisiones de calidad de datos.": (
        "Sales, costs, profit by channel, returns and data-quality checks."
    ),
    "Exportación no encontrada": "Export not found",
    "La fecha inicial no puede ser posterior a la final": "The start date cannot be after the end date",
    # Nombres de archivo (solo el prefijo; la fecha la pone el servidor).
    "estado_de_resultados": "income_statement",
    "resumen_contador": "accountant_summary",
}

# --------------------------------------------------------------------------------------- PDF
_PDF: dict[str, str] = {
    "Generado el {when}": "Generated on {when}",
    "Pagina {page} de {total}": "Page {page} of {total}",
    "Todos los canales": "All channels",
    "Periodo: {start} a {end}  |  Canal: {where}": "Period: {start} to {end}  |  Channel: {where}",
    "Mes / canal": "Month / channel",
    "Margen": "Margin",
    "TOTAL DEL PERIODO": "PERIOD TOTAL",
    "Gastos indirectos sin repartir por falta de ventas en el mes: {amount}.": (
        "Overhead expenses not allocated because the month had no sales: {amount}."
    ),
    "La utilidad por producto de las demás pantallas no incluye gastos indirectos; este estado de resultados sí.": (
        "Profit per product on the other screens excludes overhead expenses; this income statement includes them."
    ),
    "La utilidad neta de este estado de resultados INCLUYE los gastos indirectos (renta, sueldos, software...); la utilidad por producto de otras pantallas NO los incluye.": (
        "Net profit in this income statement INCLUDES overhead expenses (rent, salaries, software...); "
        "profit per product on other screens does NOT."
    ),
    "Resumen del periodo para el contador": "Period summary for your accountant",
    "Totales del periodo": "Period totals",
    "Concepto": "Item",
    "Importe": "Amount",
    "Valor": "Value",
    "(-) Promociones": "(-) Promotions",
    "(-) Comisiones de plataforma": "(-) Platform fees",
    "(-) Costo de envio": "(-) Shipping cost",
    "(-) Reembolsos": "(-) Refunds",
    "(-) Costo de producto": "(-) Product cost",
    "(-) Publicidad": "(-) Advertising",
    "(-) Gastos indirectos": "(-) Overhead expenses",
    "Margen neto sobre ventas netas": "Net margin on net sales",
    "Costos directos": "Direct costs",
    "Gastos ind.": "Overhead",
    "Sin ventas registradas en el periodo.": "No sales recorded in the period.",
    "Devoluciones (ultimos {days} dias del periodo)": "Returns (last {days} days of the period)",
    "Casos de devolucion": "Return cases",
    "Envio perdido": "Shipping lost",
    "Producto perdido (estimado)": "Product lost (estimated)",
    "Costo real de devoluciones": "Real cost of returns",
    "Revisiones de calidad de datos (las mas importantes)": "Data-quality checks (the most important)",
    "Revision": "Check",
    "Cifras en la moneda de las plataformas (USD). Documento informativo, no sustituye la contabilidad oficial.": (
        "Figures in the platforms' currency (USD). Informational document; it does not replace official accounting."
    ),
    # Etiquetas cortas de columnas del estado de resultados (caben en hoja horizontal).
    "Promoc.": "Promo.",
    "Envio": "Shipping",
    "Costo prod.": "Prod. cost",
    "Util. bruta": "Gross profit",
    "Contrib.": "Contrib.",
    "Util. neta": "Net profit",
    "Crítico": "Critical",
    "Aviso": "Warning",
    "Info": "Info",
    "Alto": "High",
    "Medio": "Medium",
    "Bajo": "Low",
}

# --------------------------------------------------------------------------------------- explicación de la utilidad
_EXPLAIN: dict[str, str] = {
    "Costo del producto": "Product cost",
    "Envío": "Shipping",
    "menores ventas": "lower sales",
    "mayores ventas": "higher sales",
    "más descuentos": "more discounts",
    "menos descuentos": "fewer discounts",
    "más comisiones de la plataforma": "higher platform fees",
    "menos comisiones": "lower fees",
    "mayor costo de envío": "higher shipping cost",
    "menor costo de envío": "lower shipping cost",
    "más reembolsos": "more refunds",
    "menos reembolsos": "fewer refunds",
    "mayor costo del producto": "higher product cost",
    "menor costo del producto": "lower product cost",
    "más gasto en publicidad": "higher ad spend",
    "menos gasto en publicidad": "lower ad spend",
    "más gastos asignados": "higher allocated expenses",
    "menos gastos asignados": "lower allocated expenses",
    "subió": "rose",
    "bajó": "fell",
    "el volumen": "volume",
    "la utilidad por unidad": "profit per unit",
    "No hay ventas registradas en los últimos {days} días: no hay nada que comparar todavía.": (
        "There are no sales in the last {days} days: there is nothing to compare yet."
    ),
    "La utilidad se mantuvo estable en los últimos {days} días ({now} contra {before}).": (
        "Profit held steady over the last {days} days ({now} versus {before})."
    ),
    "La utilidad {verb} {delta}{pct} en los últimos {days} días: de {before} a {now}.": (
        "Profit {verb} {delta}{pct} over the last {days} days: from {before} to {now}."
    ),
    "La causa principal es {phrase} ({sign}{amount} de utilidad)": (
        "The main cause is {phrase} ({sign}{amount} of profit)"
    ),
    "; el producto que más pesa es {label} ({sign}{amount}, por {lever})": (
        "; the product that weighs most is {label} ({sign}{amount}, due to {lever})"
    ),
    "No hay ventas en los {days} días anteriores: la comparación no es representativa.": (
        "There are no sales in the previous {days} days: the comparison is not representative."
    ),
    "Los datos llegan hasta el {day}: los últimos días pueden estar sin cargar.": (
        "Data only goes up to {day}: the latest days may not be loaded yet."
    ),
    "{count} producto(s) vendidos sin costo cargado ({shown}): su utilidad está sobrestimada.": (
        "{count} product(s) sold without a loaded cost ({shown}): their profit is overstated."
    ),
    "Hay {amount} en ventas sin SKU asignado; no se atribuyen a ningún producto.": (
        "There is {amount} in sales with no SKU assigned; they are not attributed to any product."
    ),
    "Hay {amount} en liquidaciones pendientes: las ventas recientes pueden no estar cobradas todavía.": (
        "There is {amount} in pending settlements: recent sales may not be collected yet."
    ),
}

# --------------------------------------------------------------------------------------- asistente
_ASSISTANT: dict[str, str] = {
    "Pregunta del usuario": "User question",
    "(Respuesta cortada por el límite de longitud.)": "(Answer cut off by the length limit.)",
    "**Informe semanal** (al {day})": "**Weekly report** (as of {day})",
    "**Qué explica el cambio**": "**What explains the change**",
    "- {label}: {sign}{amount} de utilidad": "- {label}: {sign}{amount} of profit",
    "**Productos que más pesan**": "**Products that weigh the most**",
    "**Alertas, inventario y caja**": "**Alerts, inventory and cash**",
    "- Alertas: {critical} críticas, {warning} de atención.": "- Alerts: {critical} critical, {warning} warnings.",
    "- Reposición: {late} atrasados y {now} por pedir ya.": "- Reorder: {late} late and {now} to order now.",
    "- Productos que pierden dinero: {count}.": "- Products losing money: {count}.",
    "- Liquidaciones pendientes de cobro: {amount}.": "- Settlements pending collection: {amount}.",
    "- Ojo: {note}": "- Caution: {note}",
    "Anthropic rechazó la clave de IA configurada. Revisa ANTHROPIC_API_KEY en backend/.env.": (
        "Anthropic rejected the configured AI key. Check ANTHROPIC_API_KEY in backend/.env."
    ),
    "Anthropic limitó las consultas por el momento. Intenta de nuevo en un minuto.": (
        "Anthropic is rate-limiting requests for now. Try again in a minute."
    ),
    "El servicio de Anthropic no está disponible ahora ({code}). Intenta más tarde.": (
        "The Anthropic service is unavailable right now ({code}). Try again later."
    ),
    "Anthropic rechazó la consulta ({code}). {detail}": "Anthropic rejected the request ({code}). {detail}",
    "El asistente está apagado: falta ANTHROPIC_API_KEY o CHK_AI_API_KEY.": (
        "The assistant is off: ANTHROPIC_API_KEY or CHK_AI_API_KEY is missing."
    ),
    "El asistente está apagado: configura ANTHROPIC_API_KEY o CHK_AI_API_KEY en backend/.env.": (
        "The assistant is off: set ANTHROPIC_API_KEY or CHK_AI_API_KEY in backend/.env."
    ),
    "Anthropic tardó demasiado en responder (más de 60 s). Intenta de nuevo.": (
        "Anthropic took too long to respond (over 60 s). Try again."
    ),
    "No se pudo conectar con Anthropic. Revisa la conexión a internet.": (
        "Could not connect to Anthropic. Check your internet connection."
    ),
    "Anthropic devolvió una respuesta que no se pudo leer.": "Anthropic returned a response that could not be read.",
    "Anthropic no devolvió texto. Intenta reformular la pregunta.": (
        "Anthropic returned no text. Try rephrasing the question."
    ),
    "Límite de {limit} consultas por hora alcanzado. Intenta más tarde.": (
        "Limit of {limit} requests per hour reached. Try again later."
    ),
}

# --------------------------------------------------------------------------------------- reporte mensual de TikTok (Excel / ZIP)
_TIKTOK_REPORT: dict[str, str] = {
    "TikTok Shop US — datos para la presentación mensual": "TikTok Shop US — data for the monthly presentation",
    "{start} a {end}": "{start} to {end}",
    "Ventana del reporte": "Report window",
    "Ventana de comparación": "Comparison window",
    "Filtros activos": "Active filters",
    "Ninguno (tienda completa)": "None (whole store)",
    "Familia": "Family",
    "Todas (tienda completa)": "All (whole store)",
    "Canceladas": "Cancelled",
    "Incluidas (definición de Seller Center)": "Included (Seller Center definition)",
    "Excluidas": "Excluded",
    "Generado": "Generated",
    "Órdenes en la base": "Orders in the database",
    "{count} (del {first} al {last})": "{count} (from {first} to {last})",
    "Último día en Analytics oficial": "Last day in official Analytics",
    "Última liquidación (fee)": "Latest settlement (fee)",
    "Zona horaria": "Time zone",
    "Fechas de órdenes en hora del Pacífico (como Seller Center).": (
        "Order dates in Pacific time (like Seller Center)."
    ),
    "Última sincronización exitosa por fuente": "Latest successful sync per source",
    "Hojas incluidas": "Included sheets",
    "[{label}] {title} — {count} tabla(s)": "[{label}] {title} — {count} table(s)",
    "PENDIENTE: datos que no exponen las APIs (llenar a mano)": "PENDING: data the APIs do not expose (fill in by hand)",
    "PENDIENTE: datos que no exponen las APIs (llenar a mano):": "PENDING: data the APIs do not expose (fill in by hand):",
    "Diapositiva": "Slide",
    "Fuente": "Source",
    "Qué falta": "What is missing",
    "Etiqueta: {label}": "Label: {label}",
    "(sin filas en el periodo)": "(no rows in the period)",
    "(sin filas)": "(no rows)",
    "Archivos (uno por tabla):": "Files (one per table):",
    "    nota: {note}": "    note: {note}",
    "{name} ({count} filas)": "{name} ({count} rows)",
    # Pendientes manuales (MANUAL)
    "Gasto diario, ingresos atribuidos, órdenes de anuncios, ROAS, CPA; nivel creativo (vistas 6s, CTR).": (
        "Daily spend, attributed revenue, ad orders, ROAS, CPA; creative level (6s views, CTR)."
    ),
    "Shop rank en Kitchenware (captura con fecha) y promedio de 30 días.": (
        "Shop rank in Kitchenware (dated screenshot) and 30-day average."
    ),
    "Seller Center → Rankings": "Seller Center → Rankings",
    "Kalodata": "Kalodata",
    "Ranking de búsqueda 'tortilla press' de los SKUs principales vs #1.": (
        "'tortilla press' search ranking of the main SKUs vs #1."
    ),
    "Amazon Brand Analytics": "Amazon Brand Analytics",
    "Búsquedas semanales de marca y comparativo YoY.": "Weekly brand searches and YoY comparison.",
    "TikTok Studio (solo si la cuenta no está conectada)": "TikTok Studio (only if the account is not connected)",
    "Impresiones, alcance y demografía de la cuenta de marca: la API no los entrega aunque la cuenta esté conectada.": (
        "Brand account impressions, reach and demographics: the API does not provide them even when the account is connected."
    ),
    "Contabilidad / facturas": "Accounting / invoices",
    "Herramientas, flat fee y pagos fijos a creadores, eventos, LIVE y creativos.": (
        "Tools, flat fees and fixed creator payments, events, LIVE and creatives."
    ),
    "Financial Plan V2": "Financial Plan V2",
    "Plan a Day X por línea, metas (Gates) y supuestos.": "Plan to Day X per line, goals (Gates) and assumptions.",
    "Seller Center → Account health / Finance": "Seller Center → Account health / Finance",
    "Shop Performance Score, nivel de liquidación y violaciones.": "Shop Performance Score, settlement tier and violations.",
    "Nomenclatura interna de campañas": "Internal campaign naming",
    "Filtros con que se eligió a los creadores de cada campaña.": "Filters used to choose the creators of each campaign.",
    "Costos landed": "Landed costs",
    "COGS de los SKUs en 'SKUs vendidos SIN costo' (hoy cuentan como $0).": (
        "COGS of the SKUs under 'SKUs sold WITHOUT cost' (they currently count as $0)."
    ),
    "TikTok Ads Manager → GMV Max": "TikTok Ads Manager → GMV Max",
    "S02, S09, S10-S11, S16": "S02, S09, S10-S11, S16",
    "S10, S20": "S10, S20",
    "S12": "S12",
    "S16, S17": "S16, S17",
    "S17-S19": "S17-S19",
    "S21": "S21",
    "S05": "S05",
    "S15": "S15",
    # Hojas
    "S02 Resumen": "S02 Summary",
    "Mezcla productos": "Product mix",
    "S03 Embudo creadores": "S03 Creator funnel",
    "S04 Contenido": "S04 Content",
    "S05 Campañas": "S05 Campaigns",
    "S06 Target vs Open": "S06 Target vs Open",
    "S08 Ventas diarias": "S08 Daily sales",
    "S09 Origen ordenes": "S09 Order origin",
    "S10-S11 Ads": "S10-S11 Ads",
    "S12 Embudo superior": "S12 Upper funnel",
    "S13 Muestras": "S13 Samples",
    "S14 Envios": "S14 Shipping",
    "S15 Unit economics": "S15 Unit economics",
    "S16 Gasto": "S16 Spend",
    "S17-S18 Acumulado": "S17-S18 Cumulative",
    "S20-S21 Plataforma": "S20-S21 Platform",
    # Tablas
    "Comparativa: ventana anterior vs actual": "Comparison: previous vs current window",
    "Por familia: ventana actual": "By family: current window",
    "Por familia: ventana anterior": "By family: previous window",
    "Desglose de la venta (órdenes de clientes)": "Sales breakdown (customer orders)",
    "Por familia de producto": "By product family",
    "Por SKU": "By SKU",
    "Muestras del periodo por estatus actual (COMPLETED = ya publicó)": (
        "Samples in the period by current status (COMPLETED = already posted)"
    ),
    "Tasa de publicación madura vs reciente": "Mature vs recent posting rate",
    "Backlog actual: creadores con muestra que aún no publican (a hoy)": (
        "Current backlog: creators with a sample who have not posted yet (as of today)"
    ),
    "Invitaciones vs aceptaciones (campañas Target)": "Invitations vs acceptances (Target campaigns)",
    "Resumen": "Summary",
    "Distribución de videos por creador": "Video distribution per creator",
    "Videos publicados en el periodo por creador": "Videos posted in the period per creator",
    "Creadores con venta en el periodo (órdenes de afiliado)": "Creators with sales in the period (affiliate orders)",
    "Sesiones LIVE del periodo por creador": "LIVE sessions in the period per creator",
    "Campañas creadas en el periodo": "Campaigns created in the period",
    "Agrupadas por prefijo (EXP, LIV, LFS, REP...)": "Grouped by prefix (EXP, LIV, LFS, REP...)",
    "Totales: nuevas vs anteriores": "Totals: new vs previous",
    "Atribución por canal (inferido por tasa de comisión)": "Attribution by channel (inferred from commission rate)",
    "Creadores que vendieron en ambos canales": "Creators who sold in both channels",
    "Creator share of store GMV": "Creator share of store GMV",
    "Ventas diarias (órdenes + Analytics + canal)": "Daily sales (orders + Analytics + channel)",
    "GMV por semana (lunes a domingo)": "GMV per week (Monday to Sunday)",
    "Top 5 días por órdenes": "Top 5 days by orders",
    "Órdenes por origen": "Orders by origin",
    "GMV por canal de contenido (Analytics)": "GMV by content channel (Analytics)",
    "Gasto de anuncios en la base": "Ad spend in the database",
    "Embudo de la tienda (Analytics)": "Store funnel (Analytics)",
    "Impresiones / visitas / GMV por canal": "Impressions / visits / GMV by channel",
    "Cuentas orgánicas conectadas: seguidores, likes y videos": "Connected organic accounts: followers, likes and videos",
    "Videos publicados en el periodo por cuenta orgánica": "Videos posted in the period per organic account",
    "KPIs": "KPIs",
    "Costo real de las muestras": "Real cost of samples",
    "Muestras por SKU": "Samples per SKU",
    "Detalle por muestra": "Detail per sample",
    'Prensa 8" (TOR-003, 1 unidad): etiqueta Redo y entrega por región': (
        '8" Press (TOR-003, 1 unit): Redo label and delivery by region'
    ),
    'Prensa 8" por región × carrier': '8" Press by region × carrier',
    "Órdenes no canceladas por carrier y tipo": "Non-cancelled orders by carrier and type",
    "Órdenes no canceladas por familia y carrier": "Non-cancelled orders by family and carrier",
    "Clientes por región": "Customers by region",
    "Cargos de Redo del periodo por tipo (todos los canales)": "Redo charges in the period by type (all channels)",
    "P&L por orden pagada liquidada (promedios; family vacía = TOTAL)": (
        "P&L per settled paid order (averages; empty family = TOTAL)"
    ),
    "Cobertura del P&L": "P&L coverage",
    "SKUs vendidos SIN costo (COGS) cargado": "SKUs sold WITHOUT a loaded cost (COGS)",
    "Órdenes de afiliado por tasa de comisión": "Affiliate orders by commission rate",
    "Tasa efectiva de referral fee (% del bruto)": "Effective referral fee rate (% of gross)",
    "Líneas de gasto": "Spend lines",
    "Base para eficiencia": "Efficiency base",
    "Acumulado mensual": "Monthly cumulative",
    "Pagos a banco (payouts) del periodo": "Bank payouts in the period",
    "Estados de liquidación del periodo": "Settlement statements in the period",
    "Devoluciones / reembolsos / cancelaciones": "Returns / refunds / cancellations",
    "Principales motivos": "Top reasons",
    "Promociones activas en el periodo": "Promotions active in the period",
    "Cupones activos en el periodo": "Coupons active in the period",
    "Servicio al cliente por día": "Customer service per day",
    # Notas de sección
    "Store GMV / órdenes = todas las órdenes de clientes (sin muestras, incluye canceladas, fecha en hora del Pacífico). Es la definición de Seller Center.": (
        "Store GMV / orders = all customer orders (excluding samples, including cancelled, date in Pacific time). "
        "This is the Seller Center definition."
    ),
    "GMV = precio de lista - descuento del vendedor - descuento financiado por TikTok (sub_total). No incluye impuestos ni envío pagado por el comprador.": (
        "GMV = list price - seller discount - TikTok-funded discount (sub_total). "
        "It excludes taxes and shipping paid by the buyer."
    ),
    "Las filas 'según Analytics' son la analítica oficial de TikTok (nivel tienda, puede ir 1 día atrasada).": (
        "'Per Analytics' rows are TikTok's official analytics (store level, may lag by 1 day)."
    ),
    "Creator GMV 'pagado' = lo que pagó el cliente en órdenes con afiliado; 'base de comisión' = precio de lista que usa TikTok para comisionar.": (
        "Creator GMV 'paid' = what the customer paid on affiliate orders; 'commission base' = the list price "
        "TikTok uses to calculate commissions."
    ),
    "Ad spend / ROAS: la API de TikTok Ads no devuelve gasto de GMV Max para el anunciante conectado. PENDIENTE: llenar desde Ads Manager.": (
        "Ad spend / ROAS: the TikTok Ads API does not return GMV Max spend for the connected advertiser. "
        "PENDING: fill in from Ads Manager."
    ),
    "gmv = precio de lista - descuento del vendedor - descuento de TikTok (misma definición que Store GMV). net_gmv = sin unidades canceladas.": (
        "gmv = list price - seller discount - TikTok discount (same definition as Store GMV). "
        "net_gmv = excluding cancelled units."
    ),
    "Invited→Accepted = campañas Target (S05, nivel tienda). Accepted→Posted se aproxima con las muestras: COMPLETED = contenido publicado; CONTENT_PENDING = recibió la muestra y no ha publicado.": (
        "Invited→Accepted = Target campaigns (S05, store level). Accepted→Posted is approximated with samples: "
        "COMPLETED = content posted; CONTENT_PENDING = received the sample and has not posted."
    ),
    "Tasa madura = muestras con 14+ días desde la orden.": "Mature rate = samples 14+ days after the order.",
    "Videos = API 'video performance' (videos de creadores con el producto). La API devuelve videos con actividad en su ventana: el total es un mínimo. Videos y LIVE son nivel tienda.": (
        "Videos = 'video performance' API (creator videos featuring the product). The API returns videos with "
        "activity in their window: the total is a minimum. Videos and LIVE are store level."
    ),
    "Hit rate = creadores que publicaron y vendieron / creadores que publicaron.": (
        "Hit rate = creators who posted and sold / creators who posted."
    ),
    "Fuente: API de TikTok Shop (Affiliate → Target collaborations). Conteos ACUMULADOS a la fecha de extracción (la API no da historia).": (
        "Source: TikTok Shop API (Affiliate → Target collaborations). Counts are CUMULATIVE as of the extraction "
        "date (the API gives no history)."
    ),
    "PENDIENTE: 'How creators were chosen' (filtros de cada campaña) no está en la API.": (
        "PENDING: 'How creators were chosen' (filters of each campaign) is not in the API."
    ),
    "La API no trae el tipo de colaboración; se infiere por la tasa: Target = 20%; Open = 12%-16.5%. 'Sin tasa' = Shop Ads u órdenes no elegibles.": (
        "The API does not return the collaboration type; it is inferred from the rate: Target = 20%; "
        "Open = 12%-16.5%. 'No rate' = Shop Ads or ineligible orders."
    ),
    "PENDIENTE: los creadores flat fee se separan a mano dentro de Target.": (
        "PENDING: flat-fee creators are separated by hand within Target."
    ),
    "orders / gmv = órdenes de clientes por día (hora del Pacífico); analytics_* y gmv_video/live/product_card = Analytics oficial (nivel tienda).": (
        "orders / gmv = customer orders per day (Pacific time); analytics_* and gmv_video/live/product_card = "
        "official Analytics (store level)."
    ),
    "orders_with_shop_ads_commission = órdenes liquidadas con comisión de anuncios de afiliado: es un MÍNIMO.": (
        "orders_with_shop_ads_commission = settled orders with an affiliate ads commission: it is a MINIMUM."
    ),
    "PENDIENTE: el conteo de órdenes GMV Max sale de Ads Manager. Non-Ad Orders = total - GMV Max.": (
        "PENDING: the GMV Max order count comes from Ads Manager. Non-Ad Orders = total - GMV Max."
    ),
    "PENDIENTE: export de TikTok Ads Manager → GMV Max (gasto, ingresos, órdenes, ROAS, CPA, creativos).": (
        "PENDING: TikTok Ads Manager → GMV Max export (spend, revenue, orders, ROAS, CPA, creatives)."
    ),
    "PENDIENTE: Shop rank (Kitchenware) y ranking de Kalodata (captura manual).": (
        "PENDING: Shop rank (Kitchenware) and Kalodata ranking (manual capture)."
    ),
    "Analytics de TikTok Shop (nivel tienda). VIDEO + LIVE = impresiones desde contenido de creadores.": (
        "TikTok Shop Analytics (store level). VIDEO + LIVE = impressions from creator content."
    ),
    "Cuentas orgánicas: las que se conectaron en TikTok orgánico → Conexión. Seguidores y vistas son las cifras actuales de TikTok; el crecimiento sale de nuestras fotos diarias (solo desde que se conectó cada cuenta).": (
        "Organic accounts: those connected under TikTok Organic → Connection. Followers and views are TikTok's "
        "current figures; growth comes from our daily snapshots (only since each account was connected)."
    ),
    "PENDIENTE: Amazon Brand Analytics (búsquedas de marca semanales y comparativo YoY).": (
        "PENDING: Amazon Brand Analytics (weekly brand searches and YoY comparison)."
    ),
    "COGS = costo landed vigente a la fecha de la orden. Envío real = etiqueta Redo o envío de TikTok liquidado; sin cargo todavía = estimado al promedio real del periodo.": (
        "COGS = landed cost in effect on the order date. Real shipping = Redo label or settled TikTok shipping; "
        "no charge yet = estimated at the period's real average."
    ),
    "Etiqueta = costo real cobrado por Redo. Amazon MCF no lleva etiqueta Redo (su tarifa no está en las APIs).": (
        "Label = real cost charged by Redo. Amazon MCF has no Redo label (its rate is not in the APIs)."
    ),
    "median_transit_days = recolección → entrega; solo órdenes ya entregadas.": (
        "median_transit_days = pickup → delivery; delivered orders only."
    ),
    "Base: órdenes pagadas ya liquidadas (fees y comisiones reales) con costo real de envío.": (
        "Basis: paid orders already settled (real fees and commissions) with real shipping cost."
    ),
    "Contribución antes de anuncios = ventas después de descuento - fees - comisiones - envío - COGS. Un SKU sin COGS cuenta como $0 (ver tabla de SKUs sin costo).": (
        "Contribution before ads = sales after discount - fees - commissions - shipping - COGS. "
        "A SKU without COGS counts as $0 (see the SKUs-without-cost table)."
    ),
    "PENDIENTE: GMV Max, herramientas, flat fee, eventos y LIVE/creativos salen de Ads Manager y contabilidad.": (
        "PENDING: GMV Max, tools, flat fees, events and LIVE/creatives come from Ads Manager and accounting."
    ),
    "Las comisiones de afiliado no son gasto de caja fijo: van en fila separada.": (
        "Affiliate commissions are not a fixed cash expense: they go in a separate row."
    ),
    "PENDIENTE: el Financial Plan V2 (plan a Day X por línea) no está en la base.": (
        "PENDING: the Financial Plan V2 (plan to Day X per line) is not in the database."
    ),
    "PENDIENTE: Shop Performance Score, Shop Rank y nivel de liquidación (captura de Seller Center).": (
        "PENDING: Shop Performance Score, Shop Rank and settlement tier (Seller Center capture)."
    ),
}

# --------------------------------------------------------------------------------------- reporte de TikTok Ads
_ADS: dict[str, str] = {
    "TikTok Ads · anunciante {adv} · {start} a {end} · nivel {level}": (
        "TikTok Ads · advertiser {adv} · {start} to {end} · level {level}"
    ),
    " · por día": " · by day",
    "Reporte": "Report",
    "Nombre": "Name",
    "Día": "Day",
    "Gasto": "Spend",
    "Impresiones": "Impressions",
    "Alcance": "Reach",
    "Clics": "Clicks",
    "CTR (%)": "CTR (%)",
    "CPC": "CPC",
    "CPM": "CPM",
    "Conversiones": "Conversions",
    "Costo por conversión": "Cost per conversion",
    "Tasa de conversión (%)": "Conversion rate (%)",
    "Frecuencia": "Frequency",
    "Reproducciones de video": "Video plays",
    "Vistas de 2 s": "2s views",
    "Vistas de 6 s": "6s views",
    "Segundos promedio vistos": "Average seconds watched",
    "Me gusta": "Likes",
    "Comentarios": "Comments",
    "Compartidos": "Shares",
    "Seguidores nuevos": "New followers",
}

# --------------------------------------------------------------------------------------- alertas
_ALERTS: dict[str, str] = {
    "{sku} pierde dinero en {channel}": "{sku} is losing money on {channel}",
    "{units} unidades en 30 días: utilidad {profit} ({unit} por unidad). Revisa precio, promoción y costos.": (
        "{units} units in 30 days: profit {profit} ({unit} per unit). Review price, promotion and costs."
    ),
    "{count} productos más pierden dinero": "{count} more products are losing money",
    "Pérdida acumulada de {amount} en 30 días. Filtra Pareto ABC por utilidad para verlos todos.": (
        "Accumulated loss of {amount} in 30 days. Filter Pareto ABC by profit to see them all."
    ),
    "{count} productos vendidos sin costo": "{count} products sold without a cost",
    "Representan {share} de las ventas de 30 días; su utilidad aparece inflada. Cárgalos en Costos (COGS) o importa el CSV.": (
        "They account for {share} of 30-day sales; their profit looks inflated. "
        "Load them in Costs (COGS) or import the CSV."
    ),
    "{sku} agotado y se estaba vendiendo": "{sku} is out of stock and was selling",
    "{units} unidades en {days} días (~{daily} de ventas al día que se pierden sin existencias).": (
        "{units} units in {days} days (~{daily} in daily sales lost while out of stock)."
    ),
    "{sku} se agota en {days} días": "{sku} runs out in {days} days",
    "{available} unidades disponibles y se venden ~{daily} al día. Programa la reposición.": (
        "{available} units available, selling ~{daily} per day. Schedule a reorder."
    ),
    "{sku} tiene {available} unidades pero no está publicado": "{sku} has {available} units but is not published",
    "Estado {status}": "Status {status}",
    "desconocido": "unknown",
    ". No se puede comprar hasta corregirlo en el Seller Center.": (
        ". It cannot be bought until fixed in Seller Center."
    ),
    "{count} publicaciones más bloqueadas con existencias": "{count} more listings blocked with stock",
    "Ábrelas en Inventario, filtro “Sin publicar”.": "Open them in Inventory, “Unpublished” filter.",
    "Entrega a tiempo": "On-time delivery",
    "Envío a tiempo": "On-time shipping",
    "Guía de rastreo válida": "Valid tracking",
    "Cancelaciones por tu culpa": "Seller-fault cancellations",
    "{label} en {value}% ({account})": "{label} at {value}% ({account})",
    "Meta de referencia {target}%{bound}, ventana de 30 días. Walmart puede limitar la cuenta si se mantiene.": (
        "Reference target {target}%{bound}, 30-day window. Walmart may restrict the account if this persists."
    ),
    " o más": " or more",
    " como máximo": " at most",
    "{sku} se devuelve mucho ({rate})": "{sku} has a high return rate ({rate})",
    "{returned} de {sold} unidades devueltas en 90 días ({refunded} reembolsados). Revisa descripción, fotos y empaque.": (
        "{returned} of {sold} units returned in 90 days ({refunded} refunded). Review description, photos and packaging."
    ),
    "{count} órdenes por enviar ya pasaron su fecha límite": "{count} orders to ship are past their deadline",
    "Redo no registra etiquetas: solo {pct} de los envíos tiene costo": "Redo is not recording labels: only {pct} of shipments have a cost",
    "{labeled} de {orders} órdenes enviadas por el vendedor del {start} al {end} tienen etiqueta{last}. El envío de las demás se estima con el promedio por transportista; revisa la facturación de Redo.": (
        "{labeled} of {orders} seller-shipped orders from {start} to {end} have a label{last}. Shipping for the rest is "
        "estimated with the carrier average; check the Redo billing."
    ),
    " (la última es del {date})": " (the latest is from {date})",
    "La plataforma puede cancelarlas y penalizarte. Envíalas hoy.": (
        "The platform may cancel them and penalize you. Ship them today."
    ),
    "Pagos fallidos por {amount}": "Failed payouts of {amount}",
    "La plataforma no pudo depositar. Revisa la cuenta bancaria en su panel de vendedor.": (
        "The platform could not deposit. Check the bank account in its seller dashboard."
    ),
    "La última sincronización de {source} falló": "The latest {source} sync failed",
    "Sin detalle": "No detail",
    ". Los datos de esta fuente pueden estar desactualizados.": ". Data from this source may be out of date.",
    "{source} no se sincroniza desde hace tiempo": "{source} has not synced for a while",
    "{source} nunca se ha sincronizado": "{source} has never been synced",
    "Sincroniza desde Importar o revisa que la sincronización automática esté activa.": (
        "Sync from Import or check that automatic sync is active."
    ),
}

# --------------------------------------------------------------------------------------- reporte mensual: textos armados al vuelo
_MONTHLY_DYNAMIC: dict[str, str] = {
    "familia {name}": "family {name}",
    "SKU {skus}": "SKU {skus}",
    "canal {names}": "channel {names}",
    "sin canceladas": "excluding cancelled",
    "producto": "product",
    "canal": "channel",
    "Target Collaboration (20%)": "Target Collaboration (20%)",
    "Open Collaboration (12-16.5%)": "Open Collaboration (12-16.5%)",
    "Sin tasa (Shop Ads / no elegible)": "No rate (Shop Ads / not eligible)",
    "Otra tasa de comisión": "Other commission rate",
    "Sin creador (venta directa de la tienda)": "No creator (direct store sale)",
    "Filtro de {kind} ({what}): aplica solo a las tablas que tienen ese dato; el resto es nivel tienda.": (
        "Filter by {kind} ({what}): applies only to tables that have that data; the rest is store level."
    ),
    "Filtro de {kind} ({what}): no aplica (TikTok da estos datos solo a nivel tienda).": (
        "Filter by {kind} ({what}): does not apply (TikTok provides this data only at store level)."
    ),
    "PENDIENTE: la API de TikTok Ads no devuelve gasto de GMV Max para el anunciante conectado": (
        "PENDING: the TikTok Ads API does not return GMV Max spend for the connected advertiser"
    ),
    "PENDIENTE: la cuenta de marca @{account} aún no está conectada. Conéctala en TikTok orgánico → Conexión (inicia sesión en TikTok con esa cuenta) y aparecerá aquí.": (
        "PENDING: the brand account @{account} is not connected yet. Connect it under TikTok Organic → Connection "
        "(sign in to TikTok with that account) and it will appear here."
    ),
    "@{account}: se conectó dentro o después del periodo, así que no hay foto de seguidores al inicio; el crecimiento solo se calcula con las fotos desde la conexión.": (
        "@{account}: connected during or after the period, so there is no follower snapshot at the start; "
        "growth is only calculated from the snapshots since the connection."
    ),
    "No hay cuenta de TikTok Shop en la base.": "There is no TikTok Shop account in the database.",
    "ERROR al armar esta sección ({error}); el resto del reporte sí se armó.": (
        "ERROR building this section ({error}); the rest of the report was built."
    ),
}

# Alertas de revisión de costos (cost_review.py -> alerts.py).
_COST_REVIEW: dict[str, str] = {
    " y {n} más": " and {n} more",
    "{count} productos sin costo se pueden llenar con recepciones": "{count} products without a cost can be filled from receipts",
    "Ya hay recepciones de contenedor con su costo puesto en bodega: {skus}. Aplica las recepciones en Costos para llenarlos.": (
        "Container receipts with their landed cost already exist: {skus}. Apply the receipts in Costs to fill them in."
    ),
    "{count} productos sin costo tienen una variante con costo": "{count} products without a cost have a variant with a cost",
    "Parecen el mismo producto: {pairs}. Unifica los SKU duplicados o carga el costo.": (
        "They look like the same product: {pairs}. Merge the duplicate SKUs or enter the cost."
    ),
    "{count} productos vendidos sin costo ni fuente para obtenerlo": "{count} sold products with no cost and no source to get it from",
    "Vendieron {sales} en {days} días y no hay recepción ni variante con costo: {skus}. Cárgalos en Costos (COGS).": (
        "They sold {sales} in {days} days and there is no receipt or variant with a cost: {skus}. Enter them in Costs (COGS)."
    ),
    "{count} productos con un costo distinto al de su última recepción": "{count} products with a cost different from their latest receipt",
    "Revisa si el costo cargado quedó desactualizado: {pairs}.": "Check whether the stored cost is out of date: {pairs}.",
    "{sku} (costo {current} frente a {received} en la recepción)": "{sku} (cost {current} vs {received} on the receipt)",
}

# Resumen programado (digest.py) y su entrega (notify.py).
_DIGEST: dict[str, str] = {
    "Resumen diario": "Daily summary",
    "Resumen semanal": "Weekly summary",
    "[Prueba] {label}": "[Test] {label}",
    "correcta": "successful",
    "con avisos": "with warnings",
    "falló": "failed",
    "en curso": "in progress",
    "sin ejecuciones": "no runs",
    " (atrasada)": " (overdue)",
    "sin base de comparación": "no basis for comparison",
    "{change} vs. periodo anterior": "{change} vs. previous period",
    "{start} al {end}": "{start} to {end}",
    "{critical} críticas, {warning} de atención, {info} avisos": "{critical} critical, {warning} warnings, {info} notices",
    "Dinero esperado en {days} días: sin datos de liquidaciones": "Cash expected in {days} days: no settlement data",
    "Dinero esperado en {days} días: {amount}": "Cash expected in {days} days: {amount}",
    "{name} ({sku}): {profit} en {units} uds.": "{name} ({sku}): {profit} on {units} units",
    "{name}: ventas {sales}, utilidad {profit}, {units} uds.": "{name}: sales {sales}, profit {profit}, {units} units",
    "{name}: {sales} / utilidad {profit}": "{name}: {sales} / profit {profit}",
    "Por canal:": "By channel:",
    "Por canal": "By channel",
    "Mejores productos por utilidad:": "Top products by profit:",
    "Mejores productos por utilidad": "Top products by profit",
    "Peores productos por utilidad:": "Bottom products by profit:",
    "Peores productos por utilidad": "Bottom products by profit",
    "*Mejores productos*": "*Top products*",
    "*Peores productos*": "*Bottom products*",
    "Alertas: {summary}": "Alerts: {summary}",
    "*Alertas:* {summary}": "*Alerts:* {summary}",
    "Alertas": "Alerts",
    "y {n} críticas más": "and {n} more critical",
    "Sincronización:": "Sync:",
    "Sincronización": "Sync",
}

_PLANNER_ALERTS: dict[str, str] = {
    "{count} productos se quedarán sin stock antes de que llegue lo que viene en camino": (
        "{count} products will run out of stock before what is on the way arrives"
    ),
    "Se agotan antes de su próxima llegada: {skus}. Adelanta el embarque o reparte la bodega entre los canales en el Planificador.": (
        "They run out before their next arrival: {skus}. Move the shipment up or split the warehouse stock across channels in the Planner."
    ),
    "{sku} ({days} d sin stock)": "{sku} ({days} d out of stock)",
    "{count} productos se agotarán y no tienen nada en camino": "{count} products will run out and have nothing on the way",
    "Venden y su stock no alcanza para el tiempo de entrega: {skus}. Haz el pedido desde el Planificador.": (
        "They sell and their stock will not last the lead time: {skus}. Place the order from the Planner."
    ),
    "{sku} (~{days} d de stock)": "{sku} (~{days} d of stock)",
    "Hay que pedir {units} unidades de {count} productos": "{units} units of {count} products need to be ordered",
    "Cuestan unos {cost} a costo. Los más urgentes: {skus}.": "They cost about {cost} at cost. Most urgent: {skus}.",
    "{count} productos con exceso de inventario": "{count} products with excess inventory",
    "Hay {value} inmovilizados por encima de lo que se necesita: {skus}. Considera bajar el precio o liquidar.": (
        "{value} is tied up above what is needed: {skus}. Consider lowering the price or clearing it out."
    ),
    "Los datos de {what} tienen {days} días": "The data for {what} is {days} days old",
    "la bodega": "the warehouse",
    "las órdenes en producción": "the production orders",
    "los embarques en tránsito": "the shipments in transit",
    "El plan puede estar desfasado. Vuelve a cargar el Excel del tracker en el Planificador.": (
        "The plan may be out of date. Upload the tracker Excel again in the Planner."
    ),
    "{count} líneas de órdenes o embarques parecen repetidas": "{count} order or shipment lines look duplicated",
    "Revisa si se cuentan doble: {items}.": "Check whether they are counted twice: {items}.",
    "{count} llegadas atrasadas": "{count} overdue arrivals",
    "Debían llegar y siguen pendientes: {items}.": "They were due and are still pending: {items}.",
    "{sku} ({reference}, hace {days} d)": "{sku} ({reference}, {days} d ago)",
    "{sku} en {channel}: cobra {price}, piso {floor}": "{sku} on {channel}: charging {price}, floor {floor}",
    "{count} productos se cobran por debajo de su precio mínimo": "{count} products are priced below their minimum price",
    "Revisa el precio en Precios → Recomendaciones: {items}.": "Review the price in Pricing → Recommendations: {items}.",
}

_TOKEN_ALERTS: dict[str, str] = {
    "TikTok Shop (vendedor)": "TikTok Shop (seller)",
    "TikTok Creator": "TikTok Creator",
    "TikTok orgánico": "TikTok organic",
    "Hay que reautorizar {platform}: su token de renovación venció": "{platform} must be re-authorized: its refresh token has expired",
    "Mientras no se reautorice, la sincronización de {platform} no puede renovarse y sus datos dejan de actualizarse. Autoriza la cuenta de nuevo: el token anterior no se puede recuperar.": (
        "Until it is re-authorized, the {platform} sync cannot renew itself and its data stops updating. Authorize the account again: the old token cannot be recovered."
    ),
    "El token de renovación de {platform} vence en {days} d": "The {platform} refresh token expires in {days} d",
    "Vence el {date}. Vuelve a autorizar la cuenta antes de esa fecha para que la sincronización no se interrumpa.": (
        "It expires on {date}. Re-authorize the account before then so the sync is not interrupted."
    ),
}

_AFFILIATE_ALERTS: dict[str, str] = {
    "sin inventario": "out of stock",
    "rechazado por TikTok": "rejected by TikTok",
    "oculto": "hidden",
    "comisión −{pct} %": "commission −{pct} %",
    "{title} ({issues})": "{title} ({issues})",
    "{count} productos de tu vitrina de afiliado necesitan revisión": "{count} products in your affiliate showcase need review",
    "Revísalos en TikTok → Plan de afiliados: {items}.": "Review them in TikTok → Affiliate plan: {items}.",
}

_SIMULATOR: dict[str, str] = {
    "15 de diciembre": "December 15",
    "24 de diciembre": "December 24",
    "31 de diciembre": "December 31",
    "Agotamiento lento (90 % de los casos)": "Slow sell-out (90 % of cases)",
    "Agotamiento rápido (10 % de los casos)": "Fast sell-out (10 % of cases)",
    "Agotamiento típico (50 % de los casos)": "Typical sell-out (50 % of cases)",
    "Avisos": "Warnings",
    "Año base de la temporada": "Base season year",
    "Aún no hay una temporada completa de entrenamiento y otra posterior para probar el modelo.": (
        "There is not yet a full training season plus a later one to test the model."
    ),
    "Aún no hay historial de ventas diarias: aplica la migración del simulador.": (
        "There is no daily sales history yet: apply the simulator migration."
    ),
    "Black Friday": "Black Friday",
    "Capital invertido": "Capital invested",
    "Capital invertido en el lote": "Capital invested in the lot",
    "Comisiones (% de la venta)": "Fees (% of sales)",
    "Corte de datos": "Data cutoff",
    "Costo por unidad": "Cost per unit",
    "Crecimiento": "Growth",
    "Crecimiento aplicado": "Growth applied",
    "Crecimiento frenado (el de la simulación)": "Dampened growth (the one in this simulation)",
    "Crecimiento observado completo": "Full observed growth",
    "Crecimiento observado entre años completos": "Observed growth between complete years",
    "Curva diaria": "Daily curve",
    "Cyber Monday": "Cyber Monday",
    "Demanda esperada de la temporada (con anuncios)": "Expected season demand (with ads)",
    "Demanda esperada de la temporada (sin anuncios)": "Expected season demand (without ads)",
    "Demanda esperada del día": "Expected demand of the day",
    "Demanda perdida por faltante (promedio)": "Demand lost to stock-outs (average)",
    "Demanda perdida promedio": "Average lost demand",
    "Devoluciones (% de la venta)": "Returns (% of sales)",
    "El crecimiento observado ({observed}) es muy alto: no se repite, por eso se frena.": (
        "Observed growth ({observed}) is very high: it does not repeat, so it is dampened."
    ),
    "El producto vendió solo {units} unidades la última temporada: usa la demanda manual.": (
        "The product sold only {units} units last season: use the manual demand."
    ),
    "Elasticidad de precio": "Price elasticity",
    "Escenario de crecimiento": "Growth scenario",
    "Ese SKU no tiene historial de ventas diarias.": "That SKU has no daily sales history.",
    "Evento": "Event",
    "Fecha": "Date",
    "Fecha clave": "Key date",
    "Fecha típica de agotamiento": "Typical sell-out date",
    "Fin de noviembre": "End of November",
    "Fin de octubre": "End of October",
    "Fin del horizonte": "End of horizon",
    "Frenado aplicado (fracción del crecimiento observado)": "Dampening applied (fraction of observed growth)",
    "Gasto en anuncios (promedio)": "Ad spend (average)",
    "Incertidumbre del nivel de la temporada (sigma)": "Uncertainty of the season level (sigma)",
    "Ingreso neto (promedio)": "Net revenue (average)",
    "Inicio de venta": "Sales start",
    "Intensidad de anuncios de referencia ($ por unidad)": "Reference ad intensity ($ per unit)",
    "La elasticidad de precio ({value}) es la medida en TikTok, frágil: revisa el barrido de precios.": (
        "The price elasticity ({value}) is the one measured on TikTok and is fragile: check the price sweep."
    ),
    "La respuesta a anuncios no es estable en las campañas: se usa un valor típico ({beta}).": (
        "The response to ads is not stable across campaigns: a typical value ({beta}) is used."
    ),
    "La temporada {cutoff} aún no cierra: se completó con la forma de los años completos.": (
        "The season is still open (data until {cutoff}): it was completed with the shape of complete years."
    ),
    "No se agota": "Does not sell out",
    "Parte de la demanda que no depende de anuncios": "Share of demand that does not depend on ads",
    "Parte de las ventas base no tiene costo cargado: el costo por unidad puede estar subestimado.": (
        "Part of the base sales has no cost loaded: the cost per unit may be underestimated."
    ),
    "Pico histórico": "Historical peak",
    "Poco historial propio: precio, comisiones y costo salen de toda la marca.": (
        "Little own history: price, fees and cost come from the whole brand."
    ),
    "Precio de referencia": "Reference price",
    "Precio por unidad": "Price per unit",
    "Presupuesto de anuncios": "Ad budget",
    "Prob. de agotarse antes de la fecha límite": "Prob. of selling out before the deadline",
    "Probabilidad": "Probability",
    "Probabilidad de agotarse antes de {date}": "Probability of selling out before {date}",
    "Probabilidad de agotarse en el horizonte": "Probability of selling out within the horizon",
    "Probabilidad de pérdida": "Probability of a loss",
    "Probabilidad de que el lote ya esté agotado": "Probability that the lot is already sold out",
    "Probabilidades": "Probabilities",
    "Producto (SKU)": "Product (SKU)",
    "Qué pasa si cambio el precio, los anuncios o el crecimiento": "What if I change the price, ads or growth",
    "Respuesta de las ventas a los anuncios (beta)": "Sales response to ads (beta)",
    "Riesgo por lote": "Risk by lot",
    "Sensibilidad": "Sensitivity",
    "Simulaciones": "Simulations",
    "Simulador de inventario": "Inventory simulator",
    "Sin costo por unidad: la utilidad está sobrestimada. Captúralo.": (
        "No cost per unit: profit is overstated. Enter it."
    ),
    "Sin crecimiento": "No growth",
    "Sin historial de anuncios del producto: el presupuesto no cambia la demanda.": (
        "No ad history for the product: the budget does not change demand."
    ),
    "Sobrante (promedio)": "Leftover (average)",
    "Sobrante promedio": "Average leftover",
    "Solo hay {years} años de historia: el nivel y el crecimiento son lo más incierto.": (
        "There are only {years} years of history: the level and the growth are the most uncertain parts."
    ),
    "Supuestos": "Assumptions",
    "Supuestos y calibración con el historial": "Assumptions and calibration from history",
    "Thanksgiving": "Thanksgiving",
    "Toda la marca": "Whole brand",
    "Unidades de la temporada base (estimadas)": "Base season units (estimated)",
    "Unidades del lote": "Lot units",
    "Unidades observadas hasta el corte": "Units observed until the cutoff",
    "Unidades vendidas (promedio)": "Units sold (average)",
    "Unidades vendidas acumuladas por día": "Cumulative units sold per day",
    "Utilidad de la temporada (promedio)": "Season profit (average)",
    "Utilidad en el escenario bueno (90 %)": "Profit in the good case (90 %)",
    "Utilidad en el escenario malo (10 %)": "Profit in the bad case (10 %)",
    "Utilidad promedio": "Average profit",
    "Valor recuperable del sobrante (% del costo)": "Recoverable value of leftovers (% of cost)",
    "Vendidas acumuladas (escenario lento, 10 %)": "Cumulative sold (slow case, 10 %)",
    "Vendidas acumuladas (rápido, 90 %)": "Cumulative sold (fast case, 90 %)",
    "Vendidas acumuladas (típico, 50 %)": "Cumulative sold (typical, 50 %)",
    "¿Cuántas unidades traer? Riesgo por tamaño de lote": "How many units to bring? Risk by lot size",
    "Ese canal no tiene historial de ventas diarias.": "That channel has no daily sales history.",
    "Ese producto no tiene ventas en ese canal.": "That product has no sales in that channel.",
    "{channel} tiene poca historia: su forma de temporada sale de toda la marca.": "{channel} has little history: its season shape comes from the whole brand.",
    "Todos los canales (suma)": "All channels (sum)",
    "Mezcla de canales": "Channel mix",
    "Demanda y supuestos por canal": "Demand and assumptions by channel",
    "Forma de temporada": "Season shape",
    "Demanda esperada": "Expected demand",
    "Parte del total": "Share of total",
    "Demanda lenta (10 %)": "Slow demand (10 %)",
    "Demanda típica (50 %)": "Typical demand (50 %)",
    "Demanda rápida (90 %)": "Fast demand (90 %)",
    "Propia": "Own",
    "De toda la marca": "From the whole brand",
    "Mapa de utilidad": "Profit map",
    "El pedido se calcula por producto: elige un SKU.": "The order is calculated per product: choose a SKU.",
    "Fija al menos una meta.": "Set at least one goal.",
    "Para comparar planes elige la mezcla de canales o un canal, no la suma de canales.": "To compare plans pick the channel mix or one channel, not the channel sum.",
    "No hay ventas en ese rango de fechas (el historial llega al {date}).": "There are no sales in that date range (the history ends on {date}).",
    "La fecha de inicio no puede ser posterior a la de fin.": "The start date cannot be after the end date.",
    "El rango no puede pasar de {n} días.": "The range cannot exceed {n} days.",
    "Para buscar el punto óptimo elige la mezcla de canales o un canal, no la suma de canales.": "To find the optimal point pick the channel mix or a single channel, not the sum of channels.",
    "Para probar casos extremos elige la mezcla de canales o un canal, no la suma de canales.": "To test extreme cases pick the channel mix or a single channel, not the sum of channels.",
    "Aún no hay campañas de anuncios cargadas.": "No ad campaigns have been loaded yet.",
    "Ese canal no tiene campañas de anuncios.": "That channel has no ad campaigns.",
    "Ese producto no tiene campañas de anuncios.": "That product has no ad campaigns.",
    "No hay campañas en ese rango de fechas (las campañas llegan al {date}).": "There are no campaigns in that date range (campaigns run through {date}).",
    "Un precio en dólares necesita un solo producto: elige un producto o usa cambios en %.": "A dollar price needs a single product: pick a product or use % changes.",
    "Ese precio está muy lejos del precio real del producto (entre 0.2 y 5 veces).": "That price is too far from the product's actual price (between 0.2 and 5 times).",
    "Escribe números separados por comas.": "Enter numbers separated by commas.",
    "El cambio de precio debe estar entre -80 % y 400 %.": "The price change must be between -80 % and 400 %.",
    "Máximo {n} precios por vez.": "At most {n} prices at a time.",
    "Para barrer precios elige la mezcla de canales o un canal, no la suma de canales.": "To sweep prices pick the channel mix or a single channel, not the sum of channels.",
    "las ventas": "sales",
    "las órdenes": "orders",
    "las unidades": "units",
    "la utilidad": "profit",
    "el margen": "the margin",
    "la tasa de reembolsos": "the refund rate",
    "la tasa de comisiones": "the fee rate",
    "el costo de envío sobre ventas": "shipping cost as a share of sales",
    "el gasto en anuncios sobre ventas": "ad spend as a share of sales",
    "el costo del producto sobre ventas": "product cost as a share of sales",
    "Desvío inusual en {metric} ({channel})": "Unusual deviation in {metric} ({channel})",
    "El {day} fue {value} y lo normal para ese día de la semana es {expected}.": "On {day} it was {value}; the norm for that weekday is {expected}.",
    "Datos sin actualizar ({channel})": "Data not updated ({channel})",
    "El último día con datos de utilidad es {day} (hace {days} días).": "The latest day with profit data is {day} ({days} days ago).",
    "El costo unitario de {sku} cambió": "The unit cost of {sku} changed",
    "Pasó de ${before} a ${now} por unidad ({pct}) en los últimos 14 días.": "It went from ${before} to ${now} per unit ({pct}) over the last 14 days.",
    "El rango de fechas no es válido (máximo un año).": "The date range is not valid (one year at most).",
    "el rango de 10 % a 90 % contuvo lo real solo en {pct} de los productos (esperado 80 %)": "the 10 %–90 % range held the actual result for only {pct} of products (expected 80 %)",
    "el rango de 10 % a 90 % contuvo lo real en {pct} de los productos: el rango sobra": "the 10 %–90 % range held the actual result for {pct} of products: the range is wider than needed",
    "el modelo tiene un sesgo de {pct} frente a lo vendido": "the model is biased by {pct} against what sold",
    "la cobertura bajó de {before} a {now} desde la corrida anterior": "coverage fell from {before} to {now} since the previous run",
    "el error subió de {before} a {now} desde la corrida anterior": "error rose from {before} to {now} since the previous run",
    "El pronóstico del simulador perdió confiabilidad": "The simulator forecast became less reliable",
    "El pronóstico del simulador necesita ajuste": "The simulator forecast needs tuning",
    "Backtest semanal de {year} ({n} productos): {lines}. Revisa Confiabilidad en el simulador.": "Weekly backtest for {year} ({n} products): {lines}. Check Reliability in the simulator.",
    "{channel} vende más de lo pronosticado": "{channel} is selling more than forecast",
    "{channel} vende menos de lo pronosticado": "{channel} is selling less than forecast",
    "Revisa el inventario: puede alcanzar menos días de los previstos.": "Check your inventory: it may last fewer days than planned.",
    "Revisa precio, anuncios e inventario de ese canal.": "Check the price, ads and inventory of that channel.",
    "La última semana vendió {real} unidades contra {pred} pronosticadas ({gap}) y quedó fuera del rango de 10 % a 90 %; {weeks} semana(s) seguidas en ese sentido. {advice}": "Last week it sold {real} units against {pred} forecast ({gap}) and fell outside the 10 %–90 % range; {weeks} week(s) in a row in that direction. {advice}",
    "Ninguno de esos SKU tiene historial y costo para planear la compra.": "None of those SKUs has the history and cost needed to plan the purchase.",
    "Al {date} se vendió {actual} u. contra {expected} esperadas ({pct} del ritmo).": "As of {date}, {actual} u. were sold against {expected} expected ({pct} of the pace).",
    "La temporada va por debajo del pronóstico": "The season is running below the forecast",
    "La temporada va por encima del pronóstico": "The season is running above the forecast",
    "Reposición sugerida: {units} u. (revisa Pronóstico de temporada).": "Suggested restock: {units} u. (see Season forecast).",
    "vende menos de lo pronosticado": "selling less than forecast",
    "vende más de lo pronosticado": "selling more than forecast",
    "vende sin pronóstico": "selling with no forecast",
    "{count} productos se desvían del pronóstico de temporada": "{count} products are straying from the season forecast",
    "{sku} ({kind}, {gap} u.)": "{sku} ({kind}, {gap} u.)",
    "A comprar (unidades)": "To buy (units)",
    "Abril": "April",
    "Agosto": "August",
    "Alertas de desvío": "Deviation alerts",
    "Atención": "Warning",
    "Años con historial": "Years with history",
    "Base": "Base",
    "Comprar alto": "Buy high",
    "Comprar bajo": "Buy low",
    "Comprar base": "Buy base",
    "Con ventas al": "Sales up to",
    "Crecimiento observado": "Observed growth",
    "Crítica": "Critical",
    "Curva mensual": "Monthly curve",
    "Debe llegar el": "Must arrive by",
    "Demanda (unidades)": "Demand (units)",
    "Demanda alto": "Demand high",
    "Demanda bajo": "Demand low",
    "Demanda base": "Demand base",
    "Demanda de la temporada (base)": "Season demand (base)",
    "Dentro del rango": "Within the range",
    "Desvío": "Deviation",
    "Diciembre": "December",
    "Diferencia": "Difference",
    "Efectivo FOB": "FOB cash",
    "Efectivo base": "Base cash",
    "Efectivo por mes": "Cash by month",
    "Efectivo puesto en bodega": "Landed cash",
    "Efectivo total": "Total cash",
    "El pronóstico va aceptable": "The forecast is acceptable",
    "El pronóstico va acertado": "The forecast is on target",
    "El pronóstico va desviado": "The forecast is off",
    "Enero": "January",
    "Error absoluto ponderado": "Weighted absolute error",
    "Escenario": "Scenario",
    "Esperado a la fecha": "Expected to date",
    "Esperado alto": "Expected high",
    "Esperado bajo": "Expected low",
    "Esperado base": "Expected base",
    "Febrero": "February",
    "Gravedad": "Severity",
    "Inicio de la temporada": "Season start",
    "Julio": "July",
    "Junio": "June",
    "Margen de seguridad (días)": "Safety margin (days)",
    "Marzo": "March",
    "Mayo": "May",
    "Mes transcurrido": "Month elapsed",
    "Noviembre": "November",
    "Octubre": "October",
    "Pagar al proveedor": "Pay the supplier",
    "Parte de las ventas del año que cae en la temporada": "Share of yearly sales that falls in the season",
    "Pedido atrasado": "Order is late",
    "Pedir a más tardar": "Order by",
    "Por debajo del rango": "Below the range",
    "Por encima del rango": "Above the range",
    "Pronóstico alto": "Forecast high",
    "Pronóstico bajo": "Forecast low",
    "Pronóstico base": "Forecast base",
    "Pronóstico de la temporada (base)": "Season forecast (base)",
    "Pronóstico de temporada {year}": "Season forecast {year}",
    "Pronóstico del mes": "Month forecast",
    "Real": "Actual",
    "Real {year}": "Actual {year}",
    "Ritmo contra lo esperado": "Pace vs expected",
    "SKU comparados": "SKUs compared",
    "SKU por comprar": "SKUs to buy",
    "Seguimiento": "Tracking",
    "Seguimiento contra lo real {year}": "Tracking against actuals {year}",
    "Seguimiento por SKU": "Tracking by SKU",
    "Septiembre": "September",
    "Sesgo (positivo = se pronosticó de más)": "Bias (positive = over-forecast)",
    "Sin costo cargado": "No cost loaded",
    "Sin datos": "No data",
    "Sin pronóstico": "No forecast",
    "Sin pronóstico para comparar": "No forecast to compare",
    "Tiempo de entrega (días)": "Lead time (days)",
    "Total proyectado de la temporada": "Projected season total",
    "Unidades esperadas a la fecha": "Units expected to date",
    "Unidades vendidas a la fecha": "Units sold to date",
    "Vende menos de lo pronosticado": "Selling less than forecast",
    "Vende más de lo pronosticado": "Selling more than forecast",
    "Vende sin tener pronóstico": "Selling with no forecast",
    "Veredicto": "Verdict",
    "El escenario se guarda por producto: elige un SKU.": "The scenario is saved per product: choose a SKU.",
    "Ya hay {n} escenarios guardados de este producto: borra alguno antes de guardar otro.": "This product already has {n} saved scenarios: delete one before saving another.",
    "Elige de {a} a {b} escenarios para comparar.": "Choose {a} to {b} scenarios to compare.",
    "Alguno de esos escenarios ya no existe.": "One of those scenarios no longer exists.",
    "Ponle un nombre al escenario (hasta {n} letras).": "Give the scenario a name (up to {n} characters).",
    "Ese escenario no existe.": "That scenario does not exist.",
    "Ya hay {n} escenarios con metas de esta herramienta y producto: borra alguno antes de guardar otro.": "This tool and product already have {n} scenarios with goals: delete one before saving another.",
    "Compara escenarios de la misma herramienta.": "Compare scenarios of the same tool.",
    "Hasta {n} metas por escenario.": "Up to {n} goals per scenario.",
    "Esa cifra no admite meta en esta herramienta.": "That figure does not take a goal in this tool.",
    "Cada cifra lleva una sola meta.": "Each figure takes only one goal.",
    "La meta necesita un número.": "The goal needs a number.",
    "Los datos del escenario no son válidos para esta herramienta.": "The scenario data is not valid for this tool.",
    "Se infirieron {days} días sin stock en la temporada base (~{units} unidades, {share} de la demanda): se sumaron a la demanda base.": "{days} days without stock were inferred in the base season (~{units} units, {share} of demand): they were added to the base demand.",
    "Demanda perdida inferida en la temporada base (unidades)": "Inferred lost demand in the base season (units)",
    "Días sin stock inferidos en la temporada base": "Inferred days without stock in the base season",
    "Mejores combinaciones": "Best combinations",
    "10 % peor de los casos": "Worst 10 % of cases",
    "Almacenaje por unidad al mes": "Storage per unit per month",
    "Anuncios": "Ads",
    "Arancel (% del costo)": "Duty (% of cost)",
    "Base (sin cambios)": "Base (no changes)",
    "Caso": "Case",
    "Casos": "Cases",
    "Casos con pérdida": "Cases with a loss",
    "Casos donde se agota a tiempo": "Cases that sell out on time",
    "Combinación aleatoria": "Random combination",
    "Correlación con la utilidad": "Correlation with profit",
    "Correlación entre canales": "Correlation between channels",
    "Costo fijo del lote": "Fixed cost per lot",
    "Costo puesto en bodega por unidad": "Landed cost per unit",
    "Cumple los topes": "Meets the limits",
    "Demanda": "Demand",
    "Demanda sin anuncios": "Demand without ads",
    "Descripción": "Description",
    "Devoluciones": "Returns",
    "El lote óptimo está en el borde de los tamaños probados: cambia las unidades del plan y vuelve a buscar.": "The optimal lot is at the edge of the sizes tested: change the plan units and search again.",
    "El mejor precio está en el borde de lo probado: es una extrapolación; valida con un piloto antes de moverlo tanto.": "The best price is at the edge of what was tested: it is an extrapolation; validate with a pilot before moving it that much.",
    "El mejor presupuesto de anuncios está en el borde de lo probado: la respuesta a anuncios se conoce poco a ese nivel.": "The best ads budget is at the edge of what was tested: the response to ads is poorly known at that level.",
    "El óptimo por canal": "The optimum by channel",
    "Elasticidad": "Elasticity",
    "Elasticidad de precio calibrada": "Calibrated price elasticity",
    "Elasticidades": "Elasticities",
    "Flete por unidad": "Freight per unit",
    "Gasto real en anuncios": "Actual ad spend",
    "Incertidumbre": "Uncertainty",
    "Lote": "Lot",
    "Lote con menos casos en pérdida": "Lot with the fewest loss cases",
    "Lote de mayor utilidad promedio": "Lot with the highest average profit",
    "Lote que más aguanta": "Most resilient lot",
    "Lote óptimo": "Optimal lot",
    "Margen − anuncios": "Margin − ads",
    "Mejor caso": "Best case",
    "Mejora de utilidad promedio": "Average profit improvement",
    "Mejora en el escenario malo": "Improvement in the bad scenario",
    "Multiplicador de anuncios": "Ads multiplier",
    "Multiplicador de precio": "Price multiplier",
    "Máxima utilidad en el escenario malo (10 %)": "Highest profit in the bad scenario (10 %)",
    "Máxima utilidad promedio": "Highest average profit",
    "Ninguna combinación cumple los topes: se muestra la mejor sin cumplirlos.": "No combination meets the limits: the best one is shown without meeting them.",
    "Nivel de demanda": "Demand level",
    "Número de casos": "Number of cases",
    "Objetivo": "Objective",
    "Parámetro": "Parameter",
    "Peor caso": "Worst case",
    "Plan actual: lote": "Current plan: lot",
    "Plan actual: utilidad (promedio)": "Current plan: profit (average)",
    "Por lote": "By lot",
    "Precio real de venta": "Actual selling price",
    "Prob. de pérdida máxima (%)": "Max. loss probability (%)",
    "Prob. mínima de agotarse a tiempo (%)": "Min. probability of selling out on time (%)",
    "Probabilidad de agotarse a tiempo": "Probability of selling out on time",
    "Prueba de estrés: casos extremos": "Stress test: extreme cases",
    "Punto óptimo de precio, anuncios y lote": "Optimal point for price, ads and lot",
    "Qué parámetros mandan": "Which parameters matter most",
    "Respuesta a anuncios": "Response to ads",
    "Retorno marginal": "Marginal return",
    "Ruido diario": "Daily noise",
    "Saturación de anuncios (curvatura)": "Ads saturation (curvature)",
    "Simulaciones por caso": "Simulations per case",
    "Simulaciones por punto": "Simulations per point",
    "Todos los casos": "All cases",
    "Tormenta: todo a favor": "Storm: everything in favor",
    "Tormenta: todo en contra": "Storm: everything against",
    "Unidades extra por $": "Extra units per $",
    "Utilidad": "Profit",
    "Utilidad en el 25 % mejor de los casos": "Profit in the best 25 % of cases",
    "Utilidad en el 25 % peor de los casos": "Profit in the worst 25 % of cases",
    "Utilidad en el 5 % mejor de los casos": "Profit in the best 5 % of cases",
    "Utilidad en el 5 % peor de los casos": "Profit in the worst 5 % of cases",
    "Utilidad mediana": "Median profit",
    "máximo": "maximum",
    "mínimo": "minimum",
    "¿Qué lote aguanta mejor?": "Which lot holds up best?",
}

EN: dict[str, str] = {
    **_CSV,
    **_SIMULATOR,
    **_CATALOG,
    **_PDF,
    **_EXPLAIN,
    **_ASSISTANT,
    **_TIKTOK_REPORT,
    **_ADS,
    **_ALERTS,
    **_MONTHLY_DYNAMIC,
    **_DIGEST,
    **_COST_REVIEW,
    **_PLANNER_ALERTS,
    **_TOKEN_ALERTS,
    **_AFFILIATE_ALERTS,
}
