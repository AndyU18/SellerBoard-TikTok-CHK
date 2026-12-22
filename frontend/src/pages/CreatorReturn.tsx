import { useMemo, useState } from 'react'
import { FunnelBars } from '@/components/charts/FunnelBars'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, percent } from '@/lib/format'
import { creatorReturn, type CreatorFlag } from '@/lib/creatorReturn'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const flagLabel = (f: CreatorFlag) =>
  ({
    no_conversion: t('Alcance sin ventas'),
    low_ctr: t('CTR bajo'),
    low_conversion: t('El clic no compra'),
    expensive: t('Comisión cara'),
    loses_money: t('Pierde dinero'),
    scale: t('Escalar'),
  })[f]

const flagClass = (f: CreatorFlag) => (f === 'scale' ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300' : 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300')

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-slate-100">{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function CreatorReturn() {
  const { range } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''
  const [search, setSearch] = useState('')
  const [onlyFlagged, setOnlyFlagged] = useState(false)

  const report = useAsync(() => creatorReturn.report({ start, end }), [start, end])
  const d = report.data
  const sm = d?.summary
  const needle = search.trim().toLowerCase()
  const rows = useMemo(
    () => (d?.creators ?? []).filter((r) => (!onlyFlagged || r.flags.length > 0) && (!needle || r.creator.toLowerCase().includes(needle))),
    [d, onlyFlagged, needle],
  )
  const stages = sm
    ? [
        { id: 'views', label: 'Vistas', value: sm.views },
        { id: 'clicks', label: 'Clics', value: sm.clicks },
        { id: 'orders', label: 'Órdenes', value: sm.video_orders },
      ]
    : []
  const none = t('No hay creadores en este periodo.')

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Retorno por creador')}</h1>
      <Hint>
        {t('Lo que se paga a cada creador (comisión y muestras) contra lo que vende, y dónde se pierde el embudo de sus videos. El retorno es la utilidad, ya descontada la comisión, entre lo pagado al creador. Ventas y comisión son del rango elegido; vistas, clics y órdenes de video son de la ventana de videos sincronizada (máx. 60 días), por eso no se mezclan en una misma razón. Las alertas necesitan volumen ({{views}} vistas, {{clicks}} clics o {{orders}} órdenes) y se miden contra la mediana de los creadores, no contra un número fijo.', {
          views: count(sm?.min_views ?? 5000),
          clicks: count(sm?.min_clicks ?? 100),
          orders: sm?.min_orders ?? 5,
        })}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Comisión pagada')} value={sm ? money(sm.commission) : '—'} hint={sm ? t('{{rate}} de {{sales}} vendidos', { rate: percent(sm.commission_rate), sales: money(sm.sales) }) : undefined} />
        <Kpi title={t('Ventas por $1 de comisión')} value={sm?.sales_per_dollar == null ? '—' : money(sm.sales_per_dollar)} hint={sm ? t('{{n}} creadores cobraron', { n: sm.paid_creators }) : undefined} />
        <Kpi title={t('Retorno de lo pagado')} value={sm?.roi == null ? '—' : sm.roi.toFixed(2)} hint={sm ? t('Utilidad {{profit}} · muestras {{samples}}', { profit: money(sm.profit), samples: money(sm.sample_cost) }) : undefined} />
        <Kpi title={t('Concentración')} value={sm ? percent(sm.top5_commission_share) : '—'} hint={sm ? t('de la comisión en 5 creadores · {{n}} pierden dinero', { n: sm.losing }) : undefined} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card>
          <CardContent className="pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('Embudo de videos')}</h2>
            {stages.length ? <FunnelBars stages={stages} format={count} /> : <p className="text-muted-foreground py-6 text-center text-sm">{report.loading ? t('Cargando…') : none}</p>}
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <h2 className="mb-2 text-sm font-semibold">{t('Referencias del conjunto')}</h2>
            <dl className="grid grid-cols-2 gap-y-1.5 text-sm">
              <dt className="text-muted-foreground">{t('Videos medidos')}</dt>
              <dd className="text-right tabular-nums">{sm ? count(sm.videos) : '—'}</dd>
              <dt className="text-muted-foreground">{t('CTR del conjunto')}</dt>
              <dd className="text-right tabular-nums">{sm ? percent(sm.ctr) : '—'}</dd>
              <dt className="text-muted-foreground">{t('CTR mediano')}</dt>
              <dd className="text-right tabular-nums">{sm ? percent(sm.median_ctr) : '—'}</dd>
              <dt className="text-muted-foreground">{t('Clic a orden del conjunto')}</dt>
              <dd className="text-right tabular-nums">{sm ? percent(sm.click_to_order) : '—'}</dd>
              <dt className="text-muted-foreground">{t('Clic a orden mediano')}</dt>
              <dd className="text-right tabular-nums">{sm ? percent(sm.median_click_to_order) : '—'}</dd>
              <dt className="text-muted-foreground">{t('Ventas de afiliados / ventas totales')}</dt>
              <dd className="text-right tabular-nums">{sm ? percent(sm.affiliate_share_of_sales) : '—'}</dd>
            </dl>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold">{t('Por creador')}</h2>
            <div className="flex items-center gap-3 text-sm">
              <input
                className="bg-background rounded-md border px-2 py-1 text-sm"
                placeholder={t('Buscar creador')}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <label className="text-muted-foreground flex items-center gap-1.5">
                <input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)} />
                {sm ? t('Solo con alerta ({{n}})', { n: sm.flagged }) : t('Solo con alerta')}
              </label>
            </div>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Creador')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Ventas')}</TableHead>
                <TableHead className="text-right">{t('Comisión')}</TableHead>
                <TableHead className="text-right">{t('Tasa')}</TableHead>
                <TableHead className="text-right">{t('Ventas por $1')}</TableHead>
                <TableHead className="text-right">{t('Muestras')}</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Retorno')}</TableHead>
                <TableHead className="text-right">{t('Vistas')}</TableHead>
                <TableHead className="text-right">{'CTR'}</TableHead>
                <TableHead className="text-right">{t('Clic a orden')}</TableHead>
                <TableHead>{t('Alertas')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={13} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.creator}>
                  <TableCell className="font-medium whitespace-nowrap">{r.creator}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.orders)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.sales)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.commission)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.commission_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.sales_per_dollar == null ? '—' : money(r.sales_per_dollar)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.sample_cost)}</TableCell>
                  <TableCell className={`text-right whitespace-nowrap tabular-nums ${r.profit < 0 ? 'text-red-700 dark:text-red-300' : ''}`}>{money(r.profit)}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.roi == null ? '—' : r.roi.toFixed(2)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.views)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.ctr)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(r.click_to_order)}</TableCell>
                  <TableCell className="space-x-1 whitespace-nowrap">
                    {r.flags.map((f) => (
                      <span key={f} className={`rounded-full px-1.5 text-[10px] font-medium ${flagClass(f)}`}>
                        {flagLabel(f)}
                      </span>
                    ))}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">
            {t('"Escalar" es un creador que ya rinde lo que cuesta y tiene poco alcance medido: conviene darle más producto o muestras. Un creador con la comisión cara, con una fuga en el embudo o con pérdidas no se marca para escalar. La utilidad por video y LIVE está en Rentabilidad por creador.')}
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
