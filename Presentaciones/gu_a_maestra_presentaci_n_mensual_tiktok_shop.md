# Guía Maestra (Canvas) para Presentación Mensual de Estatus — TikTok Shop US

Este documento consolida la estructura, los KPIs, las fórmulas, las gráficas y las fuentes de datos exactas necesarias para replicar y mejorar las presentaciones mensuales de estatus de **Victoria Cast Iron (TikTok Shop US)**, manteniendo la estructura madura de **22 a 24 diapositivas** (basada en la evolución de los reportes de agosto y septiembre).

---

## 1. Arquitectura General de la Presentación

La presentación está diseñada para responder una narrativa ejecutiva en **6 bloques lógicos**. Además, cada diapositiva debe llevar una **etiqueta de calidad de dato** en la esquina superior derecha para dar transparencia total a dirección:

*   `ACTUAL DATA`: Datos cerrados y verificados directamente de plataforma.
*   `REAL + ESTIMATED`: Mezcla de costos reales ya liquidados con estimaciones pendientes de *settlement* (ej. envíos recientes).
*   `CUMULATIVE`: Datos acumulados desde el Día 1 del plan (ej. Día 60, Día 90).
*   `ACTUAL VS PLAN`: Comparativa directa contra el *Financial Plan V2*.
*   `PLAN UPDATE`: Cambios en supuestos estratégicos u operativos.

### Mapa de Bloques (24 Diapositivas)
1.  **Resumen Ejecutivo y Motor de Creadores** (Slides 1 a 7)
2.  **Ventas, Atribución y Paid Media / Ads** (Slides 8 a 11)
3.  **Upper Funnel, Halo de Amazon y Logística/Muestras** (Slides 12 a 14)
4.  **Unit Economics, Gasto Mensual y Control del Plan Financiero** (Slides 15 a 19)
5.  **Evidencia de Plataforma (Rankings y Salud de Cuenta)** (Slides 20 a 21)
6.  **Plan de Acción y Actualización de Supuestos** (Slides 22 a 24)

---

## 2. Directorio Maestro de Fuentes de Datos

Antes de armar las diapositivas, debes extraer los datos de estas **8 fuentes** (asegurándote de definir exactamente la **ventana de fechas** del período; si los meses tienen distinta cantidad de días, siempre normaliza los KPIs clave a *promedio por día*):

| # | Fuente / Plataforma | Qué se extrae de aquí | Frecuencia / Notas |
| :--- | :--- | :--- | :--- |
| **1** | **TikTok Seller Center (Analytics & Orders)** | GMV total, órdenes totales, impresiones de producto, vistas de video/LIVE, *Click-to-Order* (CVR), atribución de creadores (Target vs Open), *Shop Rank* en categoría, *Shop Performance Score (SPS)* y nivel de *Settlement*. | Exportar al cierre de mes + capturas de pantalla recientes (SPS y Rankings). |
| **2** | **TikTok Seller Center (Affiliate / Campaigns)** | Invitaciones enviadas por campaña, aceptaciones, muestras enviadas, creadores que publicaron, creadores con venta, *Outreach Conversion* vs competidores. | Revisar campañas activas y excluir canceladas (documentándolo en notas). |
| **3** | **TikTok Seller Center (Finance / Settlements)** | Comisiones de afiliados reales, *Referral fees*, *Smart Promotion fees*, costos reales de etiquetas de *TikTok Shipping* ya liquidadas. | Existe un desfase (*lag*) de ~2 semanas para liquidar envíos; lo pendiente se marca como estimado. |
| **4** | **TikTok Ads Manager (GMV Max)** | Gasto diario en Ads, ingresos atribuidos a Ads, órdenes de Ads, ROAS, métricas creativas (vistas a 6 segundos, CTR por video), alertas de *ROI Protection*. | Exportar a nivel diario y a nivel creativo/video. |
| **5** | **Plataforma Logística (Redo / UPS)** | Costo real por etiqueta de envío (por destino/región), fechas de envío y entrega (para calcular días medianos de entrega y % $\le 3$ días). | Recordar anotar el *top-up fee* (~2.9% de Redo) si no viene incluido en la tarifa base. |
| **6** | **Kalodata (Tercero)** | Posición en el ranking de búsqueda por palabra clave hero (ej. *"tortilla press"*) para los SKUs principales y comparativa contra el #1 del mercado. | Siempre aclarar que es una estimación de terceros y no comparable 1:1 con el GMV real. |
| **7** | **Amazon Brand Analytics / Search Data** | Volumen semanal de búsquedas de marca (*branded searches*) en Amazon para los términos principales (ej. 5 términos de *Victoria tortilla press*) y comparativa interanual (YoY). | Sirve para medir el *Amazon Halo*. |
| **8** | **Contabilidad Interna / Financial Plan V2** | Costo *landed* real por SKU (COGS en bodega Doral), facturas de software (Kalodata, Text Blaze), prepagos de *Flat Fees*, presupuesto y metas (*Gates*) del plan financiero. | Actualizar inmediatamente si fábrica cambia precios de COGS. |

---

## 3. Desglose Detallado Diapositiva por Diapositiva

### BLOQUE 1: RESUMEN EJECUTIVO Y MOTOR DE CREADORES

#### Slide 1: Portada (Cover)
*   **Objetivo:** Contextualizar el reporte, el período exacto evaluado y la autoría.
*   **Contenido obligatorio:**
    *   Título: *TikTok Shop Status Update*.
    *   Subtítulo con los temas clave del mes (ej. *"[Mes] report: creator funnel, ads, samples, real costs and plan gates"*).
    *   **Aclaración de ventana de fechas:** Indicar fecha exacta de inicio y fin (ej. *"Oct 1 to Oct 31, 2026"*).
    *   Pie de página: Responsable, cargo, empresa, mes de elaboración y etiqueta de confidencialidad.

---

#### Slide 2: Reporte de un Vistazo (Executive Summary)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Que un director entienda el mes entero en 30 segundos: cuánto crecimos, cuánto costó y si cumplimos la meta (*Gate*).
*   **Elementos visuales:**
    1.  **Tabla comparativa (Mes Anterior vs. Mes Actual vs. Cambio):**
        *   `Store GMV per day` ($)
        *   `Store GMV` ($)
        *   `Store orders` (#)
        *   `Creator-attributed GMV` ($)
        *   `Creators with a sale` (#)
        *   `New Target invitations` (#)
        *   `Free samples shipped` (#)
        *   `Ad spend per day` ($)
        *   `Ad ROAS` (x)
    2.  **3 Tarjetas de Resumen (Callouts a la derecha):**
        *   **Volumen:** GMV total y promedio diario vs mes anterior.
        *   **Qué compró la inversión:** *"What the $X bought"* (muestras enviadas, videos publicados, creadores con venta, y % del gasto que fue a ads + muestras).
        *   **Estado del Gate del Plan:** Ej. *"Day 90 gate: [Meta] — Estado actual"*.
*   **Fórmulas:**
    *   $$\text{Store GMV per day} = \frac{\text{Store GMV}}{\text{Días del período}}$$
    *   $$\text{Change (Múltiplo)} = \frac{\text{Valor Mes Actual}}{\text{Valor Mes Anterior}}$$
    *   $$\text{Ad ROAS} = \frac{\text{Ad Revenue}}{\text{Ad Spend}}$$
*   **Fuentes:** Seller Center (Overview + Affiliate), Ads Manager, Finanzas internas.

---

#### Slide 3: El Embudo de Creadores (The Creator Funnel)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Mostrar la eficiencia de captación de creadores (volumen vs. tasas de conversión) y el inventario de creadores pendientes por publicar.
*   **Elementos visuales:**
    *   **Gráfica recomendada:** Embudo de conversión (*Funnel Chart*) o Diagrama de Sankey (como en el reporte de agosto) mostrando: `Invited` $\rightarrow$ `Accepted` $\rightarrow$ `Posted` $\rightarrow$ `Drove a Sale`.
    *   **KPI Hero:** Número total de creadores con venta por *Target Collaboration* (vs. mes anterior).
    *   **Tabla de tasas de conversión (Mes Anterior vs. Nuevas Campañas):**
        *   `Invited to accepted` (%)
        *   `Accepted to posted` (%)
        *   `Invited to posted` (%)
    *   **Bloque de contexto / maduración:** Calcular la tasa excluyendo los lotes enviados en los últimos 10–14 días (que aún están recibiendo muestras).
    *   **Foco del próximo mes:** Cantidad exacta de creadores que ya aceptaron pero **aún no publican** (backlog de seguimiento) y avance de la cuenta de marca (`@victoriacookwareus`: videos, vistas, seguidores).
*   **Fórmulas:**
    *   $$\text{Accept Rate} = \frac{\text{Creators Accepted}}{\text{Invitations Sent}} \times 100$$
    *   $$\text{Post Rate} = \frac{\text{Creators Posted}}{\text{Creators Accepted}} \times 100$$
    *   $$\text{Overall Post Rate} = \frac{\text{Creators Posted}}{\text{Invitations Sent}} \times 100$$
*   **Fuentes:** Seller Center $\rightarrow$ *Affiliate* $\rightarrow$ *Target Collaboration* (exportar campañas).

---

#### Slide 4: Producción de Contenido (Content Output)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Evaluar la cantidad, distribución y calidad (capacidad de venta) del contenido generado. Demostrar si dependemos de pocos creadores o tenemos una base amplia.
*   **Elementos visuales:**
    *   **KPI Principal:** Total de creadores que publicaron contenido en el mes, cuántos generaron al menos 1 venta y el *Hit Rate* (%).
    *   **Gráfica recomendada:** Histograma / Gráfica de barras horizontales de **frecuencia de publicación** (cuántos creadores publicaron 1 video, 2 videos, 3–4 videos, 5+ videos) + promedio y mediana de videos por creador.
    *   **Bloque de concentración:** % de videos generados por el Top 4 de creadores (vs. mes anterior) y % de transmisiones LIVE hechas por el Top 1 creador LIVE.
    *   **Insight de Calidad vs. Volumen:** Comparar un caso de alto volumen con baja venta vs. bajo volumen con alta venta (reforzar que *volumen solo no vende*).
*   **Fórmulas:**
    *   $$\text{Creator Hit Rate} = \frac{\text{Creadores con venta}}{\text{Creadores que publicaron}} \times 100$$
    *   $$\text{Concentración Top 4} = \frac{\text{Videos del Top 4 creadores}}{\text{Total de videos publicados}} \times 100$$
*   **Fuentes:** Seller Center $\rightarrow$ *Affiliate* $\rightarrow$ *Creator Analytics / Video & LIVE Performance*.

---

#### Slide 5: Resultados por Grupo de Campañas (Campaign Results)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Identificar qué filtros de segmentación, formatos (Video vs. LIVE) y ofertas tienen mayor tasa de aceptación y publicación.
*   **Elementos visuales:**
    *   **Tabla detallada agrupada por cohortes de campaña:**
        *   Columnas: `Campaign Group` | `How creators were chosen (Filtros/Segmento)` | `Valid until` | `Invited` | `Accepted` | `Accept %` | `Posted`.
        *   Fila de totales de campañas del mes actual + fila de referencia del mes anterior.
    *   **Bloques de análisis:**
        *   *What worked:* Qué cohorte superó el promedio (ej. creadores recomendados por TikTok, creadores LIVE vs. Video, efecto de la vigencia).
        *   *Estrategia de comunidad:* Avance en relaciones directas (ej. pruebas de *Flash Sale LIVE*).
*   **Fuentes:** Seller Center $\rightarrow$ *Affiliate* $\rightarrow$ *Target Collaboration* + nomenclatura interna de campañas (`EXP`, `LIV`, `LFS`, `REP`).

---

#### Slide 6: Canales de Adquisición de Creadores (Target vs. Open Collaboration)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Comparar el retorno del esfuerzo proactivo (*Target*) frente al descubrimiento orgánico (*Open Collaboration*).
*   **Elementos visuales:**
    *   **Tabla comparativa:**
        *   Filas: `Target Collaboration` (desglosado en *Commission only* y *Flat fee*), `Open Collaboration`, `TOTAL CREATOR-ATTRIBUTED`.
        *   Columnas: `New Invitations` | `Creators with sales` | `GMV ($)` | `Share (%)`.
    *   **Nota de cruce:** Indicar cuántos creadores vendieron en ambos canales (para explicar por qué la suma de creadores puede ser mayor al total único) y qué % del GMV total de la tienda representa el GMV atribuido a creadores.
    *   **Gráfica opcional:** Barras apiladas horizontales mostrando la evolución del *Share* (Target vs. Open) mes contra mes.
*   **Fórmulas:**
    *   $$\text{Creator Share of Store GMV} = \frac{\text{Total Creator-Attributed GMV}}{\text{Total Store GMV}} \times 100$$
*   **Fuentes:** Seller Center $\rightarrow$ *Affiliate Analytics* (filtrando por tipo de colaboración).

---

#### Slide 7: Experimento del Mes / Deep Dive (Ej. Flat Fee, LIVE Flash Sales o Benchmarks)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Dedicar una diapositiva completa al experimento táctico más relevante del mes (en agosto fue *Samples On vs. Off*, en septiembre fue *Flat Fee Experiment*; en futuros meses puede ser *LIVE Flash Sales*, *Bundles* o *Precio*).
*   **Elementos visuales (ejemplo basado en experimentos pagados o de contenido):**
    *   **Mini-Embudo del experimento:** `Invited` $\rightarrow$ `Accepted (%)` $\rightarrow$ `Posted` $\rightarrow$ `Drove a sale ($ GMV y órdenes)`.
    *   **Cálculo de punto de equilibrio (*Breakeven*):** Cuántas órdenes se necesitan para pagar el costo fijo del experimento.
    *   **Desempeño en Ads (si aplica):** Comparar métricas creativas del experimento vs. el resto de creadores: `6-second views (%)`, `Ad CTR (%)`, `% del Ad Spend`, y `ROAS`.
    *   **Decisión / Uso futuro:** Qué se escala, qué se pausa y cómo se reutiliza el aprendizaje (ej. usar mejores videos como guía para creadores a comisión).
*   **Fórmulas:**
    *   $$\text{Breakeven Orders} = \frac{\text{Costo Fijo por Video (Flat Fee)}}{\text{Contribución por Orden (antes de Ads)}}$$
*   **Fuentes:** Seller Center (Campaña específica) + TikTok Ads Manager (cruce por nombre de cuenta/video).

---

### BLOQUE 2: VENTAS, ATRIBUCIÓN Y PAID MEDIA (ADS)

#### Slide 8: Evolución de Ventas (Sales So Far)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Mostrar la trayectoria del crecimiento diario y semanal, identificando puntos de inflexión y alertas operativas (inventario).
*   **Elementos visuales:**
    *   **Gráfica 1 (Izquierda):** Gráfica de barras o líneas del **Store GMV diario ($)** a lo largo del mes (marcando hitos como relanzamiento de Ads, días de promoción o cambios de precio).
    *   **Gráfica 2 (Derecha):** Gráfica de barras del **Store GMV por semana ($)**.
    *   **Tarjetas de hitos:** Desglose por fases del mes (ej. antes y después de un cambio clave) y el **día pico** (órdenes, gasto en ads y comparación contra el umbral de alerta de inventario, ej. *"30 orders/day watch level"*).
*   **Fuentes:** Seller Center $\rightarrow$ *Data Compass / Analytics* $\rightarrow$ *Sales Overview* (exportación diaria).

---

#### Slide 9: Origen de las Órdenes (Paid vs. Non-Ad Orders)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Medir la dependencia real de la pauta pagada frente al crecimiento orgánico (videos de creadores, LIVE, búsqueda).
*   **Elementos visuales:**
    *   **3 KPIs Grandes (o gráfica de dona + barras):**
        1.  `% de órdenes vía GMV Max Ads` (y conteo exacto: $X$ de $Y$).
        2.  `% de órdenes sin GMV Max Ads` (y conteo exacto + evolución del promedio diario por fases).
        3.  `% de GMV atribuido a creadores` + nota de concentración (ej. *"Top 5 creadores = X% del GMV"* y *"Top 3 videos = Y% del Ad Spend"*).
    *   **Nota metodológica clave:** Aclarar que TikTok puede atribuir una misma orden a más de una fuente (creador + ad), por lo que el objetivo es reducir gradualmente el porcentaje de dependencia de Ads.
*   **Fórmulas:**
    *   $$\text{Non-Ad Orders} = \text{Total Store Orders} - \text{GMV Max Ad Orders}$$
    *   $$\text{Non-Ad Orders per day} = \frac{\text{Non-Ad Orders en la fase}}{\text{Días de la fase}}$$
*   **Fuentes:** Cruce de Seller Center (Total Orders) y TikTok Ads Manager (GMV Max Orders).

---

#### Slide 10: Estrategia de Ads y Posicionamiento (Why We Ran Ads)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Explicar el *por qué* estratégico de la inversión en Ads (construir ranking y velocidad de ventas vs. rentabilidad inmediata) y mostrar el progreso en posicionamiento.
*   **Elementos visuales:**
    *   **3 Tarjetas de Hitos Estratégicos:**
        1.  **Objetivo de ROI en GMV Max:** Ej. `1.5x` y estatus de créditos de *ROI Protection* (días con $>20$ órdenes y bajo ROI).
        2.  **Shop Rank en Kitchenware:** Posición actual vs. mes anterior (y promedio últimos 30 días).
        3.  **Ranking de Productos Hero en Kalodata:** Posición de los SKUs principales en búsqueda (ej. prensa de 8" y prensa de 6.5") vs. mes anterior.
    *   **Narrativa ("What We Expect"):** Conectar cómo la inversión en ranking debería mejorar el ROAS y las ventas orgánicas en el siguiente mes, indicando la táctica de gestión de campaña (ej. dejar aprender sin editar, revisión con Account Manager).
*   **Fuentes:** TikTok Ads Manager, Seller Center (*Marketing Analytics $\rightarrow$ Rankings*), Kalodata.

---

#### Slide 11: Desempeño de Pauta Pagada (Paid Amplification Deep Dive)
*   **Etiqueta:** `ACTUAL DATA`
*   **Objetivo:** Evaluar con precisión financiera la eficiencia diaria y por fases de la inversión en GMV Max.
*   **Elementos visuales:**
    *   **4 Tarjetas KPI (con comparativa vs. mes anterior):** `Ad Spend ($)`, `Ad Revenue ($)`, `ROAS (x)` (vs. Target), `Cost per Ad Order ($)`.
    *   **Gráfica principal:** Gráfica combinada (barras/líneas) de **Daily Ad Spend vs. Daily Ad Revenue ($)** durante todo el mes.
    *   **Tabla de Fases:** Comparativa por bloques de fechas (ej. mes anterior, inicio de mes, pausa, relanzamiento) mostrando `Spend`, `ROAS` y `Cost per order`.
    *   **Notas financieras y de control:** Pérdida neta por orden pagada ($\text{Contribución} - \text{CPA}$) y explicación de reglas de presupuesto diario (ej. tope de presupuesto automático en días de promoción de TikTok).
*   **Fórmulas:**
    *   $$\text{Cost per Ad Order (CPA)} = \frac{\text{Total Ad Spend}}{\text{Total Ad Orders}}$$
    *   $$\text{Net Result per Ad Order} = \text{Contribution per Order} - \text{Cost per Ad Order}$$
*   **Fuentes:** TikTok Ads Manager (reporte diario de campañas GMV Max).

---

### BLOQUE 3: UPPER FUNNEL, AMAZON HALO Y OPERACIONES

#### Slide 12: Embudo Superior y Efecto Halo en Amazon (Amazon Halo)
*   **Etiqueta:** `TIKTOK + AMAZON`
*   **Objetivo:** Medir la visibilidad total generada por TikTok (awareness) y comprobar si ese tráfico está impulsando búsquedas de marca en Amazon.
*   **Elementos visuales:**
    *   **Bloque superior (6 KPIs de TikTok Upper Funnel):**
        *   `Product Impressions` (Total tienda y crecimiento diario vs. mes anterior)
        *   `Creator Impressions` (% del total)
        *   `Video Views` (creadores + propios)
        *   `LIVE Views`
        *   `Brand Account Views` y `Brand Account Followers` (con cantidad de videos publicados).
    *   **Gráfica principal (Amazon Halo):** Gráfica de líneas o barras comparando **Weekly Amazon Branded Searches** (promedio mensual del año actual vs. año anterior) para los términos clave de la marca.
    *   **Lectura honesta:** Evaluar si el crecimiento de búsquedas en Amazon es real o meramente estacional (comparando con la tendencia YoY del año pasado).
*   **Fuentes:** Seller Center (*Data Compass* / *Shop Tab*), TikTok Studio (cuenta de marca), Amazon Brand Analytics / Search Query Performance.

---

#### Slide 13: Programa de Muestras (Sample Program)
*   **Etiqueta:** `REAL + ESTIMATED`
*   **Objetivo:** Cuantificar el costo real total del envío de muestras (producto + envío) y medir cuánto contenido y GMV generaron.
*   **Elementos visuales:**
    *   **4 Tarjetas KPI (vs. mes anterior):** `Free samples shipped`, `Pieces of content` (videos + LIVEs de creadores con muestra), `Content GMV` (y % del GMV de creadores), `Real cost per sample ($)`.
    *   **Tabla de Desglose de Costo Real:**
        *   Filas: `Product cost (COGS landed)` | `Shipping, real labels` | `Shipping, estimated labels` | `TOTAL`.
        *   Columnas: `Amount ($)` | `Per sample ($)`.
    *   **Insights clave:** Qué % del gasto total del mes representan las muestras y qué % del costo de cada muestra corresponde al envío vs. el producto.
*   **Fórmulas:**
    *   $$\text{Real Cost per Sample} = \frac{\text{COGS Total} + \text{Shipping Real} + \text{Shipping Estimado}}{\text{Total Samples Shipped}}$$
*   **Fuentes:** Seller Center (*Sample Requests* + *Finance*), Redo/UPS, tabla interna de COGS *landed*.

---

#### Slide 14: Costos de Envío y Logística (Shipping Cost)
*   **Etiqueta:** `REAL + ESTIMATED`
*   **Objetivo:** Monitorear el principal drenaje de margen (logística de producto pesado), comparar transportadoras (ej. TikTok Shipping vs. UPS/Redo vs. FBT) y tiempos de entrega.
*   **Elementos visuales:**
    *   **Gráfica principal:** Gráfica de barras agrupadas de **Costo por etiqueta por región de destino ($)** (ej. Florida, Southeast, Northeast/Midwest/Texas, West) comparando transportadoras para el SKU hero.
    *   **3 KPIs de Logística:** Diferencia de costo por etiqueta ($), diferencia en la región más cara (ej. California), y **Mediana de días de entrega** (ej. 2.9 vs. 3.9 días) junto con % entregado en $\le 3$ días.
    *   **Bloque de decisiones operativas:** Por qué se usa el courier actual, estatus de evaluación de **FBT (Fulfilled by TikTok)** y sus beneficios (badge de 3 días, protección de métricas de *on-time delivery*).
    *   **Transparencia de datos:** Desglose exacto de cuántas etiquetas son reales y cuántas estimadas, más advertencias metodológicas (peso declarado, *top-up fee* de Redo).
*   **Fuentes:** Redo/UPS (reporte de envíos y *tracking*), Seller Center (*Shipping & Finance*).

---

### BLOQUE 4: FINANZAS, UNIT ECONOMICS Y PLAN FINANCIERO

#### Slide 15: Economía Unitaria por Orden Pagada (Unit Economics)
*   **Etiqueta:** `REAL + ESTIMATED`
*   **Objetivo:** Mostrar cuánto dinero deja realmente cada orden pagada antes y después de Ads, identificando la brecha exacta contra el Plan Financiero.
*   **Elementos visuales:**
    *   **Tabla P&L Unitario (`Plan` vs. `Actual` por orden pagada):**
        *   `Sales after seller discount` ($)
        *   `TikTok fees (referral + Smart Promotion)` (-$ y %)
        *   `Affiliate commissions` (-$ y %)
        *   `Fulfillment and shipping` (-$ y %)
        *   `Product cost (COGS, mix promedio)` (-$ y %)
        *   **`Contribution before fixed budget`** ($ y %)
        *   `Ad cost per ad-driven order` (-$)
    *   **Mini-tabla de Escenarios de Logística/Margen:** Comparar `Actual (UPS via Redo)` vs. `Alternativa (ej. FBT o Bundles)` mostrando cuánto queda por orden.
    *   **Notas técnicas:** Desglose de tasas de comisión aplicadas (ej. cuántas órdenes pagaron 5% de Shop Ads vs. 20% estándar), impacto del *Referral Fee* (3% promocional vs. 6% estándar) y subsidios de descuento fondeados por TikTok.
*   **Fórmulas:**
    *   $$\text{Contribution per Order} = \text{Net Sales} - \text{TikTok Fees} - \text{Affiliate Comm.} - \text{Shipping} - \text{COGS}$$
*   **Fuentes:** Seller Center (*Finance Settlements* de órdenes pagadas cerradas), Redo/UPS, COGS real, *Financial Plan V2*.

---

#### Slide 16: Gasto Total del Mes (Spend in [Month])
*   **Etiqueta:** `REAL + ESTIMATED`
*   **Objetivo:** Dar visibilidad total del flujo de caja salido en el mes por línea de gasto y medir la eficiencia global de la inversión.
*   **Elementos visuales:**
    *   **Tabla de Flujo de Caja Mensual:**
        *   Columnas: `Spend line` | `Mes Anterior ($)` | `Mes Actual ($)` | `Per day (Anterior -> Actual)` | `What happened`.
        *   Filas fijas: `GMV Max ads`, `Product samples`, `Tools and software`, `Flat fee prepayment`, `Event co-funding`, `Live and creative`, **`TOTAL CASH SPENT`**.
        *   Fila separada (variable): `Affiliate commissions (variable, est.)`.
    *   **KPI de Eficiencia ("Spend vs. Sales"):** Cuántos dólares de GMV generó cada $1 invertido (excluyendo prepagos no consumidos) comparado contra el mes anterior.
*   **Fórmulas:**
    *   $$\text{GMV per \$1 Spent} = \frac{\text{Store GMV del mes}}{\text{Total Cash Spent (ajustado)}}$$
*   **Fuentes:** Ads Manager, Slide 13 (Samples), facturas de software, Contabilidad interna, Seller Center (comisiones).

---

#### Slide 17: Vista del Plan — Presupuesto Acumulado (Plan View, Day [X])
*   **Etiqueta:** `CUMULATIVE`
*   **Objetivo:** Control presupuestario acumulado desde el inicio del programa (Día 1) frente al *Financial Plan V2*.
*   **Elementos visuales:**
    *   **Tabla de Variación Acumulada:**
        *   Columnas: `Budget line` | `Plan to Day X ($)` | `Actual to Date ($)` | `Variance ($)` | `What actually happened`.
        *   Mismas líneas que la Slide 16, culminando en `TOTAL FIXED LINES` (con % ejecutado vs. plan) y fila separada de `Affiliate commissions (variable)`.
    *   **Resumen de asignación:** Explicar en qué líneas estamos sobre-invertidos (crecimiento: ads/muestras) y en cuáles sub-ejecutados (espera: eventos, herramientas).
*   **Fórmulas:**
    *   $$\text{Variance} = \text{Actual to Date} - \text{Plan to Day } X$$
    *   $$\% \text{ of Plan} = \frac{\text{Actual to Date}}{\text{Plan to Day } X} \times 100$$
*   **Fuentes:** Acumulado histórico de reportes mensuales + *Financial Plan V2*.

---

#### Slide 18: Vista del Plan — Real vs. Planificado (Actual vs. Plan)
*   **Etiqueta:** `ACTUAL VS PLAN`
*   **Objetivo:** Mostrar visualmente si el retorno de la inversión va adelantado o atrasado respecto a la curva del año de inversión.
*   **Elementos visuales:**
    *   **Gráfica principal:** Gráfica de barras comparativa (`Plan` vs. `Actual`, acumulado a la fecha en `$K`) para **Spend** y **GMV**.
    *   **Tabla resumen:** `Spend`, `GMV`, y `GMV per $1 spent` (`Plan`, `Actual`, `% of plan`).
    *   **Contexto del Año de Inversión:** Recordar cuándo se proyecta el punto de equilibrio del plan (ej. mes 4 pasa $1 de GMV por $1 gastado; meses 10–12 flujo positivo con Amazon Halo).
    *   **3 Palancas para el próximo mes:** Conectar las 3 mayores oportunidades detectadas (ej. Costo de envío, Conversión *click-to-order*, ROAS de Ads) referenciando sus diapositivas exactas.
*   **Fuentes:** Slide 17 + *Financial Plan V2*.

---

#### Slide 19: Revisión de Hitos y Puertas del Plan (Gate Review)
*   **Etiqueta:** `DAY [X]` (ej. `DAY 90`)
*   **Objetivo:** Hacer un corte estratégico de madurez: qué activos ya construimos, qué costos debemos recortar y qué métricas debemos elevar para desbloquear el siguiente presupuesto (*Gate*).
*   **Elementos visuales (Estructura de 3 columnas + Barra inferior):**
    *   **Columna 1 — The Base is Built:** Activos acumulados (muestras totales, videos totales vs. meta del plan, mejor *Shop Rank*, *Shop Score*).
    *   **Columna 2 — Now We Cut Cost:** Frentes de ahorro (envío unitario, % de envío en muestras, productividad de muestras / creadores sin publicar).
    *   **Columna 3 — Now We Lift Return:** Frentes de ingresos/conversión (*click-to-order* %, optimización de *listings*/precio, mejora de ROAS, política de presupuesto).
    *   **Barra inferior — Where We Stand on the Plan Gates:** Checklist explícito de cumplimiento de cada Gate (Day 30, Day 60, Day 90...).
*   **Fuentes:** Síntesis de todo el reporte + criterios de *Gates* del *Financial Plan V2*.

---

### BLOQUE 5: EVIDENCIA VISUAL DE PLATAFORMA

#### Slide 20: Medallas de Plataforma y Rankings de Búsqueda (Platform Medals)
*   **Etiqueta:** `REAL + ESTIMATED` (con fecha exacta de captura, ej. *As of Nov 5*)
*   **Objetivo:** Probar visualmente ante dirección el avance competitivo de la tienda y los productos.
*   **Elementos visuales (Capturas de pantalla limpias y anotadas):**
    1.  **Shop Rank (Kitchenware):** Captura de Seller Center (*Marketing Analytics $\rightarrow$ Rankings*) comparando mes anterior vs. mejor día/cierre actual.
    2.  **Search Ranking (Kalodata):** Captura de los resultados de búsqueda del término principal (ej. *"tortilla press"*) mostrando la posición del SKU #1 y SKU #2 frente a competidores directos (ingresos estimados, calificación, precio promedio).
    3.  **Nota de interpretación:** Recordar qué valida este ranking y que Kalodata es estimado.
*   **Fuentes:** Capturas directas de Seller Center y Kalodata.

---

#### Slide 21: Salud de Plataforma y Velocidad de Pagos (Platform Health)
*   **Etiqueta:** `ACTUAL DATA` (con fecha exacta de captura)
*   **Objetivo:** Demostrar control operativo, protección del tráfico orgánico (+30% boost) y mejora en flujo de caja (tiempos de liquidación).
*   **Elementos visuales (Capturas de pantalla limpias y anotadas):**
    1.  **Shop Performance Score (SPS):** Captura mostrando puntaje actual (ej. $\ge 4.5 / 5.0$), desglose (Product satisfaction, Logistics & fulfillment, Customer service) y beneficios desbloqueados (especialmente *Boost traffic +30%*).
    2.  **Payout Speed / Settlement Tier:** Captura de la línea de tiempo de pagos (*Introductory 31d $\rightarrow$ Standard 8d $\rightarrow$ Accelerated 5d $\rightarrow$ Express 1d*) y cuánto falta para subir al siguiente nivel.
    3.  **Linked Official Account & Account Health:** Captura confirmando cuenta oficial vinculada (`@victoriacookwareus`) y **0 violaciones**.
*   **Fuentes:** Capturas directas de Seller Center (*Account Health*, *Shop Performance Score*, *Finance $\rightarrow$ Settlement*).

---

### BLOQUE 6: PLAN DE ACCIÓN Y ACTUALIZACIÓN DE SUPUESTOS

#### Slide 22: Próximos Pasos (Next Steps)
*   **Etiqueta:** Ninguna / Acción
*   **Objetivo:** Traducir los hallazgos del reporte en **4 a 5 acciones concretas, medibles y con fecha** para el mes entrante.
*   **Elementos visuales:**
    *   Lista numerada (1 al 4 o 5) con bloques destacados.
    *   **Regla de oro:** Cada acción debe incluir:
        *   **El Qué:** Acción concreta (ej. *Subir click-to-order de 1.1% mediante ajuste de imágenes/título/precio*).
        *   **El Por Qué (Dato):** Métrica que lo justifica del reporte.
        *   **El Impacto esperado o Regla:** Ej. *"+$4 a $5 por orden"* o *"Mantener tope de $200/día hasta revisar ROAS"*.

---

#### Slides 23 y 24: Qué Cambió Respecto al Plan (What Changed Since the Plan — Partes 1 y 2)
*   **Etiqueta:** `PLAN UPDATE`
*   **Objetivo:** Alinear expectativas de dirección documentando qué supuestos originales del plan cambiaron según la realidad del mercado. *(Nota: En meses futuros donde haya pocos cambios estructurales, estas 2 diapositivas pueden condensarse en 1 sola de "Actualización de Supuestos y Aprendizajes del Mes" o sustituirse por un "Benchmark vs. Comparable Sellers" como la Slide 8 de agosto).*
*   **Elementos visuales (Tablas estructuradas):**
    *   Columnas: `Area` | `Plan assumed` | `What we learned` | `What we do now`.
    *   **Slide 23 (Comercial y Marketing):** `Product focus`, `Audience`, `Creators`, `Content account`, `Rank`, `Ads`.
    *   **Slide 24 (Equipo, Costos y Operaciones):** `Team`, `COGS`, `Shipping`, `Price`, `Shop score`, `Tools`.
    *   **Conclusión inferior:** Resumen del impacto financiero neto de estos cambios (ej. nueva contribución unitaria antes de ads y prioridades antes de subir presupuesto).

---

## 4. Checklist Operativo Mensual (Flujo de Preparación)

Para preparar la presentación en el menor tiempo posible y sin errores de conciliación, sigue este orden:

1.  **Día 1–2 del mes:** Definir y congelar la **ventana de fechas exacta** del reporte (para que todas las plataformas usen el mismo corte).
2.  **Día 2–3 del mes:** Descargar los exports crudos de **Seller Center** (Sales, Orders, Affiliate Campaigns, Creator Analytics, Finance Settlements) y **Ads Manager** (Daily & Creative level).
3.  **Día 3 del mes:** Descargar el reporte de envíos de **Redo/UPS** y cruzarlo con las órdenes del período para separar **costos reales vs. estimados** (identificando etiquetas de TikTok Shipping aún sin liquidar).
4.  **Día 4 del mes:** Actualizar la hoja maestra de **Unit Economics** (verificando si hubo cambios de COGS *landed* o tarifas de TikTok) y el **Tracker de Presupuesto Acumulado vs. Financial Plan V2**.
5.  **Día 4–5 del mes:** Extraer datos externos: **Kalodata** (capturas de rankings de búsqueda) y **Amazon Brand Analytics** (búsquedas semanales de marca). Tomar capturas actualizadas de **SPS**, **Shop Rank** y **Settlement Tier** en Seller Center.
6.  **Día 5–6 del mes:** Construir las gráficas, redactar los títulos orientados a conclusiones (*action titles*, ej. *"Sales Grew 6x Per Day. Next Job: Lower the Cost per Sale"* en lugar de solo *"Ventas de Septiembre"*) y revisar que los totales cuadren entre diapositivas.