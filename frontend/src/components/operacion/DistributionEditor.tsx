import { useState } from 'react'

import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { t } from '@/i18n'
import { distribution, type DistRow, type DistStore } from '@/lib/distribution'
import { count } from '@/lib/format'

const NO_DATA = '—'

type Draft = Record<string, number>

const total = (draft: Draft) => Object.values(draft).reduce((a, b) => a + b, 0)
const fromCells = (stores: DistStore[], pick: (key: string) => number | null | undefined): Draft =>
  Object.fromEntries(stores.map((s) => [s.key, pick(s.key) ?? 0]))

/**
 * Reparto de la bodega de un producto entre las tiendas: muestra lo que hay, lo que dura y lo sugerido, y deja
 * escribir cuántas unidades mandar a cada una. Guardar solo guarda el plan (inventory.edit); no mueve inventario.
 * Parte del plan guardado o, si el producto aún no tiene, de la sugerencia.
 */
export function DistributionEditor({
  row,
  stores,
  storeLabel,
  canEdit,
  onSaved,
  onClose,
}: {
  row: DistRow
  stores: DistStore[]
  storeLabel: (s: DistStore) => string
  canEdit: boolean
  onSaved: () => void
  onClose: () => void
}) {
  const [draft, setDraft] = useState<Draft>(() => fromCells(stores, (k) => (row.has_plan ? row.stores[k]?.planned : row.stores[k]?.suggested)))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const assigned = total(draft)
  const left = row.warehouse - assigned
  const over = left < 0

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await action()
      onSaved()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  const save = () =>
    run(() =>
      distribution.savePlan(
        row.sku,
        stores.filter((s) => (draft[s.key] ?? 0) > 0).map((s) => ({ channel: s.channel, account: s.account, qty: draft[s.key] })),
      ),
    )
  const set = (key: string, raw: string) => setDraft((d) => ({ ...d, [key]: Math.max(0, Math.floor(Number(raw) || 0)) }))

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>{t('Distribuir {{sku}}', { sku: row.sku })}</CardTitle>
          <p className="text-muted-foreground text-sm">{row.product_name ?? NO_DATA}</p>
        </div>
        <Button variant="outline" size="sm" onClick={onClose}>
          {t('Cerrar')}
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        <ErrorAlert message={error} />
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <div className="text-muted-foreground text-xs">{t('Bodega disponible')}</div>
            <div className="text-xl font-semibold">{count(row.warehouse)}</div>
          </div>
          <div>
            <div className="text-muted-foreground text-xs">{t('Asignado')}</div>
            <div className="text-xl font-semibold">{count(assigned)}</div>
          </div>
          <div>
            <div className="text-muted-foreground text-xs">{over ? t('Te pasas de la bodega por') : t('Sin asignar')}</div>
            <div className={`text-xl font-semibold ${over ? 'text-red-600 dark:text-red-400' : ''}`}>{count(Math.abs(left))}</div>
          </div>
        </div>
        {over && <Callout tone="warning">{t('El plan manda más unidades de las que hay en bodega. Puedes guardarlo, pero no se podrá cumplir completo.')}</Callout>}

        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Tienda')}</TableHead>
                <TableHead className="text-right">{t('Existencias')}</TableHead>
                <TableHead className="text-right">{t('Ventas por día')}</TableHead>
                <TableHead className="text-right">{t('Días de inventario')}</TableHead>
                <TableHead className="text-right">{t('Sugerido')}</TableHead>
                <TableHead className="text-right">{t('Mandar')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {stores.map((s) => {
                const c = row.stores[s.key]
                return (
                  <TableRow key={s.key}>
                    <TableCell className="font-medium">{storeLabel(s)}</TableCell>
                    <TableCell className="text-right">{count(c?.stock ?? 0)}</TableCell>
                    <TableCell className="text-right">{c && c.daily > 0 ? c.daily.toFixed(1) : NO_DATA}</TableCell>
                    <TableCell className="text-right">{c?.days == null ? NO_DATA : `${c.days.toFixed(0)} d`}</TableCell>
                    <TableCell className="text-right">{count(c?.suggested ?? 0)}</TableCell>
                    <TableCell className="text-right">
                      <Input
                        type="number"
                        min={0}
                        step={1}
                        className="ml-auto h-8 w-24 text-right"
                        aria-label={t('Unidades para {{store}}', { store: storeLabel(s) })}
                        value={draft[s.key] ?? 0}
                        disabled={!canEdit}
                        onChange={(e) => set(s.key, e.target.value)}
                      />
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>

        {canEdit ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={save} disabled={busy}>
              {t('Guardar plan')}
            </Button>
            <Button variant="outline" onClick={() => setDraft(fromCells(stores, (k) => row.stores[k]?.suggested))} disabled={busy}>
              {t('Usar la sugerencia')}
            </Button>
            <Button variant="outline" onClick={() => setDraft(fromCells(stores, () => 0))} disabled={busy}>
              {t('Vaciar')}
            </Button>
            {row.has_plan && (
              <Button variant="outline" onClick={() => run(() => distribution.clearPlan(row.sku))} disabled={busy}>
                {t('Borrar plan guardado')}
              </Button>
            )}
          </div>
        ) : (
          <Hint>{t('Tu rol puede ver la distribución pero no guardarla.')}</Hint>
        )}
        <Hint>{t('El plan solo se guarda aquí para compararlo con las existencias: no mueve inventario ni cambia nada en los marketplaces.')}</Hint>
      </CardContent>
    </Card>
  )
}
