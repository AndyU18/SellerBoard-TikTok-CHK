import { useMemo, useState } from 'react'
import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { axisMoney, ChartCard, EmptyChart, TipBox } from '@/components/charts/kit'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { shortDate } from '@/lib/chartdata_dinero'
import { count, money, tone } from '@/lib/format'
import { purchasesCash, type PurchaseEvent, type PurchaseSource } from '@/lib/purchasesCash'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const HORIZONS = ['30', '60', '90', '180'] as const
const SOURCE: Record<PurchaseSource, { label: string; pill: string }> = {
  production: { label: t('En producción'), pill: PILL.amber },
  transit: { label: t('En tránsito'), pill: PILL.blue },
  suggested: { label: t('Pedido sugerido'), pill: PILL.slate },
}
const KIND: Record<PurchaseEvent['kind'], string> = { fob: t('FOB'), landed: t('Arancel y flete') }

/**
 * Dinero que sale por compras (producción, tránsito y, si se pide, los pedidos que sugiere el Planificador) contra lo
 * que se espera cobrar. Las condiciones de pago son supuestos ajustables: el Excel no trae las fechas de pago.
 */
export function PurchasesCash() {
  const [horizon, setHorizon] = useState<(typeof HORIZONS)[number]>('60')
  const [fobDays, setFobDays] = useState(30)
  const [suggested, setSuggested] = useState(false)
  const data = useAsync(
    () => purchasesCash.get({ horizonDays: Number(horizon), fobDaysBefore: fobDays, includeSuggested: suggested }),
    [horizon, fobDays, suggested],
  )
  const d = data.data
  const sm = d?.summary
  const chart = useMemo(
    () =>
      (d?.series ?? []).map((p) => ({
        date: p.date,
        fob: -Math.round(p.fob),
        landed: -Math.round(p.landed),
        cumulative: Math.round(p.cumulative),
      })),
    [d],
  )

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-xl font-semibold">{t('Compras: qué sale y cómo queda la caja')}</h2>
        <div className="flex flex-wrap items-end gap-4">
          <NumberField label={t('FOB se paga antes de llegar')} value={fobDays} min={0} max={120} suffix={t('días')} onCommit={setFobDays} />
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input type="checkbox" checked={suggested} onChange={(e) => setSuggested(e.target.checked)} />
            {t('Incluir pedidos sugeridos')}
          </label>
        </div>
      </div>
      <Segmented
        label={t('Horizonte')}
        value={horizon}
        options={HORIZONS.map((h) => ({ value: h, label: t('{{days}} días', { days: h }) }))}
        onChange={setHorizon}
      />
      <ErrorAlert message={data.error} />
      {d && !d.has_supply_data && (
        <Callout tone="info">{t('Aún no hay órdenes en producción ni embarques en tránsito: carga el Excel del tracker en el Planificador.')}</Callout>
      )}
      {d && d.channels_covered.length === 0 && (
        <Callout tone="warning">{t('Ningún canal informa liquidaciones todavía: las entradas esperadas son cero y el neto solo refleja las compras.')}</Callout>
      )}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Sale por compras')}
          value={money(sm?.outflow_total ?? 0)}
          hint={t('{{fob}} FOB + {{landed}} arancel y flete', { fob: money(sm?.outflow_fob ?? 0), landed: money(sm?.outflow_landed ?? 0) })}
          className="text-red-600 dark:text-red-400"
        />
        <Kpi title={t('Entra por liquidaciones')} value={money(sm?.inflow_expected ?? 0)} hint={t('proyección de cobros del periodo')} className="text-green-700 dark:text-green-300" />
        <Kpi title={t('Neto del periodo')} value={money(sm?.net ?? 0)} className={tone(sm?.net)} />
        <Kpi
          title={t('Punto más bajo de la caja')}
          value={money(sm?.lowest_point?.cumulative ?? 0)}
          hint={sm?.first_negative_date ? t('en negativo desde {{date}}', { date: sm.first_negative_date }) : t('no pasa a negativo')}
          className={sm?.first_negative_date ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>
      {(sm?.outflow_beyond_horizon ?? 0) > 0 && (
        <Callout tone="info">{t('Hay {{money}} más en pagos que caen después de este horizonte.', { money: money(sm?.outflow_beyond_horizon ?? 0) })}</Callout>
      )}
      {d && (d.undated.lines > 0 || d.without_cost.length > 0) && (
        <Callout tone="warning">
          {d.undated.lines > 0 && t('{{lines}} líneas ({{qty}} unidades) no tienen fecha de llegada y no entran a la proyección. ', { lines: count(d.undated.lines), qty: count(d.undated.qty) })}
          {d.without_cost.length > 0 && t('Sin costo cargado, no suman dinero: {{skus}}.', { skus: d.without_cost.slice(0, 8).join(', ') + (d.without_cost.length > 8 ? '…' : '') })}
        </Callout>
      )}

      <ChartCard
        title={t('Pagos de compras y saldo acumulado')}
        subtitle={t('Barras hacia abajo: pagos por día (FOB y arancel y flete). Línea: saldo acumulado = cobros esperados menos compras.')}
        csv={chart.map((r) => ({ fecha: r.date, fob: -r.fob, arancel_y_flete: -r.landed, saldo_acumulado: r.cumulative }))}
        filename="flujo-de-caja-compras"
      >
        {chart.length === 0 ? (
          <EmptyChart>{data.loading ? t('Cargando…') : t('Sin proyección.')}</EmptyChart>
        ) : (
          <ResponsiveContainer width="100%" height={320}>
            <ComposedChart data={chart} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fontSize: 11 }} />
              <YAxis yAxisId="left" tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
              <YAxis yAxisId="right" orientation="right" tickFormatter={axisMoney} tick={{ fontSize: 11 }} width={56} />
              <Tooltip
                content={({ active, payload, label }) =>
                  active && payload?.length ? (
                    <TipBox
                      title={String(label)}
                      rows={payload.map((p) => ({ label: p.name, value: money(Number(p.value)), color: String(p.color ?? p.stroke ?? '') }))}
                    />
                  ) : null
                }
              />
              <Bar yAxisId="left" dataKey="fob" name={KIND.fob} stackId="day" fill="#ef4444" />
              <Bar yAxisId="left" dataKey="landed" name={KIND.landed} stackId="day" fill="#fca5a5" />
              <Line yAxisId="right" type="monotone" dataKey="cumulative" name={t('Saldo acumulado')} stroke="#f59e0b" strokeWidth={2} dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </ChartCard>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Fecha de pago')}</TableHead>
                <TableHead>{t('SKU')}</TableHead>
                <TableHead>{t('Origen')}</TableHead>
                <TableHead>{t('Concepto')}</TableHead>
                <TableHead>{t('Referencia')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Importe')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.events.length ?? 0) === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('No hay pagos de compras proyectados.')}
                  </TableCell>
                </TableRow>
              )}
              {(d?.events ?? []).slice(0, 40).map((e, i) => (
                <TableRow key={`${e.date}-${e.sku}-${e.kind}-${e.source}-${i}`}>
                  <TableCell className="whitespace-nowrap">
                    {e.date}
                    {e.overdue && <span className="ml-1 text-xs text-amber-700 dark:text-amber-300">{t('vencido')}</span>}
                  </TableCell>
                  <TableCell className="font-medium">{e.sku}</TableCell>
                  <TableCell>
                    <Pill label={SOURCE[e.source].label} className={SOURCE[e.source].pill} />
                  </TableCell>
                  <TableCell>{KIND[e.kind]}</TableCell>
                  <TableCell className="text-muted-foreground text-xs">{e.reference || '—'}</TableCell>
                  <TableCell className="text-right">{count(e.qty)}</TableCell>
                  <TableCell className="text-right">{money(e.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      <Hint>
        {t('Supuestos: en producción el FOB se paga los días indicados antes de llegar a bodega y el arancel y flete al llegar; en tránsito el FOB ya está pagado. Los pedidos sugeridos pagan el FOB el día de pedir. El costo sale de la última recepción de contenedor de cada SKU o, si no hay, del costo vigente. Una fecha vencida se paga mañana. Es una proyección, no un calendario de pagos.')}
      </Hint>
    </section>
  )
}
