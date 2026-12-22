import { useMemo, useRef, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, Segmented, days1 } from '@/components/analytics/ui'
import { SeasonClose } from '@/components/analytics/SeasonClose'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import {
  planner,
  type ControlIssue,
  type ControlSeverity,
  type PlannerChannel,
  type PlannerImportResult,
  type PlannerRow,
  type PlannerStatus,
  type SnapshotKind,
} from '@/lib/planner'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS: Record<PlannerStatus, { label: string; pill: string }> = {
  late: { label: t('Pedir ya (llegarás tarde)'), pill: PILL.red },
  order_now: { label: t('Pedir ahora'), pill: PILL.orange },
  ok: { label: t('Bien'), pill: PILL.green },
  overstock: { label: t('Exceso'), pill: PILL.amber },
  dead: { label: t('Sin ventas'), pill: PILL.slate },
  no_demand: { label: t('Sin demanda ni stock'), pill: PILL.slate },
}

const CHANNELS: { id: PlannerChannel; label: string }[] = [
  { id: 'amazon', label: t('Amazon') },
  { id: 'tiktok_shop', label: t('TikTok') },
  { id: 'walmart', label: t('Walmart') },
]

const SEVERITY: Record<ControlSeverity, { label: string; pill: string }> = {
  high: { label: t('Alta'), pill: PILL.red },
  medium: { label: t('Media'), pill: PILL.amber },
  low: { label: t('Baja'), pill: PILL.slate },
}

const SNAPSHOT_LABEL: Record<SnapshotKind, string> = {
  warehouse: t('la bodega'),
  production: t('las órdenes en producción'),
  transit: t('los embarques en tránsito'),
}

const SUPPLY_LABEL: Record<string, string> = {
  warehouse: t('bodega'),
  production: t('producción'),
  transit: t('tránsito'),
  channel: t('un canal'),
}

type Tab = 'plan' | 'season' | 'control' | 'upload'
type Filter = 'all' | 'gap' | PlannerStatus

/** Redacta un hallazgo del control en el idioma de la interfaz (el backend solo manda el código y los datos). */
function describe(i: ControlIssue): string {
  const d = i.data
  const sku = i.sku ?? ''
  const label = (map: Record<string, string>, key: unknown) => map[String(key)] ?? String(key)
  switch (i.code) {
    case 'missing_snapshot':
      return t('Falta cargar {{what}}: el plan no lo considera.', { what: label(SNAPSHOT_LABEL, d.kind) })
    case 'stale_snapshot':
      return t('La foto de {{what}} tiene {{days}} días: vuelve a cargar el Excel.', {
        what: label(SNAPSHOT_LABEL, d.kind),
        days: d.days,
      })
    case 'duplicate_supply':
      return t('{{sku}}: la línea de {{kind}} {{reference}} ({{qty}} u.) aparece {{times}} veces; revisa si se cuenta doble.', {
        sku,
        kind: label(SUPPLY_LABEL, d.kind),
        reference: d.reference,
        qty: d.qty,
        times: d.times,
      })
    case 'overdue_supply':
      return t('{{sku}}: {{kind}} {{reference}} ({{qty}} u.) debía llegar el {{eta}} (hace {{days}} días).', {
        sku,
        kind: label(SUPPLY_LABEL, d.kind),
        reference: d.reference,
        qty: d.qty,
        eta: d.eta,
        days: d.days,
      })
    case 'unmatched_sku':
      return t('{{sku}} ({{qty}} u. en {{where}}) no existe como producto: agrégalo o crea un alias.', {
        sku,
        qty: d.qty,
        where: label(SUPPLY_LABEL, d.where),
      })
    case 'committed_over_on_hand':
      return t('{{sku}}: en bodega hay {{committed}} comprometidas y solo {{on_hand}} en mano.', {
        sku,
        committed: d.committed,
        on_hand: d.on_hand,
      })
    case 'sales_without_stock':
      return t('{{sku}} vendió {{units}} u. en 30 días y no tiene stock ni nada en camino.', { sku, units: d.units })
    case 'stock_without_cost':
      return t('{{sku}}: tiene {{units}} u. sin costo cargado; el valor del inventario queda incompleto.', {
        sku,
        units: d.units,
      })
  }
}

export function Planner() {
  const [tab, setTab] = useState<Tab>('plan')
  const [lead, setLead] = useState(60)
  const [safety, setSafety] = useState(14)
  const [cover, setCover] = useState(60)
  const [multiplier, setMultiplier] = useState(1)
  const [recentPct, setRecentPct] = useState(50)
  const [filter, setFilter] = useState<Filter>('all')
  const [search, setSearch] = useState('')
  const [reload, setReload] = useState(0)

  const plan = useAsync(
    () => planner.plan({ lead, safety, cover, multiplier, recentWeight: recentPct / 100 }),
    [lead, safety, cover, multiplier, recentPct, reload],
  )
  const control = useAsync(() => planner.control(), [reload])
  const sm = plan.data?.summary

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (plan.data?.rows ?? []).filter(
      (r) =>
        (filter === 'all' || (filter === 'gap' ? r.gap_days > 0 : r.status === filter)) &&
        (!q || `${r.sku} ${r.product_name ?? ''}`.toLowerCase().includes(q)),
    )
  }, [plan.data, filter, search])

  const missingWarehouse = plan.data != null && !plan.data.snapshots.warehouse

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Planificador de inventario')}</h1>
        {tab === 'plan' && (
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
            <NumberField label={t('Peso de la última semana')} value={recentPct} min={0} max={100} suffix="%" onCommit={setRecentPct} />
          </div>
        )}
      </div>

      <Segmented
        label={t('Sección')}
        value={tab}
        options={[
          { value: 'plan', label: t('Plan por SKU') },
          { value: 'season', label: t('Cierre de temporada') },
          { value: 'control', label: t('Control'), count: control.data?.summary.total },
          { value: 'upload', label: t('Cargar Excel') },
        ]}
        onChange={setTab}
      />

      {tab === 'season' && <SeasonClose />}

      {tab === 'plan' && (
        <>
          <ErrorAlert message={plan.error} />
          {missingWarehouse && (
            <Callout tone="info">
              {t('Todavía no hay datos de bodega, tránsito ni producción: el plan usa solo lo que hay en los canales. Carga el Excel del tracker en «Cargar Excel».')}
            </Callout>
          )}
          {(sm?.with_gap ?? 0) > 0 && (
            <Callout tone="danger">
              <strong>
                {t('{{count}} productos se quedarán sin stock antes de que llegue lo que viene en camino.', { count: count(sm?.with_gap ?? 0) })}
              </strong>{' '}
              {t('Filtra por «Hueco sin stock» para verlos.')}
            </Callout>
          )}

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <Kpi
              title={t('Por pedir')}
              value={count((sm?.late ?? 0) + (sm?.order_now ?? 0))}
              hint={t('{{count}} unidades · {{money}} a costo', { count: count(sm?.units_to_order ?? 0), money: money(sm?.order_cost ?? 0) })}
              className={(sm?.late ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
            />
            <Kpi
              title={t('Hueco sin stock')}
              value={count(sm?.with_gap ?? 0)}
              hint={t('{{count}} sin nada en camino y menos días que la entrega', { count: count(sm?.uncovered ?? 0) })}
              className={(sm?.with_gap ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
            />
            <Kpi
              title={t('Mover desde bodega')}
              value={count(sm?.units_to_move ?? 0)}
              hint={t('unidades a repartir entre canales')}
            />
            <Kpi
              title={t('En camino')}
              value={count(sm?.units_in_pipeline ?? 0)}
              hint={t('tránsito + producción · capital en stock {{money}}', { money: money(sm?.capital_in_stock ?? 0) })}
            />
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
              value={filter}
              options={[
                { value: 'all', label: t('Todos') },
                { value: 'late', label: t('Pedir ya'), count: sm?.late },
                { value: 'order_now', label: t('Pedir ahora'), count: sm?.order_now },
                { value: 'gap', label: t('Hueco sin stock'), count: sm?.with_gap },
                { value: 'ok', label: t('Bien'), count: sm?.ok },
                { value: 'overstock', label: t('Exceso'), count: sm?.overstock },
                { value: 'dead', label: t('Sin ventas'), count: sm?.dead },
              ]}
              onChange={setFilter}
            />
          </div>

          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Producto')}</TableHead>
                    <TableHead>{t('Estado')}</TableHead>
                    <TableHead className="text-right">{t('En canales (AMZ / TT / WM)')}</TableHead>
                    <TableHead className="text-right">{t('Bodega')}</TableHead>
                    <TableHead className="text-right">{t('Tránsito')}</TableHead>
                    <TableHead className="text-right">{t('Producción')}</TableHead>
                    <TableHead className="text-right">{t('Venta diaria')}</TableHead>
                    <TableHead className="text-right">{t('Días de inventario')}</TableHead>
                    <TableHead>{t('Se agota')}</TableHead>
                    <TableHead>{t('Próxima llegada')}</TableHead>
                    <TableHead className="text-right">{t('Pedir')}</TableHead>
                    <TableHead>{t('Pedir antes del')}</TableHead>
                    <TableHead>{t('Mover desde bodega')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={13} className="text-muted-foreground py-10 text-center">
                        {plan.loading ? t('Cargando…') : t('Sin productos con este filtro.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {rows.map((r) => (
                    <PlanRow key={r.sku} r={r} />
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Hint>
            {t('Venta diaria = mezcla del ritmo de la última semana y del último mes, por el factor de temporada. Días de inventario = lo que hay en canales y bodega entre la venta diaria. Se pide cuando todo lo disponible (incluido lo que está en camino) dura menos que el tiempo de entrega más el colchón. El reparto de bodega iguala los días de cobertura de cada canal. Solo recomienda: no escribe nada en Amazon, TikTok ni Walmart.')}
          </Hint>
        </>
      )}

      {tab === 'control' && (
        <>
          <ErrorAlert message={control.error} />
          {control.data && control.data.summary.total === 0 && (
            <Callout tone="info">{t('Todo en orden: el control no encontró nada que revisar.')}</Callout>
          )}
          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Gravedad')}</TableHead>
                    <TableHead>{t('Hallazgo')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(control.data?.issues ?? []).map((i, n) => (
                    <TableRow key={`${i.code}-${i.sku}-${n}`}>
                      <TableCell>
                        <Pill label={SEVERITY[i.severity].label} className={SEVERITY[i.severity].pill} />
                      </TableCell>
                      <TableCell>{describe(i)}</TableCell>
                    </TableRow>
                  ))}
                  {control.loading && (
                    <TableRow>
                      <TableCell colSpan={2} className="text-muted-foreground py-10 text-center">
                        {t('Cargando…')}
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Hint>
            {t('Reemplaza la hoja «Control» del tracker: revisa que las fotos estén al día, que no haya órdenes repetidas o atrasadas, que los SKU existan como producto y que nada se venda sin stock.')}
          </Hint>
        </>
      )}

      {tab === 'upload' && <UploadPanel snapshots={plan.data?.snapshots} onDone={() => setReload((n) => n + 1)} />}
    </div>
  )
}

function PlanRow({ r }: { r: PlannerRow }) {
  const moves = CHANNELS.filter((c) => (r.moves[c.id] ?? 0) > 0)
  return (
    <TableRow>
      <TableCell>
        <div className="flex min-w-48 flex-col">
          <span className="font-medium">{r.product_name ?? r.sku}</span>
          <span className="text-muted-foreground text-xs">{r.sku}</span>
          {!r.has_cost && r.sellable + r.warehouse > 0 && (
            <span className="text-xs text-amber-700 dark:text-amber-300">{t('sin costo cargado')}</span>
          )}
        </div>
      </TableCell>
      <TableCell>
        <div className="flex flex-col items-start gap-1">
          <Pill label={STATUS[r.status].label} className={STATUS[r.status].pill} />
          {r.gap_days > 0 && (
            <Pill label={t('{{days}} d sin stock', { days: r.gap_days })} className={PILL.red} />
          )}
          {r.uncovered && <Pill label={t('Nada en camino')} className={PILL.orange} />}
        </div>
      </TableCell>
      <TableCell className="text-right whitespace-nowrap">
        {count(r.stock.amazon)} / {count(r.stock.tiktok_shop)} / {count(r.stock.walmart)}
      </TableCell>
      <TableCell className="text-right">{count(r.warehouse)}</TableCell>
      <TableCell className="text-right">{count(r.transit)}</TableCell>
      <TableCell className="text-right">{count(r.production)}</TableCell>
      <TableCell className="text-right">{r.daily_units.toFixed(2)}</TableCell>
      <TableCell className="text-right">{days1(r.network_days)}</TableCell>
      <TableCell>{r.stockout_date ?? '—'}</TableCell>
      <TableCell>{r.next_arrival ?? '—'}</TableCell>
      <TableCell className="text-right font-medium">{r.order_qty > 0 ? count(r.order_qty) : '—'}</TableCell>
      <TableCell>{r.order_qty > 0 ? (r.order_by ?? '—') : '—'}</TableCell>
      <TableCell>
        {moves.length === 0 ? (
          '—'
        ) : (
          <div className="flex flex-col text-xs">
            {moves.map((c) => (
              <span key={c.id}>
                {c.label}: <strong>{count(r.moves[c.id] ?? 0)}</strong>
              </span>
            ))}
          </div>
        )}
      </TableCell>
    </TableRow>
  )
}

function UploadPanel({
  snapshots,
  onDone,
}: {
  snapshots: Partial<Record<SnapshotKind, { rows: number; imported_at: string }>> | undefined
  onDone: () => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<PlannerImportResult | null>(null)

  const submit = async () => {
    const file = input.current?.files?.[0]
    if (!file) return
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(await planner.importFile(file))
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-4 pt-4">
          <p className="text-sm">
            {t('Sube el Excel del tracker de inventario (.xlsx). Se leen las hojas «WH» (descarga de NetSuite), «POs in production» y «POs in transit»; las demás se ignoran. Cada carga reemplaza la foto anterior de lo que trae el archivo.')}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Input ref={input} type="file" accept=".xlsx" aria-label={t('Archivo del tracker')} className="w-80" />
            <Button onClick={submit} disabled={busy}>
              {busy ? t('Cargando…') : t('Cargar')}
            </Button>
          </div>
          <ErrorAlert message={error} />
          {result && (
            <Callout tone="info">
              {t('Listo: {{wh}} ítems de bodega, {{po}} líneas en producción y {{tr}} en tránsito.', {
                wh: result.warehouse ?? t('sin cambios'),
                po: result.production ?? t('sin cambios'),
                tr: result.transit ?? t('sin cambios'),
              })}
            </Callout>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="pt-4">
          <h2 className="mb-2 text-sm font-medium">{t('Última carga')}</h2>
          <ul className="space-y-1 text-sm">
            {(['warehouse', 'production', 'transit'] as SnapshotKind[]).map((k) => {
              const s = snapshots?.[k]
              return (
                <li key={k}>
                  <strong>{SNAPSHOT_LABEL[k]}</strong>:{' '}
                  {s
                    ? t('{{rows}} filas · {{date}}', { rows: count(s.rows), date: new Date(s.imported_at).toLocaleString() })
                    : t('sin datos')}
                </li>
              )
            })}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
