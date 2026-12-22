// Panel "Confiabilidad del modelo": el simulador pronostica a ciegas las temporadas pasadas y se compara con lo vendido.
// Importado por pages/InventorySimulator.tsx. API: GET /api/inventory-simulator/backtest (ver lib/inventorySimulator.ts).
import { useMemo, useState } from 'react'
import { Loader2, Wand2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { inventorySimulator, type BacktestFinding, type BacktestScope, type BacktestYear } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signed = (v: number | null | undefined) => (v == null ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const CHANNELS: Record<string, string> = { amazon: 'Amazon', tiktok_shop: 'TikTok Shop', walmart: 'Walmart' }
const channelName = (c: string) => CHANNELS[c] ?? c

function findingText(f: BacktestFinding): string {
  switch (f.code) {
    case 'few_skus':
      return t('Solo {{n}} productos con historial suficiente: las cifras son orientativas.', { n: f.n })
    case 'overconfident':
      return t('El rango de 10 % a 90 % contuvo lo real solo en {{coverage}} de los productos (debería ser 80 %): el simulador está demasiado seguro de sí mismo.', { coverage: pct0(f.coverage) })
    case 'underconfident':
      return t('El rango de 10 % a 90 % contuvo lo real en {{coverage}} de los productos (debería ser 80 %): el rango sobra.', { coverage: pct0(f.coverage) })
    case 'calibrated':
      return t('El rango de 10 % a 90 % contuvo lo real en {{coverage}} de los productos (esperado 80 %): la incertidumbre está bien calibrada.', { coverage: pct0(f.coverage) })
    case 'underpredicts':
      return t('El modelo se quedó corto: lo real fue {{bias}} mayor que lo esperado (mediana por producto).', { bias: pct0(f.bias) })
    case 'overpredicts':
      return t('El modelo se pasó: lo real fue {{bias}} menor que lo esperado (mediana por producto).', { bias: pct0(Math.abs(f.bias)) })
    case 'growth_underestimated':
      return t('El crecimiento aplicado ({{applied}}) fue mucho menor que el que se dio ({{implied}}).', { applied: signed(f.applied), implied: signed(f.implied) })
    case 'new_channels':
      return t('Los canales nuevos aportaron {{share}} de las unidades y no se pueden pronosticar con historial propio.', { share: pct0(f.share) })
    case 'new_products':
      return t('Productos sin historial previo vendieron {{share}} de lo real: el modelo no puede anticiparlos (usa la demanda manual).', { share: pct0(f.share) })
    case 'low_coverage_of_units':
      return t('Los productos evaluados cubren solo {{share}} de las unidades.', { share: pct0(f.share) })
  }
}

const GOOD = new Set(['calibrated'])

/** Rango esperado (10-90 %) con la marca de la mediana y el punto de lo realmente vendido. */
function RangeBar({ s }: { s: BacktestScope }) {
  const max = Math.max(s.predicted.p90, s.realized, 1) * 1.05
  const at = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%`
  return (
    <div
      className="relative h-4 w-48 rounded bg-slate-100 dark:bg-slate-800"
      role="img"
      aria-label={`${count(Math.round(s.predicted.p10))}–${count(Math.round(s.predicted.p90))} / ${count(s.realized)}`}
    >
      <div className="absolute inset-y-1 rounded bg-blue-200 dark:bg-blue-900" style={{ left: at(s.predicted.p10), width: `calc(${at(s.predicted.p90)} - ${at(s.predicted.p10)})` }} />
      <div className="absolute inset-y-0 w-px bg-blue-700" style={{ left: at(s.predicted.p50) }} />
      <div className={`absolute top-0.5 size-3 -translate-x-1/2 rounded-full border-2 border-white ${s.in_band ? 'bg-emerald-500' : 'bg-red-500'}`} style={{ left: at(s.realized) }} />
    </div>
  )
}

function Kpi({ title, value, hint, tone }: { title: string; value: string; hint?: string; tone?: 'good' | 'warn' | 'bad' }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'warn' ? 'text-amber-600 dark:text-amber-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function SimulatorBacktest({ onApply }: { onApply: (v: { sigma: number | null; damping: number | null }) => void }) {
  const bt = useAsync(() => inventorySimulator.backtest(), [])
  const [picked, setPicked] = useState<number | null>(null)
  const data = bt.data
  const h: BacktestYear | undefined = useMemo(
    () => data?.holdouts.find((x) => x.year === (picked ?? data.headline_year)),
    [data, picked],
  )

  if (bt.loading)
    return (
      <Card>
        <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
          <Loader2 className="size-4 animate-spin" />
          {t('Probando el modelo con las temporadas pasadas…')}
        </CardContent>
      </Card>
    )
  if (bt.error) return <ErrorAlert message={bt.error} />
  if (!data || !h) return null

  const s = h.summary
  const cov = s.coverage_80
  const covTone = cov == null ? undefined : cov >= 0.65 ? 'good' : cov >= 0.4 ? 'warn' : 'bad'
  const biasTone = s.bias == null ? undefined : Math.abs(Math.log1p(s.bias)) <= 0.15 ? 'good' : Math.abs(Math.log1p(s.bias)) <= 0.4 ? 'warn' : 'bad'
  const rec = data.recommended

  return (
    <div className="space-y-6">
      <Hint>
        {t('Para cada temporada pasada, el modelo se calibra solo con lo que se sabía antes de que empezara, pronostica por producto y se compara con lo que de verdad se vendió. Así se ve cuánto creerle a las probabilidades del simulador. No se pueden probar anuncios ni precio: no hay anuncios antes de 2026 ni precios históricos por producto.')}
      </Hint>

      <div className="flex flex-wrap items-center gap-2">
        {data.holdouts.map((x) => (
          <Button key={x.year} size="sm" variant={x.year === h.year ? 'default' : 'outline'} onClick={() => setPicked(x.year)}>
            {t('Temporada {{year}}', { year: x.year })}
          </Button>
        ))}
        <span className="text-muted-foreground text-xs">
          {t('Entrenado con {{train}} y evaluado en {{year}} hasta el {{cutoff}} (solo {{channels}}, los canales que ya vendían).', {
            train: h.train_year,
            year: h.year,
            cutoff: day(h.cutoff),
            channels: h.channels.map(channelName).join(', '),
          })}
        </span>
      </div>

      <Callout tone="info">
        <ul className="list-disc space-y-1 pl-4">
          {h.findings.map((f, i) => (
            <li key={i} className={GOOD.has(f.code) ? 'text-emerald-700 dark:text-emerald-300' : ''}>
              {findingText(f)}
            </li>
          ))}
        </ul>
      </Callout>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Rango que acertó')} value={pct0(cov)} tone={covTone} hint={t('Esperado: 80 % de los productos')} />
        <Kpi title={t('Sesgo')} value={signed(s.bias)} tone={biasTone} hint={t('Real frente a esperado (mediana por producto)')} />
        <Kpi title={t('Error de volumen')} value={pct0(s.wape)} hint={t('Diferencia absoluta entre lo esperado y lo real, sobre las unidades reales')} />
        <Kpi
          title={t('Toda la marca')}
          value={t('{{real}} u. reales', { real: count(h.brand.realized) })}
          hint={t('Esperado {{mean}} (rango {{lo}}–{{hi}})', { mean: count(Math.round(h.brand.predicted.mean)), lo: count(Math.round(h.brand.predicted.p10)), hi: count(Math.round(h.brand.predicted.p90)) })}
        />
      </div>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div>
            <h2 className="text-lg font-semibold">{t('Producto por producto')}</h2>
            <p className="text-muted-foreground text-xs">{t('La franja azul es el rango esperado (10 % a 90 %), la raya es el caso típico y el punto es lo que de verdad se vendió: verde si cayó dentro, rojo si no.')}</p>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Entrenamiento')}</TableHead>
                <TableHead className="text-right">{t('Esperado')}</TableHead>
                <TableHead>{t('Rango 10–90 %')}</TableHead>
                <TableHead className="text-right">{t('Real')}</TableHead>
                <TableHead className="text-right">{t('Real / esperado')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {h.skus.map((x) => (
                <TableRow key={x.scope}>
                  <TableCell className="font-medium">{x.scope}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(x.base_units)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(x.predicted.mean))}</TableCell>
                  <TableCell>
                    <RangeBar s={x} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{count(x.realized)}</TableCell>
                  <TableCell className={`text-right tabular-nums ${x.in_band ? '' : 'text-red-600 dark:text-red-400'}`}>{x.ratio == null ? '—' : `${x.ratio.toFixed(2)}×`}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div>
            <h2 className="text-lg font-semibold">{t('¿Cuánto frenar el crecimiento?')}</h2>
            <p className="text-muted-foreground text-xs">
              {h.growth.testable && h.growth.pair
                ? t('Entre {{a}} y {{b}} las unidades crecieron {{o}}; en {{year}} el crecimiento que habría acertado fue {{i}}. Cada fila aplica una parte del crecimiento observado.', {
                    a: h.growth.pair[0],
                    b: h.growth.pair[1],
                    o: signed(h.growth.observed),
                    year: h.year,
                    i: signed(h.growth.implied),
                  })
                : t('Con una sola temporada de entrenamiento no hay crecimiento que probar.')}
            </p>
          </div>
          {h.damping_sweep.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Freno')}</TableHead>
                  <TableHead className="text-right">{t('Crecimiento aplicado')}</TableHead>
                  <TableHead className="text-right">{t('Error por producto')}</TableHead>
                  <TableHead className="text-right">{t('Sesgo')}</TableHead>
                  <TableHead className="text-right">{t('Error en la marca')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {h.damping_sweep.map((d) => (
                  <TableRow key={d.damping} className={d.damping === h.best_damping ? 'bg-emerald-50 font-medium dark:bg-slate-800' : ''}>
                    <TableCell>
                      {pct0(d.damping)}
                      {d.damping === h.best_damping && <span className="ml-2 rounded bg-emerald-100 dark:bg-emerald-950 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 dark:text-emerald-300">{t('Mejor')}</span>}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{signed(d.applied_growth)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(d.wape)}</TableCell>
                    <TableCell className="text-right tabular-nums">{signed(d.bias)}</TableCell>
                    <TableCell className="text-right tabular-nums">{signed(d.brand_error)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {h.new_channels.length > 0 && (
        <Card>
          <CardContent className="space-y-3 pt-6">
            <div>
              <h2 className="text-lg font-semibold">{t('Canales nuevos (sin historial propio)')}</h2>
              <p className="text-muted-foreground text-xs">{t('No hay con qué pronosticarlos: se comparan con lo que el modelo esperaba de los canales que ya existían.')}</p>
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead className="text-right">{t('Unidades')}</TableHead>
                  <TableHead className="text-right">{t('Desde')}</TableHead>
                  <TableHead className="text-right">{t('Por día')}</TableHead>
                  <TableHead className="text-right">{t('Frente a lo esperado')}</TableHead>
                  <TableHead className="text-right">{t('Peso en el total')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {h.new_channels.map((c) => (
                  <TableRow key={c.channel}>
                    <TableCell className="font-medium">{channelName(c.channel)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(c.units)}</TableCell>
                    <TableCell className="text-right">{day(c.first_day)}</TableCell>
                    <TableCell className="text-right tabular-nums">{c.units_per_day.toFixed(1)}</TableCell>
                    <TableCell className="text-right tabular-nums">{c.vs_model == null ? '—' : `${c.vs_model.toFixed(2)}×`}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(c.share_of_total)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="space-y-3 pt-6">
          <h2 className="text-lg font-semibold">{t('Qué sugiere la prueba')}</h2>
          <ul className="text-muted-foreground list-disc space-y-1 pl-5 text-sm">
            <li>
              {rec.sigma == null
                ? t('No hay productos suficientes para estimar la incertidumbre.')
                : t('Incertidumbre del nivel de la temporada: {{sigma}} (el simulador usa {{used}} por defecto).', { sigma: pct0(rec.sigma), used: pct0(data.sigma) })}
            </li>
            <li>
              {rec.damping == null
                ? t('No se pudo probar el freno al crecimiento.')
                : t('Freno al crecimiento: {{d}} del observado (el simulador usa {{used}}).', { d: pct0(rec.damping), used: pct0(data.damping) })}
            </li>
          </ul>
          <p className="text-muted-foreground text-xs">
            {t('Con solo {{n}} temporadas probadas es una guía, no una garantía; un cambio de régimen (canales o productos nuevos, más anuncios) no se corrige con estos ajustes.', { n: data.holdouts.length })}
          </p>
          <Button disabled={rec.sigma == null && rec.damping == null} onClick={() => onApply(rec)}>
            <Wand2 className="mr-2 size-4" />
            {t('Usar en el simulador')}
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
