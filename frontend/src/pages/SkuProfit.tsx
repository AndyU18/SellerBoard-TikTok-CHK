import { useEffect, useMemo, useState } from 'react'

import { ErrorAlert, Hint, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { skuProfit, type SkuCostKey, type SkuProfitFilter, type SkuProfitRow, type SkuVerdict } from '@/lib/skuProfit'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const VERDICT_STYLE: Record<SkuVerdict, string> = {
  loss: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
  thin: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300',
  ok: 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300',
}

const verdictLabel = (v: SkuVerdict) => (v === 'loss' ? t('Pierde dinero') : v === 'thin' ? t('Deja poco') : t('Rentable'))

const costLabel = (k: SkuCostKey) =>
  ({ cogs: t('Costo del producto'), fees: t('Comisiones'), shipping: t('Envío'), refunds: t('Reembolsos'), promo: t('Promociones') })[k]

function csvCell(v: string | number | null | undefined): string {
  const s = v == null ? '' : String(v)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

function Kpi({ title, value, tone = 'plain', hint }: { title: string; value: string; tone?: 'good' | 'bad' | 'plain'; hint?: string }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function SkuProfit() {
  const scope = useScope()
  const description = useScopeDescription()
  const { range, channelParam, account } = scope
  const start = range.start ?? ''
  const end = range.end ?? ''

  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [onlyLoss, setOnlyLoss] = useState(false)

  // El buscador espera 300 ms después de la última tecla antes de consultar.
  useEffect(() => {
    const tt = setTimeout(() => setQ(text.trim()), 300)
    return () => clearTimeout(tt)
  }, [text])

  const filter = useMemo<SkuProfitFilter>(
    () => ({ start, end, channel: channelParam, account, q, only_loss: onlyLoss }),
    [start, end, channelParam, account, q, onlyLoss],
  )
  const report = useAsync(() => skuProfit.report(filter), [filter])
  const d = report.data
  const sm = d?.summary
  const rows = d?.rows ?? []
  const months = d?.months ?? []
  const monthData = (d?.by_month ?? []).map((m) => ({
    label: m.month,
    loss: m.profit < 0 ? m.profit : 0,
    gain: m.profit >= 0 ? m.profit : 0,
    margin: m.margin == null ? null : m.margin * 100,
  }))

  const download = () => {
    const header = ['SKU', t('Producto'), t('Unidades'), t('Ventas netas'), t('Comisiones'), t('Envío'), t('Reembolsos'), 'COGS', t('Utilidad'), t('Margen'), t('Utilidad por unidad'), t('Veredicto'), ...months.map((m) => `${t('Utilidad')} ${m}`)]
    const line = (r: SkuProfitRow) => [
      r.sku, r.name, r.units, r.net_sales.toFixed(2), r.fees.toFixed(2), r.shipping.toFixed(2), r.refunds.toFixed(2),
      r.cogs.toFixed(2), r.profit.toFixed(2), r.margin == null ? '' : (r.margin * 100).toFixed(1) + '%',
      r.unit_profit == null ? '' : r.unit_profit.toFixed(2), verdictLabel(r.verdict),
      ...months.map((m) => (r.months[m] ? r.months[m].profit.toFixed(2) : '')),
    ]
    const body = [header, ...rows.map(line)].map((l) => l.map(csvCell).join(',')).join('\r\n')
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'utilidad-por-producto.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const none = t('No hay ventas con estos filtros.')

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Utilidad por producto')}</h1>
      <Hint>
        {t('Cuánto deja cada SKU después de comisiones, envío, reembolsos y costo del producto, mes por mes. La publicidad no se puede atribuir a un SKU, así que es utilidad antes de publicidad. Un SKU sin costo cargado se marca porque su utilidad está inflada.')}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Productos')} value={sm ? count(sm.skus) : '—'} hint={sm ? t('{{count}} dejan poco', { count: count(sm.thin_skus) }) : undefined} />
        <Kpi title={t('Venden pero pierden')} value={sm ? count(sm.loss_skus) : '—'} tone={sm && sm.loss_skus > 0 ? 'bad' : 'plain'} hint={t('utilidad negativa en el periodo')} />
        <Kpi title={t('Pérdida de esos productos')} value={sm ? money(-sm.loss_total) : '—'} tone={sm && sm.loss_total > 0 ? 'bad' : 'plain'} />
        <Kpi title={t('Utilidad total')} value={sm ? money(sm.profit_total) : '—'} tone={sm ? (sm.profit_total >= 0 ? 'good' : 'bad') : 'plain'} hint={sm && sm.no_cost_skus > 0 ? t('{{count}} SKU sin costo cargado', { count: count(sm.no_cost_skus) }) : undefined} />
      </div>

      <ChartCard
        title={t('Utilidad por mes — {{description}}', { description })}
        subtitle={t('Suma de la utilidad de todos los productos del filtro, antes de publicidad.')}
        filename="utilidad-por-producto-mes"
        csv={(d?.by_month ?? []).map((m) => ({ Mes: m.month, Unidades: m.units, 'Ventas netas': m.net_sales, Utilidad: m.profit }))}
      >
        {monthData.length === 0 ? (
          <EmptyChart>{report.loading ? t('Cargando…') : none}</EmptyChart>
        ) : (
          <ComboChart
            data={monthData}
            xKey="label"
            height={240}
            rightFormat={(v) => `${v.toFixed(0)}%`}
            series={[
              { key: 'loss', label: t('Pérdida'), type: 'bar', color: COLOR.bad, stack: 'a', format: money },
              { key: 'gain', label: t('Ganancia'), type: 'bar', color: COLOR.good, stack: 'a', format: money },
              { key: 'margin', label: t('Margen'), type: 'line', axis: 'right', color: COLOR.blue, format: (v: number) => `${v.toFixed(1)}%` },
            ]}
          />
        )}
      </ChartCard>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3 pt-4">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('SKU o nombre')}</span>
            <Input className="h-9 w-56" value={text} placeholder={t('Ej. XMAS-7702')} onChange={(e) => setText(e.target.value)} />
          </label>
          <label className="flex h-9 items-center gap-2 text-sm">
            <input type="checkbox" className="size-4" checked={onlyLoss} onChange={(e) => setOnlyLoss(e.target.checked)} />
            {t('Solo los que pierden')}
          </label>
          <Button onClick={download} disabled={rows.length === 0} className="sm:ml-auto">
            {t('Descargar (CSV)')}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>SKU</TableHead>
                <TableHead className="text-right">{t('Un.')}</TableHead>
                <TableHead className="text-right">{t('Ventas netas')}</TableHead>
                <TableHead className="text-right">{t('Comisiones')}</TableHead>
                <TableHead className="text-right">{t('Envío')}</TableHead>
                <TableHead className="text-right">{t('Reembolsos')}</TableHead>
                <TableHead className="text-right">COGS</TableHead>
                <TableHead className="text-right">{t('Utilidad')}</TableHead>
                <TableHead className="text-right">{t('Margen')}</TableHead>
                <TableHead className="text-right">{t('Por unidad')}</TableHead>
                <TableHead>{t('Veredicto')}</TableHead>
                {months.map((m) => (
                  <TableHead key={m} className="text-right whitespace-nowrap">
                    {m}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={11 + months.length} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.sku}>
                  <TableCell>
                    <div className="font-mono text-xs">{r.sku}</div>
                    {r.name && <div className="text-muted-foreground max-w-56 truncate text-xs" title={r.name}>{r.name}</div>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.units)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.net_sales)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.fees)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.shipping)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.refunds)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(r.cogs)}</TableCell>
                  <TableCell className={`text-right font-semibold whitespace-nowrap tabular-nums ${r.profit < 0 ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400'}`}>{money(r.profit)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct1(r.margin)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{r.unit_profit == null ? '—' : money(r.unit_profit)}</TableCell>
                  <TableCell>
                    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${VERDICT_STYLE[r.verdict]}`}>{verdictLabel(r.verdict)}</span>
                    {r.driver && <div className="text-muted-foreground mt-0.5 text-[11px]">{costLabel(r.driver)}</div>}
                    {r.no_cost && <div className="mt-0.5 text-[11px] text-amber-700 dark:text-amber-300">{t('Sin costo cargado')}</div>}
                  </TableCell>
                  {months.map((m) => {
                    const c = r.months[m]
                    return (
                      <TableCell key={m} className={`text-right whitespace-nowrap tabular-nums ${c && c.profit < 0 ? 'text-red-600 dark:text-red-400' : ''}`} title={c ? t('{{count}} unidades', { count: count(c.units) }) : undefined}>
                        {c ? money(c.profit) : '—'}
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Hint>{t('Se marca "Deja poco" cuando el margen sobre ventas netas es menor a {{pct}}. El envío incluye la etiqueta real de Redo repartida por unidades entre las líneas de la orden.', { pct: sm ? pct1(sm.thin_margin) : '10%' })}</Hint>
    </div>
  )
}
