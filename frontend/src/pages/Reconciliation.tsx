import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, EmptyChart, PALETTE } from '@/components/charts/kit'
import { Waterfall, type WaterfallStep } from '@/components/charts/Waterfall'
import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, pct1 } from '@/components/analytics/ui'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { analytics, type LabelKind } from '@/lib/analytics'
import { api, CHANNEL_LABEL, type Filters, type SettlementRow } from '@/lib/api'
import { count, money, tone } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { type AggregateSpec } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

/** Lo que no cuadra en un estado de cuenta: ventas - comisiones - envío + ajustes - neto depositado. */
const gap = (r: SettlementRow) => r.gross_amount - r.fees_amount - r.shipping_amount + r.adjustment_amount - r.net_payout
const monthOf = (r: SettlementRow) => (r.statement_date ?? r.payout_date ?? '').slice(0, 7)

const LABEL_KIND: Record<LabelKind, { label: string; explain: string; pill: string }> = {
  order: {
    label: t('Orden de venta'),
    explain: t('Ya está en la utilidad de su orden.'),
    pill: PILL.green,
  },
  sample: {
    label: t('Muestra a creador'),
    explain: t('Su costo se ve en Muestras; no entra a la utilidad.'),
    pill: PILL.blue,
  },
  shipment_without_order: {
    label: t('Envío sin orden de venta'),
    explain:
      t('Hay envío pero la orden aún no se liquida (o se canceló). Suele ser dinero ya gastado con ingreso pendiente.'),
    pill: PILL.amber,
  },
  unmatched: {
    label: t('Sin coincidencia'),
    explain: t('La etiqueta no corresponde a ninguna orden ni envío conocidos: órdenes viejas, otra tienda o un error.'),
    pill: PILL.red,
  },
}

/** Un día de cargos de etiquetas por tipo de orden. */
type LabelDay = { day: string } & Record<LabelKind, number>
const LABEL_SPEC: AggregateSpec<LabelDay> = { dateKey: 'day', sum: ['order', 'sample', 'shipment_without_order', 'unmatched'] }

export function Reconciliation() {
  const data = useAsync(() => analytics.reconciliation(), [])
  const scope = useScope()
  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const cash = useAsync(() => api.cashflow(filters), [filters])
  const [detail, setDetail] = useState<{ title: string; rows: SettlementRow[] } | null>(null)
  const d = data.data
  const labelDays = useMemo<LabelDay[]>(() => d?.labels.by_day ?? [], [d])
  const labelLine = usePeriodSeries(labelDays, LABEL_SPEC)
  const statements = useMemo(() => cash.data?.rows ?? [], [cash.data])

  const steps = useMemo<WaterfallStep[]>(() => {
    if (!statements.length) return []
    const sum = (f: (r: SettlementRow) => number) => statements.reduce((a, r) => a + f(r), 0)
    const gross = sum((r) => r.gross_amount)
    const fees = sum((r) => r.fees_amount)
    const ship = sum((r) => r.shipping_amount)
    const adj = sum((r) => r.adjustment_amount)
    const net = sum((r) => r.net_payout)
    const other = net - (gross - fees - ship + adj)
    return [
      { id: 'gross', label: t('Lo vendido'), kind: 'total', value: gross },
      { id: 'fees', label: t('Comisiones'), kind: 'delta', value: -fees },
      { id: 'shipping', label: t('Envío'), kind: 'delta', value: -ship },
      { id: 'adj', label: t('Reembolsos y ajustes'), kind: 'delta', value: adj },
      ...(Math.abs(other) >= 0.5 ? [{ id: 'other', label: t('Otras diferencias'), kind: 'delta' as const, value: other }] : []),
      { id: 'net', label: t('Lo liquidado'), kind: 'total', value: net },
    ]
  }, [statements])

  const onStep = (st: WaterfallStep) => {
    const by: Record<string, (r: SettlementRow) => number> = {
      gross: (r) => r.gross_amount,
      fees: (r) => r.fees_amount,
      shipping: (r) => r.shipping_amount,
      adj: (r) => Math.abs(r.adjustment_amount),
      other: (r) => Math.abs(gap(r)),
      net: (r) => r.net_payout,
    }
    const f = by[st.id] ?? by.gross
    setDetail({ title: t('Estados de cuenta con más peso en «{{label}}»', { label: st.label }), rows: [...statements].sort((a, b) => f(b) - f(a)).slice(0, 15) })
  }

  // Diferencias por mes y canal (suma de lo que no cuadra en cada estado de cuenta).
  const channels = useMemo(() => [...new Set(statements.map((r) => r.channel))], [statements])
  const gaps = useMemo(() => {
    const m = new Map<string, Record<string, string | number>>()
    for (const r of statements) {
      const k = monthOf(r)
      if (!k) continue
      const row = m.get(k) ?? { month: k }
      row[r.channel] = Number(row[r.channel] ?? 0) + gap(r)
      m.set(k, row)
    }
    return [...m.values()].sort((a, b) => String(a.month).localeCompare(String(b.month)))
  }, [statements])
  const sm = d?.summary
  const payments = [...(d?.settlements.failed ?? []), ...(d?.settlements.stuck ?? [])]

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Conciliación y fugas')}</h1>
      <ErrorAlert message={data.error} />
      <ErrorAlert message={cash.error} />

      {((sm?.failed_payments ?? 0) > 0 || (sm?.stuck_payments ?? 0) > 0) && (
        <Callout tone="danger">
          <strong>
            {t('{{money}} en pagos fallidos y {{money2}} sin depositar tras {{v}} días.', { money: money(sm?.failed_payments ?? 0), money2: money(sm?.stuck_payments ?? 0), v: d?.settlements.stuck_days })}</strong>{' '}
          {t('Revisa la cuenta bancaria en el panel de cada plataforma.')}
        </Callout>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Etiquetas sin explicar')}
          value={money(sm?.unassigned_labels_total ?? 0)}
          hint={t('{{count}} órdenes de Redo sin venta asociada', { count: count(sm?.unassigned_labels_count ?? 0) })}
          className={(sm?.unassigned_labels_total ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Líneas sin comisión')}
          value={count(sm?.zero_fee_lines ?? 0)}
          hint={t('venta con comisión $0 (posible dato faltante)')}
          className={(sm?.zero_fee_lines ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Comisión anormal')}
          value={count(sm?.high_fee_lines ?? 0)}
          hint={t('más del doble de la tasa típica del canal')}
          className={(sm?.high_fee_lines ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Canales con cambio de tasa')}
          value={count(sm?.fee_drift_channels ?? 0)}
          hint={t('2 puntos o más contra las semanas anteriores')}
          className={(sm?.fee_drift_channels ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('De lo vendido a lo que realmente se liquida')}
          subtitle={t('Suma de los estados de cuenta del período global. Clic en una barra para ver qué estados pesan más.')}
          csv={steps.map((x) => ({ concepto: x.label, tipo: x.kind === 'total' ? 'total' : 'cambio', monto: x.value }))}
          filename="conciliacion-cascada"
        >
          {steps.length === 0 ? (
            <EmptyChart>{cash.loading ? t('Cargando…') : t('Sin estados de cuenta en este período.')}</EmptyChart>
          ) : (
            <Waterfall steps={steps} onStepClick={onStep} />
          )}
        </ChartCard>

        <ChartCard
          title={t('Diferencias por mes y canal')}
          subtitle={t('Ventas - comisiones - envío + ajustes - neto depositado. Cerca de $0 = el estado cuadra. Clic en un mes para ver sus estados.')}
          csv={gaps.map((g) => ({ ...g }))}
          filename="conciliacion-diferencias"
        >
          {gaps.length === 0 ? (
            <EmptyChart>{cash.loading ? t('Cargando…') : t('Sin estados de cuenta en este período.')}</EmptyChart>
          ) : (
            <ComboChart
              data={gaps}
              xKey="month"
              leftFormat={(v) => money(v)}
              series={channels.map((c, i) => ({ key: c, label: CHANNEL_LABEL[c] ?? c, type: 'bar' as const, color: PALETTE[i % PALETTE.length] }))}
              onPointClick={(r) => {
                const month = String(r.month)
                setDetail({ title: t('Estados de cuenta de {{month}}', { month }), rows: statements.filter((x) => monthOf(x) === month) })
              }}
            />
          )}
        </ChartCard>
      </div>

      {detail && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">{t(detail.title)}</CardTitle>
            <button type="button" onClick={() => setDetail(null)} className="rounded border px-2 py-0.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800">
              {t('Cerrar')}
            </button>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead>{t('Estado de cuenta')}</TableHead>
                  <TableHead>{t('Cierre')}</TableHead>
                  <TableHead className="text-right">{t('Ventas')}</TableHead>
                  <TableHead className="text-right">{t('Comisiones')}</TableHead>
                  <TableHead className="text-right">{t('Envío')}</TableHead>
                  <TableHead className="text-right">{t('Ajustes')}</TableHead>
                  <TableHead className="text-right">{t('Neto')}</TableHead>
                  <TableHead className="text-right">{t('Diferencia')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {detail.rows.map((r) => (
                  <TableRow key={`${r.channel}-${r.external_id}`}>
                    <TableCell>
                      <ChannelBadge channel={r.channel} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{r.external_id}</TableCell>
                    <TableCell>{r.statement_date ?? '—'}</TableCell>
                    <TableCell className="text-right">{money(r.gross_amount)}</TableCell>
                    <TableCell className="text-right">{money(r.fees_amount)}</TableCell>
                    <TableCell className="text-right">{money(r.shipping_amount)}</TableCell>
                    <TableCell className={`text-right ${tone(r.adjustment_amount)}`}>{money(r.adjustment_amount)}</TableCell>
                    <TableCell className="text-right font-medium">{money(r.net_payout)}</TableCell>
                    <TableCell className={`text-right ${Math.abs(gap(r)) >= 0.5 ? 'font-medium text-amber-700 dark:text-amber-300' : 'text-muted-foreground'}`}>{money(gap(r))}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>{t('Cargos de etiquetas (Redo) según su orden')}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead>{t('Qué significa')}</TableHead>
                <TableHead className="text-right">{t('Órdenes')}</TableHead>
                <TableHead className="text-right">{t('Monto')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(Object.keys(LABEL_KIND) as LabelKind[]).map((k) => (
                <TableRow key={k}>
                  <TableCell>
                    <Pill label={LABEL_KIND[k].label} className={LABEL_KIND[k].pill} />
                  </TableCell>
                  <TableCell className="text-muted-foreground max-w-md text-sm">{LABEL_KIND[k].explain}</TableCell>
                  <TableCell className="text-right">{count(d?.labels.summary[k].orders ?? 0)}</TableCell>
                  <TableCell className="text-right">{money(d?.labels.summary[k].amount ?? 0)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <ChartCard
        title={t('Cargos de etiquetas en el tiempo según su orden')}
        subtitle={t('Dinero cobrado por Redo y a qué corresponde. Lo amarillo y rojo es lo que no se explica con una venta.')}
        csv={labelLine.data.map((m) => ({ ...m, day: labelLine.titleFormat(m.day) }))}
        filename="conciliacion-etiquetas-en-el-tiempo"
        actions={labelLine.controls}
      >
        <ComboChart
          data={labelLine.data}
          xKey="day"
          xFormat={labelLine.xFormat}
          titleFormat={labelLine.titleFormat}
          series={(Object.keys(LABEL_KIND) as LabelKind[]).map((k) => ({
            key: k,
            label: LABEL_KIND[k].label,
            type: 'bar' as const,
            stack: 'l',
            color: { order: '#10b981', sample: '#3b82f6', shipment_without_order: '#f59e0b', unmatched: '#ef4444' }[k],
          }))}
        />
      </ChartCard>

      <Card>
        <CardHeader>
          <CardTitle>{t('Etiquetas más caras sin orden de venta')}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Orden')}</TableHead>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead>{t('Cobrada')}</TableHead>
                <TableHead className="text-right">{t('Monto')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.labels.unmatched.length ?? 0) === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-muted-foreground py-8 text-center">
                    {data.loading ? t('Cargando…') : t('No hay etiquetas sin explicar.')}
                  </TableCell>
                </TableRow>
              )}
              {(d?.labels.unmatched ?? []).slice(0, 25).map((u) => (
                <TableRow key={u.order_id}>
                  <TableCell className="font-mono text-xs">{u.order_id}</TableCell>
                  <TableCell>
                    <Pill label={LABEL_KIND[u.kind].label} className={LABEL_KIND[u.kind].pill} />
                  </TableCell>
                  <TableCell>{u.charged ?? '—'}</TableCell>
                  <TableCell className="text-right">{money(u.amount)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t('Tasa de comisión por canal')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead className="text-right">{t('Líneas')}</TableHead>
                  <TableHead className="text-right">{t('Típica')}</TableHead>
                  <TableHead className="text-right">{t('Reciente')}</TableHead>
                  <TableHead className="text-right">{t('Anterior')}</TableHead>
                  <TableHead className="text-right">{t('Cambio')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.fees.channels ?? []).map((c) => (
                  <TableRow key={c.channel}>
                    <TableCell>
                      <ChannelBadge channel={c.channel} />
                    </TableCell>
                    <TableCell className="text-right">{count(c.lines)}</TableCell>
                    <TableCell className="text-right">{pct1(c.median_rate)}</TableCell>
                    <TableCell className="text-right">{pct1(c.recent_rate)}</TableCell>
                    <TableCell className="text-right">{pct1(c.baseline_rate)}</TableCell>
                    <TableCell className={`text-right ${c.drift_alert ? 'font-medium text-red-600 dark:text-red-400' : tone(c.drift)}`}>
                      {c.drift == null ? '—' : `${c.drift > 0 ? '+' : ''}${(c.drift * 100).toFixed(1)} pts`}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t('Pagos fallidos y atorados')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead>{t('Estado de cuenta')}</TableHead>
                  <TableHead>{t('Cierre')}</TableHead>
                  <TableHead>{t('Estado')}</TableHead>
                  <TableHead className="text-right">{t('Monto')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {payments.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin pagos fallidos ni atorados.')}
                    </TableCell>
                  </TableRow>
                )}
                {payments.map((s) => (
                  <TableRow key={s.external_id}>
                    <TableCell>
                      <ChannelBadge channel={s.channel} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{s.external_id}</TableCell>
                    <TableCell>{s.statement_date ?? '—'}</TableCell>
                    <TableCell>
                      <Pill
                        label={s.status === 'failed' ? t('Fallido') : t('Sin depositar')}
                        className={s.status === 'failed' ? PILL.red : PILL.amber}
                      />
                    </TableCell>
                    <TableCell className="text-right">{money(s.net_payout)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t('Líneas con comisión anormal')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Orden')}</TableHead>
                  <TableHead>SKU</TableHead>
                  <TableHead className="text-right">{t('Venta')}</TableHead>
                  <TableHead className="text-right">{t('Comisión')}</TableHead>
                  <TableHead className="text-right">{t('Tasa (típica)')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.fees.high_fee.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin comisiones fuera de lo normal.')}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.fees.high_fee ?? []).slice(0, 15).map((l) => (
                  <TableRow key={`${l.order_id}-${l.sku}`}>
                    <TableCell className="font-mono text-xs">{l.order_id}</TableCell>
                    <TableCell>{l.sku}</TableCell>
                    <TableCell className="text-right">{money(l.gross)}</TableCell>
                    <TableCell className="text-right">{money(l.fees)}</TableCell>
                    <TableCell className="text-right">
                      {pct1(l.rate)} <span className="text-muted-foreground">({pct1(l.typical)})</span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t('Líneas con comisión $0')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Orden')}</TableHead>
                  <TableHead>SKU</TableHead>
                  <TableHead>{t('Fecha')}</TableHead>
                  <TableHead className="text-right">{t('Venta')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(d?.fees.zero_fee.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Todas las ventas traen comisión.')}
                    </TableCell>
                  </TableRow>
                )}
                {(d?.fees.zero_fee ?? []).slice(0, 15).map((l) => (
                  <TableRow key={`${l.order_id}-${l.sku}`}>
                    <TableCell className="font-mono text-xs">{l.order_id}</TableCell>
                    <TableCell>{l.sku}</TableCell>
                    <TableCell>{l.date}</TableCell>
                    <TableCell className="text-right">{money(l.gross)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <Hint>
        {t('Cada cargo de etiqueta se cruza por número de orden con tus ventas y con los envíos de la plataforma. Los “sin orden de venta” no siempre son fuga: en TikTok Shop solo entran a la utilidad las órdenes ya liquidadas, así que la etiqueta de una orden pendiente aparece aquí hasta que se liquide.')}
      </Hint>
    </div>
  )
}
