// Exactitud histórica del pronóstico: error de cada temporada cerrada y los SKU que más fallan.
// Importado por pages/SeasonForecast.tsx. Solo lee GET /api/season-forecast/accuracy (AccuracyResponse).
import { Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisNumber, axisPct, ChartCard, COLOR } from '@/components/charts/kit'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import type { AccuracyResponse } from '@/lib/seasonForecast'
import { t } from '@/i18n'

const pct0 = (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signedPct = (v: number | null) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)

export function ForecastAccuracy({ d, loading }: { d: AccuracyResponse | null; loading: boolean }) {
  const title = <h2 className="text-lg font-semibold">{t('Exactitud de temporadas anteriores')}</h2>
  if (!d || d.seasons.length === 0) {
    return (
      <div className="space-y-3">
        {title}
        <Hint>{loading ? t('Cargando…') : t('Hace falta al menos una temporada cerrada con un año previo de historial para medir la exactitud.')}</Hint>
      </div>
    )
  }
  const seasons = d.seasons.map((s) => ({
    label: String(s.year),
    forecast: s.forecast.base,
    actual: s.actual,
    wape: s.wape ?? 0,
    bias: s.bias ?? 0,
  }))
  const first = d.seasons[0]
  const last = d.seasons.at(-1)!
  const improving = d.seasons.length > 1 && first.wape != null && last.wape != null && last.wape < first.wape
  return (
    <div className="space-y-4">
      {title}
      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Pronóstico contra lo vendido por temporada')}
          subtitle={t('Gris: lo que se pronosticó solo con los años anteriores. Verde: lo que se vendió de octubre a diciembre.')}
          filename="exactitud-temporadas"
          csv={d.seasons.map((s) => ({ año: s.year, pronostico_bajo: s.forecast.low, pronostico_base: s.forecast.base, pronostico_alto: s.forecast.high, real: s.actual, error: s.wape, sesgo: s.bias }))}
        >
          <ComboChart
            data={seasons}
            xKey="label"
            height={260}
            leftFormat={axisNumber}
            series={[
              { key: 'forecast', label: t('Pronóstico (base)'), type: 'bar', color: COLOR.neutral, format: count },
              { key: 'actual', label: t('Real'), type: 'bar', color: COLOR.good, format: count },
            ]}
          />
        </ChartCard>
        <ChartCard
          title={t('Error y sesgo por temporada')}
          subtitle={t('Error: qué tanto se aparta el pronóstico por SKU (menos es mejor). Sesgo: positivo = se pronosticó de más.')}
          filename="exactitud-error"
          csv={seasons.map((s) => ({ año: s.label, error: s.wape, sesgo: s.bias }))}
        >
          <ComboChart
            data={seasons}
            xKey="label"
            height={260}
            leftFormat={axisPct}
            series={[
              { key: 'wape', label: t('Error'), type: 'bar', color: COLOR.amber, format: (v) => pct0(v) },
              { key: 'bias', label: t('Sesgo'), type: 'line', color: COLOR.blue, format: (v) => signedPct(v) },
            ]}
          />
        </ChartCard>
      </div>
      {d.seasons.length > 1 && (
        <Hint>
          {improving
            ? t('El error bajó de {{a}} ({{ya}}) a {{b}} ({{yb}}): el modelo viene mejorando.', { a: pct0(first.wape), ya: first.year, b: pct0(last.wape), yb: last.year })
            : t('El error pasó de {{a}} ({{ya}}) a {{b}} ({{yb}}): el modelo no está mejorando, conviene revisar los supuestos.', { a: pct0(first.wape), ya: first.year, b: pct0(last.wape), yb: last.year })}
        </Hint>
      )}
      {d.worst_skus.length > 0 && (
        <Card>
          <CardContent className="space-y-2 overflow-x-auto pt-4">
            <h3 className="text-sm font-semibold">{t('Los SKU que más fallan')}</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>SKU</TableHead>
                  <TableHead className="text-right">{t('Temporadas')}</TableHead>
                  <TableHead className="text-right">{t('Vendido')}</TableHead>
                  <TableHead className="text-right">{t('Error')}</TableHead>
                  <TableHead>{t('Tendencia')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.worst_skus.map((w) => (
                  <TableRow key={w.sku}>
                    <TableCell className="font-mono text-xs">{w.sku}</TableCell>
                    <TableCell className="text-right tabular-nums">{w.seasons}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(w.actual)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(w.wape)}</TableCell>
                    <TableCell className="text-xs whitespace-nowrap">{w.direction === 'over' ? t('Se pronostica de más') : t('Se pronostica de menos')}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      <Hint>{t('Cada temporada se pronostica solo con los años anteriores a ella, sin TikTok Shop (no tiene historial propio), y se compara con las unidades reales de octubre a diciembre.')}</Hint>
    </div>
  )
}
