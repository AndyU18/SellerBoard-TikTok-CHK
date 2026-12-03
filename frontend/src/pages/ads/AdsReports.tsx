import { useState } from 'react'

import { DataTable } from '@/components/ads/common'
import { DownloadButton } from '@/components/analytics/DownloadButton'
import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { CHIP, SELECT, TD, TH, formatMetric, lastDays } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext, type ReportDefinition, type ReportLevel, type ReportResponse, type SavedReport } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { msg, t } from '@/i18n'

const LEVELS: { id: ReportLevel; label: string }[] = [
  { id: 'advertiser', label: msg('Cuenta') },
  { id: 'campaign', label: msg('Campañas') },
  { id: 'adgroup', label: msg('Grupos de anuncios') },
  { id: 'ad', label: msg('Anuncios') },
]
const PRESETS = [7, 14, 30, 90]
const ACTIVE = 'bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900'
const TEXT_COLUMNS = new Set(['name', 'id', 'day'])

/** Constructor de reportes: nivel, métricas, periodo y por día; vista previa, exportación y reportes guardados. */
export function AdsReports({ ctx }: { ctx: AdsContext }) {
  const [level, setLevel] = useState<ReportLevel>('campaign')
  const [metrics, setMetrics] = useState<string[]>(ctx.status.default_metrics)
  const [daily, setDaily] = useState(false)
  const [days, setDays] = useState(30)
  const [custom, setCustom] = useState(false)
  const [range, setRange] = useState(lastDays(30))
  const [result, setResult] = useState<ReportResponse | null>(null)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saveName, setSaveName] = useState('')
  const [shared, setShared] = useState(false)
  const [savedVersion, setSavedVersion] = useState(0)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)
  const saved = useAsync(() => tiktokAds.savedReports(), [savedVersion])

  const window_ = custom ? range : lastDays(days)
  const definition: ReportDefinition = { level, metrics, daily, start: window_.start, end: window_.end }
  const invalid = metrics.length === 0 || window_.start > window_.end
  const kind = (id: string) => ctx.status.metrics.find((m) => m.id === id)?.kind

  // Se conserva el orden del catálogo al marcar o desmarcar.
  const toggleMetric = (id: string, on: boolean) =>
    setMetrics((cur) => ctx.status.metrics.map((m) => m.id).filter((m) => (m === id ? on : cur.includes(m))))

  async function run() {
    setRunning(true)
    setError(null)
    try {
      setResult(await tiktokAds.runReport(ctx.advertiserId, definition))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setRunning(false)
    }
  }

  async function save() {
    setSavedMessage(null)
    try {
      await tiktokAds.saveReport({ name: saveName.trim(), is_shared: shared, definition: { level, metrics, daily, days } })
      setSaveName('')
      setSavedVersion((v) => v + 1)
      setSavedMessage(t('Reporte guardado. Al aplicarlo se recalcula el periodo hasta hoy.'))
    } catch (e) {
      setSavedMessage(e instanceof Error ? e.message : String(e))
    }
  }

  function apply(r: SavedReport) {
    setLevel(r.definition.level)
    setMetrics(r.definition.metrics)
    setDaily(r.definition.daily)
    setDays(r.definition.days)
    setCustom(false)
    setResult(null)
  }

  async function remove(r: SavedReport) {
    if (!window.confirm(t('¿Borrar el reporte «{{name}}»?', { name: r.name }))) return
    try {
      await tiktokAds.deleteSavedReport(r.id)
      setSavedVersion((v) => v + 1)
    } catch (e) {
      setSavedMessage(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Constructor de reportes')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Nivel')}</span>
              <select className={SELECT} value={level} onChange={(e) => setLevel(e.target.value as ReportLevel)}>
                {LEVELS.map((l) => (
                  <option key={l.id} value={l.id}>
                    {t(l.label)}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Periodo')}</span>
              <div className="flex flex-wrap gap-1">
                {PRESETS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    aria-pressed={!custom && days === p}
                    className={`${CHIP} ${!custom && days === p ? ACTIVE : ''}`}
                    onClick={() => {
                      setCustom(false)
                      setDays(p)
                    }}
                  >
                    {t('{{p}} días', { p })}</button>
                ))}
                <button type="button" aria-pressed={custom} className={`${CHIP} ${custom ? ACTIVE : ''}`} onClick={() => setCustom(!custom)}>
                  {t('Fechas')}
                </button>
              </div>
            </div>
            {custom && (
              <>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-muted-foreground text-xs">{t('Desde')}</span>
                  <Input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} />
                </label>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-muted-foreground text-xs">{t('Hasta')}</span>
                  <Input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} />
                </label>
              </>
            )}
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={daily} onChange={(e) => setDaily(e.target.checked)} />
              {t('Desglosar por día')}
            </label>
          </div>

          <fieldset className="rounded-md border p-3">
            <legend className="px-1 text-xs font-medium">{t('Métricas')}</legend>
            <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-4">
              {ctx.status.metrics.map((m) => (
                <label key={m.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={metrics.includes(m.id)} onChange={(e) => toggleMetric(m.id, e.target.checked)} />
                  {t(m.label)}
                </label>
              ))}
            </div>
            <p className="text-muted-foreground mt-2 text-xs">
              {t('Las razones (CTR, CPC, CPM, costo por conversión) se recalculan desde las sumas, así filas y totales cuadran.')}
            </p>
          </fieldset>

          {invalid && <Callout tone="danger">{metrics.length === 0 ? t('Elige al menos una métrica.') : t('La fecha inicial no puede ser posterior a la final.')}</Callout>}
          <div className="flex flex-wrap items-start gap-2">
            <Button type="button" onClick={run} disabled={invalid || running}>
              {running ? t('Generando…') : t('Generar reporte')}
            </Button>
            <DownloadButton label={t('Descargar CSV')} disabled={invalid} onDownload={() => tiktokAds.exportReport(ctx.advertiserId, definition, 'csv')} />
            <DownloadButton label={t('Descargar Excel')} disabled={invalid} onDownload={() => tiktokAds.exportReport(ctx.advertiserId, definition, 'xlsx')} />
          </div>
          <ErrorAlert message={error} />
        </CardContent>
      </Card>

      {result && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t('Resultado · {{start}} a {{end}} · {{length}} fila(s)', { start: result.window.start, end: result.window.end, length: result.rows.length })}</CardTitle>
          </CardHeader>
          <CardContent>
            {result.rows.length === 0 ? (
              <Callout tone="info">{t('TikTok no devolvió filas para este nivel y periodo (la cuenta no tuvo entrega o aún no tiene campañas).')}</Callout>
            ) : (
              <DataTable
                maxHeight="max-h-[30rem]"
                head={result.columns.map((c) => (
                  <th key={c.key} className={`${TH} ${TEXT_COLUMNS.has(c.key) ? '' : 'text-right'}`}>
                    {t(c.label)}
                  </th>
                ))}
              >
                {result.rows.map((r, i) => (
                  <tr key={i} className="border-t">
                    {result.columns.map((c) => (
                      <td key={c.key} className={`${TD} ${TEXT_COLUMNS.has(c.key) ? '' : 'text-right tabular-nums'}`}>
                        {TEXT_COLUMNS.has(c.key) ? String(r[c.key] ?? '—') : formatMetric(kind(c.key), r[c.key] as number | null)}
                      </td>
                    ))}
                  </tr>
                ))}
                <tr className="border-t-2 bg-slate-50 font-semibold dark:bg-slate-900">
                  {result.columns.map((c, i) => (
                    <td key={c.key} className={`${TD} ${TEXT_COLUMNS.has(c.key) ? '' : 'text-right tabular-nums'}`}>
                      {i === 0 ? t('Total') : c.key in result.totals ? formatMetric(kind(c.key), result.totals[c.key]) : ''}
                    </td>
                  ))}
                </tr>
              </DataTable>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Reportes guardados')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Guardar la configuración actual como')}</span>
              <Input className="w-64" maxLength={80} value={saveName} onChange={(e) => setSaveName(e.target.value)} placeholder={t('Ej. Semanal por campaña')} />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} />
              {t('Compartir con el equipo')}
            </label>
            <Button type="button" variant="outline" disabled={!saveName.trim() || metrics.length === 0} onClick={save}>
              {t('Guardar')}
            </Button>
          </div>
          {savedMessage && <Callout tone="info">{savedMessage}</Callout>}
          <ErrorAlert message={saved.error} />
          {(saved.data ?? []).length === 0 ? (
            <p className="text-muted-foreground text-sm">{t('Todavía no hay reportes guardados.')}</p>
          ) : (
            <ul className="divide-y rounded-md border text-sm">
              {saved.data?.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 p-2">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">
                      {r.name}
                      {r.is_shared && <span className="text-muted-foreground ml-2 text-xs">{t('compartido{{v}}', { v: r.owner_email ? ` · ${r.owner_email}` : '' })}</span>}
                    </div>
                    <div className="text-muted-foreground text-xs">
                      {t('{{v}} · {{length}} métricas · últimos {{days}} días{{v2}}', { v: LEVELS.find((l) => l.id === r.definition.level)?.label, length: r.definition.metrics.length, days: r.definition.days, v2: r.definition.daily ? t('· por día') : '' })}
                    </div>
                  </div>
                  <Button type="button" size="sm" variant="outline" onClick={() => apply(r)}>
                    {t('Aplicar')}
                  </Button>
                  {r.can_edit && (
                    <Button type="button" size="sm" variant="outline" onClick={() => remove(r)}>
                      {t('Borrar')}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
