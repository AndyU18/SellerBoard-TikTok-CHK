// Pronóstico por semana y por canal contra lo vendido, con mapa de calor SKU x semana. Importado por pages/SeasonForecast.tsx.
// API: GET /api/season-forecast/weekly (backend: season_weekly.py). Solo lectura.
import { Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisNumber, ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import type { WeeklyResponse, WeeklySku } from '@/lib/seasonForecast'
import { dl, t } from '@/i18n'

type Ok = Extract<WeeklyResponse, { status: 'ok' }>

const NEUTRAL_BAND = 0.1 // dentro de ±10 % del esperado se considera "en línea"
const MIN_EXPECTED = 3 // con menos unidades esperadas a la fecha, el porcentaje no dice nada

const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const signedPct = (r: number) => `${r - 1 > 0 ? '+' : r - 1 < 0 ? '−' : ''}${Math.abs((r - 1) * 100).toFixed(0)} %`
const pct0 = (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)

/** Rojo si se vendió menos de lo esperado, azul si más; la intensidad crece con el desvío (con transparencia: sirve en claro y oscuro). */
function heatColor(ratio: number): string {
  const dev = Math.max(-1, Math.min(1, ratio - 1))
  if (Math.abs(dev) <= NEUTRAL_BAND) return 'rgba(148, 163, 184, 0.18)'
  const alpha = Math.min(0.85, 0.2 + 0.65 * Math.abs(dev))
  return dev < 0 ? `rgba(239, 68, 68, ${alpha})` : `rgba(59, 130, 246, ${alpha})`
}

function Legend({ color, label, border }: { color: string; label: string; border?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span className={`inline-block size-3 rounded-sm ${border ? 'border border-dashed' : ''}`} style={{ background: color }} />
      {label}
    </span>
  )
}

function Cell({ sku, i, first, last, covered }: { sku: WeeklySku; i: number; first: string; last: string; covered: number }) {
  const actual = sku.actual[i]
  const expected = sku.expected_to_date[i]
  const range = `${shortDay(first)} – ${shortDay(last)}`
  if (actual == null) {
    return (
      <div
        className="rounded-sm border border-dashed"
        title={t('{{sku}} · {{range}}: esperado {{exp}} u. (aún no pasa)', { sku: sku.sku, range, exp: count(Math.round(sku.expected[i])) })}
      />
    )
  }
  const ratio = expected >= MIN_EXPECTED ? actual / expected : null
  const text = ratio == null ? (actual > 0 ? `${count(actual)}` : '') : signedPct(ratio)
  const detail = t('{{sku}} · {{range}}: real {{act}} u. vs esperado {{exp}} u.{{partial}}', {
    sku: sku.sku,
    range,
    act: count(actual),
    exp: count(Math.round(expected)),
    partial: covered < 7 ? ` (${t('{{n}} días', { n: covered })})` : '',
  })
  return (
    <div
      role="img"
      aria-label={detail}
      title={detail}
      className="flex h-6 items-center justify-center rounded-sm text-[10px] tabular-nums"
      style={{ background: ratio == null ? 'rgba(148, 163, 184, 0.1)' : heatColor(ratio) }}
    >
      {text}
    </div>
  )
}

function WeekHeat({ d }: { d: Ok }) {
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <div className="grid min-w-2xl gap-0.5" style={{ gridTemplateColumns: `7rem repeat(${d.weeks.length}, minmax(0, 1fr))` }}>
          <div />
          {d.weeks.map((w) => (
            <div key={w.start} className="text-muted-foreground text-center text-[10px]">
              {shortDay(w.first)}
            </div>
          ))}
          {d.skus.map((r) => (
            <div key={r.sku} className="contents">
              <div className="truncate pr-2 text-right font-mono text-[11px] leading-6" title={r.name ?? r.sku}>
                {r.sku}
              </div>
              {d.weeks.map((w, i) => (
                <Cell key={w.start} sku={r} i={i} first={w.first} last={w.last} covered={w.covered_days} />
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="text-muted-foreground flex flex-wrap items-center gap-3 text-[11px]">
        <Legend color={heatColor(0.4)} label={t('Se vendió menos de lo esperado')} />
        <Legend color={heatColor(1)} label={t('En línea (±{{pct}})', { pct: `${NEUTRAL_BAND * 100} %` })} />
        <Legend color={heatColor(1.6)} label={t('Se vendió más de lo esperado')} />
        <Legend color="transparent" border label={t('Semana que aún no pasa')} />
      </div>
    </div>
  )
}

export function ForecastWeekly({ d, loading }: { d: WeeklyResponse | null; loading: boolean }) {
  const title = <h2 className="text-lg font-semibold">{t('Por semana y por canal')}</h2>
  if (!d || d.status !== 'ok') {
    return (
      <div className="space-y-3">
        {title}
        <Hint>{loading ? t('Cargando…') : t('Hace falta historial de años anteriores para repartir el pronóstico por semana.')}</Hint>
      </div>
    )
  }
  const weeks = d.weeks.map((w) => ({
    label: shortDay(w.first),
    low: Math.round(w.expected.low),
    base: Math.round(w.expected.base),
    high: Math.round(w.expected.high),
    actual: w.actual,
  }))
  const channels = d.channels.filter((c) => c.total_expected > 0.5 || (c.total_actual ?? 0) > 0)
  const byWeek = d.weeks.map((w, i) => ({
    label: shortDay(w.first),
    ...Object.fromEntries(channels.map((c) => [c.channel, Math.round(c.expected[i])])),
  }))
  return (
    <div className="space-y-4">
      {title}
      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Pronóstico y ventas por semana')}
          subtitle={t('Barras: lo vendido hasta ayer. Línea azul: pronóstico base; las claras son el escenario bajo y el alto. La semana de un pico (Black Friday) sale por encima y las de alrededor por debajo porque el pronóstico reparte cada mes de forma pareja.')}
          filename="pronostico-semanal"
          csv={d.weeks.map((w) => ({ semana: w.start, bajo: w.expected.low, base: w.expected.base, alto: w.expected.high, real: w.actual }))}
        >
          <ComboChart
            data={weeks}
            xKey="label"
            height={280}
            leftFormat={axisNumber}
            series={[
              { key: 'actual', label: t('Vendido'), type: 'bar', color: COLOR.good, format: count },
              { key: 'high', label: t('Escenario alto'), type: 'line', color: '#93c5fd', format: count },
              { key: 'base', label: t('Pronóstico base'), type: 'line', color: COLOR.blue, format: count },
              { key: 'low', label: t('Escenario bajo'), type: 'line', color: '#bfdbfe', format: count },
            ]}
          />
        </ChartCard>
        <ChartCard
          title={t('Pronóstico por canal')}
          subtitle={t('Unidades esperadas cada semana, repartidas entre canales según lo que cada producto vendió en cada uno su último año.')}
          filename="pronostico-por-canal"
          csv={d.channels.flatMap((c) => d.weeks.map((w, i) => ({ canal: channelLabel(c.channel), semana: w.start, esperado: c.expected[i], real: c.actual[i] })))}
        >
          <ComboChart
            data={byWeek}
            xKey="label"
            height={280}
            leftFormat={axisNumber}
            series={channels.map((c) => ({ key: c.channel, label: channelLabel(c.channel), type: 'bar' as const, stack: 'canal', format: count }))}
          />
        </ChartCard>
      </div>

      <Card>
        <CardContent className="space-y-2 overflow-x-auto pt-4">
          <h3 className="text-sm font-semibold">{t('Cada canal contra lo esperado')}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead className="text-right">{t('Pronóstico de la temporada')}</TableHead>
                <TableHead className="text-right">{t('Esperado a la fecha')}</TableHead>
                <TableHead className="text-right">{t('Vendido')}</TableHead>
                <TableHead className="text-right">{t('Ritmo')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {channels.map((c) => (
                <TableRow key={c.channel}>
                  <TableCell className="font-medium">{channelLabel(c.channel)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(c.total_expected))}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(c.total_expected_to_date))}</TableCell>
                  <TableCell className="text-right tabular-nums">{c.tracked ? count(c.total_actual ?? 0) : t('Sin ventas diarias')}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(c.ratio)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-2 pt-4">
          <h3 className="text-sm font-semibold">{t('Mapa de calor: producto por semana')}</h3>
          <p className="text-muted-foreground text-xs">
            {t('Cada celda compara lo vendido en la semana con lo esperado hasta ayer. Mostrando {{n}} de {{total}} productos, los de mayor volumen.', { n: d.skus.length, total: d.skus_total })}
          </p>
          <WeekHeat d={d} />
        </CardContent>
      </Card>
      <Hint>{t('El pronóstico semanal es una aproximación: reparte cada mes de forma pareja entre sus días. Un canal sin ventas diarias en el sistema no se puede comparar y aparece sin dato en lugar de en cero.')}</Hint>
    </div>
  )
}
