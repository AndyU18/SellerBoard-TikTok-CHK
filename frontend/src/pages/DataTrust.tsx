// Vista "Confianza en las cifras": qué tan completo y fresco está el dato detrás de cada KPI del encabezado.
// Importado por App.tsx. API: GET /api/data-trust (ver lib/dataTrust.ts). Las insignias viven en components/DataTrustBadge.tsx.
import { Callout, ErrorAlert, Hint, Kpi, Pill } from '@/components/analytics/ui'
import { issueText, issueTitle, LEVEL_LABEL, LEVEL_STYLE } from '@/components/DataTrustBadge'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { CHANNEL_LABEL, type Channel, type Filters } from '@/lib/api'
import { dataTrust, type TrustKpi, type TrustLevel } from '@/lib/dataTrust'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const channelName = (c: string) => CHANNEL_LABEL[c as Channel] ?? c

const KPI_ORDER: TrustKpi[] = ['net_sales', 'units', 'refunds', 'ads', 'net_profit', 'shipping', 'fees', 'cogs', 'contribution']

/** Nombre de cada KPI, igual que en el encabezado (cada rama es un literal para el chequeo de idiomas). */
function kpiName(k: TrustKpi): string {
  switch (k) {
    case 'net_sales':
      return t('Ventas netas')
    case 'units':
      return t('Unidades')
    case 'refunds':
      return t('Reembolsos')
    case 'ads':
      return t('Publicidad')
    case 'net_profit':
      return t('Ganancia neta')
    case 'shipping':
      return t('Costos de envío')
    case 'fees':
      return t('Tarifas de la plataforma')
    case 'cogs':
      return t('Costo de mercancía (COGS)')
    case 'contribution':
      return t('Margen de contribución')
  }
}

const levelPill = (level: TrustLevel) => <Pill label={LEVEL_LABEL[level]()} className={LEVEL_STYLE[level]} />

export function DataTrust({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const scope = useScope()
  const description = useScopeDescription()
  const filters: Filters = { ...scope.range, channel: scope.channelParam, account: scope.account, skus: scope.filters.skus, family: scope.filters.family }
  const data = useAsync(() => dataTrust.report(filters), [
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
    scope.filters.skus,
    scope.filters.family,
  ])
  const report = data.data
  const loading = data.loading && !report
  const s = report?.summary
  const placeholder = loading ? t('Cargando…') : '—'
  const missing = report?.issues.find((i) => i.code === 'missing_cost')

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Confianza en las cifras')}</h1>
        <p className="text-muted-foreground text-sm">{description}</p>
        <Hint>
          {t('Cada indicador del encabezado lleva una insignia cuando su dato es parcial, está atrasado o le falta información (por ejemplo, costo). Aquí ves el detalle de lo que afecta a cada cifra, con los mismos filtros que estás usando.')}
        </Hint>
      </header>

      <ErrorAlert message={data.error} />

      {s && s.level !== 'ok' && (
        <Callout tone={s.level === 'danger' ? 'danger' : s.level === 'warning' ? 'warning' : 'info'}>
          {t('{{n}} de {{total}} indicadores tienen avisos de calidad. Lee las cifras marcadas con cuidado antes de decidir con ellas.', {
            n: s.kpis_affected,
            total: s.kpis_total,
          })}
        </Callout>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi title={t('Indicadores con aviso')} value={s ? `${s.kpis_affected} / ${s.kpis_total}` : placeholder} hint={t('De los que muestra el encabezado')} />
        <Kpi title={t('Poco confiables')} value={s ? count(s.danger) : placeholder} hint={t('Datos atrasados o con mucha información faltante')} className={s && s.danger > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Parciales')} value={s ? count(s.warning) : placeholder} hint={t('Con datos incompletos')} className={s && s.warning > 0 ? 'text-amber-600 dark:text-amber-400' : ''} />
        <Kpi title={t('Con matices')} value={s ? count(s.info) : placeholder} hint={t('Cifras que aún pueden cambiar')} />
      </div>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <h2 className="text-lg font-medium">{t('Qué afecta a cada indicador')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Indicador')}</TableHead>
                <TableHead>{t('Confianza')}</TableHead>
                <TableHead>{t('Motivos')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {KPI_ORDER.map((k) => {
                const hit = report?.kpis[k]
                return (
                  <TableRow key={k}>
                    <TableCell className="font-medium">{kpiName(k)}</TableCell>
                    <TableCell>{hit ? levelPill(hit.level) : placeholder}</TableCell>
                    <TableCell className="text-sm">
                      {hit && hit.issues.length > 0 ? hit.issues.map(issueTitle).join(' · ') : hit ? '—' : ''}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <h2 className="text-lg font-medium">{t('Detalle de los avisos')}</h2>
          {(report?.issues.length ?? 0) === 0 && (
            <p className="text-muted-foreground text-sm">{loading ? t('Cargando…') : t('No hay avisos: los datos de este rango se ven completos y al día.')}</p>
          )}
          <ul className="space-y-3">
            {report?.issues.map((i) => (
              <li key={i.code} className="rounded-md border p-3">
                <div className="flex flex-wrap items-center gap-2">
                  {levelPill(i.level)}
                  <span className="font-medium">{issueTitle(i.code)}</span>
                </div>
                <p className="mt-1 text-sm">{issueText(i)}</p>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {missing && missing.code === 'missing_cost' && (
        <Card>
          <CardContent className="space-y-3 pt-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-medium">{t('SKU vendidos sin costo')}</h2>
              {onNavigate && (
                <Button size="sm" variant="outline" onClick={() => onNavigate('costs')}>
                  {t('Cargar costos')}
                </Button>
              )}
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>SKU</TableHead>
                  <TableHead className="text-right">{t('Unidades')}</TableHead>
                  <TableHead className="text-right">{t('Ventas')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {missing.skus.map((x) => (
                  <TableRow key={x.sku}>
                    <TableCell className="font-medium">{x.sku}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(x.units)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(x.sales)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {missing.sku_count > missing.skus.length && (
              <p className="text-muted-foreground text-xs">
                {t('Se muestran los {{shown}} con más ventas de {{total}} SKU sin costo.', { shown: missing.skus.length, total: missing.sku_count })}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="space-y-3 pt-6">
          <h2 className="text-lg font-medium">{t('Frescura por canal')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Último día con datos')}</TableHead>
                <TableHead className="text-right">{t('Atraso (días)')}</TableHead>
                <TableHead className="text-right">{t('Días con datos')}</TableHead>
                <TableHead className="text-right">{t('Días sin datos')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(report?.channels ?? []).map((c) => (
                <TableRow key={c.channel}>
                  <TableCell className="font-medium">{channelName(c.channel)}</TableCell>
                  <TableCell>{c.last_day ?? '—'}</TableCell>
                  <TableCell className={`text-right tabular-nums ${(c.stale_days ?? 0) >= 2 ? 'font-semibold text-red-600 dark:text-red-400' : ''}`}>{c.stale_days ?? '—'}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.days_with_data)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.gap_days)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
