/** Inglés de Alertas, Asistente, Dashboard (títulos de gráficas), Conciliación y Análisis visual (textos restantes). */
const alerts: Record<string, string> = {
  // ---- Alertas
  Crítica: 'Critical',
  Atención: 'Attention',
  Aviso: 'Notice',
  Correcta: 'Successful',
  'Con avisos': 'With warnings',
  'En curso': 'In progress',
  'Todo en orden: no hay alertas con este filtro.': 'All good: there are no alerts with this filter.',
  'Sincronización automática': 'Automatic sync',
  'Apagada. Actívala con CHK_AUTO_SYNC=true en el .env del backend y reinícialo.': 'Off. Enable it with CHK_AUTO_SYNC=true in the backend .env and restart it.',
  'Última ejecución': 'Last run',
  Próxima: 'Next',
  'Sin credenciales': 'No credentials',
  Automática: 'Automatic',
  'Las alertas se calculan en el momento con los datos sincronizados. Los umbrales (pérdida desde 3 unidades, devoluciones desde 20 %, menos de 14 días de inventario) y las metas de desempeño son de referencia.':
    'Alerts are calculated on the spot from synced data. The thresholds (loss from 3 units, returns from 20%, less than 14 days of inventory) and the performance targets are for reference.',

  // ---- Asistente
  '¿Por qué cambió la utilidad?': 'Why did profit change?',
  'Periodo a comparar': 'Period to compare',
  '{{start}} a {{end}} contra {{start2}} a {{end2}}. Cálculo automático con tus datos, sin IA.': '{{start}} to {{end}} versus {{start2}} to {{end2}}. Automatic calculation from your data, no AI.',
  'Utilidad previa': 'Previous profit',
  'Efecto de cada componente en la utilidad': 'Effect of each component on profit',
  'Productos que más explican el cambio': 'Products that explain the change most',
  'Volumen: cambio en unidades vendidas a la utilidad unitaria previa. Tasa: cambio en la utilidad por unidad de lo que se vendió ahora.':
    'Volume: change in units sold at the previous unit profit. Rate: change in profit per unit of what was sold now.',
  'Por canal': 'By channel',
  'Pregúntale al asistente': 'Ask the assistant',
  'Datos de los últimos': 'Data from the last',
  'El asistente con IA está apagado.': 'The AI assistant is off.',
  'Para activarlo, agrega ANTHROPIC_API_KEY (o CHK_AI_API_KEY) en backend/.env y reinicia el backend. Mientras tanto, la explicación de arriba y el informe automático siguen funcionando sin enviar nada fuera.':
    'To enable it, add ANTHROPIC_API_KEY (or CHK_AI_API_KEY) in backend/.env and restart the backend. Meanwhile, the explanation above and the automatic report keep working without sending anything outside.',
  'Escribe tu pregunta sobre ventas, utilidad, inventario o caja…': 'Type your question about sales, profit, inventory or cash…',
  'Pregunta para el asistente': 'Question for the assistant',
  Preguntar: 'Ask',
  'Tú: {{question}}': 'You: {{question}}',
  'Pensando…': 'Thinking…',
  'Tus cifras (ventas, costos, SKU) se envían a Anthropic para responder; no se envían datos de clientes.': 'Your figures (sales, costs, SKUs) are sent to Anthropic to answer; no customer data is sent.',
  'Las respuestas pueden contener errores: verifica las cifras importantes.': 'Answers may contain errors: verify important figures.',
  'Informe semanal': 'Weekly report',
  'Generar informe semanal': 'Generate weekly report',
  'Redacta con IA un resumen de la semana. Tus cifras (sin datos de clientes) se envían a Anthropic.': 'Writes an AI summary of the week. Your figures (without customer data) are sent to Anthropic.',
  'Sin clave de IA se genera un informe automático con reglas, sin enviar nada fuera.': 'Without an AI key, an automatic rules-based report is generated, sending nothing outside.',
  'Informe automático, sin IA.': 'Automatic report, no AI.',
  'La explicación de la utilidad es un cálculo de tus datos; las preguntas y el informe narrado usan IA.': 'The profit explanation is a calculation from your data; the questions and the narrated report use AI.',

  // ---- Dashboard
  'Evolución {{v}} — {{description}}': 'Trend ({{v}}) — {{description}}',
  'De ventas a utilidad neta — {{description}}': 'From sales to net profit — {{description}}',
  '{{v}} · toca una barra para ver el detalle por canal': '{{v}} · tap a bar to see the breakdown by channel',
  'Sin ventas en el período': 'No sales in the period',
  'Producto × mes — {{description}}': 'Product × month — {{description}}',
  'Utilidad neta por canal ({{v}}) — {{description}}': 'Net profit by channel ({{v}}) — {{description}}',

  // ---- Conciliación / Análisis visual
  'Revisa la cuenta bancaria en el panel de cada plataforma.': 'Check the bank account in each platform’s panel.',
  'Cumplimiento y proyección al cierre · faltan {{v}} días': 'Attainment and projection at close · {{v}} days left',
}

export default alerts
