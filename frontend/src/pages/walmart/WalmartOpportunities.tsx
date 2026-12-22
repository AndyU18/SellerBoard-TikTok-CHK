// Pestaña "Oportunidades" de Walmart: dinero que se escapa o está en riesgo por SKU (stock WFS, Buy Box, precio, listado).
// Importado por pages/WalmartHub.tsx. API: GET /api/walmart/opportunities (ver lib/walmartCatalog.ts).
import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'

import { ErrorAlert, Hint, Kpi, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { downloadCsv, walmartCatalog, type CsvRecord, type OpportunityIssue, type OpportunityRow } from '@/lib/walmartCatalog'
import { t } from '@/i18n'

type Kind = 'all' | 'leaking' | 'at_risk'

/** Texto del problema; se arma aquí (no en el servidor) para que cambie con el idioma. */
function issueText(i: OpportunityIssue): string {
  switch (i.code) {
    case 'out_of_stock':
      return t('Sin stock en WFS y con ventas')
    case 'below_floor':
      return t('Se vende {{gap}} bajo el precio mínimo real', { gap: money(i.gap) })
    case 'low_stock':
      return t('Stock WFS para {{days}} días', { days: i.cover_days.toFixed(1) })
    case 'unpublished':
      return t('Listado sin publicar ({{status}})', { status: i.status ?? '—' })
    case 'no_buybox':
      return t('No es elegible para el Buy Box')
    case 'buybox_cheaper':
      return t('El Buy Box está a {{buybox}} y tu precio es {{price}}', { buybox: money(i.buybox_price), price: money(i.price) })
    case 'low_rating':
      return t('Calificación baja ({{rating}} de 5)', { rating: i.rating.toFixed(1) })
  }
}

const issueCsv = (r: OpportunityRow) => r.issues.map(issueText).join(' | ')

function csvRow(r: OpportunityRow): CsvRecord {
  return {
    sku: r.sku,
    producto: r.product_name,
    unidades_por_semana: r.units_week,
    utilidad_por_semana: r.profit_week.toFixed(2),
    se_pierde_por_semana: r.leaking_week.toFixed(2),
    en_riesgo_por_semana: r.at_risk_week.toFixed(2),
    problemas: issueCsv(r),
  }
}

export function WalmartOpportunities() {
  const { preset } = useScope()
  const description = useScopeDescription()
  const days = daysFromPreset(preset)
  const [kind, setKind] = useState<Kind>('all')
  const data = useAsync(() => walmartCatalog.opportunities(days), [days])
  const report = data.data
  const summary = report?.summary
  const loading = data.loading && !report
  const placeholder = loading ? t('Cargando…') : '—'

  const rows = useMemo(() => {
    const all = report?.rows ?? []
    if (kind === 'leaking') return all.filter((r) => r.leaking_week > 0)
    if (kind === 'at_risk') return all.filter((r) => r.at_risk_week > 0)
    return all
  }, [report, kind])

  const options: { value: Kind; label: string }[] = [
    { value: 'all', label: t('Todos') },
    { value: 'leaking', label: t('Ya se pierde') },
    { value: 'at_risk', label: t('En riesgo') },
  ]

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Oportunidades de Walmart')}</h1>
        <p className="text-muted-foreground text-sm">{description}</p>
        <Hint>
          {t('Cruza, por SKU, la utilidad con el stock de WFS, el Buy Box, el precio mínimo real y la calificación del ítem. "Ya se pierde" es dinero que hoy no entra (sin stock o vendiendo bajo el mínimo); "en riesgo" es utilidad semanal que depende de arreglar el listado. Son estimaciones con el ritmo reciente de ventas.')}
        </Hint>
      </header>

      <ErrorAlert message={data.error} />

      <section aria-label={t('Indicadores')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Se pierde por semana')}
          value={summary ? money(summary.leaking_week) : placeholder}
          hint={t('Sin stock con ventas o vendido bajo el mínimo')}
          className={summary && summary.leaking_week > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi
          title={t('En riesgo por semana')}
          value={summary ? money(summary.at_risk_week) : placeholder}
          hint={t('Utilidad que depende de arreglar el listado')}
          className={summary && summary.at_risk_week > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('SKU con problemas')}
          value={summary ? count(summary.with_issues) : placeholder}
          hint={summary ? t('de {{count}} que vendieron', { count: count(summary.skus) }) : undefined}
        />
        <Kpi
          title={t('Utilidad semanal de Walmart')}
          value={summary ? money(summary.profit_week) : placeholder}
          hint={t('Con el ritmo de los últimos {{days}} días', { days })}
        />
      </section>

      {loading && <EmptyChart>{t('Cargando…')}</EmptyChart>}

      {report && (
        <Card>
          <CardContent className="space-y-3 pt-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Segmented label={t('Filtrar')} value={kind} onChange={setKind} options={options} />
              <Button type="button" variant="outline" size="sm" onClick={() => downloadCsv('walmart-oportunidades.csv', rows.map(csvRow))} disabled={!rows.length}>
                <Download className="mr-1 size-4" aria-hidden="true" />
                {t('Descargar CSV')}
              </Button>
            </div>
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>SKU</TableHead>
                    <TableHead className="text-right">{t('Unid./semana')}</TableHead>
                    <TableHead className="text-right">{t('Utilidad/semana')}</TableHead>
                    <TableHead className="text-right">{t('Se pierde')}</TableHead>
                    <TableHead className="text-right">{t('En riesgo')}</TableHead>
                    <TableHead>{t('Qué pasa')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={6} className="text-muted-foreground py-8 text-center">
                        {t('Ningún SKU tiene problemas con este filtro.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {rows.map((r) => (
                    <TableRow key={r.sku}>
                      <TableCell>
                        <div className="font-mono text-xs">{r.sku}</div>
                        {r.product_name && <div className="text-muted-foreground max-w-56 truncate text-xs">{r.product_name}</div>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{r.units_week.toFixed(1)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(r.profit_week)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${r.leaking_week > 0 ? 'font-medium text-red-700 dark:text-red-300' : ''}`}>{r.leaking_week > 0 ? money(r.leaking_week) : '—'}</TableCell>
                      <TableCell className={`text-right tabular-nums ${r.at_risk_week > 0 ? 'text-amber-700 dark:text-amber-300' : ''}`}>{r.at_risk_week > 0 ? money(r.at_risk_week) : '—'}</TableCell>
                      <TableCell>
                        <div className="flex flex-col gap-1">
                          {r.issues.map((i) => (
                            <div key={i.code} className="flex items-center gap-2 text-xs">
                              <Pill label={i.kind === 'leaking' ? t('Se pierde') : t('En riesgo')} className={i.kind === 'leaking' ? PILL.red : PILL.amber} />
                              <span>{issueText(i)}</span>
                            </div>
                          ))}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
