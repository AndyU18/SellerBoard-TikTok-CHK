import { useMemo, useState } from 'react'

import { ChannelOnlyNotice } from '@/components/ScopeBar'
import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, Segmented, days1 } from '@/components/analytics/ui'
import { ChartCard } from '@/components/charts/kit'
import { DepletionChart } from '@/components/operacion/DepletionChart'
import { AsyncBody, ColorDonut, HBars, SEMAFORO, type HBarItem } from '@/components/operacion/shared'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { analytics, type ReorderStatus } from '@/lib/analytics'
import { count, money } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS_COLOR: Record<ReorderStatus, string> = {
  late: '#ef4444',
  order_now: '#f59e0b',
  ok: '#10b981',
  overstock: '#8b5cf6',
  dead: '#94a3b8',
  no_demand: '#cbd5e1',
}
const rowKey = (r: { account: string; sku: string }) => `${r.account}|${r.sku}`

const STATUS: Record<ReorderStatus, { label: string; pill: string }> = {
  late: { label: t('Pedir ya (llegarás tarde)'), pill: PILL.red },
  order_now: { label: t('Pedir ahora'), pill: PILL.orange },
  ok: { label: t('Bien'), pill: PILL.green },
  overstock: { label: t('Exceso'), pill: PILL.amber },
  dead: { label: t('Sin ventas'), pill: PILL.slate },
  no_demand: { label: t('Sin demanda ni stock'), pill: PILL.slate },
}

export function Reorder() {
  const scope = useScope()
  const [lead, setLead] = useState(60)
  const [safety, setSafety] = useState(14)
  const [cover, setCover] = useState(60)
  const [multiplier, setMultiplier] = useState(1)
  const [status, setStatus] = useState<ReorderStatus | 'all'>('all')
  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState<string | null>(null)

  const sc = useMemo(
    () => ({ channel: scope.channelParam, account: scope.account }),
    [scope.channelParam, scope.account],
  )
  const data = useAsync(
    () => analytics.reorder(sc, { lead, safety, cover, multiplier }),
    [sc, lead, safety, cover, multiplier],
  )
  const sm = data.data?.summary

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (data.data?.rows ?? []).filter(
      (r) =>
        (status === 'all' || r.status === status) &&
        (!q || `${r.sku} ${r.product_name ?? ''}`.toLowerCase().includes(q)),
    )
  }, [data.data, status, search])

  const all = useMemo(() => data.data?.rows ?? [], [data.data])
  // Días de inventario por SKU, de menos a más; rojo si no alcanzan hasta que llegue un pedido hecho hoy.
  const coverRows = useMemo(
    () =>
      all
        .filter((r) => r.days_of_cover != null && r.daily_units > 0)
        .sort((a, b) => (a.days_of_cover ?? 0) - (b.days_of_cover ?? 0))
        .slice(0, 20),
    [all],
  )
  const coverBars: HBarItem[] = coverRows.map((r) => {
    const d = r.days_of_cover ?? 0
    return {
      id: rowKey(r),
      label: r.product_name ?? r.sku,
      value: Math.min(d, 180),
      color: d < lead ? SEMAFORO.red : d < lead + safety ? SEMAFORO.amber : SEMAFORO.green,
      extra: t('{{toFixed}} días · {{sku}}', { toFixed: d.toFixed(0), sku: r.sku }),
    }
  })
  const selectedRow = all.find((r) => rowKey(r) === picked) ?? coverRows[0]
  const statusSlices = (Object.keys(STATUS) as ReorderStatus[]).map((k) => ({
    id: k,
    label: STATUS[k].label,
    value: sm?.[k] ?? 0,
    color: STATUS_COLOR[k],
  }))
  const healthy = Math.max(0, (sm?.capital_in_stock ?? 0) - (sm?.capital_excess ?? 0) - (sm?.capital_dead ?? 0))
  const capitalSlices = [
    { id: 'ok', label: t('Stock sano'), value: healthy, color: '#10b981' },
    { id: 'overstock', label: t('Exceso'), value: sm?.capital_excess ?? 0, color: '#f59e0b' },
    { id: 'dead', label: t('Sin ventas'), value: sm?.capital_dead ?? 0, color: '#ef4444' },
  ]
  const pick = (id: string) => {
    const next = picked === id ? null : id
    setPicked(next)
    const row = all.find((r) => rowKey(r) === next)
    setSearch(row ? row.sku : '')
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Reposición e inventario parado')}</h1>
        <div className="flex flex-wrap items-end gap-4">
          <NumberField label={t('Tiempo de entrega')} value={lead} min={1} max={365} suffix={t('días')} onCommit={setLead} />
          <NumberField label={t('Colchón')} value={safety} min={0} max={180} suffix={t('días')} onCommit={setSafety} />
          <NumberField label={t('Cubrir después')} value={cover} min={7} max={365} suffix={t('días')} onCommit={setCover} />
          <NumberField
            label={t('Temporada')}
            value={multiplier}
            min={0.1}
            max={10}
            step={0.1}
            suffix={t('× demanda')}
            onCommit={setMultiplier}
          />
        </div>
      </div>

      <ChannelOnlyNotice channels={['walmart']} what={t('La reposición')} />
      <ErrorAlert message={data.error} />

      {(sm?.late ?? 0) > 0 && (
        <Callout tone="danger">
          <strong>
            {t('{{count}} productos se agotarán antes de que llegue un pedido hecho hoy', { count: count(sm?.late ?? 0) })}</strong>{' '}
          {t('(entrega de {{lead}} días). Pedir cuesta unos {{cost}} por {{units}} unidades.', { lead, cost: money(sm?.order_cost ?? 0), units: count(sm?.units_to_order ?? 0) })}
        </Callout>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Por pedir')}
          value={count((sm?.late ?? 0) + (sm?.order_now ?? 0))}
          hint={t('{{count}} unidades · {{money}} a costo', { count: count(sm?.units_to_order ?? 0), money: money(sm?.order_cost ?? 0) })}
          className={(sm?.late ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi title={t('Capital en inventario')} value={money(sm?.capital_in_stock ?? 0)} hint={t('existencias al costo')} />
        <Kpi
          title={t('Capital en exceso')}
          value={money(sm?.capital_excess ?? 0)}
          hint={t('más de lo que cubren la entrega, el colchón y los días a cubrir')}
          className={(sm?.capital_excess ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Capital sin ventas')}
          value={money(sm?.capital_dead ?? 0)}
          hint={t('{{count}} productos con stock y 0 ventas', { count: count(sm?.dead ?? 0) })}
          className={(sm?.capital_dead ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Días de inventario por SKU')}
          subtitle={t('Los que menos duran, primero. Clic en una barra para ver su proyección y filtrar la tabla.')}
          csv={coverRows.map((r) => ({ sku: r.sku, producto: r.product_name, tienda: r.account, disponible: r.avail_to_sell, venta_diaria: r.daily_units, dias_de_inventario: r.days_of_cover, pedir: r.order_qty, pedir_antes_del: r.order_by }))}
          filename="reposicion-dias-de-inventario"
        >
          <AsyncBody state={data} empty={coverBars.length === 0}>
            <HBars
              data={coverBars}
              format={(v) => `${v.toFixed(0)} d`}
              valueLabel={t('Días de inventario')}
              selected={selectedRow ? rowKey(selectedRow) : null}
              onBarClick={(b) => pick(b.id)}
              legend={[
                { color: SEMAFORO.red, label: t('Menos de {{lead}} días (entrega)', { lead }) },
                { color: SEMAFORO.amber, label: t('Menos de {{v}} días (entrega + colchón)', { v: lead + safety }) },
                { color: SEMAFORO.green, label: t('Alcanza') },
              ]}
            />
          </AsyncBody>
        </ChartCard>
        {selectedRow ? (
          <DepletionChart
            name={selectedRow.product_name ?? selectedRow.sku}
            sku={selectedRow.sku}
            stock={selectedRow.avail_to_sell}
            daily={selectedRow.daily_units}
            orderBy={selectedRow.order_qty > 0 ? selectedRow.order_by : null}
            leadDays={lead}
            reorderPoint={selectedRow.reorder_point}
          />
        ) : (
          <ChartCard title={t('Proyección de agotamiento')} filename="proyeccion">
            <AsyncBody state={data} empty>
              {null}
            </AsyncBody>
          </ChartCard>
        )}
        <ChartCard
          title={t('Productos por estado de reposición')}
          subtitle={t('Clic en una porción para filtrar la tabla.')}
          csv={statusSlices.map((s) => ({ estado: s.label, productos: s.value }))}
          filename="reposicion-por-estado"
        >
          <AsyncBody state={data} empty={statusSlices.every((s) => s.value === 0)}>
            <ColorDonut
              slices={statusSlices}
              format={count}
              centerLabel={t('productos')}
              selected={status === 'all' ? null : status}
              onSliceClick={(s) => setStatus(status === s.id ? 'all' : (s.id as ReorderStatus))}
            />
          </AsyncBody>
        </ChartCard>
        <ChartCard
          title={t('Capital inmovilizado')}
          subtitle={t('Existencias al costo: sano, en exceso y sin ventas.')}
          csv={capitalSlices.map((s) => ({ concepto: s.label, capital: Math.round(s.value * 100) / 100 }))}
          filename="capital-inmovilizado"
        >
          <AsyncBody state={data} empty={capitalSlices.every((s) => s.value === 0)}>
            <ColorDonut
              slices={capitalSlices}
              format={money}
              centerLabel={t('al costo')}
              selected={status === 'ok' || status === 'overstock' || status === 'dead' ? status : null}
              onSliceClick={(s) => setStatus(status === s.id ? 'all' : (s.id as ReorderStatus))}
            />
          </AsyncBody>
        </ChartCard>
      </div>

      <div className="flex flex-wrap items-end gap-4">
        <Input
          placeholder={t('Buscar por SKU o nombre')}
          aria-label={t('Buscar producto')}
          className="w-64"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Segmented
          label={t('Estado')}
          value={status}
          options={[
            { value: 'all', label: t('Todos') },
            { value: 'late', label: t('Pedir ya'), count: sm?.late },
            { value: 'order_now', label: t('Pedir ahora'), count: sm?.order_now },
            { value: 'ok', label: t('Bien'), count: sm?.ok },
            { value: 'overstock', label: t('Exceso'), count: sm?.overstock },
            { value: 'dead', label: t('Sin ventas'), count: sm?.dead },
          ]}
          onChange={setStatus}
        />
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead className="text-right">{t('Disponible')}</TableHead>
                <TableHead className="text-right">{t('Venta diaria')}</TableHead>
                <TableHead className="text-right">{t('Días de inventario')}</TableHead>
                <TableHead className="text-right">{t('Pedir')}</TableHead>
                <TableHead>{t('Pedir antes del')}</TableHead>
                <TableHead className="text-right">{t('Valor en stock')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={8} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Sin productos. Sincroniza Walmart desde Importar.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={`${r.account}-${r.sku}`}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground text-xs">
                        {r.sku} · {r.account}
                      </span>
                      {!r.has_cost && r.avail_to_sell > 0 && (
                        <span className="text-xs text-amber-700 dark:text-amber-300">{t('sin costo cargado')}</span>
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Pill label={STATUS[r.status].label} className={STATUS[r.status].pill} />
                    {r.status === 'late' && r.days_late > 0 && (
                      <div className="text-muted-foreground mt-1 text-xs">{t('{{days_late}} días tarde', { days_late: r.days_late })}</div>
                    )}
                  </TableCell>
                  <TableCell className="text-right">{count(r.avail_to_sell)}</TableCell>
                  <TableCell className="text-right">{r.daily_units.toFixed(2)}</TableCell>
                  <TableCell className="text-right">{days1(r.days_of_cover)}</TableCell>
                  <TableCell className="text-right font-medium">{r.order_qty > 0 ? count(r.order_qty) : '—'}</TableCell>
                  <TableCell>{r.order_qty > 0 ? (r.order_by ?? '—') : '—'}</TableCell>
                  <TableCell className="text-right">{money(r.stock_value)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Hint>{t('Venta diaria = unidades de los últimos {{v}} días entre los días, por el factor de temporada. Se pide cuando el inventario dura menos que el tiempo de entrega más el colchón, y la cantidad cubre entrega + colchón + días a cubrir menos lo que ya tienes. El tiempo de entrega no viene en los reportes de contenedores (solo la fecha de recepción), por eso es un ajuste manual; no se descuentan pedidos en tránsito. Hoy las existencias solo se conocen en Walmart.', { v: data.data?.params.window_days ?? 30 })}</Hint>
    </div>
  )
}
