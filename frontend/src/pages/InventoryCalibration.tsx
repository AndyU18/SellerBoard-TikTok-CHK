// Calibración del pronóstico: prueba de avance de la corrección del sesgo y de los rangos (¿habría acertado más si se hubiera
// corregido con lo ya conocido?), la incertidumbre sugerida por temporada y la tasa de devolución por canal. Solo lectura: no
// cambia lo que calcula el simulador. Importado por App.tsx. API: GET /api/inventory-simulator/calibration (backend:
// inventory_simulator_calibration.py).
import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Kpi } from '@/components/inventory/SimulatorPlan'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { inventorySimulator, type CalChannel, type CalFinding, type CalRefundChannel, type CalVerdict, type CalibrationResponse } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signedPct = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const times = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(2)}×`)

const VERDICT_CLASS: Record<CalVerdict, string> = {
  helps: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  hurts: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  neutral: 'bg-muted text-muted-foreground',
  too_few: 'bg-muted text-muted-foreground',
}
const verdictName = (v: CalVerdict) => (v === 'helps' ? t('Ayuda') : v === 'hurts' ? t('Empeora') : v === 'neutral' ? t('Sin efecto') : t('Pocos cortes'))
function Verdict({ v }: { v: CalVerdict }) {
  return <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${VERDICT_CLASS[v]}`}>{verdictName(v)}</span>
}

const sourceName = (s: CalRefundChannel['source']) => (s === 'real' ? t('Real') : s === 'mixed' ? t('Parte estimada') : t('Estimada'))

/** Una lectura clave como texto en el idioma activo (el servidor manda códigos y cifras). */
function findingText(f: CalFinding): { tone: 'info' | 'warning'; text: string } {
  const ch = typeof f.channel === 'string' ? channelLabel(f.channel) : ''
  switch (f.code) {
    case 'too_few':
      return { tone: 'info', text: t('Todavía hay pocos cortes para probar una corrección del pronóstico.') }
    case 'bias_helps':
      return { tone: 'info', text: t('{{ch}} a {{h}} días: corregir el sesgo con lo ya conocido habría bajado el error; conviene aplicarlo.', { ch, h: f.horizon ?? '' }) }
    case 'bias_hurts':
      return { tone: 'warning', text: t('{{ch}} a {{h}} días: corregir el sesgo con lo ya conocido habría empeorado el error; no se recomienda aplicarlo.', { ch, h: f.horizon ?? '' }) }
    case 'band_helps':
      return { tone: 'info', text: t('{{ch}} a {{h}} días: ensanchar el rango habría acercado su cobertura al 80 %.', { ch, h: f.horizon ?? '' }) }
    case 'season_hurts':
      return { tone: 'warning', text: t('De la temporada {{a}} a la {{b}}: aplicar el factor de la anterior habría empeorado el error por producto.', { a: f.from ?? '', b: f.to ?? '' }) }
    case 'season_helps':
      return { tone: 'info', text: t('De la temporada {{a}} a la {{b}}: aplicar el factor de la anterior habría bajado el error por producto.', { a: f.from ?? '', b: f.to ?? '' }) }
    case 'spread':
      return {
        tone: 'warning',
        text: t('{{high}} devuelve {{x}} veces más que {{low}}: no conviene mezclar sus tasas.', { high: channelLabel(String(f.high)), low: channelLabel(String(f.low)), x: Number(f.ratio).toFixed(1) }),
      }
    case 'estimated':
      return { tone: 'warning', text: t('Las devoluciones de {{ch}} son estimadas en {{n}} de sus ventas del último año.', { ch, n: pct0(Number(f.share)) }) }
    case 'thin':
      return { tone: 'info', text: t('{{ch}} tiene pocas ventas ({{n}}) para confiar en su tasa de devolución.', { ch, n: count(Number(f.sales)) }) }
    case 'mix_gap':
      return {
        tone: 'info',
        text: t('Con la mezcla de canales de las últimas semanas la devolución esperada es {{a}}, contra {{b}} de la temporada que usa la vista general.', { a: pct1(Number(f.mix)), b: pct1(Number(f.blended)) }),
      }
    default:
      return { tone: 'info', text: String(f.code) }
  }
}

export function InventoryCalibration() {
  const res = useAsync(() => inventorySimulator.calibration(), [])
  const d = res.data

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Calibración del pronóstico')}</h1>
      <Hint>
        {t('Prueba si corregir el sesgo y ensanchar los rangos del pronóstico habría acertado más, usando en cada corte solo lo que ya se sabía ese día. Solo recomienda lo que de verdad mejora; no cambia lo que calcula el simulador. Incluye la tasa de devolución por canal.')}
      </Hint>
      <ErrorAlert message={res.error} />
      {res.loading && !d && (
        <Card>
          <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
            <Loader2 className="size-4 animate-spin" />
            {t('Calculando… puede tardar unos segundos.')}
          </CardContent>
        </Card>
      )}
      {d && <Report d={d} />}
    </div>
  )
}

function Report({ d }: { d: CalibrationResponse }) {
  const tested = d.channels.filter((c) => c.points.length > 0)
  const [sel, setSel] = useState(0)
  const chosen: CalChannel | undefined = tested[Math.min(sel, tested.length - 1)]
  const all = [...d.findings, ...d.refunds.findings]

  return (
    <>
      {all.map((f, i) => {
        const x = findingText(f)
        return (
          <Callout key={i} tone={x.tone}>
            {x.text}
          </Callout>
        )
      })}

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-6">
          <h2 className="text-lg font-semibold">{t('Sesgo corregido: prueba de avance')}</h2>
          <p className="text-muted-foreground text-xs">
            {t('Cada corte semanal se corrige con la mediana de real ÷ pronóstico de los cortes cuyo resultado ya se conocía. Si el error baja al menos 5 %, ayuda; si sube, empeora y no se recomienda.')}
          </p>
          {d.channels.length === 0 ? (
            <p className="text-muted-foreground text-sm">{t('Todavía no hay canales con ventas suficientes en la temporada para probar.')}</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead>{t('Horizonte')}</TableHead>
                  <TableHead className="text-right">{t('Cortes probados')}</TableHead>
                  <TableHead className="text-right">{t('Error sin corregir')}</TableHead>
                  <TableHead className="text-right">{t('Error corregido')}</TableHead>
                  <TableHead className="text-right">{t('Sesgo antes → después')}</TableHead>
                  <TableHead className="text-right">{t('Factor de hoy')}</TableHead>
                  <TableHead>{t('Veredicto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.channels.map((c) => {
                  const i = tested.indexOf(c)
                  return (
                    <TableRow key={`${c.channel}-${c.horizon}`} className={i >= 0 && chosen === c ? 'bg-muted/40' : i >= 0 ? 'cursor-pointer' : undefined} onClick={() => i >= 0 && setSel(i)}>
                      <TableCell>{channelLabel(c.channel)}</TableCell>
                      <TableCell>{t('{{n}} días', { n: c.horizon })}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {c.n} / {c.n_records}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(c.raw?.wape)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(c.corrected?.wape)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {signedPct(c.raw?.bias)} → {signedPct(c.corrected?.bias)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{times(c.now.factor)}</TableCell>
                      <TableCell>
                        <Verdict v={c.verdict_bias} />
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
          <p className="text-muted-foreground text-[11px]">{t('El error es el error absoluto total ÷ lo vendido de verdad. Un sesgo positivo es pronóstico por encima de lo real. Toca una fila para ver sus cortes.')}</p>
        </CardContent>
      </Card>

      {chosen && (
        <ChartCard
          title={t('{{ch}} a {{h}} días: real, pronóstico y pronóstico corregido', { ch: channelLabel(chosen.channel), h: chosen.horizon })}
          subtitle={t('Unidades por corte semanal.')}
          filename="calibracion-cortes"
          csv={chosen.points.map((p) => ({ corte: p.cutoff, real: p.real, pronostico: p.predicted, corregido: p.corrected, rango_bajo: p.lo, rango_alto: p.hi }))}
        >
          <ComboChart
            data={chosen.points.map((p) => ({ label: p.cutoff.slice(5), real: p.real, predicted: p.predicted, corrected: p.corrected }))}
            xKey="label"
            height={260}
            series={[
              { key: 'real', label: t('Real'), type: 'bar' as const, color: COLOR.good, format: count },
              { key: 'predicted', label: t('Pronóstico'), type: 'line' as const, color: '#64748b', format: count },
              { key: 'corrected', label: t('Pronóstico corregido'), type: 'line' as const, color: '#2563eb', format: count },
            ]}
          />
        </ChartCard>
      )}

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-6">
          <h2 className="text-lg font-semibold">{t('Rangos calibrados')}</h2>
          <p className="text-muted-foreground text-xs">
            {t('El rango de 10 % a 90 % debería contener lo real el 80 % de las veces. Aquí se ensancha lo justo con los cortes ya conocidos y se mide la cobertura en los siguientes.')}
          </p>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Horizonte')}</TableHead>
                <TableHead className="text-right">{t('Cobertura sin calibrar')}</TableHead>
                <TableHead className="text-right">{t('Cobertura calibrada')}</TableHead>
                <TableHead className="text-right">{t('Ancho del rango')}</TableHead>
                <TableHead>{t('Veredicto')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.channels.map((c) => (
                <TableRow key={`${c.channel}-${c.horizon}`}>
                  <TableCell>{channelLabel(c.channel)}</TableCell>
                  <TableCell>{t('{{n}} días', { n: c.horizon })}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(c.coverage?.raw)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct0(c.coverage?.calibrated)}</TableCell>
                  <TableCell className="text-right tabular-nums">{times(c.coverage?.width_ratio)}</TableCell>
                  <TableCell>
                    <Verdict v={c.verdict_band} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {d.seasons.seasons.length > 0 && (
            <>
              <h3 className="pt-2 text-sm font-semibold">{t('Temporadas completas')}</h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Temporada')}</TableHead>
                    <TableHead className="text-right">{t('Productos')}</TableHead>
                    <TableHead className="text-right">{t('Incertidumbre usada')}</TableHead>
                    <TableHead className="text-right">{t('Incertidumbre sugerida')}</TableHead>
                    <TableHead className="text-right">{t('Cobertura')}</TableHead>
                    <TableHead className="text-right">{t('Cobertura con la sugerida')}</TableHead>
                    <TableHead className="text-right">{t('Sesgo')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.seasons.seasons.map((s) => (
                    <TableRow key={s.year}>
                      <TableCell>{s.year}</TableCell>
                      <TableCell className="text-right tabular-nums">{s.n}</TableCell>
                      <TableCell className="text-right tabular-nums">{s.sigma_used?.toFixed(2) ?? '—'}</TableCell>
                      <TableCell className="text-right tabular-nums">{s.sigma_suggested?.toFixed(2) ?? '—'}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(s.coverage_80)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(s.coverage_80_suggested)}</TableCell>
                      <TableCell className="text-right tabular-nums">{signedPct(s.bias)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </>
          )}
          {d.seasons.steps.length > 0 && (
            <>
              <h3 className="pt-2 text-sm font-semibold">{t('Corrección entre temporadas')}</h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('De → a')}</TableHead>
                    <TableHead className="text-right">{t('Factor')}</TableHead>
                    <TableHead className="text-right">{t('Error sin corregir')}</TableHead>
                    <TableHead className="text-right">{t('Error corregido')}</TableHead>
                    <TableHead>{t('Veredicto')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.seasons.steps.map((s) => (
                    <TableRow key={`${s.from}-${s.to}`}>
                      <TableCell>
                        {s.from} → {s.to}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{times(s.factor)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(s.raw.wape)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(s.corrected.wape)}</TableCell>
                      <TableCell>
                        <Verdict v={s.verdict} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </>
          )}
        </CardContent>
      </Card>

      <Refunds d={d} />
    </>
  )
}

const CHANNEL_COLORS = ['#2563eb', '#db2777', '#16a34a', '#d97706']

function Refunds({ d }: { d: CalibrationResponse }) {
  const { channels, blended, mix } = d.refunds
  const months = [...new Set(channels.flatMap((c) => c.months.map((m) => m.month)))].sort()
  const chart = months.map((m) => {
    const row: Record<string, string | number | null> = { label: m }
    for (const c of channels) {
      const v = c.months.find((x) => x.month === m)?.rate
      row[c.channel] = v == null ? null : Number((v * 100).toFixed(2))
    }
    return row
  })
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Kpi title={t('Devolución de la temporada (mezclada)')} value={pct1(blended)} hint={t('La que usa la vista general del simulador.')} />
        <Kpi title={t('Devolución con la mezcla actual')} value={pct1(mix)} hint={t('Cada canal con su tasa, pesado por sus ventas de las últimas semanas.')} />
      </div>
      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-6">
          <h2 className="text-lg font-semibold">{t('Devoluciones por canal')}</h2>
          <p className="text-muted-foreground text-xs">{t('Devoluciones ÷ ventas del último año y de la temporada. Una tasa estimada no es una cifra real: se marca como tal.')}</p>
          {channels.length === 0 ? (
            <p className="text-muted-foreground text-sm">{t('Sin ventas en el historial.')}</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead className="text-right">{t('Ventas del año')}</TableHead>
                  <TableHead className="text-right">{t('Tasa del año')}</TableHead>
                  <TableHead className="text-right">{t('Tasa de la temporada')}</TableHead>
                  <TableHead className="text-right">{t('Por unidad')}</TableHead>
                  <TableHead>{t('Origen')}</TableHead>
                  <TableHead className="text-right">{t('Tasa recomendada')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {channels.map((c) => (
                  <TableRow key={c.channel}>
                    <TableCell>{channelLabel(c.channel)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(c.sales)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct1(c.rate_year)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct1(c.rate_season)}</TableCell>
                    <TableCell className="text-right tabular-nums">{c.per_unit == null ? '—' : c.per_unit.toFixed(2)}</TableCell>
                    <TableCell className="text-xs">{sourceName(c.source)}</TableCell>
                    <TableCell className="text-right font-medium tabular-nums">{pct1(c.recommended)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      {chart.length > 1 && (
        <ChartCard
          title={t('Tasa de devolución por mes')}
          subtitle={t('Últimos meses con ventas, por canal (%).')}
          filename="devoluciones-por-canal"
          csv={chart.map((r) => ({ mes: r.label, ...Object.fromEntries(channels.map((c) => [c.channel, r[c.channel]])) }))}
        >
          <ComboChart
            data={chart}
            xKey="label"
            height={240}
            series={channels.map((c, i) => ({
              key: c.channel,
              label: channelLabel(c.channel),
              type: 'line' as const,
              color: CHANNEL_COLORS[i % CHANNEL_COLORS.length],
              format: (v: number) => `${v.toFixed(1)} %`,
            }))}
          />
        </ChartCard>
      )}
    </>
  )
}
