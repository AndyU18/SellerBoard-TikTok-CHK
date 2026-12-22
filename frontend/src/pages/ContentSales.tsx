// Vista "Contenido → ventas" (TikTok): qué videos y LIVE mueven unidades, de qué SKU y cuántos días después de publicar.
// Importado por pages/TikTokHub.tsx. API: GET /api/content-sales (ver lib/contentSales.ts).
import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { axisPct, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { shortDate } from '@/lib/chartdata_dinero'
import {
  contentSales,
  type ContentFinding,
  type ContentRow,
  type ContentSkuRow,
  type ContentType,
  type LagKind,
} from '@/lib/contentSales'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const days1 = (v: number | null | undefined) => (v == null ? '—' : t('{{n}} d', { n: Number.isInteger(v) ? v : v.toFixed(1) }))
const day = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—'

const kindName = (k: LagKind) => (k === 'video' ? t('video') : t('LIVE'))

/** Texto de cada lectura clave; se arma aquí (no en el servidor) para seguir el idioma de la pantalla. */
function findingText(f: ContentFinding): string {
  switch (f.code) {
    case 'content_share':
      return t('El {{share}} del GMV de la tienda viene de videos ({{video}}) y LIVE ({{live}}).', { share: pct0(f.share), video: pct0(f.video), live: pct0(f.live) })
    case 'concentrated':
      return t('El {{share}} de las ventas de creadores sale de solo {{top}} de {{total}} contenidos: dependes de pocos videos.', { share: pct0(f.share), top: f.top_n, total: f.contents })
    case 'fast_decay':
      return t('En {{kind}}, el {{share}} de las unidades se vende en los primeros 3 días: venden rápido.', { kind: kindName(f.kind), share: pct0(f.share) })
    case 'slow_burn':
      return t('En {{kind}}, la mitad de las unidades llega {{days}} después de publicar: un buen contenido sigue vendiendo.', { kind: kindName(f.kind), days: days1(f.median_days) })
    case 'unlinked':
      return t('El {{share}} de las órdenes de afiliado no se pudo enlazar con su video o LIVE.', { share: pct0(f.share) })
  }
}

const SOURCE_SERIES = (): ComboSeries[] => [
  { key: 'video', label: t('Video'), type: 'bar', stack: 'gmv', color: COLOR.blue },
  { key: 'live', label: 'LIVE', type: 'bar', stack: 'gmv', color: '#8b5cf6' },
  { key: 'product_card', label: t('Tarjeta de producto'), type: 'bar', stack: 'gmv', color: COLOR.amber },
  { key: 'other', label: t('Otros'), type: 'bar', stack: 'gmv', color: COLOR.neutral },
]

function ContentTable({ rows }: { rows: ContentRow[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Contenido')}</TableHead>
          <TableHead>{t('Creador')}</TableHead>
          <TableHead>{t('Publicado')}</TableHead>
          <TableHead className="text-right">{t('Vistas')}</TableHead>
          <TableHead className="text-right">{t('Unidades')}</TableHead>
          <TableHead className="text-right">{t('Ventas')}</TableHead>
          <TableHead className="text-right">{t('Ventas por 1,000 vistas')}</TableHead>
          <TableHead className="text-right">{t('Desfase típico')}</TableHead>
          <TableHead>SKU</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={9} className="text-muted-foreground py-8 text-center">
              {t('No hay contenido con ventas en este rango.')}
            </TableCell>
          </TableRow>
        )}
        {rows.map((r) => (
          <TableRow key={`${r.type}:${r.id}`}>
            <TableCell className="max-w-64">
              <Pill label={r.type === 'VIDEO' ? t('Video') : 'LIVE'} className={r.type === 'VIDEO' ? PILL.blue : PILL.orange} />
              <div className="text-muted-foreground mt-1 truncate text-xs" title={r.title ?? undefined}>
                {r.title ?? r.id}
              </div>
            </TableCell>
            <TableCell>{r.creator ?? '—'}</TableCell>
            <TableCell className="whitespace-nowrap">{day(r.started_at)}</TableCell>
            <TableCell className="text-right tabular-nums">{r.views ? count(r.views) : '—'}</TableCell>
            <TableCell className="text-right tabular-nums">{count(r.units)}</TableCell>
            <TableCell className="text-right font-medium tabular-nums">{money(r.sales)}</TableCell>
            <TableCell className="text-right tabular-nums">{r.sales_per_1k_views != null ? money(r.sales_per_1k_views) : '—'}</TableCell>
            <TableCell className="text-right tabular-nums">{days1(r.median_lag_days)}</TableCell>
            <TableCell className="text-xs">{r.skus.map((s) => `${s.sku} (${s.units})`).join(', ')}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function SkuTable({ rows }: { rows: ContentSkuRow[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>SKU</TableHead>
          <TableHead className="text-right">{t('Unidades por video')}</TableHead>
          <TableHead className="text-right">{t('Unidades por LIVE')}</TableHead>
          <TableHead className="text-right">{t('Ventas')}</TableHead>
          <TableHead className="text-right">{t('Contenidos')}</TableHead>
          <TableHead className="text-right">{t('Creadores')}</TableHead>
          <TableHead className="text-right">{t('Depende del mejor')}</TableHead>
          <TableHead className="text-right">{t('Desfase típico')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={8} className="text-muted-foreground py-8 text-center">
              {t('Ningún SKU se vendió por contenido de creadores en este rango.')}
            </TableCell>
          </TableRow>
        )}
        {rows.map((r) => (
          <TableRow key={r.sku}>
            <TableCell className="font-mono text-xs">{r.sku}</TableCell>
            <TableCell className="text-right tabular-nums">{count(r.video_units)}</TableCell>
            <TableCell className="text-right tabular-nums">{count(r.live_units)}</TableCell>
            <TableCell className="text-right font-medium tabular-nums">{money(r.sales)}</TableCell>
            <TableCell className="text-right tabular-nums">{count(r.contents)}</TableCell>
            <TableCell className="text-right tabular-nums">{count(r.creators)}</TableCell>
            <TableCell className={`text-right tabular-nums ${(r.top_content_share ?? 0) >= 0.6 && r.contents > 1 ? 'font-medium text-amber-700 dark:text-amber-300' : ''}`}>{pct0(r.top_content_share)}</TableCell>
            <TableCell className="text-right tabular-nums">{days1(r.median_lag_days)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function ContentSales() {
  const { range } = useScope()
  const description = useScopeDescription()
  const data = useAsync(() => contentSales.report({ start: range.start, end: range.end }), [range.start, range.end])
  const report = data.data
  const loading = data.loading && !report
  const [lagKind, setLagKind] = useState<LagKind>('video')
  const [type, setType] = useState<'all' | ContentType>('all')

  const contents = useMemo(() => (report?.contents ?? []).filter((c) => type === 'all' || c.type === type), [report, type])
  const lag = report?.lag[lagKind]
  const s = report?.summary
  const placeholder = loading ? t('Cargando…') : '—'

  const lagRows = useMemo(
    () => (lag?.buckets ?? []).map((b) => ({ bucket: b.bucket, share: b.share, cumulative: b.cumulative, units: b.units })),
    [lag],
  )

  const downloadCsv = () => {
    const rows = contents.map((c) => ({
      tipo: c.type,
      id: c.id,
      creador: c.creator,
      titulo: c.title,
      publicado: c.started_at,
      vistas: c.views,
      unidades: c.units,
      ordenes: c.orders,
      ventas: c.sales.toFixed(2),
      ventas_por_mil_vistas: c.sales_per_1k_views?.toFixed(2),
      desfase_tipico_dias: c.median_lag_days,
      skus: c.skus.map((x) => `${x.sku}:${x.units}`).join(' | '),
    }))
    if (!rows.length) return
    const cols = Object.keys(rows[0])
    const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`
    const body = [cols, ...rows.map((r) => cols.map((c) => (r as Record<string, unknown>)[c]))].map((l) => l.map(esc).join(',')).join('\n')
    const url = URL.createObjectURL(new Blob([`\ufeff${body}`], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'contenido-ventas.csv'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Contenido → ventas')}</h1>
        <p className="text-muted-foreground text-sm">{description}</p>
        <Hint>
          {t('Enlaza las órdenes de afiliado con el video o LIVE que las originó. Muestra qué contenido vende, qué SKU mueve y cuántos días después de publicar llegan las ventas. La mezcla diaria por origen incluye también tu contenido propio; el ranking y el desfase solo cubren contenido de creadores, porque el contenido propio no trae órdenes enlazadas.')}
        </Hint>
      </header>

      <ErrorAlert message={data.error} />

      {report && report.findings.length > 0 && (
        <Callout tone="info">
          <ul className="list-disc space-y-1 pl-4">
            {report.findings.map((f, i) => (
              <li key={i}>{findingText(f)}</li>
            ))}
          </ul>
        </Callout>
      )}

      <section aria-label={t('Indicadores')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Ventas por contenido de creadores')} value={s ? money(s.sales) : placeholder} hint={s ? t('{{units}} unidades en {{contents}} contenidos', { units: count(s.units), contents: count(s.contents) }) : undefined} />
        <Kpi title={t('GMV que viene de video y LIVE')} value={report ? pct0(report.sources.shares.video + report.sources.shares.live) : placeholder} hint={t('De toda la tienda, contenido propio incluido')} />
        <Kpi title={t('Desfase típico de un video')} value={s ? days1(s.median_lag_video) : placeholder} hint={t('Días entre publicar y la mitad de las unidades')} />
        <Kpi title={t('Peso del 10 % mejor')} value={s ? pct0(s.top_share) : placeholder} hint={s ? t('{{n}} contenidos concentran esa parte de las ventas', { n: s.top_n }) : undefined} className={s?.top_share != null && s.top_share >= 0.5 ? 'text-amber-600 dark:text-amber-400' : ''} />
      </section>

      {loading && <EmptyChart>{t('Cargando…')}</EmptyChart>}

      {report && (
        <>
          <ChartCard
            title={t('GMV diario por origen')}
            subtitle={t('Cuánto vendió cada día la tienda según de dónde llegó el comprador.')}
            csv={report.sources.days.map((d) => ({ dia: d.day, video: d.video, live: d.live, tarjeta_de_producto: d.product_card, otros: d.other }))}
            filename="gmv-por-origen"
          >
            {report.sources.days.length ? (
              <ComboChart data={report.sources.days.map((d) => ({ ...d }))} xKey="day" series={SOURCE_SERIES()} xFormat={(v) => shortDate(v)} />
            ) : (
              <EmptyChart>{t('Sin datos de tráfico en este rango.')}</EmptyChart>
            )}
          </ChartCard>

          <ChartCard
            title={t('¿Cuántos días después de publicar se vende?')}
            subtitle={t('Porción de las unidades vendidas en cada tramo de días desde que se publicó el contenido.')}
            actions={
              <Segmented
                label={t('Tipo de contenido')}
                value={lagKind}
                onChange={setLagKind}
                options={[
                  { value: 'video', label: t('Video') },
                  { value: 'live', label: 'LIVE' },
                ]}
              />
            }
            csv={lagRows.map((r) => ({ tramo_dias: r.bucket, unidades: r.units, porcion: r.share, acumulado: r.cumulative }))}
            filename={`desfase-${lagKind}`}
          >
            {lag && lag.units > 0 ? (
              <ComboChart
                data={lagRows}
                xKey="bucket"
                leftFormat={axisPct}
                series={[
                  { key: 'share', label: t('Porción de unidades'), type: 'bar', color: COLOR.blue, format: pct0 },
                  { key: 'cumulative', label: t('Acumulado'), type: 'line', color: COLOR.good, format: pct0 },
                ]}
              />
            ) : (
              <EmptyChart>{t('No hay ventas de este tipo de contenido en el rango.')}</EmptyChart>
            )}
          </ChartCard>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold">{t('Contenido que más vende')}</h2>
                <div className="flex items-center gap-2">
                  <Segmented
                    label={t('Filtrar')}
                    value={type}
                    onChange={setType}
                    options={[
                      { value: 'all', label: t('Todos') },
                      { value: 'VIDEO', label: t('Video') },
                      { value: 'LIVE', label: 'LIVE' },
                    ]}
                  />
                  <Button type="button" variant="outline" size="sm" onClick={downloadCsv} disabled={!contents.length}>
                    <Download className="mr-1 size-4" aria-hidden="true" />
                    {t('Descargar CSV')}
                  </Button>
                </div>
              </div>
              <div className="overflow-x-auto">
                <ContentTable rows={contents} />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-3 pt-6">
              <h2 className="text-base font-semibold">{t('Qué SKU se mueven con contenido')}</h2>
              <div className="overflow-x-auto">
                <SkuTable rows={report.skus} />
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
