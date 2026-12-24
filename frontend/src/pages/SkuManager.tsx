import { useState } from 'react'

import { Callout, ErrorAlert, Hint, PILL, Pill } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, CHANNEL_LABEL, type Channel } from '@/lib/api'
import { count, money } from '@/lib/format'
import { skus, type CrosswalkResponse, type DuplicateGroup, type MergeResult } from '@/lib/skus'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

interface Pending {
  source: string
  target: string
}

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Confirmación explícita: la fusión no se puede deshacer, así que se explica qué se mueve. */
function ConfirmMerge({
  pending,
  onCancel,
  onDone,
}: {
  pending: Pending
  onCancel: () => void
  onDone: (result: MergeResult) => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run() {
    setBusy(true)
    setError(null)
    try {
      onDone(await skus.merge(pending.source, pending.target, t('Fusión desde el Gestor de SKU')))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  return (
    <div role="alertdialog" aria-label={t('Confirmar fusión')} className="space-y-3 rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-4 text-sm text-red-900 dark:text-red-300">
      <p className="font-semibold">
        {t('¿Fusionar {{source}} dentro de {{target}}?', { source: pending.source, target: pending.target })}
      </p>
      <p>{t('Esta acción es irreversible. Se hará lo siguiente:')}</p>
      <ul className="list-disc space-y-1 pl-5">
        <li>
          {t('Todas las ventas, listados por canal, gasto publicitario, devoluciones, muestras y afiliados de {{source}} pasan a {{target}} (si una orden tiene ambos SKU, se suman en una sola línea).', { source: pending.source, target: pending.target })}
        </li>
        <li>{t('Se conserva el costo de {{target}}; del otro solo se copian las vigencias que no tenga.', { target: pending.target })}</li>
        <li>
          {t('{{source}} se elimina como producto y queda como alias: las próximas importaciones con ese SKU irán a {{target}}.', { source: pending.source, target: pending.target })}
        </li>
        <li>{t('Se recalcula la utilidad histórica de todos los días (puede tardar unos segundos).')}</li>
      </ul>
      {error && <p className="font-medium">{t('No se pudo fusionar: {{error}}', { error })}</p>}
      <div className="flex gap-2">
        <Button variant="destructive" onClick={run} disabled={busy}>
          {busy ? t('Fusionando…') : t('Sí, fusionar definitivamente')}
        </Button>
        <Button variant="outline" onClick={onCancel} disabled={busy}>
          {t('Cancelar')}
        </Button>
      </div>
    </div>
  )
}

function GroupCard({ group, onMerge }: { group: DuplicateGroup; onMerge: (p: Pending) => void }) {
  const [target, setTarget] = useState(group.suggested_sku)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <span className="font-mono">{group.members.map((m) => m.sku).join('  ·  ')}</span>
          <span className="text-muted-foreground text-sm font-normal">
            {t('{{money}} en {{count}} unidades', { money: money(group.total_sales), count: count(group.total_units) })}</span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Maestro')}</TableHead>
              <TableHead>SKU</TableHead>
              <TableHead>{t('Nombre')}</TableHead>
              <TableHead className="text-right">{t('Unidades')}</TableHead>
              <TableHead className="text-right">{t('Ventas')}</TableHead>
              <TableHead>{t('Canales')}</TableHead>
              <TableHead>{t('Costo')}</TableHead>
              <TableHead className="text-right">{t('Listados')}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {group.members.map((m) => (
              <TableRow key={m.sku}>
                <TableCell>
                  <input
                    type="radio"
                    name={`target-${group.key}`}
                    aria-label={t('Usar {{sku}} como maestro', { sku: m.sku })}
                    checked={target === m.sku}
                    onChange={() => setTarget(m.sku)}
                  />
                  {m.suggested && <Pill label={t('Sugerido')} className={`ml-2 ${PILL.green}`} />}
                </TableCell>
                <TableCell className="font-mono text-xs">{m.sku}</TableCell>
                <TableCell className="max-w-xs truncate">{m.name ?? '—'}</TableCell>
                <TableCell className="text-right">{count(m.units)}</TableCell>
                <TableCell className="text-right">{money(m.sales)}</TableCell>
                <TableCell>{m.channels.join(', ') || '—'}</TableCell>
                <TableCell>
                  <Pill label={m.has_cost ? t('Con costo') : t('Sin costo')} className={m.has_cost ? PILL.green : PILL.amber} />
                </TableCell>
                <TableCell className="text-right">{count(m.listings)}</TableCell>
                <TableCell className="text-right">
                  {m.sku !== target && (
                    <Button size="sm" variant="outline" onClick={() => onMerge({ source: m.sku, target })}>{t('Fusionar en {{target}}', { target })}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Hint>{t('Elige con el círculo cuál SKU se conserva; los demás se fusionan en él.')}</Hint>
      </CardContent>
    </Card>
  )
}

/** Fusión manual: dos SKU buscados entre los productos existentes. */
function ManualMerge({ onMerge }: { onMerge: (p: Pending) => void }) {
  const products = useAsync(() => api.products(), [])
  const [source, setSource] = useState('')
  const [target, setTarget] = useState('')
  const known = new Set((products.data ?? []).map((p) => p.sku))
  const problem =
    source && target && source === target
      ? t('El origen y el destino deben ser distintos.')
      : (source && !known.has(source)) || (target && !known.has(target))
        ? t('Elige SKU de la lista de productos existentes.')
        : null
  const ready = !!source && !!target && !problem

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Fusión manual')}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <ErrorAlert message={products.error} />
        <datalist id="sku-options">
          {(products.data ?? []).map((p) => (
            <option key={p.id} value={p.sku}>
              {p.name ?? ''}
            </option>
          ))}
        </datalist>
        <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <label className="space-y-1 text-sm">
            <span className="font-medium">{t('SKU que desaparece (origen)')}</span>
            <Input list="sku-options" value={source} onChange={(e) => setSource(e.target.value.trim())} placeholder={t('Busca por SKU')} />
          </label>
          <label className="space-y-1 text-sm">
            <span className="font-medium">{t('SKU que se conserva (destino)')}</span>
            <Input list="sku-options" value={target} onChange={(e) => setTarget(e.target.value.trim())} placeholder={t('Busca por SKU')} />
          </label>
          <Button disabled={!ready} onClick={() => onMerge({ source, target })}>
            {t('Fusionar…')}
          </Button>
        </div>
        {problem && <p className="text-sm text-red-700 dark:text-red-300">{problem}</p>}
      </CardContent>
    </Card>
  )
}

function Aliases({ reload, onChanged }: { reload: number; onChanged: () => void }) {
  const aliases = useAsync(() => skus.aliases(), [reload])
  const products = useAsync(() => api.products(), [])
  const [alias, setAlias] = useState('')
  const [target, setTarget] = useState('')
  const [error, setError] = useState<string | null>(null)

  async function add() {
    setError(null)
    try {
      await skus.addAlias(alias.trim(), target.trim())
      setAlias('')
      setTarget('')
      onChanged()
    } catch (e) {
      setError(errorText(e))
    }
  }

  async function remove(id: number) {
    setError(null)
    try {
      await skus.deleteAlias(id)
      onChanged()
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Alias de SKU')}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4 overflow-x-auto">
        <Hint>
          {t('Un alias es otro nombre de un producto: cuando una importación trae ese SKU, se asigna al producto maestro y no se crea uno nuevo. Quitar un alias no deshace fusiones ya hechas.')}
        </Hint>
        <ErrorAlert message={aliases.error} />
        {error && <Callout tone="danger">{error}</Callout>}
        <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
          <label className="space-y-1 text-sm">
            <span className="font-medium">{t('Nuevo alias')}</span>
            <Input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder={t('SKU alterno')} />
          </label>
          <label className="space-y-1 text-sm">
            <span className="font-medium">{t('Producto maestro')}</span>
            <Input list="sku-options" value={target} onChange={(e) => setTarget(e.target.value)} placeholder={t('Busca por SKU')} />
          </label>
          <Button disabled={!alias.trim() || !target.trim() || !products.data} onClick={add}>
            {t('Agregar alias')}
          </Button>
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Alias')}</TableHead>
              <TableHead>{t('Producto maestro')}</TableHead>
              <TableHead>{t('Nombre')}</TableHead>
              <TableHead>{t('Motivo')}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {(aliases.data?.length ?? 0) === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                  {aliases.loading ? t('Cargando…') : t('Aún no hay alias. Se crean solos al fusionar SKU.')}
                </TableCell>
              </TableRow>
            )}
            {(aliases.data ?? []).map((a) => (
              <TableRow key={a.id}>
                <TableCell className="font-mono text-xs">{a.alias}</TableCell>
                <TableCell className="font-mono text-xs">{a.sku}</TableCell>
                <TableCell className="max-w-xs truncate">{a.product_name ?? '—'}</TableCell>
                <TableCell className="text-muted-foreground text-sm">{a.reason ?? '—'}</TableCell>
                <TableCell className="text-right">
                  <Button size="sm" variant="ghost" onClick={() => remove(a.id)}>
                    {t('Quitar')}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

const channelName = (ch: string) => CHANNEL_LABEL[ch as Channel] ?? ch

/** Cruce de SKU: cada producto maestro por canal, con los huecos (canales donde no vende) y los SKU sin asociar. */
function Crosswalk({ data }: { data: CrosswalkResponse }) {
  const { summary, rows, unmapped, active_channels: channels } = data
  const gaps = rows.filter((r) => r.missing.length > 0)
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">{t('Cruce de SKU por canal')}</h2>
      <Hint>
        {t('Cada producto maestro con lo que vendió en cada canal en los últimos {{days}} días. Los SKU de cada plataforma se asocian por SKU exacto, alias o clave normalizada.', { days: data.days })}
      </Hint>
      <div className="flex flex-wrap gap-2 text-sm">
        <Pill label={t('{{n}} productos', { n: count(summary.products) })} className={PILL.slate} />
        <Pill label={t('{{n}} en todos los canales', { n: count(summary.all_channels) })} className={PILL.green} />
        <Pill label={t('{{n}} en un solo canal', { n: count(summary.single_channel) })} className={PILL.amber} />
        {summary.no_cost_products > 0 && (
          <Pill label={t('{{n}} sin costo ({{units}} unidades)', { n: count(summary.no_cost_products), units: count(summary.no_cost_units) })} className={PILL.red} />
        )}
        {summary.unmapped > 0 && (
          <Pill label={t('{{n}} SKU sin asociar ({{units}} unidades)', { n: count(summary.unmapped), units: count(summary.unmapped_units) })} className={PILL.orange} />
        )}
      </div>
      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>SKU</TableHead>
                <TableHead>{t('Nombre')}</TableHead>
                {channels.map((ch) => (
                  <TableHead key={ch} className="text-right">{channelName(ch)}</TableHead>
                ))}
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead>{t('Costo')}</TableHead>
                <TableHead>{t('Falta en')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.sku}>
                  <TableCell className="font-mono text-xs">{r.sku}</TableCell>
                  <TableCell className="max-w-xs truncate">{r.name ?? '—'}</TableCell>
                  {channels.map((ch) => (
                    <TableCell key={ch} className="text-right">
                      {r.channels[ch]?.units ? count(r.channels[ch]!.units) : <span className="text-muted-foreground">—</span>}
                    </TableCell>
                  ))}
                  <TableCell className="text-right">{count(r.units)}</TableCell>
                  <TableCell>
                    <Pill label={r.has_cost ? t('Con costo') : t('Sin costo')} className={r.has_cost ? PILL.green : PILL.amber} />
                  </TableCell>
                  <TableCell>{r.missing.length ? r.missing.map(channelName).join(', ') : '—'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      {gaps.length > 0 && (
        <Hint>
          {t('{{n}} productos no venden en todos los canales activos: son candidatos para listarse donde faltan.', { n: count(gaps.length) })}
        </Hint>
      )}
      {unmapped.length > 0 && (
        <Callout tone="warning">
          <strong>{t('SKU de canales que no se asocian a ningún producto maestro')}</strong>
          <ul className="mt-1 list-disc pl-5">
            {unmapped.map((u) => (
              <li key={u.sku}>
                <span className="font-mono text-xs">{u.sku}</span> — {t('{{units}} unidades en {{channels}}', { units: count(u.units), channels: u.channels.map(channelName).join(', ') })}
                {u.candidates.length > 1 && <> · {t('podría ser: {{skus}}', { skus: u.candidates.join(', ') })}</>}
              </li>
            ))}
          </ul>
          <p className="mt-1">{t('Regístralos como alias del producto correcto (abajo) o fusiona los duplicados.')}</p>
        </Callout>
      )}
    </section>
  )
}

export function SkuManager() {
  const [reload, setReload] = useState(0)
  const [pending, setPending] = useState<Pending | null>(null)
  const [done, setDone] = useState<MergeResult | null>(null)
  const duplicates = useAsync(() => skus.duplicates(), [reload])
  const groups = duplicates.data?.groups ?? []
  const crosswalk = useAsync(() => skus.crosswalk(), [reload])

  function finished(result: MergeResult) {
    setPending(null)
    setDone(result)
    setReload((n) => n + 1)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Gestor de SKU')}</h1>
      <Hint>
        {t('Un mismo producto puede llegar con SKU distintos ("XMAS8027", "XMAS-8027", "-1PK", sufijo E). Fusionarlos junta sus ventas, costos y listados para que la utilidad sea correcta.')}
      </Hint>

      {done && (
        <Callout tone="info">
          <strong>
            {t('{{source_sku}} se fusionó en {{target_sku}}.', { source_sku: done.source_sku, target_sku: done.target_sku })}</strong>{' '}
          {t('{{moved}} líneas movidas, {{merged}} sumadas a una orden existente, {{listings}} listados y {{ads}} registros de publicidad trasladados. Se recalcularon {{gold}} filas de utilidad.', { moved: count(done.lines_moved), merged: count(done.lines_merged), listings: count(done.listings_moved), ads: count(done.ad_rows_moved), gold: count(done.gold_rows) })}
        </Callout>
      )}

      {pending && <ConfirmMerge pending={pending} onCancel={() => setPending(null)} onDone={finished} />}

      <ErrorAlert message={crosswalk.error} />
      {crosswalk.data && <Crosswalk data={crosswalk.data} />}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">{t('Duplicados sugeridos')}</h2>
        <ErrorAlert message={duplicates.error} />
        {duplicates.loading && !duplicates.data && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
        {!duplicates.loading && !duplicates.error && groups.length === 0 && (
          <Callout tone="info">{t('No se detectaron SKU duplicados.')}</Callout>
        )}
        {groups.map((g) => (
          <GroupCard key={g.key} group={g} onMerge={setPending} />
        ))}
      </section>

      <ManualMerge onMerge={setPending} />
      <Aliases reload={reload} onChanged={() => setReload((n) => n + 1)} />
    </div>
  )
}
