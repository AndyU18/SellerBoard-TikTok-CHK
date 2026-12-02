# Guía para generar la presentación mensual — TikTok Shop US · Noviembre 2026

> Instrucciones para la IA que construirá la presentación. Léelas completas antes de empezar.
> Todas las cifras salen del archivo de datos indicado abajo. **No inventes números**: si un dato no está en el archivo ni en esta guía, deja el marcador `[PENDIENTE: …]`.

---

## 0. Contexto en una línea

Noviembre fue el mes de Navidad: la tienda **multiplicó por 2.8 su GMV** ($80.1K) y, por primera vez, **dejó resultado positivo** (≈ **+$17.3K antes de herramientas y flat fee**, 21.5% del GMV), con **poco más de la mitad del gasto en anuncios** de octubre. El reto ahora es operativo: cancelaciones por falta de inventario, costo de envío y salud de la cuenta.

## 1. Entradas

| Archivo | Uso |
|---|---|
| `Presentaciones/Datos/TikTok_Shop_Datos_Noviembre_2026.xlsx` | **Fuente única de cifras.** Cada hoja corresponde a una o varias diapositivas (ver sección 5). |
| `Presentaciones/2026 November Report/Capturas Seller Center/*.png` | Capturas para las diapositivas de plataforma (score, rankings, salud de cuenta). |
| `Presentaciones/2026 November Report/Income Payouts/Payouts Level Speeds.png` | Captura del nivel de pago (Express, 1 día). |
| `Presentaciones/TikTok_Shop_September_Status_v15.pptx` | **Referencia de estilo visual** (paleta, tipografía, etiquetas, pie de página). Replica el estilo, no el contenido. |
| `Presentaciones/gu_a_maestra_presentaci_n_mensual_tiktok_shop.md` | Guía maestra original (definiciones y fórmulas). Esta guía la **reordena** para la versión ejecutiva. |

La hoja `README` del Excel explica las fuentes, las ventanas de fechas y lo pendiente.

## 2. Audiencia y enfoque (decidido con dirección)

- **Audiencia:** Bibi (dirección), Pablo (TikTok Shop Specialist) y Ángel (finanzas). Pablo aprobó el esquema: **primero los resultados financieros y el neto, luego el desglose operativo y al final las áreas de mejora.**
- Bibi quiere ver **números generales**: cuánto vendimos, **cuánto ganamos o perdimos** y **la proyección**. Eso va en las **primeras 5 diapositivas**.
- Noviembre es el reporte **detallado**; octubre es solo referencia y va en otra presentación más corta.
- Sección final de mejora con **enfoque constructivo**: título "Where we improve next" u "Opportunities". **Nunca** "what went wrong", "failures" ni "problems". Cada punto = dato + acción + resultado esperado.
- La versión final se entrega el **viernes**, después de los comentarios de Ángel.

## 3. Reglas de construcción

1. **Idioma de las diapositivas:** inglés (igual que los reportes de agosto y septiembre). Si Pablo pide español, traduce todo menos los nombres de productos y campañas.
2. **Títulos de acción** (la conclusión, no el tema): "Sales Grew 2.8x and the Shop Turned Profitable", no "November Sales".
3. **Etiqueta de calidad del dato** arriba a la derecha de cada diapositiva: `ACTUAL DATA`, `REAL + ESTIMATED`, `CUMULATIVE`, `PROJECTION` o `PLAN UPDATE`.
4. **Pie de página** con la fuente en cada diapositiva: "Source: CHK Sellerboard export (TikTok Shop API, Seller Center Income, Ads Manager, TikTok Studio)".
5. **Formato de números:** `$80.1K` en títulos y tarjetas, `$80,135` en tablas; porcentajes con 1 decimal; multiplicadores como `2.8x`. Redondea igual en toda la presentación.
6. **Ventana:** Nov 1–30, 2026 (hora del Pacífico). El corte incluye el 30 hasta el cierre del día; diciembre empieza el 1.
7. **Gráficas:** barras para comparar meses, líneas para series diarias, cascada (waterfall) para el P&L, barras apiladas para la mezcla. Sin 3D ni pasteles de más de 3 partes.
8. Marca como estimado todo lo que la hoja `P&L Ejecutivo` señala como proyectado o estimado.
9. **Fuera de alcance:** Kalodata y Amazon Brand Analytics (indicación de dirección). No los menciones.
10. **Total: 20–22 diapositivas** (5 ejecutivas, 13 de desglose, 2–3 de cierre y un apéndice opcional).

---

## 4. Estructura y contenido diapositiva por diapositiva

### BLOQUE A — Resultados ejecutivos (diapositivas 1–5)

#### 1. Portada
- Título: **TikTok Shop Status Update — November 2026**
- Subtítulo: "Holiday month: sales, profit, creators, ads and where we improve next"
- Ventana: "November covers Nov 1 to Nov 30, 2026 (Pacific time)."
- Pie: "Prepared by Pablo · TikTok Shop Specialist · Creative Home & Kitchen · December 2026 · CHK Confidential"

#### 2. El mes de un vistazo — "Sales Grew 2.8x and the Shop Turned Profitable" · `REAL + ESTIMATED`
Hojas: `P&L Ejecutivo` (columna TOTAL) y `S02 Resumen`.
- **4 tarjetas grandes:**
  - **Store GMV $80.1K** ($2,671 al día) · octubre $28.5K → **2.8x**
  - **Orders 1,723** · octubre 703 → 2.4x · ticket promedio $46.51 (octubre $40.48)
  - **Contribution before marketing $22.2K** (27.7% del GMV)
  - **Net result +$17.3K** (21.5% del GMV) · octubre **−$5.0K** · *antes de herramientas y flat fee*
- **Tabla pequeña, octubre vs noviembre:** GMV, órdenes, gasto en anuncios ($6,251 → $3,606), ROAS (2.82x → 12.54x), creadores con venta (73 → 72), muestras enviadas (141 → 53), seguidores de la cuenta propia (415 → 2,279).
- Nota al pie: "Net result = TikTok settlement − shipping − product cost − ads − samples − FBT. Tools and flat fees pending from accounting. The 607 orders not yet settled on Nov 30 are projected at the month's average settlement."

#### 3. Cuánto ganamos: cascada del mes — "From $80.1K in Sales to $17.3K Left" · `REAL + ESTIMATED`
Hoja: `P&L Ejecutivo`. **Gráfica waterfall** con estos pasos (columna TOTAL):

| Paso | Monto |
|---|---|
| Store GMV (lo que pagaron los clientes) | $80,135 |
| Cancelaciones | −$8,897 |
| Reembolsos, fees y comisiones de TikTok (ajuste de GMV a settlement) | −$10,178 (cifra de cuadre: $80,135 − $8,897 − $61,060) |
| **TikTok settlement (real $37,599 + proyectado $23,461)** | **$61,060** |
| Envío (Redo real $10,122 + estimado $11,200) | −$21,322 |
| Costo de producto (real $13,516 + estimado $3,997) | −$17,513 |
| **Contribución antes de marketing** | **$22,225** |
| Anuncios GMV Max | −$3,606 |
| Muestras gratis | −$921 |
| Bodega FBT | −$440 |
| **Resultado neto (antes de herramientas y flat fee)** | **$17,258** |

- Fees de las 1,108 órdenes ya liquidadas: referral −$2,879 (6.0% de las ventas netas), Smart Promotion −$2,210 (4.6%), comisiones de afiliados −$5,113 (10.7%), reembolsos netos −$10,503. Todos los fees juntos: 21.5% de las ventas netas.
- **Callout obligatorio (honestidad del dato):** "About $38.7K of this P&L is estimated: unsettled orders ($23.5K), Amazon MCF and not-yet-billed shipping ($11.2K), and product cost for SKUs without a landed cost, mainly Burrito Sabanero ($4.0K). The final number will move as these close."

#### 4. Por línea de negocio — "Christmas Carried the Month; Victoria Needs a Reset" · `REAL + ESTIMATED`
Hojas: `P&L Ejecutivo` (columnas Victoria y Navidad) y `Mezcla productos`.
- Tabla con GMV, órdenes, contribución, anuncios, muestras y **resultado neto** por familia:
  - **Navidad:** GMV $78.3K (97.7%), 1,636 órdenes, contribución $22.9K, anuncios $3.6K, muestras $570, **neto +$18.7K** (23.9%).
  - **Victoria Cast Iron:** GMV $1.8K (2.3%), 87 órdenes, contribución $90, muestras $352, **neto −$262**.
- Barras apiladas del GMV por familia, octubre vs noviembre (octubre: Navidad $20.5K / Victoria $7.9K; noviembre: $78.3K / $1.8K).
- Top 5 SKU de noviembre (hoja `Mezcla productos`, tabla "Por SKU"): XMAS-7702-1PK Santa PR 18" ($28.1K), XMAS-8220 Burrito Sabanero ($16.0K), XMAS-8895-1PK Santa inflable PR ($13.3K), XMAS-9072 Santa PR 32" ($8.6K), XMAS-1307 inflable ($3.6K).
- Mensaje: Victoria pasó de $7.9K a $1.8K porque **todo el presupuesto de anuncios y campañas se movió a Navidad**. Su contribución por orden sigue baja ($3.64 en las órdenes liquidadas).
- Nota: el neto de las dos familias no suma el total porque la bodega FBT ($440) solo se carga al total y las órdenes no liquidadas se proyectan con el promedio de cada familia.

#### 5. Proyección — "December Outlook: $33K–$67K of Sales" · `PROJECTION`
Hoja: `P&L Ejecutivo`, tabla "Proyección de diciembre 2026".

| Escenario | GMV neto de diciembre | Resultado neto estimado | Supuestos |
|---|---|---|---|
| Conservador | $32.8K | $8.0K | Navidad al 70% del ritmo de las últimas 2 semanas, hasta el 18-dic; Victoria al ritmo de noviembre |
| **Base** | **$54.0K** | **$13.1K** | Navidad a $2,472 al día (ritmo del 17 al 30-nov) hasta el 20-dic; Victoria entre octubre y noviembre |
| Optimista | $67.2K | $16.3K | Navidad 10% arriba del mejor ritmo reciente, hasta el 22-dic; Victoria vuelve al nivel de octubre |

- Resultado = GMV neto × margen neto de noviembre (24.2% sobre el GMV neto de cancelaciones).
- Texto obligatorio: "Illustrative. Christmas demand stops after the last shipping day; January returns to Victoria-only sales unless we plan the next season."
- **Plan financiero:** el Victoria financial plan de Ángel está localizado, pero dirección no decidió si comparar contra el presupuesto original, porque la ejecución cambió (se agregó Navidad). Deja la línea `[PENDIENTE: comparación contra Financial Plan — confirmar con Ángel]`. **No inventes cifras del plan.**

---

### BLOQUE B — Desglose operativo (diapositivas 6–18)

#### 6. Ventas diarias y semanales — "Steady $2.7K a Day, With Peaks on Promotion Days" · `ACTUAL DATA`
Hoja: `S08 Ventas diarias`.
- Gráfica de líneas con `gmv_api` por día (opcional: dos series, `gmv_victoria_api` y `gmv_xmas_api`).
- Barras por semana (tabla "GMV por semana"): semana del 2-nov $17.2K · 9-nov $18.9K · 16-nov $19.4K · 23-nov $17.2K. La semana del 26-oct solo incluye el 1-nov y la del 30-nov solo el 30-nov.
- Días pico (tabla "Top 5"): 17-nov con 144 órdenes ($5.1K), 28-nov (Black Friday) con 138 ($4.0K), 1-nov con 99 ($5.8K).
- Nota: 141 órdenes canceladas (8.2%); ver la diapositiva 18.

#### 7. Embudo de la tienda — "3x More Reach, Better Conversion" · `ACTUAL DATA`
Hoja: `S12 Embudo superior`.
- KPIs: impresiones **3.62M** (120.6K al día, **3.0x** octubre), page views 116.3K, visitantes 85.1K, **click-to-order 1.48%** (octubre 1.17%), conversión de visitantes 1.97%.
- El 85% de las impresiones vienen de videos y LIVE de creadores (tabla "Impresiones / visitas / GMV por canal").

#### 8. Cuenta propia @creativehomeandkitchen — "Our Account Grew to 2,279 Followers" · `ACTUAL DATA`
Hoja: `Cuenta propia (Studio)`.
- Seguidores: 415 → **2,279** (+1,864 en el mes). Vistas de video 180.4K (6.0K al día), visitas al perfil 815.
- Videos del mes con más vistas (tabla "Videos del mes"): Santa con sombrero de paja (6.2K vistas), piñata y serape (5.0K), Abuela (4.3K).
- Audiencia: 74% mujeres, 86% EE. UU. Para las mejores horas usa la tabla "Seguidores activos por hora".
- Nota: @creativehomeandkitchen es la cuenta oficial vinculada a la tienda.

#### 9. Creadores: quién vende — "Creators Drove 77% of Sales" · `ACTUAL DATA`
Hojas: `S02 Resumen`, `S06 Target vs Open` y `S04 Contenido`.
- GMV atribuido a creadores: **$61.7K = 77% del GMV** (octubre 49%). 72 creadores con venta y 1,322 órdenes de afiliado.
- **Open Collaboration $36.7K (59%)**; Target $11.9K (19%); tasa de 8.7% (6 creadores) $9.7K (16%); Shop Ads $3.7K (6%).
- Top creadores (tabla "Creadores con venta"): josue202626 ($16.8K, 376 órdenes), liz.tiktokshop24 ($11.5K), lunexisshop ($4.3K), xenia.broad ($4.3K), that_si_girl ($3.3K).
- Concentración: el top 5 hace el 71% del GMV de creadores (riesgo de dependencia; ver la diapositiva 19).

#### 10. Contenido — "Fewer Creators Posted More, and 9 in 10 Sold" · `ACTUAL DATA`
Hoja: `S04 Contenido`.
- 36 creadores publicaron 122 videos (octubre: 76 creadores, 122 videos). Promedio de 3.4 videos por creador; 4 creadores con 10 o más.
- **Hit rate 88.9%** (creadores que publicaron y vendieron / creadores que publicaron); octubre 43%.
- El top 4 de creadores hizo el 56% de los videos (octubre 24%). LIVE: 281 sesiones de 65 creadores; emilymago1 hizo el 20%.
- Histograma: tabla "Distribución de videos por creador".

#### 11. Campañas Target y filtros — "10 New Campaigns, One Per Product Audience" · `ACTUAL DATA`
Hoja: `S05 Campañas`.
- Tabla de las campañas creadas en noviembre (EXP019–EXP028) con invitados, aceptados y %.
- Totales: 371 invitaciones y **23 aceptaciones (6.2%)**, contra 16.3% en octubre. Las campañas del 20 al 25-nov (ABUELA, CASCA) aún no maduran.
- Columna "How creators were chosen": usa la tabla "Filtros de búsqueda de afiliados por producto" (Burrito, prensa 8"/10" HD, Brasil, Soccer, Camo, Abuela, Cascanueces).
- Mejores resultados: EXP019 prensa 8" (20%) y EXP021 Burrito (16%; el 14% pidió muestra).

#### 12. Muestras — "53 Samples at $17.39 Each" · `REAL + ESTIMATED`
Hojas: `S13 Muestras` y `S03 Embudo creadores`.
- 53 muestras (octubre 141) para 51 creadores. Costo real total **$921**: $17.39 por muestra (producto $7.32, envío $10.07; el envío es el 58% del costo).
- Estatus: 21 completadas, 22 enviadas, 9 pendientes de contenido. De las muestras con 14 días o más, el 70.4% ya publicó.
- Los creadores con muestra hicieron el 12% del GMV de creadores (octubre 45%): las ventas de noviembre vinieron sobre todo de Open Collaboration, sin muestra.

#### 13. Anuncios: inversión y retorno — "42% Less Ad Spend, 2.6x the Ad Revenue" · `ACTUAL DATA`
Hoja: `S10-S11 Ads`.
- KPIs: gasto **$3,606** (octubre $6,251), ingresos atribuidos **$45.2K**, **ROAS 12.5x** (octubre 2.8x), **$3.17 por orden** (octubre $14.64), 1,139 órdenes vía anuncios.
- Gráfica combinada por día: gasto vs ingresos (tabla "Gasto vs ingresos por día").
- Campañas (tabla "Campañas de producto"): BF26 Santas 18" ($1,266, ROAS 1.6x), BF26 Xmas Stock Push ($938, 2.3x), XMAS8220 Recovery ($382, 14.0x), BF26 Rest of Catalog ($379 con $28.4K atribuidos).
- **Aclaración obligatoria:** el ROAS de 12.5x es atribución de TikTok; GMV Max se acredita ventas que también hicieron los creadores. Úsalo como tendencia, no como utilidad (la utilidad está en la diapositiva 3).
- Resultado neto por orden de anuncio = contribución por orden ($17.06, hoja `S15 Unit economics`) − $3.17 = **+$13.89**.

#### 14. Creativos de anuncios — "Affiliate Videos Took 90% of Spend" · `ACTUAL DATA`
Hoja: `S11b Ads creativos` (ventana del 1-oct al 30-nov: Ads Manager no separa por mes).
- Videos de afiliados: 90% del gasto, ROAS 5.3x. Cuenta oficial: 9% del gasto, ROAS 11.3x.
- El top 3 de videos se llevó el 30% del gasto y el top 10 el 55%.
- Vista a 6 segundos 13.6%, CTR 5.4%, conversión 2.6%.
- Tabla "Top 30 videos por gasto": muestra los 5 primeros (creador, producto, gasto, ingresos y ROAS).

#### 15. Origen de las órdenes — "One in Three Orders Came Without Ads" · `ACTUAL DATA`
Hoja: `S09 Origen ordenes`.
- 1,139 de 1,723 órdenes vía GMV Max (66%); **584 sin anuncios (34%) = 19.5 al día** (octubre 8.9; septiembre 1.3).
- El 77% de las órdenes tiene un creador asociado.
- Nota: TikTok puede atribuir una misma orden a un creador y a un anuncio.

#### 16. Economía por orden — "Each Order Leaves $17 Before Ads" · `REAL + ESTIMATED`
Hoja: `S15 Unit economics` (745 órdenes liquidadas con costo real).

| Por orden | Total | Navidad | Victoria |
|---|---|---|---|
| Ventas después del descuento | $53.05 | $55.66 | $27.14 |
| Fees de TikTok | −$5.34 | −$5.62 | −$2.47 |
| Comisiones de afiliados | −$5.34 | −$5.60 | −$2.76 |
| Envío | −$13.47 | −$13.94 | −$8.74 |
| COGS | −$11.85 | −$12.08 | −$9.52 |
| **Contribución antes de anuncios** | **$17.06 (32%)** | **$18.41** | **$3.64** |

- Advertencia: el COGS de Navidad no incluye el Burrito Sabanero (no tiene costo cargado), así que la contribución real será menor.
- Referencia del plan (mes 12): $8.04 por orden (25%).

#### 17. Envíos — "USPS Is Cheaper and Faster; Amazon MCF Needs a Cost Check" · `REAL + ESTIMATED`
Hoja: `S14 Envios`.
- Por carrier (clientes; tabla "Todas las órdenes no canceladas por carrier y tipo"):
  - **USPS:** 561 órdenes, $10.14 por etiqueta, 2.8 días de tránsito, 59% en 3 días o menos.
  - **UPS:** 619 órdenes, **$18.66** por etiqueta, 4.9 días, 25% en 3 días o menos.
  - **Amazon MCF:** 383 órdenes, 2.0 días, 79% en 3 días o menos. Su costo no está en los datos (en el P&L va estimado).
- FBT: se envió un lote de prueba a Fulfilled by TikTok (bodega $440 en noviembre). `[PENDIENTE: cantidad enviada a FBT — confirmar con Pablo]`.
- Cargos de Redo del mes: tabla "Cargos de Redo del periodo por tipo".

#### 18. Liquidación, pagos y salud de la plataforma — "Score 4.2 and Express Payouts Unlocked" · `ACTUAL DATA`
Hojas: `Liquidacion real (Income)` y `S20-S21 Plataforma`, más las capturas.
- **Shop Performance Score 4.2/5** (mejor que el 77% de los pares): Product satisfaction 4.4, Logistics 4.0, **Customer service 3.3** (el más bajo).
- **Payout:** se cumplen los criterios de Express (1 día: 1,014 órdenes enviadas ≥ 500 y score ≥ 4.0), pero los settlements revisados siguen tardando unos 5 días. Mantener el score en 4.0 o más es requisito.
- **Rankings del 1 al 30-nov** (capturas): Home Supplies #519 (▼58), Toys & Hobbies #1,318 (▲20), Kitchenware #2,426 (▼125). Top 5,000 en las tres.
- **Salud de la cuenta 178/1000** ("Needs attention"; base 200): 4 violaciones por cancelaciones = 22 puntos. **Creator health 162/1000:** 5 violaciones por "inconsistent product promotion".
- Liquidaciones del mes: 47 statements por $55.0K, $55.3K pagables, 14 pendientes al 30-nov.
- Devoluciones y cancelaciones: 290 casos y $16.6K reembolsados. La causa #1 es **"Out of stock" (122 casos, $7.9K)** y la #2 "Unable to fulfill" (38 casos, $3.0K).
- Capturas: `4.2 Shop Performance Score.png`, `519 Home Supplies Ranking.png`, `178 Account Health Rating….png`, `162 Creator Health Rating….png`, `Payouts Level Speeds.png`.

---

### BLOQUE C — Mejora y próximos pasos (diapositivas 19–21)

#### 19. Dónde mejoramos — "Five Levers for December"
Formato: 5 bloques, cada uno con **qué hacemos · el dato que lo justifica · resultado esperado**. Tono constructivo.

1. **Inventory before promotion.** 122 cancellations for "out of stock" ($7.9K refunded) and 4 account violations (22 points; account health at 178). Daily stock counts, a manual check before each campaign and a daily stand-up (already started). Goal: account health back to 200 and fewer than 3% of orders cancelled.
2. **Lower cost per shipped order.** UPS costs $18.66 per label against $10.14 for USPS, and is slower (4.9 vs 2.8 days). Move UPS volume to USPS where the weight allows, and confirm the real Amazon MCF cost. Goal: an average label close to $10 on orders that fit USPS.
3. **Protect the 4.0 score and express payouts.** Customer service is 3.3/5, the weakest part of the score. Faster replies and after-sales handling. Goal: keep the score at 4.0 or more and confirm the 1-day payout with TikTok (settlements still take about 5 days).
4. **Creator compliance and a broader base.** 5 creator violations for inconsistent product promotion, and 5 creators drive 71% of creator sales. Brief creators on approved claims, and activate the new audience campaigns (Abuela, Cascanueces, Soccer). Goal: no new violations and no single creator above 25% of creator GMV.
5. **A plan for Victoria after Christmas.** Victoria fell to $1.8K with no ads or campaigns of its own. Restart the 8" press campaign (EXP019 was accepted at 20%) and load the Burrito Sabanero landed cost so the margin is exact. Goal: Victoria back to its October level (about $8K a month) in January.

#### 20. Próximos pasos con fecha — "What We Do Before Christmas"
Lista numerada de 4–5 acciones tomadas de la diapositiva 19, con responsable y fecha. Fechas sugeridas: antes del 5-dic (conteo de inventario y regla de stock), antes del 10-dic (prueba de pasar UPS a USPS), 18–20-dic (fin de los anuncios de Navidad según el corte de envíos), primera semana de enero (relanzamiento de Victoria). `[PENDIENTE: responsables — confirmar con Pablo]`.

#### 21. Reportes y herramientas internas — "Reporting Is Now Automated" (opcional)
- El Sellerboard de TikTok ya está desplegado y extrae el Excel mensual con estos datos (este reporte salió de ahí). El asistente sigue en preparación; la generación automática de presentaciones es una posibilidad.
- El proyecto de inventario está en pausa hasta fin de año.

### Apéndice (opcional)
- **A1. Cobertura de datos:** el 64% de las órdenes de noviembre ya estaba liquidado al 30-nov (hoja `Liquidacion real (Income)`, tabla "Cobertura"); 835 órdenes con envío estimado; 641 unidades sin COGS (618 son Burrito Sabanero).
- **A2. Acumulado desde agosto:** hoja `S17-S18 Acumulado`.
- **A3. Pendientes:** herramientas y flat fee (contabilidad), comparación con el Financial Plan (Ángel), cantidad enviada a FBT y costo landed del Burrito Sabanero.

---

## 5. Mapa de hojas del Excel → diapositivas

| Hoja | Diapositivas |
|---|---|
| `P&L Ejecutivo` | 2, 3, 4, 5 |
| `S02 Resumen` | 2, 9 |
| `Mezcla productos` | 4 |
| `S08 Ventas diarias` | 6 |
| `S12 Embudo superior` | 7 |
| `Cuenta propia (Studio)` | 8 |
| `S06 Target vs Open`, `S04 Contenido` | 9, 10 |
| `S05 Campañas`, `S03 Embudo creadores`, `S13 Muestras` | 11, 12 |
| `S10-S11 Ads`, `S11b Ads creativos` | 13, 14 |
| `S09 Origen ordenes` | 15 |
| `S15 Unit economics` | 16 |
| `S14 Envios` | 17 |
| `Liquidacion real (Income)`, `S20-S21 Plataforma`, `S16 Gasto` | 18 y apéndice |
| `S17-S18 Acumulado` | apéndice |

## 6. Checklist antes de entregar

- [ ] Las diapositivas 2 a 5 responden: ¿cuánto vendimos?, ¿cuánto quedó? y ¿qué esperamos en diciembre?
- [ ] El resultado neto dice siempre "before tools and flat fees" y la parte estimada está señalada.
- [ ] El ROAS de 12.5x lleva la aclaración de atribución.
- [ ] La sección de mejora usa lenguaje constructivo y cada punto tiene dato, acción y meta.
- [ ] No aparecen Kalodata ni Amazon Brand Analytics.
- [ ] Todos los `[PENDIENTE: …]` quedan visibles para que Pablo los complete.
- [ ] Las cifras coinciden entre diapositivas (GMV $80.1K, 1,723 órdenes, neto $17.3K).
