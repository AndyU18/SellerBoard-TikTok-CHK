import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { Callout, ErrorAlert, Hint, PILL, Pill, Segmented, pct1 } from '@/components/analytics/ui'
import { BubbleChart, type BubblePoint } from '@/components/charts/BubbleChart'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { stateCode, UsTileMap } from '@/components/charts/UsTileMap'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { CHANNEL_LABEL, type Channel } from '@/lib/api'
import { count, money } from '@/lib/format'
import { daysFromPreset, redo, type RedoCostBucket, type RedoOrderRow, type RedoOrigin } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const ORIGIN_LABEL: Record<RedoOrigin, { label: string; pill: string }> = {
  tiktok_shop: { label: t('TikTok Shop'), pill: PILL.green },
  walmart: { label: t('Walmart'), pill: PILL.blue },
  tiktok_pendiente: { label: t('TikTok (sin sincronizar)'), pill: PILL.amber },
  shopify: { label: t('Shopify (sin integrar)'), pill: PILL.slate },
  otro: { label: t('Otro'), pill: PILL.slate },
}

/** Rangos de costo que entrega la API (mismos textos que backend/app/redo_analytics.py BUCKETS). */
const BUCKET_RANGE: Record<string, [number, number]> = {
  'Menos de $8': [0, 8],
  '$8 a $12': [8, 12],
  '$12 a $16': [12, 16],
  '$16 a $25': [16, 25],
  '$25 o más': [25, Infinity],
}

type SortKey = 'cost' | 'orders' | 'avg_cost' | 'cost_per_unit' | 'share_of_sales' | 'key'
type Metric = 'avg_cost' | 'cost' | 'share_of_sales'

const METRICS: { value: Metric; label: string }[] = [
  { value: 'avg_cost', label: t('Costo promedio por orden') },
  { value: 'cost', label: t('Costo total') },
  { value: 'share_of_sales', label: t('% de la venta') },
]

const channelName = (key: string) => CHANNEL_LABEL[key as Channel] ?? key
const pctAxis = (v: number) => `${(v * 100).toFixed(1)}%`

function OrdersTable({ rows, empty, focus }: { rows: RedoOrderRow[]; empty: string; focus: string | null }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Orden')}</TableHead>
          <TableHead>{t('Origen')}</TableHead>
          <TableHead>{t('Estado')}</TableHead>
          <TableHead>{t('Fecha')}</TableHead>
          <TableHead className="text-right">{t('Etiquetas')}</TableHead>
          <TableHead className="text-right">{t('Corrección')}</TableHead>
          <TableHead className="text-right">{t('Venta neta')}</TableHead>
          <TableHead className="text-right">{t('Costo')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={8} className="text-muted-foreground py-8 text-center">
              {empty}
            </TableCell>
          </TableRow>
        )}
        {rows.map((o) => (
          <TableRow key={o.order} className={focus === o.order ? 'bg-blue-50 dark:bg-blue-950/60' : ''}>
            <TableCell className="font-mono text-xs">{o.order}</TableCell>
            <TableCell>
              <Pill label={ORIGIN_LABEL[o.channel]?.label ?? o.channel} className={ORIGIN_LABEL[o.channel]?.pill ?? PILL.slate} />
            </TableCell>
            <TableCell>{o.state ? tb(o.state) : '—'}</TableCell>
            <TableCell>{o.date}</TableCell>
            <TableCell className="text-right">
              {count(o.labels)}
              {o.voids > 0 && <span className="text-muted-foreground">{t(' ({{voids}} anul.)', { voids: o.voids })}</span>}
            </TableCell>
            <TableCell className={`text-right ${o.surcharge > 0 ? 'text-amber-600 dark:text-amber-400' : ''}`}>{money(o.surcharge)}</TableCell>
            <TableCell className="text-right">{money(o.net_sales)}</TableCell>
            <TableCell className="text-right font-medium">{money(o.cost)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

/** Chip que muestra un filtro activo y permite quitarlo. */
function ActiveFilter({ label, onClear }: { label: string; onClear: () => void }) {
  return (
    <button type="button" onClick={onClear} className="rounded-full border bg-blue-50 dark:bg-blue-950/60 px-3 py-1 text-xs hover:bg-blue-100 dark:hover:bg-blue-900">
      {label} ✕
    </button>
  )
}

export function RedoCosts() {
  const { preset } = useScope()
  const days = daysFromPreset(preset)
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'cost', dir: -1 })
  const [metric, setMetric] = useState<Metric>('avg_cost')
  const [selState, setSelState] = useState<string | null>(null)
  const [bucket, setBucket] = useState<string | null>(null)
  const [focusOrder, setFocusOrder] = useState<string | null>(null)
  const data = useAsync(() => redo.costs(days), [days])
  const d = data.data
  const empty = (msg: string) => <EmptyChart>{data.loading ? t('Cargando…') : msg}</EmptyChart>

  const states = useMemo(() => {
    const rows = [...(d?.by_state ?? [])]
    rows.sort((a, b) => {
      const av = a[sort.key] ?? -Infinity
      const bv = b[sort.key] ?? -Infinity
      if (typeof av === 'string' && typeof bv === 'string') return av.localeCompare(bv) * sort.dir
      return ((av as number) - (bv as number)) * sort.dir
    })
    return rows
  }, [d?.by_state, sort])

  // Un estado es "caro" si su costo promedio por orden supera 1.25 veces el promedio general.
  const avgAll = useMemo(() => {
    const rows = d?.by_state ?? []
    const orders = rows.reduce((s, r) => s + r.orders, 0)
    return orders ? rows.reduce((s, r) => s + r.cost, 0) / orders : null
  }, [d?.by_state])
  const pricey = (r: RedoCostBucket) => avgAll != null && r.orders >= 5 && r.avg_cost != null && r.avg_cost > avgAll * 1.25

  const toggle = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'key' ? 1 : -1 }))
  const head = (key: SortKey, label: string, right = true) => (
    <TableHead className={right ? 'text-right' : ''}>
      <button type="button" onClick={() => toggle(key)} className="hover:underline">
        {label}
        {sort.key === key ? (sort.dir === 1 ? ' ▲' : ' ▼') : ''}
      </button>
    </TableHead>
  )

  const metricFmt = metric === 'share_of_sales' ? pctAxis : money
  const mapData = (d?.by_state ?? [])
    .filter((s) => s[metric] != null)
    .map((s) => ({ state: s.key, value: s[metric] as number, extra: t('{{orders}} órdenes', { orders: s.orders }) }))

  const pickState = (name: string) => {
    const next = selState === name ? null : name
    setSelState(next)
    if (next) {
      const row = (d?.by_state ?? []).find((s) => stateCode(s.key) === stateCode(next))
      if (row) document.getElementById(`redo-state-${row.key}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }
  const selCode = stateCode(selState)

  const range = bucket ? BUCKET_RANGE[bucket] : null
  const inBucket = (o: RedoOrderRow) => !range || (o.cost >= range[0] && o.cost < range[1])
  const topOrders = (d?.top_orders ?? []).filter(inBucket)
  const relabeled = (d?.relabeled_orders ?? []).filter(inBucket)

  const bubbles = useMemo<BubblePoint[]>(() => {
    const seen = new Map<string, RedoOrderRow>()
    for (const o of [...(d?.top_orders ?? []), ...(d?.relabeled_orders ?? [])]) seen.set(o.order, o)
    return [...seen.values()].map((o) => ({
      id: o.order,
      label: t('Orden {{order}}', { order: o.order }),
      x: o.cost,
      y: o.surcharge,
      z: Math.max(o.net_sales ?? 0, 1),
      group: ORIGIN_LABEL[o.channel]?.label ?? o.channel,
    }))
  }, [d?.top_orders, d?.relabeled_orders])

  const channels = (d?.by_channel ?? []).map((c) => ({ ...c, name: channelName(c.key) }))

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{t('Redo: costo por orden')}</h1>
        {d && (
          <p className="text-muted-foreground text-xs">{t('Del {{start}} al {{end}} (período global: {{days}} días)', { start: d.window.start, end: d.window.end, days })}</p>
        )}
      </div>

      <ErrorAlert message={data.error} />
      {data.loading && !d && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}

      {(d?.unmatched_orders ?? 0) > 0 && (
        <Callout tone="warning">
          <strong>{t('{{count}} órdenes con etiqueta no están en las ventas de la app', { count: count(d?.unmatched_orders) })}</strong> {t('(TikTok sin sincronizar, Shopify sin integrar u otras), así que no aparecen en las tablas por canal y por estado.')} {t('Las {{count}} restantes sí se pudieron comparar con su venta.', { count: count(d?.matched_orders) })}
        </Callout>
      )}

      <ChartCard
        title={t('Por canal de venta')}
        subtitle={t('Barras: costo total. Línea (eje derecho): costo promedio por orden.')}
        filename="redo-por-canal"
        csv={channels.map((c) => ({
          Canal: tb(c.name),
          Ordenes: c.orders,
          Costo: c.cost,
          'Costo promedio': c.avg_cost,
          'Costo por unidad': c.cost_per_unit,
          '% de la venta neta': c.share_of_sales == null ? null : Math.round(c.share_of_sales * 10000) / 100,
        }))}
      >
        {channels.length === 0 ? (
          empty(t('Sin órdenes comparables con ventas en este período.'))
        ) : (
          <div className="space-y-4">
            <ComboChart
              data={channels}
              xKey="name"
              height={240}
              rightFormat={(v) => `$${v.toFixed(0)}`}
              series={[
                { key: 'cost', label: t('Costo total'), type: 'bar', color: '#2563eb', format: money },
                { key: 'avg_cost', label: t('Costo promedio por orden'), type: 'line', axis: 'right', color: '#dc2626', format: money },
              ]}
            />
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Canal')}</TableHead>
                    <TableHead className="text-right">{t('Órdenes')}</TableHead>
                    <TableHead className="text-right">{t('Costo')}</TableHead>
                    <TableHead className="text-right">{t('Costo promedio')}</TableHead>
                    <TableHead className="text-right">{t('Costo por unidad')}</TableHead>
                    <TableHead className="text-right">{t('% de la venta neta')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {channels.map((c) => (
                    <TableRow key={c.key}>
                      <TableCell>
                        <ChannelBadge channel={c.key as Channel} />
                      </TableCell>
                      <TableCell className="text-right">{count(c.orders)}</TableCell>
                      <TableCell className="text-right">{money(c.cost)}</TableCell>
                      <TableCell className="text-right">{money(c.avg_cost)}</TableCell>
                      <TableCell className="text-right">{money(c.cost_per_unit)}</TableCell>
                      <TableCell className="text-right">{pct1(c.share_of_sales)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
      </ChartCard>

      <ChartCard
        title={t('Mapa de EE. UU. por estado de destino')}
        subtitle={t('Elige la métrica; pasa el cursor para el detalle y haz clic en un estado para resaltar su fila en la tabla.')}
        filename="redo-mapa-estados"
        csv={(d?.by_state ?? []).map((s) => ({
          Estado: s.key,
          Ordenes: s.orders,
          Costo: s.cost,
          'Costo promedio': s.avg_cost,
          '% de la venta': s.share_of_sales == null ? null : Math.round(s.share_of_sales * 10000) / 100,
        }))}
        actions={<Segmented label={t('Métrica del mapa')} value={metric} options={METRICS} onChange={setMetric} />}
      >
        {mapData.length === 0 ? (
          empty(t('Sin datos por estado.'))
        ) : (
          <UsTileMap
            data={mapData}
            format={metricFmt}
            selected={selState}
            onStateClick={pickState}
            describe={(name, v, extra) =>
              v == null ? t('{{name}}: sin datos', { name }) : `${name}: ${metricFmt(v)} (${METRICS.find((m) => m.value === metric)?.label.toLowerCase()}) · ${extra ?? ''}`
            }
          />
        )}
      </ChartCard>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle>{t('Por estado de destino')}</CardTitle>
            {selState && <ActiveFilter label={t('Resaltado: {{selState}}', { selState })} onClear={() => setSelState(null)} />}
          </CardHeader>
          <CardContent className="max-h-[32rem] overflow-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  {head('key', t('Estado'), false)}
                  {head('orders', t('Órdenes'))}
                  {head('cost', t('Costo'))}
                  {head('avg_cost', 'Promedio')}
                  {head('share_of_sales', '% venta')}
                </TableRow>
              </TableHeader>
              <TableBody>
                {states.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin datos.')}
                    </TableCell>
                  </TableRow>
                )}
                {states.map((s) => {
                  const on = selCode != null && stateCode(s.key) === selCode
                  return (
                    <TableRow
                      key={s.key}
                      id={`redo-state-${s.key}`}
                      className={on ? 'bg-blue-100 dark:bg-blue-950' : pricey(s) ? 'bg-red-50 dark:bg-red-950/60' : ''}
                      onClick={() => setSelState(on ? null : s.key)}
                    >
                      <TableCell className={on ? 'font-semibold' : ''}>{tb(s.key)}</TableCell>
                      <TableCell className="text-right">{count(s.orders)}</TableCell>
                      <TableCell className="text-right">{money(s.cost)}</TableCell>
                      <TableCell className={`text-right ${pricey(s) ? 'font-medium text-red-700 dark:text-red-300' : ''}`}>
                        {money(s.avg_cost)}
                      </TableCell>
                      <TableCell className="text-right">{pct1(s.share_of_sales)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <ChartCard
          title={t('Órdenes por rango de costo')}
          subtitle={t('Haz clic en una barra para filtrar las tablas de órdenes de abajo a ese rango.')}
          filename="redo-distribucion"
          csv={(d?.distribution ?? []).map((b) => ({ Rango: b.bucket, Ordenes: b.orders }))}
        >
          {Math.max(0, ...(d?.distribution ?? []).map((b) => b.orders)) === 0 ? (
            empty(t('Sin órdenes con costo en este período.'))
          ) : (
            <ComboChart
              data={(d?.distribution ?? []).map((b) => ({ ...b, label: tb(b.bucket) }))}
              xKey="label"
              leftFormat={(v) => String(v)}
              series={[{ key: 'orders', label: t('Órdenes'), type: 'bar', color: '#2563eb', format: (v) => t('{{count}} órdenes', { count: count(v) }) }]}
              onPointClick={(row) => setBucket((b) => (b === row.bucket ? null : String(row.bucket)))}
            />
          )}
          {bucket && (
            <div className="mt-2">
              <ActiveFilter label={t('Rango: {{bucket}}', { bucket })} onClear={() => setBucket(null)} />
            </div>
          )}
        </ChartCard>
      </div>

      <ChartCard
        title={t('Costo por orden frente a corrección del carrier')}
        subtitle={t('Cada burbuja es una orden (las 25 más caras y las re-etiquetadas). Tamaño = venta neta; color = origen. Clic para resaltarla en las tablas.')}
        filename="redo-dispersion"
        csv={bubbles.map((b) => ({ Orden: b.id, Origen: b.group, Costo: b.x, 'Correccion del carrier': b.y, 'Venta neta': b.z }))}
      >
        {bubbles.length === 0 ? (
          empty(t('Sin órdenes en este período.'))
        ) : (
          <>
            <BubbleChart
              points={bubbles}
              xLabel={t('Costo de la orden')}
              yLabel={t('Corrección del carrier')}
              zLabel={t('Venta neta')}
              xFormat={money}
              yFormat={money}
              zFormat={money}
              onPointClick={(p) => setFocusOrder((cur) => (cur === p.id ? null : p.id))}
            />
            {focusOrder && (
              <div className="mt-2">
                <ActiveFilter label={t('Orden resaltada: {{focusOrder}}', { focusOrder })} onClear={() => setFocusOrder(null)} />
              </div>
            )}
          </>
        )}
      </ChartCard>

      <Card>
        <CardHeader>
          <CardTitle>{t('Las 25 órdenes más caras{{v}}', { v: bucket ? ` · ${bucket}` : '' })}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <OrdersTable rows={topOrders} focus={focusOrder} empty={data.loading ? t('Cargando…') : t('Sin órdenes en este periodo o rango.')} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t('Órdenes re-etiquetadas{{v}}', { v: bucket ? ` · ${bucket}` : '' })}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <OrdersTable
            rows={relabeled}
            focus={focusOrder}
            empty={data.loading ? t('Cargando…') : t('Ninguna orden re-etiquetada en este periodo o rango.')}
          />
        </CardContent>
      </Card>

      <Hint>
        {t('El costo de una orden suma sus etiquetas y correcciones del carrier y resta las anulaciones. Los estados en rojo cuestan más de 1.25 veces el promedio (con al menos 5 órdenes). Re-etiquetada significa que se compró más de una etiqueta para la misma orden.')}
      </Hint>
    </div>
  )
}
