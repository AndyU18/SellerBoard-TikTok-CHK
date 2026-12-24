// Una tarjeta por canal con su desvío: estado, semanas seguidas fuera del rango, gráfica de lo real contra lo pronosticado y la tabla
// de las últimas semanas. Importado por pages/InventoryDeviation.tsx. Datos: `DeviationChannel` de
// GET /api/inventory-simulator/deviation (backend: inventory_simulator_deviation.py). Los textos salen de los códigos de `findings`.
import { Callout } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import type { DeviationChannel, DeviationFinding, DeviationStatus } from '@/lib/inventorySimulator'
import { t } from '@/i18n'

const signedPct = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(0)} %`)

const STATUS_CLASS: Record<DeviationStatus, string> = {
  above: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  below: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  within: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  quiet: 'bg-muted text-muted-foreground',
  stale: 'bg-muted text-muted-foreground',
  no_base: 'bg-muted text-muted-foreground',
}
export const statusName = (s: DeviationStatus): string =>
  ({
    above: t('Vende más de lo esperado'),
    below: t('Vende menos de lo esperado'),
    within: t('Dentro de lo esperado'),
    quiet: t('Muy pocas ventas'),
    stale: t('Datos atrasados'),
    no_base: t('Sin base para pronosticar'),
  })[s]

export function StatusBadge({ s }: { s: DeviationStatus }) {
  return <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${STATUS_CLASS[s]}`}>{statusName(s)}</span>
}

function findingText(f: DeviationFinding): { tone: 'info' | 'warning'; text: string } {
  switch (f.code) {
    case 'no_base':
      return { tone: 'info', text: t('Este canal aún no tiene ventas suficientes en las semanas previas para pronosticar y comparar.') }
    case 'stale':
      return { tone: 'info', text: t('Sus datos tienen {{n}} días de atraso: no se juzga el desvío hasta que se sincronice.', { n: f.days ?? 0 }) }
    case 'above':
      return { tone: 'warning', text: t('La última semana vendió {{n}} frente a lo pronosticado y quedó por encima del rango.', { n: signedPct(f.gap_pct) }) }
    case 'below':
      return { tone: 'warning', text: t('La última semana vendió {{n}} frente a lo pronosticado y quedó por debajo del rango.', { n: signedPct(f.gap_pct) }) }
    case 'persistent':
      return { tone: 'warning', text: t('Lleva {{n}} semanas seguidas fuera del rango en el mismo sentido: no parece casualidad.', { n: f.weeks ?? 0 }) }
    case 'few_weeks':
      return { tone: 'info', text: t('Solo {{n}} de {{of}} semanas tuvieron base para pronosticar.', { n: f.n ?? 0, of: f.of ?? 0 }) }
  }
}

const weekStatusName = (s: DeviationChannel['points'][number]['status']) =>
  s === 'above' ? t('Por encima') : s === 'below' ? t('Por debajo') : s === 'quiet' ? t('Pocas ventas') : t('Dentro')

export function DeviationChannelCard({ c }: { c: DeviationChannel }) {
  const name = channelLabel(c.channel)
  const data = c.points.map((p) => ({ label: p.cutoff.slice(5), real: p.real, predicted: p.predicted, p10: p.p10, p90: p.p90 }))
  return (
    <Card>
      <CardContent className="space-y-4 pt-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">{name}</h2>
            <p className="text-muted-foreground text-xs">
              {t('Último dato: {{d}}.', { d: c.last_day })} {c.drift != null && t('Acumulado de las semanas: {{x}} contra lo pronosticado.', { x: signedPct(c.drift) })}
            </p>
          </div>
          <StatusBadge s={c.status} />
        </div>

        {c.findings.map((f, i) => {
          const x = findingText(f)
          return (
            <Callout key={`${f.code}-${i}`} tone={x.tone}>
              {x.text}
            </Callout>
          )
        })}

        {c.points.length > 0 && (
          <ChartCard
            title={t('{{ch}}: real, pronóstico y rango por semana', { ch: name })}
            subtitle={t('Unidades de los 7 días siguientes a cada corte. El rango es de 10 % a 90 % del pronóstico.')}
            filename={`desvio-${c.channel}`}
            csv={c.points.map((p) => ({ corte: p.cutoff, real: p.real, pronostico: p.predicted, rango_bajo: p.p10, rango_alto: p.p90, estado: p.status }))}
          >
            <ComboChart
              data={data}
              xKey="label"
              height={240}
              series={[
                { key: 'real', label: t('Real'), type: 'bar' as const, color: COLOR.good, format: count },
                { key: 'predicted', label: t('Pronóstico'), type: 'line' as const, color: '#64748b', format: count },
                { key: 'p10', label: t('Rango bajo'), type: 'line' as const, color: '#94a3b8', format: count },
                { key: 'p90', label: t('Rango alto'), type: 'line' as const, color: '#94a3b8', format: count },
              ]}
            />
          </ChartCard>
        )}

        {c.points.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Corte')}</TableHead>
                <TableHead className="text-right">{t('Real')}</TableHead>
                <TableHead className="text-right">{t('Pronóstico')}</TableHead>
                <TableHead className="text-right">{t('Rango')}</TableHead>
                <TableHead className="text-right">{t('Diferencia')}</TableHead>
                <TableHead>{t('Semana')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {c.points.map((p) => (
                <TableRow key={p.cutoff}>
                  <TableCell>{p.cutoff}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(p.real)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(Math.round(p.predicted))}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {count(Math.round(p.p10))} – {count(Math.round(p.p90))}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{signedPct(p.gap_pct)}</TableCell>
                  <TableCell>{weekStatusName(p.status)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
