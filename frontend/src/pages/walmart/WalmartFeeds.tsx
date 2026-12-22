import { useMemo, useState } from 'react'

import { HBarChart, type HBarRow } from '@/components/analytics/HBarChart'
import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, pct1 } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { type FeedView, walmartQuality } from '@/lib/walmartQuality'

import { CsvButton, PageTitle, SearchBox } from './walmartUi'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'

const UNKNOWN_TYPE = t('Sin tipo')
const DAY_LENGTH = 10 // "YYYY-MM-DD" dentro de una fecha ISO
const STACK = 'items'

/** Estado de Walmart (en mayúsculas) -> etiqueta y color de la insignia. */
const STATUS_PILL: Record<string, { label: string; className: string }> = {
  PROCESSED: { label: t('Procesada'), className: PILL.green },
  ERROR: { label: t('Con error'), className: PILL.red },
  FAILED: { label: t('Fallida'), className: PILL.red },
  RECEIVED: { label: t('Recibida'), className: PILL.blue },
  INPROGRESS: { label: t('En proceso'), className: PILL.blue },
}

function StatusPill({ status }: { status: string | null }) {
  const key = (status ?? '').toUpperCase()
  const p = STATUS_PILL[key] ?? { label: status ?? t('Sin estado'), className: PILL.slate }
  return <Pill label={p.label} className={p.className} />
}

const dateTime = (iso: string | null) => (iso ? iso.slice(0, 16).replace('T', ' ') : '—')
type FeedDay = { date: string; feeds: number; with_failures: number }
/** Por semana o mes, las cargas y las que traen fallos se suman. */
const DAY_SPEC: AggregateSpec<FeedDay> = { dateKey: 'date', sum: ['feeds', 'with_failures'] }

/** Cargas por día: total y las que traen fallos (el día se toma de la fecha ISO de la carga). */
function feedsPerDay(feeds: FeedView[]) {
  const byDay = new Map<string, { date: string; feeds: number; with_failures: number }>()
  for (const f of feeds) {
    if (!f.feed_date) continue
    const date = f.feed_date.slice(0, DAY_LENGTH)
    const cur = byDay.get(date) ?? { date, feeds: 0, with_failures: 0 }
    cur.feeds += 1
    if (f.items_failed > 0) cur.with_failures += 1
    byDay.set(date, cur)
  }
  return [...byDay.values()].sort((a, b) => a.date.localeCompare(b.date))
}

const DAY_SERIES: ComboSeries[] = [
  { key: 'with_failures', label: t('Con fallos'), type: 'bar', color: COLOR.bad, format: count },
  { key: 'feeds', label: t('Cargas'), type: 'line', color: COLOR.blue, format: count },
]

function FeedsTable({ feeds, loading, emptyText }: { feeds: FeedView[]; loading: boolean; emptyText: string }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Fecha')}</TableHead>
          <TableHead>{t('Tipo')}</TableHead>
          <TableHead>{t('Estado')}</TableHead>
          <TableHead className="text-right">{t('Recibidos')}</TableHead>
          <TableHead className="text-right">{t('Correctos')}</TableHead>
          <TableHead className="text-right">{t('Fallidos')}</TableHead>
          <TableHead className="text-right">{t('En proceso')}</TableHead>
          <TableHead>{t('ID de carga')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {feeds.length === 0 && (
          <TableRow>
            <TableCell colSpan={8} className="text-muted-foreground py-8 text-center">
              {loading ? t('Cargando…') : emptyText}
            </TableCell>
          </TableRow>
        )}
        {feeds.map((f) => (
          <TableRow key={f.feed_id} className={f.items_failed > 0 ? 'bg-red-50 dark:bg-red-950/60' : ''}>
            <TableCell className="whitespace-nowrap">{dateTime(f.feed_date)}</TableCell>
            <TableCell>{f.feed_type ?? UNKNOWN_TYPE}</TableCell>
            <TableCell>
              <StatusPill status={f.status} />
            </TableCell>
            <TableCell className="text-right">{count(f.items_received)}</TableCell>
            <TableCell className="text-right">{count(f.items_succeeded)}</TableCell>
            <TableCell className={`text-right ${f.items_failed > 0 ? 'font-medium text-red-700 dark:text-red-300' : ''}`}>{count(f.items_failed)}</TableCell>
            <TableCell className="text-right">{count(f.items_processing)}</TableCell>
            <TableCell className="font-mono text-xs">{f.feed_id}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function WalmartFeeds() {
  const { preset } = useScope()
  const days = daysFromPreset(preset)
  const scope = useScopeDescription()
  const state = useAsync(() => walmartQuality.feeds(days), [days])
  const d = state.data
  const s = d?.summary
  const [search, setSearch] = useState('')
  const empty = (msg: string) => <EmptyChart>{state.loading ? t('Cargando…') : msg}</EmptyChart>

  const typeRows = useMemo<HBarRow[]>(
    () => (d?.by_type ?? []).map((tt) => ({ id: tt.feed_type, label: tt.feed_type, succeeded: tt.succeeded, failed: tt.failed })),
    [d?.by_type],
  )
  const perDayRaw = useMemo(() => feedsPerDay(d?.recent ?? []), [d?.recent])
  const period = usePeriodSeries(perDayRaw, DAY_SPEC)
  const perDay = period.data
  const recent = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return (d?.recent ?? []).filter((f) => !needle || (f.feed_type ?? '').toLowerCase().includes(needle) || f.feed_id.toLowerCase().includes(needle))
  }, [d?.recent, search])
  const failing = d?.with_failures ?? []

  const csvRows = recent.map((f) => ({
    Fecha: f.feed_date,
    Tipo: f.feed_type,
    Estado: f.status,
    Recibidos: f.items_received,
    Correctos: f.items_succeeded,
    Fallidos: f.items_failed,
    'En proceso': f.items_processing,
    'Errores de datos': f.data_errors,
    'Errores de sistema': f.system_errors,
    'ID de carga': f.feed_id,
  }))
  const rate = s?.success_rate

  return (
    <div className="space-y-6">
      <PageTitle title={t('Estado de cargas (Feeds)')} scope={scope} note={d ? t('Cargas de los últimos {{days}} días (período global)', { days: d.days }) : undefined} />

      <ErrorAlert message={state.error} />
      {state.loading && !d && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Tasa de éxito')}
          value={pct1(rate)}
          hint={t('artículos correctos / recibidos')}
          className={rate == null ? '' : rate >= 0.98 ? 'text-emerald-600 dark:text-emerald-400' : rate >= 0.9 ? 'text-amber-600 dark:text-amber-400' : 'text-red-600 dark:text-red-400'}
        />
        <Kpi title={t('Cargas')} value={count(s?.feeds ?? 0)} hint={t('en el período')} />
        <Kpi
          title={t('Cargas con fallos')}
          value={count(s?.feeds_with_failures ?? 0)}
          hint={t('{{count}} artículos fallidos', { count: count(s?.items_failed ?? 0) })}
          className={(s?.feeds_with_failures ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi title={t('Artículos procesados')} value={count(s?.items_succeeded ?? 0)} hint={t('de {{count}} recibidos', { count: count(s?.items_received ?? 0) })} />
      </div>

      {failing.length > 0 && (
        <Callout tone="danger">
          {t('{{count}} {{v}} artículos fallidos. Revisa la lista de abajo: corrige los datos y vuelve a enviarlas.', { count: count(failing.length), v: failing.length === 1 ? t('carga trae') : t('cargas traen') })}</Callout>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Artículos por tipo de carga')}
          subtitle={t('Correctos y fallidos apilados por tipo de carga.')}
          filename="walmart-feeds-por-tipo"
          csv={(d?.by_type ?? []).map((tt) => ({ Tipo: tt.feed_type, Cargas: tt.feeds, Recibidos: tt.received, Correctos: tt.succeeded, Fallidos: tt.failed, 'Tasa de éxito': tt.success_rate }))}
        >
          {typeRows.length === 0 ? (
            empty(t('Sin cargas en este período.'))
          ) : (
            <HBarChart
              rows={typeRows}
              series={[
                { key: 'succeeded', label: t('Correctos'), color: COLOR.good, stack: STACK },
                { key: 'failed', label: t('Fallidos'), color: COLOR.bad, stack: STACK },
              ]}
              format={count}
              labelWidth={150}
              onRowClick={(row) => setSearch(row.id)}
            />
          )}
        </ChartCard>

        <ChartCard
          title={t('Cargas enviadas')}
          actions={period.controls}
          subtitle={t('Línea: cargas enviadas. Barras: cargas con artículos fallidos.')}
          filename="walmart-feeds-por-dia"
          csv={perDay.map((r) => ({ Fecha: r.date, Cargas: r.feeds, 'Con fallos': r.with_failures }))}
        >
          {perDay.length === 0 ? empty(t('Sin cargas en este período.')) : <ComboChart data={perDay} xKey="date" series={DAY_SERIES} xFormat={period.xFormat} leftFormat={count} height={280} />}
        </ChartCard>
      </div>

      <Card className={failing.length > 0 ? 'border-red-300 dark:border-red-800' : ''}>
        <CardHeader>
          <CardTitle>{t('Cargas con fallos')}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <FeedsTable feeds={failing} loading={state.loading} emptyText={t('Ninguna carga con fallos en este período.')} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle>{t('Cargas recientes')}</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <SearchBox value={search} onChange={setSearch} placeholder={t('Buscar tipo o ID de carga')} />
            <CsvButton filename="walmart-feeds-recientes.csv" rows={csvRows} />
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <FeedsTable feeds={recent} loading={state.loading} emptyText={t('Ninguna carga coincide o no hay cargas en este período.')} />
        </CardContent>
      </Card>

      <Hint>
        {t('Una carga (feed) es un envío masivo de artículos, precios o inventario a Walmart. Se considera con fallos si algún artículo falló o el estado es de error. Se muestran hasta las 200 cargas más recientes; los totales de arriba cubren todo el período.')}
      </Hint>
    </div>
  )
}
