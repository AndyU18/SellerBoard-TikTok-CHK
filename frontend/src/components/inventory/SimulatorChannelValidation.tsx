// Validación del pronóstico por canal: el simulador predice 7 y 14 días hacia adelante desde cada lunes de la temporada, usando solo lo
// que se sabía ese día, y se compara con lo vendido de verdad. Importado por pages/InventorySimulator.tsx (vista Confiabilidad).
// API: GET /api/inventory-simulator/channel-validation (backend: app/inventory_simulator_validation.py).
import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { Callout, ErrorAlert, Hint, Segmented } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { axisNumber, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { shortDate } from '@/lib/chartdata_dinero'
import { count } from '@/lib/format'
import { inventorySimulator, type ValidationFinding, type ValidationLevel } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signed = (v: number | null | undefined) => (v == null ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)
const num2 = (v: number | null | undefined) => (v == null ? '—' : v.toFixed(2))
const longDate = (iso: string) => new Date(iso).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })

const LEVEL_STYLE: Record<ValidationLevel, string> = {
  good: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  fair: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  poor: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  unknown: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
}

function levelName(level: ValidationLevel): string {
  switch (level) {
    case 'good':
      return t('Bueno')
    case 'fair':
      return t('Aceptable')
    case 'poor':
      return t('Malo')
    case 'unknown':
      return t('Sin datos suficientes')
  }
}

export function findingText(f: ValidationFinding): string {
  switch (f.code) {
    case 'too_few':
      return t('Solo hay {{n}} cortes evaluables (se piden al menos {{min}}): la conclusión es débil.', { n: f.n, min: f.min })
    case 'season_shifted':
      return t('La temporada se movió: el pronóstico se quedó corto al inicio ({{early}}) y se pasó al final ({{late}}).', { early: signed(f.early), late: signed(f.late) })
    case 'overforecast':
      return t('El modelo pronostica de más: {{bias}} frente a lo vendido.', { bias: signed(f.bias) })
    case 'underforecast':
      return t('El modelo pronostica de menos: {{bias}} frente a lo vendido.', { bias: signed(f.bias) })
    case 'narrow_band':
      return t('El rango de 10 % a 90 % contuvo lo real solo en {{coverage}} de los cortes (debería ser {{nominal}}): el modelo está demasiado seguro.', {
        coverage: pct0(f.coverage),
        nominal: pct0(f.nominal),
      })
    case 'beats_naive':
      return t('Supera a la regla simple «seguir al ritmo de los últimos 7 días» (error {{wape}} contra {{naive}}).', { wape: num2(f.wape), naive: num2(f.wape_naive) })
    case 'worse_than_naive':
      return t('Es peor que la regla simple «seguir al ritmo de los últimos 7 días» (error {{wape}} contra {{naive}}).', { wape: num2(f.wape), naive: num2(f.wape_naive) })
    case 'correction':
      return t('Un factor de ×{{factor}} sobre el pronóstico habría acercado más lo pronosticado a lo vendido.', { factor: f.factor.toFixed(2) })
  }
}

const channelName = (c: string) => (c === 'amazon' ? 'Amazon' : c === 'walmart' ? 'Walmart' : c === 'tiktok' ? 'TikTok Shop' : c)

export function SimulatorChannelValidation() {
  const res = useAsync(() => inventorySimulator.channelValidation(), [])
  const [horizon, setHorizon] = useState('7')
  const [channel, setChannel] = useState<string | null>(null)
  const data = res.data

  if (res.loading)
    return (
      <Card>
        <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-8 text-sm">
          <Loader2 className="size-4 animate-spin" />
          {t('Validando el pronóstico de cada canal contra lo vendido…')}
        </CardContent>
      </Card>
    )
  if (res.error) return <ErrorAlert message={res.error} />
  if (!data) return null
  if (data.channels.length === 0) return <div className="text-muted-foreground text-sm">{t('No hay canales con ventas recientes para validar.')}</div>

  const current = data.channels.find((c) => c.channel === channel) ?? data.channels[0]
  const block = current.horizons[horizon]
  const chartData = (block?.records ?? []).map((r) => ({
    cutoff: r.cutoff,
    real: r.real,
    predicted: r.predicted,
    p10: r.p10,
    p90: r.p90,
    naive: r.naive,
  }))
  const series: ComboSeries[] = [
    { key: 'real', label: t('Vendido'), type: 'bar', color: COLOR.blue, format: (v) => count(v) },
    { key: 'predicted', label: t('Pronóstico'), type: 'line', color: COLOR.neutral, format: (v) => count(v) },
    { key: 'p10', label: t('Rango bajo (10 %)'), type: 'line', color: COLOR.amber, format: (v) => count(v) },
    { key: 'p90', label: t('Rango alto (90 %)'), type: 'line', color: COLOR.amber, format: (v) => count(v) },
  ]

  return (
    <div className="space-y-4">
      <Hint>
        {t('Desde cada lunes de la temporada, el simulador pronostica los siguientes 7 o 14 días usando solo lo que se sabía ese día, y se compara con lo que de verdad se vendió. El sesgo dice si pronostica de más o de menos; el error se compara con una regla simple (seguir al ritmo de los últimos 7 días).')}
      </Hint>

      <div className="text-muted-foreground text-xs">
        {t('Temporada desde {{from}}; datos hasta {{today}}.', { from: data.season_from ? longDate(data.season_from) : '—', today: longDate(data.today) })}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label={t('Canal')}
          value={current.channel}
          options={data.channels.map((c) => ({ value: c.channel, label: channelName(c.channel) }))}
          onChange={setChannel}
        />
        <Segmented
          label={t('Horizonte')}
          value={horizon}
          options={data.horizons.map((h) => ({ value: String(h), label: t('{{n}} días', { n: h }) }))}
          onChange={setHorizon}
        />
      </div>

      <Card>
        <CardContent className="overflow-x-auto p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Horizonte')}</TableHead>
                <TableHead className="text-right">{t('Cortes')}</TableHead>
                <TableHead className="text-right">{t('Vendido')}</TableHead>
                <TableHead className="text-right">{t('Pronosticado')}</TableHead>
                <TableHead className="text-right">{t('Sesgo')}</TableHead>
                <TableHead className="text-right">{t('Error')}</TableHead>
                <TableHead className="text-right">{t('Error regla simple')}</TableHead>
                <TableHead className="text-right">{t('Rango acertado')}</TableHead>
                <TableHead>{t('Nivel')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.channels.flatMap((c) =>
                data.horizons.map((h) => {
                  const s = c.horizons[String(h)]?.summary
                  if (!s) return null
                  return (
                    <TableRow key={`${c.channel}-${h}`}>
                      <TableCell className="font-medium">{channelName(c.channel)}</TableCell>
                      <TableCell>{t('{{n}} días', { n: h })}</TableCell>
                      <TableCell className="text-right tabular-nums">{s.n}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(s.real)}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(s.predicted)}</TableCell>
                      <TableCell className="text-right tabular-nums">{signed(s.bias)}</TableCell>
                      <TableCell className="text-right tabular-nums">{num2(s.wape)}</TableCell>
                      <TableCell className="text-right tabular-nums">{num2(s.wape_naive)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct0(s.coverage)}</TableCell>
                      <TableCell>
                        <Badge className={LEVEL_STYLE[s.level]} variant="secondary">
                          {levelName(s.level)}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  )
                }),
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {block && block.findings.length > 0 && (
        <Callout tone={block.summary.level === 'poor' ? 'warning' : 'info'}>
          <div className="mb-1 font-medium">{t('{{channel}} a {{n}} días', { channel: channelName(current.channel), n: horizon })}</div>
          <ul className="list-disc space-y-1 pl-4">
            {block.findings.map((f, i) => (
              <li key={i}>{findingText(f)}</li>
            ))}
          </ul>
        </Callout>
      )}

      <Card>
        <CardContent className="pt-4">
          {chartData.length > 0 ? (
            <ChartCard
              title={t('Vendido contra pronóstico, por corte')}
              subtitle={t('Cada barra es lo vendido en los días siguientes al corte; las líneas, lo que el modelo esperaba y su rango')}
              csv={chartData.map((r) => ({ corte: r.cutoff, vendido: r.real, pronostico: r.predicted, rango_bajo: r.p10, rango_alto: r.p90, regla_simple: r.naive }))}
              filename={`validacion-pronostico-${current.channel}-${horizon}d`}
            >
              <ComboChart data={chartData} xKey="cutoff" series={series} xFormat={(v) => shortDate(String(v))} leftFormat={axisNumber} />
            </ChartCard>
          ) : (
            <EmptyChart />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
