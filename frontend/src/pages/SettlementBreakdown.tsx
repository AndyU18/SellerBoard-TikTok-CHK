import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { Donut } from '@/components/charts/Donut'
import { ChartCard, EmptyChart, PALETTE } from '@/components/charts/kit'
import { Waterfall, type WaterfallStep } from '@/components/charts/Waterfall'
import { useScopeDescription } from '@/components/PageHeader'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { settlements, type ConceptKind, type ConceptRow } from '@/lib/settlements'
import { useAsync } from '@/lib/useAsync'
import { getLang, t } from '@/i18n'

const KIND_LABEL: Record<ConceptKind, { label: string; pill: string }> = {
  revenue: { label: t('Venta'), pill: PILL.blue },
  fee: { label: t('Comisión'), pill: PILL.amber },
  shipping: { label: t('Envío'), pill: PILL.slate },
  adjustment: { label: t('Ajuste'), pill: PILL.slate },
  memo: { label: t('Informativo'), pill: PILL.slate },
}

const pctText = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(1)}%`)
const shortName = (name: string) => t(name).replace(/ \(.*\)/, '')
const monthLabel = (v: string | number) => {
  const [y, m] = String(v).split('-')
  const names = getLang() === 'en' ? ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] : ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
  return `${names[Number(m) - 1] ?? m} ${y}`
}

/** Variación del costo contra el período anterior: rojo si el costo crece, verde si baja. */
function Change({ row }: { row: ConceptRow }) {
  if (row.kind === 'memo') return <span className="text-muted-foreground">—</span>
  if (row.change_pct == null) {
    return row.cost > 0 && row.previous_cost === 0 ? (
      <span className="font-medium text-red-600 dark:text-red-400">{t('nuevo')}</span>
    ) : (
      <span className="text-muted-foreground">—</span>
    )
  }
  const up = row.change_pct > 0
  return (
    <span className={`font-medium tabular-nums ${row.change_pct === 0 ? '' : up ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400'}`} title={t('Contra el período anterior')}>
      {up ? '▲' : row.change_pct < 0 ? '▼' : ''} {Math.abs(row.change_pct).toFixed(1)}%
    </span>
  )
}

export function SettlementBreakdown() {
  const { range, channel, account } = useScope()
  const description = useScopeDescription()
  const applies = channel === 'all' || channel === 'tiktok_shop'
  const start = range.start ?? '2020-01-01'
  const end = range.end
  const store = channel === 'tiktok_shop' ? account : ''

  const data = useAsync(
    () => (applies ? settlements.breakdown({ start, end, account: store }) : Promise.resolve(null)),
    [applies, start, end, store],
  )
  const d = data.data
  const [picked, setPicked] = useState<number | null>(null)
  const statements = useMemo(() => d?.statements ?? [], [d?.statements])
  // Si la elegida ya no está en el período, se usa la más reciente.
  const selected = statements.find((s) => s.id === picked)?.id ?? statements[0]?.id ?? null

  const wf = useAsync(() => (selected == null ? Promise.resolve(null) : settlements.waterfall(selected)), [selected])
  const w = wf.data

  const steps = useMemo<WaterfallStep[]>(() => {
    if (!w) return []
    const sales = w.steps.find((s) => s.code === 'gross_sales')?.amount ?? 0
    return [
      { id: 'gross_sales', label: t('Ventas brutas'), kind: 'total', value: sales },
      ...w.steps.filter((s) => s.code !== 'gross_sales').map((s) => ({ id: s.code, label: shortName(s.name), kind: 'delta' as const, value: s.amount })),
      { id: 'payout', label: t('Depósito'), kind: 'total', value: w.net_payout },
    ]
  }, [w])

  const feeConcepts = useMemo(() => (d?.by_concept ?? []).filter((c) => c.kind === 'fee' && (c.cost > 0 || c.previous_cost > 0)), [d?.by_concept])
  const monthly = useMemo(
    () => (d?.by_month ?? []).map((m) => ({ month: m.month, fee_pct: m.fee_pct, ...Object.fromEntries(feeConcepts.map((c) => [c.code, m.concepts[c.code] ?? 0])) })),
    [d?.by_month, feeConcepts],
  )
  const series: ComboSeries[] = [
    ...feeConcepts.map((c, i) => ({ key: c.code, label: shortName(c.name), type: 'bar' as const, stack: 'fees', color: PALETTE[i % PALETTE.length], format: money })),
    { key: 'fee_pct', label: t('% efectivo de comisión'), type: 'line' as const, axis: 'right' as const, color: '#111827', format: pctText },
  ]
  const slices = (d?.by_concept ?? [])
    .filter((c) => (c.kind === 'fee' || c.kind === 'shipping') && c.cost > 0)
    .map((c) => ({ id: c.code, label: shortName(c.name), value: c.cost }))

  const sum = d?.summary
  const pts = sum?.fee_pct_change_points
  const empty = (msg: string) => <EmptyChart>{data.loading ? t('Cargando…') : msg}</EmptyChart>

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{t('Desglose de la liquidación de TikTok')}</h1>
        <p className="text-muted-foreground text-xs">
          {description}
          {d && t(' · del {{start}} al {{end}}, comparado con {{previous_start}} a {{previous_end}}', { start: d.start, end: d.end, previous_start: d.previous_start, previous_end: d.previous_end })}
        </p>
      </div>

      {!applies && <Callout tone="info">{t('Este desglose solo existe para TikTok Shop. Elige «Todos los canales» o TikTok Shop en el filtro de arriba.')}</Callout>}
      <ErrorAlert message={data.error} />
      {applies && data.loading && !d && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      {sum && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Kpi title={t('Ventas brutas')} value={money(sum.sales)} hint={t('{{statements}} liquidaciones', { statements: sum.statements })} />
          <Kpi
            title={t('Comisiones')}
            value={money(sum.fees)}
            hint={sum.fees_change_pct == null ? undefined : t('{{v}}{{toFixed}}% vs período anterior', { v: sum.fees_change_pct > 0 ? '+' : '', toFixed: sum.fees_change_pct.toFixed(1) })}
            className={sum.fees_change_pct != null && sum.fees_change_pct > 0 ? 'text-red-600 dark:text-red-400' : ''}
          />
          <Kpi
            title={t('% efectivo de comisión')}
            value={pctText(sum.fee_pct)}
            hint={pts == null ? undefined : `${pts > 0 ? '+' : ''}${pts.toFixed(1)} pts vs ${pctText(sum.previous_fee_pct)}`}
            className={pts != null && pts > 0 ? 'text-red-600 dark:text-red-400' : ''}
          />
          <Kpi
            title={t('Concepto más grande')}
            value={sum.biggest_concept ? shortName(sum.biggest_concept.name) : '—'}
            hint={sum.biggest_concept ? t('{{money}} · {{pctText}} de la venta', { money: money(sum.biggest_concept.cost), pctText: pctText(sum.biggest_concept.pct_of_sales) }) : undefined}
            className="text-lg"
          />
          <Kpi title={t('Depósitos netos')} value={money(sum.net_payout)} hint={t('Envío: {{money}}', { money: money(sum.shipping) })} />
        </div>
      )}

      <ChartCard
        title={t('Cascada de un depósito')}
        subtitle={t('Ventas brutas → cada concepto → lo que TikTok depositó. Elige la liquidación.')}
        filename="liquidacion-cascada"
        csv={(w?.steps ?? []).map((s) => ({ Liquidacion: w?.external_id, Concepto: s.name, Monto: s.amount }))}
        actions={
          statements.length > 0 && (
            <select
              aria-label={t('Liquidación')}
              value={selected ?? ''}
              onChange={(e) => setPicked(Number(e.target.value))}
              className="max-w-48 rounded-md border bg-white px-2 py-1 text-xs sm:max-w-none dark:bg-slate-900"
            >
              {statements.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.statement_date ?? 's/f'} · {money(s.net_payout)}
                </option>
              ))}
            </select>
          )
        }
      >
        {statements.length === 0 ? (
          empty(t('Sin liquidaciones con desglose en este período.'))
        ) : wf.error ? (
          <ErrorAlert message={wf.error} />
        ) : !w ? (
          empty(t('Cargando…'))
        ) : (
          <div className="space-y-2">
            <div className="text-muted-foreground text-xs">{t('Liquidación {{external_id}}{{v}} · comisiones {{money}} ({{pctText}} de la venta)', { external_id: w.external_id, v: w.status ? ` · ${w.status}` : '', money: money(w.fees), pctText: pctText(w.fee_pct) })}</div>
            <div className="overflow-x-auto">
              <div className="min-w-160">
                <Waterfall steps={steps} />
              </div>
            </div>
          </div>
        )}
      </ChartCard>

      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard
          className="xl:col-span-2"
          title={t('Comisiones por mes y concepto')}
          subtitle={t('Barras apiladas: costo de cada comisión. Línea (eje derecho): % efectivo sobre la venta bruta. Clic en la leyenda para ocultar series.')}
          filename="liquidacion-mensual"
          csv={(d?.by_month ?? []).map((m) => ({ Mes: m.month, Ventas: m.sales, Comisiones: m.fees, '% efectivo': m.fee_pct, ...Object.fromEntries(feeConcepts.map((c) => [c.name, m.concepts[c.code] ?? 0])) }))}
        >
          {monthly.length === 0 ? (
            empty(t('Sin liquidaciones en este período.'))
          ) : (
            <ComboChart data={monthly} xKey="month" xFormat={monthLabel} series={series} rightFormat={(v) => `${v.toFixed(0)}%`} />
          )}
        </ChartCard>

        <ChartCard
          title={t('¿Dónde se va el dinero?')}
          subtitle={t('Comisiones y envío del período.')}
          filename="liquidacion-conceptos"
          csv={slices.map((s) => ({ Concepto: s.label, Costo: s.value }))}
        >
          {slices.length === 0 ? empty(t('Sin costos en este período.')) : <Donut slices={slices} format={money} centerLabel={t('Total')} />}
        </ChartCard>
      </div>

      <ChartCard
        title={t('Conceptos de la liquidación')}
        subtitle={t('Variación contra el período anterior de la misma duración: en rojo si el costo crece.')}
        filename="liquidacion-conceptos-tabla"
        csv={(d?.by_concept ?? []).map((c) => ({
          Concepto: c.name,
          Tipo: KIND_LABEL[c.kind].label,
          Monto: c.amount,
          'Costo': c.cost,
          '% de la venta': c.pct_of_sales,
          'Costo periodo anterior': c.previous_cost,
          'Variacion %': c.change_pct,
        }))}
      >
        {(d?.by_concept ?? []).length === 0 ? (
          empty(t('Sin datos en este período.'))
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Concepto')}</TableHead>
                  <TableHead>{t('Tipo')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                  <TableHead className="text-right">{t('% de la venta')}</TableHead>
                  <TableHead className="text-right">{t('Período anterior')}</TableHead>
                  <TableHead className="text-right">{t('Variación')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.by_concept ?? []).map((c) => (
                  <TableRow key={c.code} className={c.kind === 'memo' ? 'text-muted-foreground' : ''}>
                    <TableCell>{t(c.name)}</TableCell>
                    <TableCell>
                      <Pill label={KIND_LABEL[c.kind].label} className={KIND_LABEL[c.kind].pill} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{money(c.amount)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pctText(c.pct_of_sales)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(-c.previous_cost)}</TableCell>
                    <TableCell className="text-right">
                      <Change row={c} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </ChartCard>

      <Hint>
        {t('Los montos son los de las transacciones de cada liquidación de TikTok (ingresos positivos, costos negativos). El % de la venta usa la venta bruta. Smart Promotion y su cuota de campaña se muestran aparte; «Promoción y campañas» agrupa las demás comisiones que la API de TikTok no desglosa. El impuesto de venta y el descuento de plataforma son informativos: no cambian el depósito.')}
      </Hint>
    </div>
  )
}
