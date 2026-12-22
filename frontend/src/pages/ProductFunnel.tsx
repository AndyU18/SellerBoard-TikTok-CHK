import { useState } from 'react'
import { FunnelBars } from '@/components/charts/FunnelBars'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, percent } from '@/lib/format'
import { productFunnel, type FunnelFlag } from '@/lib/productFunnel'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const flagLabel = (flag: FunnelFlag) =>
  ({
    low_conversion: t('Convierte poco'),
    low_ctr: t('Casi nadie entra'),
    no_sales: t('Sin ventas'),
    poor_listing: t('Listing débil'),
    scale: t('Para escalar'),
  })[flag]

const flagHelp = (flag: FunnelFlag) =>
  ({
    low_conversion: t('Recibe visitas pero convierte menos de la mitad que el promedio del catálogo: revisa precio, fotos y reseñas.'),
    low_ctr: t('Tiene muchas impresiones y pocas visitas: el video, la miniatura o el título no atraen.'),
    no_sales: t('Tiene visitas suficientes y cero órdenes.'),
    poor_listing: t('La calidad del listing es baja o regular y ya recibe tráfico: mejórala antes de invertir más en tráfico.'),
    scale: t('Convierte muy bien pero recibe pocas impresiones: candidato a más videos o afiliados.'),
  })[flag]

const flagTone: Record<FunnelFlag, string> = {
  low_conversion: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  low_ctr: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  no_sales: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
  poor_listing: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
  scale: 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300',
}

const sourceLabel = (source: 'video' | 'live' | 'card') => ({ video: t('Videos'), live: t('LIVE'), card: t('Tarjeta de producto') })[source]

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-slate-100">{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function ProductFunnel() {
  const [snapshot, setSnapshot] = useState('')
  const [filter, setFilter] = useState<FunnelFlag | 'all' | 'flagged'>('flagged')

  const report = useAsync(() => productFunnel.report(snapshot || undefined), [snapshot])
  const d = report.data
  const sm = d?.summary
  const rows = (d?.products ?? []).filter((p) => (filter === 'all' ? true : filter === 'flagged' ? p.flags.length > 0 : p.flags.includes(filter)))
  const none = t('No hay productos para mostrar.')
  const stages = sm
    ? [
        { id: 'impressions', label: 'Impresiones', value: sm.impressions },
        { id: 'views', label: 'Visitas a la página', value: sm.views },
        { id: 'orders', label: 'Órdenes', value: sm.orders },
      ]
    : []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Embudo por producto')}</h1>
        <label className="text-muted-foreground flex items-center gap-2 text-sm">
          {t('Foto del')}
          <select className="bg-background rounded-md border px-2 py-1 text-sm" value={snapshot} onChange={(e) => setSnapshot(e.target.value)}>
            <option value="">{t('Más reciente')}</option>
            {[...(d?.history ?? [])]
              .reverse()
              .slice(0, 30)
              .map((h) => (
                <option key={h.snapshot} value={h.snapshot}>
                  {h.snapshot}
                </option>
              ))}
          </select>
        </label>
      </div>
      <Hint>
        {t('Cómo se pierde la gente entre ver tu producto, entrar a su página y comprar. Cada foto es una ventana móvil de 30 días de TikTok, por eso se muestra una sola a la vez. La conversión es órdenes entre visitas a la página; las alertas se calculan contra el promedio de tu catálogo.')}
      </Hint>
      <ErrorAlert message={report.error} />
      {sm && sm.window_start && (
        <p className="text-muted-foreground text-xs">{t('Ventana: {{start}} a {{end}}', { start: sm.window_start, end: sm.window_end ?? '' })}</p>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('GMV de la ventana')} value={sm ? money(sm.gmv) : '—'} hint={sm ? t('{{count}} productos con tráfico', { count: count(sm.with_traffic) }) : undefined} />
        <Kpi title={t('CTR')} value={sm ? percent(sm.ctr) : '—'} hint={t('visitas entre impresiones')} />
        <Kpi title={t('Conversión')} value={sm ? percent(sm.conversion) : '—'} hint={t('órdenes entre visitas')} />
        <Kpi title={t('GMV por visita')} value={sm ? money(sm.gmv_per_view) : '—'} hint={sm ? t('{{count}} productos con alertas', { count: count(sm.flagged) }) : undefined} />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardContent className="pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('Embudo del catálogo')}</h2>
            <FunnelBars stages={stages} />
          </CardContent>
        </Card>
        <Card>
          <CardContent className="overflow-x-auto pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('De dónde viene el GMV')}</h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Origen')}</TableHead>
                  <TableHead className="text-right">{t('GMV')}</TableHead>
                  <TableHead className="text-right">{t('Parte')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.mix ?? []).map((m) => (
                  <TableRow key={m.source}>
                    <TableCell className="font-medium">{sourceLabel(m.source)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{money(m.gmv)}</TableCell>
                    <TableCell className="text-right tabular-nums">{percent(m.share)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Resumen de alertas')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Alerta')}</TableHead>
                <TableHead>{t('Qué significa')}</TableHead>
                <TableHead className="text-right">{t('Productos')}</TableHead>
                <TableHead className="text-right">{t('GMV')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_flag ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-muted-foreground py-8 text-center">
                    {report.loading ? t('Cargando…') : t('Sin alertas en esta foto.')}
                  </TableCell>
                </TableRow>
              )}
              {(d?.by_flag ?? []).map((g) => (
                <TableRow key={g.flag}>
                  <TableCell className="font-medium whitespace-nowrap">{flagLabel(g.flag)}</TableCell>
                  <TableCell className="text-muted-foreground max-w-xl text-xs">{flagHelp(g.flag)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.products)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(g.gmv)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">{t('Productos')}</h2>
            <select className="bg-background rounded-md border px-2 py-1 text-sm" value={filter} onChange={(e) => setFilter(e.target.value as FunnelFlag | 'all' | 'flagged')}>
              <option value="flagged">{t('Con alertas')}</option>
              <option value="all">{t('Todos')}</option>
              {(d?.by_flag ?? []).map((g) => (
                <option key={g.flag} value={g.flag}>
                  {flagLabel(g.flag)}
                </option>
              ))}
            </select>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Impresiones')}</TableHead>
                <TableHead className="text-right">{t('Visitas')}</TableHead>
                <TableHead className="text-right">{t('CTR')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Conversión')}</TableHead>
                <TableHead className="text-right">{t('GMV')}</TableHead>
                <TableHead className="text-right">{t('% video')}</TableHead>
                <TableHead>{t('Calidad')}</TableHead>
                <TableHead>{t('Alertas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={10} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.slice(0, 200).map((p) => (
                <TableRow key={p.product_id}>
                  <TableCell className="max-w-xs truncate font-medium" title={p.title}>
                    {p.title}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{count(p.impressions)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(p.views)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(p.ctr)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(p.orders)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(p.conversion)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(p.gmv)}</TableCell>
                  <TableCell className="text-right tabular-nums">{p.gmv > 0 ? percent(p.gmv_video / p.gmv) : '—'}</TableCell>
                  <TableCell className="text-muted-foreground text-xs">{p.tier ?? '—'}</TableCell>
                  <TableCell className="space-x-1 whitespace-nowrap">
                    {p.flags.map((f) => (
                      <span key={f} className={`rounded-full px-1.5 text-[10px] font-medium ${flagTone[f]}`} title={flagHelp(f)}>
                        {flagLabel(f)}
                      </span>
                    ))}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {rows.length > 200 && <p className="text-muted-foreground mt-2 text-xs">{t('Se muestran los 200 con más impresiones.')}</p>}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Evolución por foto')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Foto del')}</TableHead>
                <TableHead className="text-right">{t('Impresiones')}</TableHead>
                <TableHead className="text-right">{t('Visitas')}</TableHead>
                <TableHead className="text-right">{t('CTR')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Conversión')}</TableHead>
                <TableHead className="text-right">{t('GMV')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {[...(d?.history ?? [])]
                .reverse()
                .slice(0, 14)
                .map((h) => (
                  <TableRow key={h.snapshot}>
                    <TableCell className="whitespace-nowrap">{h.snapshot}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(h.impressions)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(h.views)}</TableCell>
                    <TableCell className="text-right tabular-nums">{percent(h.ctr)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(h.orders)}</TableCell>
                    <TableCell className="text-right tabular-nums">{percent(h.conversion)}</TableCell>
                    <TableCell className="text-right whitespace-nowrap tabular-nums">{money(h.gmv)}</TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">{t('Cada fila es una ventana de 30 días que termina en esa fecha; las filas contiguas se traslapan.')}</p>
        </CardContent>
      </Card>

      {sm && <Hint>{t('Solo se juzga la conversión con {{views}}+ visitas y el CTR con {{imps}}+ impresiones, para no señalar productos con muy poco tráfico.', { views: count(sm.min_views), imps: count(sm.min_impressions) })}</Hint>}
    </div>
  )
}
