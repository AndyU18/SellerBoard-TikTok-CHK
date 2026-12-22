// Seguimiento del pronóstico contra lo vendido: veredicto, exactitud, gráficos, alertas de desvío y tabla por SKU.
// Importado por pages/SeasonForecast.tsx. Solo lee la respuesta de GET /api/season-forecast/tracking (TrackingResponse).
import { Callout, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisNumber, ChartCard, COLOR } from '@/components/charts/kit'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import type { ReorderAdvice, TrackingAlert, TrackingResponse, TrackingRow, TrackingStatus, TrackingVerdict } from '@/lib/seasonForecast'
import { dl, t } from '@/i18n'

const TOP = 10
const pct0 = (v: number) => `${(v * 100).toFixed(0)} %`
const signedPct = (v: number | null) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const signedCount = (v: number) => `${v > 0 ? '+' : ''}${count(v)}`
const longDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const monthNames = () => [t('Ene'), t('Feb'), t('Mar'), t('Abr'), t('May'), t('Jun'), t('Jul'), t('Ago'), t('Sep'), t('Oct'), t('Nov'), t('Dic')]

const STATUS_STYLE: Record<TrackingStatus, string> = {
  below: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  within: 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300',
  above: 'bg-sky-100 dark:bg-sky-950 text-sky-800 dark:text-sky-300',
  unforecast: 'bg-violet-100 dark:bg-violet-950 text-violet-800 dark:text-violet-300',
}
const statusLabel = (s: TrackingStatus) =>
  s === 'below' ? t('Por debajo del rango') : s === 'within' ? t('Dentro del rango') : s === 'above' ? t('Por encima del rango') : t('Sin pronóstico')

const verdictTitle = (v: TrackingVerdict) =>
  v === 'accurate' ? t('El pronóstico va acertado') : v === 'fair' ? t('El pronóstico va aceptable') : v === 'off' ? t('El pronóstico va desviado') : t('Sin pronóstico para comparar')
const verdictTone = (v: TrackingVerdict) => (v === 'accurate' ? 'info' : v === 'fair' ? 'warning' : v === 'off' ? 'danger' : 'info')

const alertText = (a: TrackingAlert) =>
  a.kind === 'above' ? t('Vende más de lo pronosticado') : a.kind === 'below' ? t('Vende menos de lo pronosticado') : t('Vende sin tener pronóstico')

function Kpi({ title, value, hint, tone = 'plain' }: { title: string; value: string; hint?: string; tone?: 'good' | 'bad' | 'plain' }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

function AlertList({ alerts }: { alerts: TrackingAlert[] }) {
  if (alerts.length === 0) return <Hint>{t('Ningún producto se desvía del pronóstico más de lo normal.')}</Hint>
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">{t('Alertas de desvío')}</h3>
      <ul className="grid gap-2 lg:grid-cols-2">
        {alerts.map((a) => (
          <li key={a.sku}>
            <Callout tone={a.severity}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className="font-mono text-xs font-semibold">{a.sku}</span>
                <span className="font-semibold">{alertText(a)}</span>
              </div>
              {a.name && <div className="max-w-full truncate text-xs opacity-80" title={a.name}>{a.name}</div>}
              <div className="mt-1 text-xs">
                {t('Vendió {{actual}} u. y se esperaban {{expected}} ({{gap}} u., {{dev}}).', {
                  actual: count(a.actual),
                  expected: count(Math.round(a.expected)),
                  gap: signedCount(Math.round(a.gap)),
                  dev: signedPct(a.deviation),
                })}
              </div>
            </Callout>
          </li>
        ))}
      </ul>
    </div>
  )
}

function ReorderPanel({ r }: { r: ReorderAdvice }) {
  if (r.status === 'inactive') return null
  const rows = r.rows.filter((x) => x.suggest > 0)
  const hot = (r.pace ?? 1) > 1
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">{t('Reajuste durante la temporada')}</h3>
      {r.status === 'on_track' && <Hint>{t('El ritmo va dentro de ±{{pct}} del pronóstico: no hace falta reponer.', { pct: pct0(r.trigger ?? 0.15) })}</Hint>}
      {r.status === 'triggered' && (
        <Callout tone={r.too_late ? 'danger' : 'warning'}>
          <div className="space-y-1">
            <p>
              {hot
                ? t('Vas {{pct}} por encima del pronóstico: lo que falta de la temporada se venderá más rápido de lo planeado.', { pct: pct0((r.pace ?? 1) - 1) })
                : t('Vas {{pct}} por debajo del pronóstico: no repongas de más y revisa lo que ya está pedido.', { pct: pct0(1 - (r.pace ?? 1)) })}
            </p>
            {r.too_late ? (
              <p className="font-semibold">{t('Con {{days}} días de entrega un pedido de hoy llegaría el {{date}}, cuando la temporada ya terminó.', { days: r.lead_days ?? 0, date: longDay(r.arrives ?? '') })}</p>
            ) : (
              <p>
                {t('Un pedido hoy llegaría el {{date}} y todavía cubre {{pct}} de la demanda que falta.', { date: longDay(r.arrives ?? ''), pct: pct0(r.share_after_arrival ?? 0) })}
                {(r.total_suggest ?? 0) > 0 && ' ' + t('Reposición sugerida: {{units}} u. por {{cash}}.', { units: count(r.total_suggest ?? 0), cash: money(r.total_cash ?? 0) })}
              </p>
            )}
          </div>
        </Callout>
      )}
      {r.status === 'triggered' && !r.too_late && rows.length > 0 && (
        <Card>
          <CardContent className="overflow-x-auto pt-4">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>SKU</TableHead>
                  <TableHead className="text-right">{t('Ritmo')}</TableHead>
                  <TableHead className="text-right">{t('Demanda que falta')}</TableHead>
                  <TableHead className="text-right">{t('Disponible')}</TableHead>
                  <TableHead className="text-right">{t('Reponer')}</TableHead>
                  <TableHead className="text-right">{t('Efectivo')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((x) => (
                  <TableRow key={x.sku}>
                    <TableCell>
                      <div className="font-mono text-xs">{x.sku}</div>
                      {x.name && <div className="text-muted-foreground max-w-56 truncate text-xs" title={x.name}>{x.name}</div>}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(x.pace)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(Math.round(x.remaining_projected))}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(x.available)}</TableCell>
                    <TableCell className="text-right font-semibold tabular-nums">{count(x.suggest)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{x.no_cost ? <span className="text-amber-700 dark:text-amber-300">{t('Sin costo')}</span> : money(x.cash)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      <Hint>{t('El ritmo de cada SKU se mezcla con el global para que pocas ventas no disparen cifras absurdas. Solo cuenta la demanda posterior a la llegada del pedido; lo que hay en bodega cubre primero lo que se venda antes. Es una guía, no una orden de compra.')}</Hint>
    </div>
  )
}

function SkuTable({ rows }: { rows: TrackingRow[] }) {
  return (
    <Card>
      <CardContent className="overflow-x-auto pt-4">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>SKU</TableHead>
              <TableHead className="text-right">{t('Real')}</TableHead>
              <TableHead className="text-right">{t('Esperado a la fecha')}</TableHead>
              <TableHead className="text-right">{t('Rango esperado')}</TableHead>
              <TableHead className="text-right">{t('Diferencia')}</TableHead>
              <TableHead className="text-right">{t('Desvío')}</TableHead>
              <TableHead>{t('Estado')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.sku}>
                <TableCell>
                  <div className="font-mono text-xs">{r.sku}</div>
                  {r.name && <div className="text-muted-foreground max-w-56 truncate text-xs" title={r.name}>{r.name}</div>}
                </TableCell>
                <TableCell className="text-right tabular-nums">{count(r.actual)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(Math.round(r.expected.base))}</TableCell>
                <TableCell className="text-muted-foreground text-right text-xs whitespace-nowrap tabular-nums">
                  {count(Math.round(r.expected.low))} – {count(Math.round(r.expected.high))}
                </TableCell>
                <TableCell className="text-right tabular-nums">{signedCount(Math.round(r.gap))}</TableCell>
                <TableCell className="text-right tabular-nums">{signedPct(r.deviation)}</TableCell>
                <TableCell>
                  <span className={`rounded-full px-2 py-0.5 text-xs whitespace-nowrap ${STATUS_STYLE[r.status]}`}>{statusLabel(r.status)}</span>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

export function ForecastTracking({ d, loading }: { d: TrackingResponse | null; loading: boolean }) {
  const title = <h2 className="text-lg font-semibold">{t('Seguimiento contra lo real')}{d ? ` ${d.target_year}` : ''}</h2>
  if (!d) return <div className="space-y-3">{title}<Hint>{loading ? t('Cargando…') : t('No se pudo cargar el seguimiento.')}</Hint></div>
  if (d.status === 'not_started') {
    return <div className="space-y-3">{title}<Hint>{t('La temporada {{year}} empieza el {{date}}: el seguimiento arranca con las primeras ventas.', { year: d.target_year, date: longDay(d.season_start) })}</Hint></div>
  }
  if (d.status === 'no_history' || !d.summary || !d.accuracy || !d.monthly || !d.rows || !d.alerts || !d.as_of) {
    return <div className="space-y-3">{title}<Hint>{t('Todavía no hay historial de años anteriores para pronosticar esta temporada.')}</Hint></div>
  }

  const { summary: s, accuracy: acc } = d
  const names = monthNames()
  const monthly = d.monthly.map((m) => ({ label: names[m.month - 1], forecast: m.forecast.base, expected: Math.round(m.expected_to_date), actual: m.actual }))
  const top = [...d.rows].sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap)).slice(0, TOP)
  const skuData = top.map((r) => ({ label: r.sku, expected: Math.round(r.expected.base), actual: r.actual }))
  const paceTone = s.pace == null ? 'plain' : Math.abs(s.pace - 1) <= 0.1 ? 'good' : 'bad'
  const projectedGap = s.projected_total != null && s.season_forecast.base > 0 ? s.projected_total / s.season_forecast.base - 1 : null

  return (
    <div className="space-y-4">
      {title}
      <Callout tone={verdictTone(s.verdict)}>
        <div className="space-y-1">
          <div className="text-base font-semibold">{verdictTitle(s.verdict)}</div>
          <p>
            {t('Al {{date}} se vendieron {{actual}} u. contra {{expected}} esperadas.', { date: longDay(d.as_of), actual: count(s.actual), expected: count(Math.round(s.expected.base)) })}
            {s.pace != null && ' ' + (s.direction === 'above' ? t('Va {{pct}} por encima del pronóstico.', { pct: pct0(s.pace - 1) }) : t('Va {{pct}} por debajo del pronóstico.', { pct: pct0(1 - s.pace) }))}
            {!d.complete && s.projected_total != null && ' ' + t('Al ritmo actual la temporada cerraría en {{units}} u. frente a {{forecast}} pronosticadas.', { units: count(Math.round(s.projected_total)), forecast: count(s.season_forecast.base) })}
          </p>
        </div>
      </Callout>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Vendido a la fecha')} value={count(s.actual)} hint={t('{{count}} SKU comparados', { count: count(acc.skus) })} />
        <Kpi title={t('Esperado a la fecha')} value={count(Math.round(s.expected.base))} hint={d.share_elapsed ? t('{{pct}} de la temporada ya pasó', { pct: pct0(d.share_elapsed.base) }) : undefined} />
        <Kpi title={t('Ritmo contra lo esperado')} value={s.pace == null ? '—' : pct0(s.pace)} tone={paceTone} hint={projectedGap == null ? undefined : t('cierre proyectado {{pct}} vs pronóstico', { pct: signedPct(projectedGap) })} />
        <Kpi title={t('Error del pronóstico')} value={acc.wape == null ? '—' : pct0(acc.wape)} hint={t('Sesgo {{pct}}', { pct: signedPct(acc.bias) })} />
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Kpi title={t('Dentro del rango')} value={count(acc.within_band)} tone="good" />
        <Kpi title={t('Por encima del rango')} value={count(acc.above)} />
        <Kpi title={t('Por debajo del rango')} value={count(acc.below)} />
        <Kpi title={t('Sin pronóstico')} value={count(acc.unforecast)} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Pronóstico, esperado a la fecha y real por mes')}
          subtitle={t('Gris: lo pronosticado para todo el mes. Azul: lo que ya debería haberse vendido. Verde: lo vendido.')}
          filename="seguimiento-mensual"
          csv={monthly.map((m) => ({ mes: m.label, pronostico: m.forecast, esperado_a_la_fecha: m.expected, real: m.actual }))}
        >
          <ComboChart
            data={monthly}
            xKey="label"
            height={260}
            leftFormat={axisNumber}
            series={[
              { key: 'forecast', label: t('Pronóstico del mes'), type: 'bar', color: COLOR.neutral, format: count },
              { key: 'expected', label: t('Esperado a la fecha'), type: 'bar', color: COLOR.blue, format: count },
              { key: 'actual', label: t('Real'), type: 'bar', color: COLOR.good, format: count },
            ]}
          />
        </ChartCard>
        <ChartCard
          title={t('Los {{n}} SKU que más se desvían', { n: top.length })}
          subtitle={t('Azul: esperado a la fecha. Verde: lo vendido.')}
          filename="seguimiento-sku"
          csv={top.map((r) => ({ sku: r.sku, esperado: Math.round(r.expected.base), real: r.actual, diferencia: Math.round(r.gap) }))}
        >
          <ComboChart
            data={skuData}
            xKey="label"
            height={260}
            leftFormat={axisNumber}
            series={[
              { key: 'expected', label: t('Esperado a la fecha'), type: 'bar', color: COLOR.blue, format: count },
              { key: 'actual', label: t('Real'), type: 'bar', color: COLOR.good, format: count },
            ]}
          />
        </ChartCard>
      </div>

      {d.reorder && <ReorderPanel r={d.reorder} />}
      <AlertList alerts={d.alerts} />
      <SkuTable rows={d.rows} />
      <Hint>
        {t('Cómo se compara: el pronóstico se vuelve a armar solo con los años anteriores a {{year}}; lo esperado a la fecha reparte la demanda de la temporada según la forma mensual y prorratea el mes en curso por días, así que cerca de un pico (Black Friday) es una aproximación. Hay alerta cuando un producto se desvía al menos 25 % y 15 u. del escenario base.', { year: d.target_year })}
      </Hint>
    </div>
  )
}
