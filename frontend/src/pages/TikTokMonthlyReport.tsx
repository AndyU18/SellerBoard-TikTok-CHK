import { useMemo, useState } from 'react'

import { DownloadButton } from '@/components/analytics/DownloadButton'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ChannelFilter, SkuFilter } from '@/components/reports/ReportFilters'
import { TemplateBar } from '@/components/reports/TemplateBar'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  columnsOf,
  downloadReport,
  formatCell,
  monthRange,
  tiktokReportApi,
  type ChannelId,
  type FamilyId,
  type FilterScope,
  type PeriodMode,
  type Report,
  type ReportCatalog,
  type ReportFilters,
  type ReportRequest,
  type ReportSection,
  type ReportTemplate,
  type TemplateConfig,
} from '@/lib/tiktokMonthlyReport'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const SELECT = 'h-9 rounded-md border bg-white px-2 text-sm dark:bg-slate-900'
const CHIP = 'rounded-md border px-3 py-1.5 text-sm hover:bg-slate-100 dark:hover:bg-slate-800'
const PREVIEW_ROWS = 25

const SCOPE_TEXT: Record<FilterScope, string> = { full: t('sí'), partial: 'parcial', store: t('nivel tienda') }

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

function previousMonth(): string {
  const n = new Date()
  const d = new Date(n.getFullYear(), n.getMonth() - 1, 1)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`
}

function todayIso(): string {
  const n = new Date()
  return `${n.getFullYear()}-${pad(n.getMonth() + 1)}-${pad(n.getDate())}`
}

/** ¿La ventana es un mes calendario completo? */
function isFullMonth(start: string, end: string): boolean {
  return start.endsWith('-01') && monthRange(start.slice(0, 7)).end === end
}

/** Hojas, tablas y métricas elegidas; si están todas, el request no las manda (= todas). */
type Selection = { sections: Set<string>; tables: Set<string>; metrics: Set<string> }

function fullSelection(cat: ReportCatalog): Selection {
  return {
    sections: new Set(cat.sections.map((s) => s.id)),
    tables: new Set(cat.sections.flatMap((s) => s.tables.map((tt) => tt.id))),
    metrics: new Set(cat.metrics.map((m) => m.id)),
  }
}

function toggle(set: Set<string>, id: string, on: boolean): Set<string> {
  const next = new Set(set)
  if (on) next.add(id)
  else next.delete(id)
  return next
}

const sameSet = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every((x) => b.has(x))

/** Qué tipos de filtro están activos: producto (familia o SKU) y canal. */
type ActiveFilters = { product: boolean; channel: boolean }

function ScopeBadge({ label, scope }: { label: string; scope: FilterScope }) {
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-xs ${
        scope === 'store'
          ? 'bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-100'
          : 'bg-slate-100 dark:bg-slate-800'
      }`}
    >
      {label}: {SCOPE_TEXT[scope]}
    </span>
  )
}

// --------------------------------------------------------------------------------------- selector de contenido
function SectionPicker({
  cat,
  sel,
  setSel,
  active,
}: {
  cat: ReportCatalog
  sel: Selection
  setSel: (s: Selection) => void
  active: ActiveFilters
}) {
  const [open, setOpen] = useState<string | null>(null)
  const activeCount = Number(active.product) + Number(active.channel)
  return (
    <ul className="divide-y rounded-md border">
      {cat.sections.map((s) => {
        const on = sel.sections.has(s.id)
        const picked = s.tables.filter((tt) => sel.tables.has(tt.id)).length
        const expanded = open === s.id
        return (
          <li key={s.id} className="p-2">
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex flex-1 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={on}
                  onChange={(e) => setSel({ ...sel, sections: toggle(sel.sections, s.id, e.target.checked) })}
                />
                <span className="font-medium">{s.sheet}</span>
                <span className="text-muted-foreground hidden md:inline">{tb(s.title)}</span>
              </label>
              {active.product && <ScopeBadge label={t('producto')} scope={s.product_scope} />}
              {active.channel && <ScopeBadge label={t('canal')} scope={s.channel_scope} />}
              <button
                type="button"
                className="text-xs text-blue-700 hover:underline dark:text-blue-300"
                aria-expanded={expanded}
                onClick={() => setOpen(expanded ? null : s.id)}
              >
                {t('{{picked}}/{{length}} tablas {{v}}', { picked, length: s.tables.length, v: expanded ? '▲' : '▼' })}
              </button>
            </div>
            {expanded && (
              <div className="mt-2 ml-6 space-y-2">
                <div className="grid gap-1 sm:grid-cols-2">
                  {s.tables.map((tt) => (
                    <label key={tt.id} className="flex items-start gap-2 text-sm">
                      <input
                        type="checkbox"
                        className="mt-1"
                        checked={sel.tables.has(tt.id)}
                        disabled={!on}
                        onChange={(e) => setSel({ ...sel, tables: toggle(sel.tables, tt.id, e.target.checked) })}
                      />
                      <span>{tt.name}</span>
                    </label>
                  ))}
                </div>
                {s.id === 'S02' && (
                  <fieldset className="rounded-md border p-2">
                    <legend className="px-1 text-xs font-medium">{t('Métricas de la comparativa')}</legend>
                    <div className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
                      {cat.metrics.map((m) => {
                        const misses =
                          Number(active.product && !m.product_filtered) + Number(active.channel && !m.channel_filtered)
                        return (
                          <label key={m.id} className="flex items-start gap-2 text-xs">
                            <input
                              type="checkbox"
                              className="mt-0.5"
                              checked={sel.metrics.has(m.id)}
                              disabled={!on || !sel.tables.has('S02.glance')}
                              onChange={(e) => setSel({ ...sel, metrics: toggle(sel.metrics, m.id, e.target.checked) })}
                            />
                            <span>
                              {t(m.label)}
                              {misses > 0 && (
                                <span className="text-amber-700 dark:text-amber-300">
                                  {' '}
                                  ({misses === activeCount ? t('nivel tienda') : t('filtro parcial')})
                                </span>
                              )}
                            </span>
                          </label>
                        )
                      })}
                    </div>
                  </fieldset>
                )}
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}

// --------------------------------------------------------------------------------------- vista previa
function SheetPreview({ section }: { section: ReportSection }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-lg font-semibold">{tb(section.title)}</h3>
        <span className="rounded bg-amber-100 dark:bg-amber-950 px-1.5 py-0.5 text-xs font-medium text-amber-900 dark:text-amber-300">{tb(section.label)}</span>
      </div>
      <ul className="space-y-1 text-xs">
        {section.notes.map((n, i) => (
          <li
            key={i}
            className={
              n.includes('ERROR') || n.includes('PENDIENTE')
                ? 'rounded bg-red-50 px-2 py-1 text-red-900 dark:bg-red-950/40 dark:text-red-100'
                : 'text-muted-foreground'
            }
          >
            • {tb(n)}
          </li>
        ))}
      </ul>
      {section.tables.length === 0 && <p className="text-muted-foreground text-sm">{t('Sin tablas seleccionadas.')}</p>}
      {section.tables.map((tt) => {
        const cols = columnsOf(tt.rows)
        const total = tt.total_rows ?? tt.rows.length
        return (
          <div key={tt.id} className="space-y-1">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="text-sm font-medium">{tt.name}</h4>
              <span className="text-muted-foreground text-xs">
                {total > tt.rows.length ? t('Mostrando {{length}} de {{total}} filas', { length: tt.rows.length, total }) : `${total} fila(s)`}
              </span>
            </div>
            {tt.rows.length === 0 ? (
              <p className="text-muted-foreground text-xs">{t('(sin filas en el periodo)')}</p>
            ) : (
              <div className="max-h-96 overflow-auto rounded-md border">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-slate-100 dark:bg-slate-800">
                    <tr>
                      {cols.map((c) => (
                        <th key={c} scope="col" className="px-2 py-1 text-left font-medium whitespace-nowrap">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {tt.rows.map((row, i) => (
                      <tr key={i} className="border-t">
                        {cols.map((c) => {
                          const v = row[c] ?? null
                          return (
                            <td
                              key={c}
                              className={`px-2 py-1 whitespace-nowrap ${typeof v === 'number' ? 'text-right tabular-nums' : ''}`}
                            >
                              {formatCell(c, v)}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function MetaPanel({ report }: { report: Report }) {
  const m = report.meta
  return (
    <div className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2 lg:grid-cols-3">
      <span>
        <b>{t('Ventana:')}</b> {t('{{a}} a {{b}}', { a: m.window[0], b: m.window[1] })}
      </span>
      <span>
        <b>{t('Comparación:')}</b> {t('{{a}} a {{b}}', { a: m.previous_window[0], b: m.previous_window[1] })}
      </span>
      <span>
        <b>{t('Órdenes cargadas:')}</b> {m.orders_loaded.toLocaleString('en-US')}
      </span>
      <span className="sm:col-span-2 lg:col-span-3">
        <b>{t('Filtros:')}</b> {m.filters?.length ? m.filters.join(' · ') : t('ninguno (tienda completa)')}
      </span>
      <span>
        <b>{t('Órdenes en la base:')}</b> {t('{{a}} a {{b}}', { a: m.first_order_day ?? '—', b: m.last_order_day ?? '—' })}
      </span>
      <span>
        <b>{t('Analytics hasta:')}</b> {m.last_analytics_day ?? '—'} · <b>{t('Liquidación hasta:')}</b> {m.last_settlement_fee ?? '—'}
      </span>
    </div>
  )
}

// --------------------------------------------------------------------------------------- página
export function TikTokMonthlyReport() {
  const catalog = useAsync(() => tiktokReportApi.catalog(), [])
  const [templatesVersion, setTemplatesVersion] = useState(0)
  const templates = useAsync(() => tiktokReportApi.templates(), [templatesVersion])
  const [templateId, setTemplateId] = useState('')

  const [month, setMonth] = useState(previousMonth)
  const [custom, setCustom] = useState(false)
  const [range, setRange] = useState(() => monthRange(previousMonth()))
  const [compareCustom, setCompareCustom] = useState(false)
  const [prev, setPrev] = useState({ start: '', end: '' })
  const [family, setFamily] = useState<FamilyId | ''>('')
  const [includeCancelled, setIncludeCancelled] = useState(true)
  const [skus, setSkus] = useState<string[]>([])
  const [channels, setChannels] = useState<ChannelId[] | null>(null)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [selState, setSel] = useState<Selection | null>(null)

  const [report, setReport] = useState<Report | null>(null)
  const [reportKey, setReportKey] = useState<string | null>(null)
  const [tab, setTab] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const cat = catalog.data
  const sel = useMemo(() => selState ?? (cat ? fullSelection(cat) : null), [selState, cat])
  const win = custom ? range : monthRange(month)
  const active: ActiveFilters = { product: Boolean(family || skus.length), channel: channels !== null }

  /** Filtros y selección actuales (sin fechas): lo que comparten la petición y las plantillas. */
  const filters: ReportFilters | null = useMemo(() => {
    if (!cat || !sel) return null
    const all = fullSelection(cat)
    return {
      ...(family ? { family } : {}),
      include_cancelled: includeCancelled,
      ...(skus.length ? { skus } : {}),
      ...(channels !== null ? { channels } : {}),
      ...(sameSet(sel.sections, all.sections) ? {} : { sections: [...sel.sections] }),
      ...(sameSet(sel.tables, all.tables) ? {} : { tables: [...sel.tables] }),
      ...(sameSet(sel.metrics, all.metrics) ? {} : { metrics: [...sel.metrics] }),
    }
  }, [cat, sel, family, includeCancelled, skus, channels])

  const compare = compareCustom && prev.start && prev.end ? { prev_start: prev.start, prev_end: prev.end } : {}
  const request: ReportRequest | null = filters ? { ...filters, start: win.start, end: win.end, ...compare } : null

  const problems: string[] = []
  if (!win.start || !win.end) problems.push(t('Elige la ventana del reporte.'))
  else if (win.start > win.end) problems.push(t('La fecha inicial no puede ser posterior a la final.'))
  if (compareCustom && (!prev.start || !prev.end)) problems.push(t('Completa las dos fechas de la comparación.'))
  else if (compareCustom && prev.start > prev.end) problems.push(t('La comparación tiene las fechas al revés.'))
  if (channels !== null && channels.length === 0) problems.push(t('Marca al menos un canal de atribución.'))
  if (sel && sel.sections.size === 0) problems.push(t('Elige al menos una hoja.'))
  const blocked = !request || problems.length > 0
  const stale = report !== null && request !== null && JSON.stringify(request) !== reportKey

  const today = todayIso()
  let suggestedPeriod: PeriodMode = 'custom'
  if (!custom && month === previousMonth()) suggestedPeriod = 'previous_month'
  else if (custom && range.start === `${today.slice(0, 7)}-01` && range.end === today) suggestedPeriod = 'current_month'

  const buildConfig = (period: PeriodMode): TemplateConfig => ({
    ...(filters ?? { include_cancelled: true }),
    period,
    ...(period === 'custom' ? { start: win.start, end: win.end } : {}),
    ...compare,
  })

  function applyTemplate(tt: ReportTemplate) {
    if (!cat) return
    const c = tt.config
    const [start, end] = tt.window
    if (isFullMonth(start, end)) {
      setCustom(false)
      setMonth(start.slice(0, 7))
    } else {
      setCustom(true)
      setRange({ start, end })
    }
    setCompareCustom(Boolean(c.prev_start && c.prev_end))
    setPrev({ start: c.prev_start ?? '', end: c.prev_end ?? '' })
    setFamily(c.family ?? '')
    setIncludeCancelled(c.include_cancelled)
    setSkus(c.skus ?? [])
    setChannels(c.channels ?? null)
    setShowAdvanced(Boolean(c.skus?.length || c.channels))
    const all = fullSelection(cat)
    setSel({
      sections: c.sections ? new Set(c.sections) : all.sections,
      tables: c.tables ? new Set(c.tables) : all.tables,
      metrics: c.metrics ? new Set(c.metrics) : all.metrics,
    })
  }

  async function runPreview() {
    if (!request) return
    setLoading(true)
    setError(null)
    try {
      const r = await tiktokReportApi.preview(request, PREVIEW_ROWS)
      setReport(r)
      setReportKey(JSON.stringify(request))
      setTab(r.sections[0]?.id ?? null)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('No se pudo generar la vista previa'))
    } finally {
      setLoading(false)
    }
  }

  const current = report?.sections.find((s) => s.id === tab) ?? report?.sections[0]
  const advancedCount = Number(skus.length > 0) + Number(channels !== null)

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{t('Reporte mensual de TikTok Shop')}</h1>
        <Hint>
          {t('Todos los datos de la guía de la presentación mensual, una hoja por diapositiva. Parte de una plantilla o elige periodo, filtros y hojas; revisa la vista previa y descarga en Excel o CSV.')}
        </Hint>
      </div>
      <ErrorAlert message={catalog.error} />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Plantillas')}</CardTitle>
        </CardHeader>
        <CardContent>
          <TemplateBar
            templates={templates.data}
            loading={templates.loading}
            error={templates.error}
            selectedId={templateId}
            onSelect={setTemplateId}
            onApply={applyTemplate}
            buildConfig={buildConfig}
            suggestedPeriod={suggestedPeriod}
            onSaved={(id) => {
              setTemplateId(id)
              setTemplatesVersion((v) => v + 1)
            }}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t('Periodo y filtros')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            {!custom ? (
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Mes')}</span>
                <Input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
              </label>
            ) : (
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
            <button
              type="button"
              className={CHIP}
              onClick={() => {
                if (!custom) setRange(monthRange(month))
                setCustom(!custom)
              }}
            >
              {custom ? t('Usar mes completo') : t('Rango personalizado')}
            </button>
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-muted-foreground text-xs">{t('Familia de producto')}</span>
              <select className={SELECT} value={family} onChange={(e) => setFamily(e.target.value as FamilyId | '')}>
                <option value="">{t('Todas (tienda completa)')}</option>
                {cat?.families.map((f) => (
                  <option key={f.id} value={f.id}>
                    {t(f.label)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={includeCancelled} onChange={(e) => setIncludeCancelled(e.target.checked)} />
              {t('Incluir canceladas (como Seller Center)')}
            </label>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={compareCustom} onChange={(e) => setCompareCustom(e.target.checked)} />
              {t('Comparar contra otra ventana')}
            </label>
            {compareCustom ? (
              <>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-muted-foreground text-xs">{t('Comparación desde')}</span>
                  <Input type="date" value={prev.start} onChange={(e) => setPrev({ ...prev, start: e.target.value })} />
                </label>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-muted-foreground text-xs">{t('hasta')}</span>
                  <Input type="date" value={prev.end} onChange={(e) => setPrev({ ...prev, end: e.target.value })} />
                </label>
              </>
            ) : (
              <span className="text-muted-foreground text-xs">
                {t('Se compara contra el mes anterior (o la ventana del mismo largo justo antes).')}
              </span>
            )}
          </div>

          <div>
            <button
              type="button"
              className="text-sm text-blue-700 hover:underline dark:text-blue-300"
              aria-expanded={showAdvanced}
              onClick={() => setShowAdvanced(!showAdvanced)}
            >{t('Filtros avanzados: SKU y canal{{v}} {{v2}}', { v: advancedCount > 0 ? t(' ({{n}} activo/s)', { n: advancedCount }) : '', v2: showAdvanced ? '▲' : '▼' })}
            </button>
            {showAdvanced && cat && (
              <div className="mt-3 grid gap-3 lg:grid-cols-[2fr_1fr]">
                <SkuFilter start={win.start} end={win.end} selected={skus} onChange={setSkus} />
                <ChannelFilter cat={cat} selected={channels} onChange={setChannels} />
              </div>
            )}
          </div>

          {(active.product || active.channel) && (
            <Callout tone="info">
              {t('Los filtros de producto y canal aplican a lo que tiene ese dato (órdenes, afiliados, muestras, P&L). En el P&L, fees, comisiones y envío se cobran por orden completa: con filtro de SKU se prorratean por la parte de la venta de los SKU elegidos. Analytics, campañas, videos, LIVE y pagos son nivel tienda; cada hoja lo indica.')}
            </Callout>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">{t('Hojas e indicadores')}</CardTitle>
          {cat && (
            <div className="flex flex-wrap gap-1">
              <button type="button" className={CHIP} onClick={() => setSel(fullSelection(cat))}>
                {t('Todo (presentación completa)')}
              </button>
              <button type="button" className={CHIP} onClick={() => setSel({ ...fullSelection(cat), sections: new Set() })}>
                {t('Ninguna hoja')}
              </button>
            </div>
          )}
        </CardHeader>
        <CardContent>
          {catalog.loading && <p className="text-muted-foreground text-sm">{t('Cargando catálogo…')}</p>}
          {cat && sel && <SectionPicker cat={cat} sel={sel} setSel={setSel} active={active} />}
        </CardContent>
      </Card>

      {problems.map((p) => (
        <Callout key={p} tone="danger">
          {p}
        </Callout>
      ))}

      <div className="flex flex-wrap items-start gap-3">
        <Button type="button" disabled={blocked || loading} onClick={runPreview}>
          {loading ? t('Generando…') : report ? t('Actualizar vista previa') : t('Generar vista previa')}
        </Button>
        <DownloadButton
          label={t('Descargar Excel')}
          variant="default"
          disabled={blocked}
          onDownload={() => downloadReport(request as ReportRequest, 'xlsx')}
        />
        <DownloadButton
          label={t('Descargar CSV (ZIP)')}
          disabled={blocked}
          onDownload={() => downloadReport(request as ReportRequest, 'csv')}
        />
      </div>
      <ErrorAlert message={error} />

      {report && (
        <Card>
          <CardHeader className="space-y-2">
            <CardTitle className="text-base">{t('Vista previa ({{PREVIEW_ROWS}} filas por tabla)', { PREVIEW_ROWS })}</CardTitle>
            <MetaPanel report={report} />
          </CardHeader>
          <CardContent className="space-y-4">
            {stale && <Callout tone="warning">{t('Cambiaste filtros u hojas: la vista previa ya no refleja la selección.')}</Callout>}
            <div className="flex flex-wrap gap-1 border-b pb-2" role="tablist" aria-label={t('Hojas del reporte')}>
              {report.sections.map((s) => {
                const hasError = s.notes.some((n) => n.includes('ERROR'))
                const isActive = current?.id === s.id
                return (
                  <button
                    key={s.id}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    onClick={() => setTab(s.id)}
                    className={`rounded-md px-2.5 py-1 text-xs ${
                      isActive
                        ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                        : 'border hover:bg-slate-100 dark:hover:bg-slate-800'
                    } ${hasError ? 'ring-1 ring-red-500' : ''}`}
                  >
                    {s.sheet}
                  </button>
                )
              })}
            </div>
            {current && <SheetPreview section={current} />}
          </CardContent>
        </Card>
      )}

      {cat && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t('Datos que no exponen las APIs (se llenan a mano)')}</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left">
                    <th scope="col" className="py-1 pr-3">
                      {t('Diapositiva')}
                    </th>
                    <th scope="col" className="py-1 pr-3">
                      {t('Fuente')}
                    </th>
                    <th scope="col" className="py-1">
                      {t('Qué falta')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {cat.manual.map((m) => (
                    <tr key={m.source} className="border-t align-top">
                      <td className="py-1 pr-3 whitespace-nowrap">{m.slides}</td>
                      <td className="py-1 pr-3">{tb(m.source)}</td>
                      <td className="py-1">{tb(m.missing)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
