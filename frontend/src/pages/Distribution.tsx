import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { DistributionEditor } from '@/components/operacion/DistributionEditor'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { t } from '@/i18n'
import { useAuth } from '@/lib/auth'
import { distribution, type DistCell, type DistRow, type DistSource, type DistStore, type SourceOrigin } from '@/lib/distribution'
import { count } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'

import { Pager } from './tiktok/tiktokCreatorUi'
import { CsvButton } from './walmart/walmartUi'

const PAGE_SIZE = 25
const NO_DATA = '—'
const LOW_DAYS = 14
const WARN_DAYS = 30
const ALL = 'all'

const CHANNEL_LABEL: Record<string, string> = {
  amazon: t('Amazon'),
  tiktok_shop: t('TikTok'),
  walmart: t('Walmart'),
}
const channelLabel = (id: string) => CHANNEL_LABEL[id] ?? id
const storeLabel = (s: Pick<DistStore, 'channel' | 'account'>) => `${channelLabel(s.channel)} · ${s.account}`

const SOURCE_LABEL: Record<DistSource['key'], string> = {
  walmart: t('Walmart'),
  tiktok_shop: t('TikTok Shop'),
  amazon: t('Amazon (FBA)'),
  netsuite: t('NetSuite (bodega)'),
}
const ORIGIN_LABEL: Record<SourceOrigin, string> = {
  listing_stock: t('sincronizado'),
  fba_inventory: t('inventario FBA de Amazon'),
  tiktok_catalog: t('catálogo de TikTok (bodega propia)'),
  inventory_tracker: t('Excel del tracker'),
}
/** Qué falta para que una fuente tenga datos. */
const SOURCE_MISSING: Record<DistSource['key'], string> = {
  walmart: t('Sincroniza Walmart desde Importar.'),
  tiktok_shop: t('Sincroniza TikTok Shop para ver sus unidades.'),
  amazon: t('Aún no se sincronizan las existencias de FBA.'),
  netsuite: t('Carga el Excel del tracker en el Planificador.'),
}

type Filter = 'all' | 'suggest' | 'plan' | 'over'
type Column = { key: string; label: string; pick: (r: DistRow) => DistCell | undefined }

const daysTone = (d: number | null) => (d == null ? '' : d < LOW_DAYS ? 'text-red-600 dark:text-red-400' : d < WARN_DAYS ? 'text-amber-600 dark:text-amber-400' : 'text-green-700 dark:text-green-300')

/** La celda que resume un producto en la vista elegida: el general o el subtotal del canal. */
const scopeCell = (r: DistRow, scope: string): DistCell | undefined => (scope === ALL ? r.total : r.channels[scope])

function StockCell({ cell }: { cell: DistCell | undefined }) {
  if (!cell || (cell.stock === 0 && cell.daily === 0 && cell.suggested === 0 && !cell.planned)) return <span className="text-muted-foreground">{NO_DATA}</span>
  return (
    <div className="leading-tight">
      <div className="font-medium">{count(cell.stock)}</div>
      <div className="text-xs">
        <span className={daysTone(cell.days)}>{cell.days == null ? '' : `${cell.days.toFixed(0)} d`}</span>
        {cell.suggested > 0 && <span className="ml-1 text-blue-600 dark:text-blue-400">{t('+{{n}} sug.', { n: count(cell.suggested) })}</span>}
        {cell.planned != null && cell.planned > 0 && <span className="ml-1 text-slate-600 dark:text-slate-300">{t('plan {{n}}', { n: count(cell.planned) })}</span>}
      </div>
    </div>
  )
}

function SourcesStrip({ sources }: { sources: DistSource[] }) {
  return (
    <Card>
      <CardContent className="flex flex-wrap gap-x-6 gap-y-2 pt-4">
        {sources.map((s) => (
          <div key={s.key} className="flex flex-col gap-0.5 text-sm">
            <span className="flex items-center gap-2">
              <span className="font-medium">{SOURCE_LABEL[s.key]}</span>
              <Pill className={s.status === 'connected' ? PILL.green : PILL.slate} label={s.status === 'connected' ? t('con datos') : t('sin datos')} />
            </span>
            <span className="text-muted-foreground text-xs">
              {s.status === 'connected' && s.origin ? t('{{rows}} SKU · {{origin}}', { rows: count(s.rows), origin: ORIGIN_LABEL[s.origin] }) : SOURCE_MISSING[s.key]}
            </span>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}

export function Distribution() {
  const { can } = useAuth()
  const [lead, setLead] = useState(60)
  const [cover, setCover] = useState(60)
  const [scope, setScope] = useState<string>(ALL)
  const [filter, setFilter] = useState<Filter>('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [pickedSku, setPickedSku] = useState<string | null>(null)
  const [reload, setReload] = useState(0)

  const data = useAsync(() => distribution.get({ lead, cover }), [lead, cover, reload])
  const d = data.data
  const sm = d?.summary

  // Columnas de la matriz: en la vista general, un canal por columna; en la de un canal, una tienda por columna.
  const columns = useMemo<Column[]>(() => {
    if (!d) return []
    if (scope === ALL) return d.channels.map((c) => ({ key: c.channel, label: channelLabel(c.channel), pick: (r) => r.channels[c.channel] }))
    return d.stores.filter((s) => s.channel === scope).map((s) => ({ key: s.key, label: s.account, pick: (r) => r.stores[s.key] }))
  }, [d, scope])

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (d?.rows ?? []).filter((r) => {
      const cell = scopeCell(r, scope)
      if (scope !== ALL && !cell) return false
      if (filter === 'suggest' && !(cell?.suggested ?? 0)) return false
      if (filter === 'plan' && !r.has_plan) return false
      if (filter === 'over' && r.planned_over <= 0) return false
      return !q || `${r.sku} ${r.product_name ?? ''}`.toLowerCase().includes(q)
    })
  }, [d, scope, filter, search])

  const pages = Math.ceil(rows.length / PAGE_SIZE)
  const visible = rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)
  const picked = d?.rows.find((r) => r.sku === pickedSku) ?? null

  const csv = rows.map((r) => {
    const cell = scopeCell(r, scope)
    return {
      SKU: r.sku,
      Producto: r.product_name,
      Bodega: r.warehouse,
      ...Object.fromEntries(columns.map((c) => [c.label, c.pick(r)?.stock ?? 0])),
      Total: cell?.stock ?? 0,
      'Días de inventario': cell?.days == null ? null : Number(cell.days.toFixed(1)),
      Sugerido: cell?.suggested ?? 0,
      Plan: cell?.planned ?? null,
    }
  })

  const scopeOptions = [{ value: ALL, label: t('General') }, ...(d?.channels ?? []).map((c) => ({ value: c.channel, label: channelLabel(c.channel), count: c.skus }))]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Distribución de inventario')}</h1>
          <p className="text-muted-foreground max-w-3xl text-sm">{t('Qué hay en cada canal y tienda, cuánto dura y cómo repartir la bodega entre ellas. Como el Excel, pero con el reparto calculado.')}</p>
        </div>
        <div className="flex flex-wrap items-end gap-4">
          <NumberField label={t('Tiempo de entrega')} value={lead} min={1} max={365} suffix={t('días')} onCommit={setLead} />
          <NumberField label={t('Cubrir después')} value={cover} min={7} max={365} suffix={t('días')} onCommit={setCover} />
        </div>
      </div>

      <ErrorAlert message={data.error} />
      {d && <SourcesStrip sources={d.sources} />}
      {d && (
        <p className="text-muted-foreground max-w-3xl text-xs">
          {t('Amazon muestra las existencias de FBA que ya están en sus centros. TikTok Shop no usa FBT en esta cuenta: sus unidades son las de tu propia bodega publicadas en el catálogo, y pueden ser las mismas que cuenta NetSuite, así que el total general las puede contar dos veces.')}
        </p>
      )}
      {(sm?.unmatched_skus ?? 0) > 0 && (
        <Callout tone="info">{t('{{n}} SKU con existencias no existen como producto: agrégalos o crea un alias para que cuenten aquí.', { n: count(sm?.unmatched_skus) })}</Callout>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('En tiendas')} value={sm ? count(sm.units_in_channels) : NO_DATA} hint={sm ? t('{{n}} productos', { n: count(sm.skus) }) : undefined} />
        <Kpi title={t('En bodega')} value={sm ? count(sm.units_in_warehouse) : NO_DATA} hint={t('disponibles para repartir')} />
        <Kpi title={t('Total')} value={sm ? count(sm.units_total) : NO_DATA} hint={t('tiendas + bodega')} />
        <Kpi
          title={t('Plan guardado')}
          value={sm ? count(sm.skus_with_plan) : NO_DATA}
          hint={sm ? t('{{units}} unidades · {{over}} se pasan de la bodega', { units: count(sm.planned_units), over: count(sm.skus_over_plan) }) : undefined}
          className={(sm?.skus_over_plan ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>

      <div className="flex flex-wrap items-end gap-4">
        <Segmented
          label={t('Vista')}
          value={scope}
          options={scopeOptions}
          onChange={(v) => {
            setScope(v)
            setPage(0)
          }}
        />
        <Input
          placeholder={t('Buscar por SKU o nombre')}
          aria-label={t('Buscar producto')}
          className="w-64"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(0)
          }}
        />
        <Segmented
          label={t('Filtro')}
          value={filter}
          options={[
            { value: 'all', label: t('Todos') },
            { value: 'suggest', label: t('Con reparto sugerido') },
            { value: 'plan', label: t('Con plan'), count: sm?.skus_with_plan },
            { value: 'over', label: t('Plan pasado de bodega'), count: sm?.skus_over_plan },
          ]}
          onChange={(v) => {
            setFilter(v)
            setPage(0)
          }}
        />
        <CsvButton filename={`distribucion-${scope}.csv`} rows={csv} />
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Bodega')}</TableHead>
                {columns.map((c) => (
                  <TableHead key={c.key}>{c.label}</TableHead>
                ))}
                <TableHead>{scope === ALL ? t('Total en tiendas') : t('Total del canal')}</TableHead>
                {scope === ALL && <TableHead className="text-right">{t('Días con bodega')}</TableHead>}
                <TableHead className="text-right">{t('Plan')}</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.length === 0 && (
                <TableRow>
                  <TableCell colSpan={columns.length + 6} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Ningún producto coincide.')}
                  </TableCell>
                </TableRow>
              )}
              {visible.map((r) => (
                <TableRow key={r.sku} className={r.sku === pickedSku ? 'bg-slate-50 dark:bg-slate-800/50' : ''}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground text-xs">{r.sku}</span>
                    </div>
                  </TableCell>
                  <TableCell className="text-right">{count(r.warehouse)}</TableCell>
                  {columns.map((c) => (
                    <TableCell key={c.key}>
                      <StockCell cell={c.pick(r)} />
                    </TableCell>
                  ))}
                  <TableCell>
                    <StockCell cell={scopeCell(r, scope)} />
                  </TableCell>
                  {scope === ALL && <TableCell className={`text-right ${daysTone(r.network_days)}`}>{r.network_days == null ? NO_DATA : `${r.network_days.toFixed(0)} d`}</TableCell>}
                  <TableCell className="text-right">
                    {r.has_plan ? <span className={r.planned_over > 0 ? 'text-red-600 dark:text-red-400' : ''}>{count(r.planned_total)}</span> : <span className="text-muted-foreground">{NO_DATA}</span>}
                  </TableCell>
                  <TableCell>
                    <Button variant="outline" size="sm" onClick={() => setPickedSku(r.sku)}>
                      {t('Distribuir')}
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager page={page} pages={pages} onChange={setPage} />
        </CardContent>
      </Card>

      {picked && d && (
        <DistributionEditor
          key={`${picked.sku}-${reload}`}
          row={picked}
          stores={d.stores}
          storeLabel={storeLabel}
          canEdit={can('inventory.edit')}
          onSaved={() => setReload((n) => n + 1)}
          onClose={() => setPickedSku(null)}
        />
      )}

      <Hint>
        {t('Cada celda muestra las existencias, los días que duran al ritmo de venta actual, lo que sugiere el reparto de la bodega («+N sug.») y lo que tu plan guardado manda («plan N»). Rojo: menos de {{low}} días; ámbar: menos de {{warn}}.', { low: LOW_DAYS, warn: WARN_DAYS })}
      </Hint>
    </div>
  )
}
