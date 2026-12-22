import { useState } from 'react'

import { DataTable } from '@/components/ads/common'
import { Callout, ErrorAlert, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { ACTION_LABEL, SELECT, TD, TH } from '@/lib/adsFormat'
import { tiktokAds, type ActionLogRow, type AdsContext } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS_PILL: Record<ActionLogRow['status'], { label: string; className: string }> = {
  ok: { label: t('Hecho'), className: PILL.green },
  error: { label: t('TikTok lo rechazó'), className: PILL.red },
  blocked: { label: t('Bloqueado por la app'), className: PILL.amber },
}

/** Resumen corto de lo pedido y del estado de antes, sin identificadores de personas. */
function summary(row: ActionLogRow): string {
  const r = row.request
  if (row.action === 'set_status') return `${r.operation === 'ENABLE' ? t('Encender') : t('Pausar')} ${row.target_ids.join(', ')}`
  if (row.action === 'update_budget') {
    const before = Array.isArray(row.before) ? (row.before[0] as { budget?: number } | undefined)?.budget : undefined
    return `${row.target_ids.join(', ')}: ${before != null ? `$${before} → ` : ''}$${String(r.budget)}`
  }
  if (row.action === 'create_campaign') return `«${String(r.name)}» (${String(r.objective)})`
  if (row.action === 'create_audience') return t('«{{name}}»: {{sent}} enviados, {{rejected}} descartados', { name: String(r.name), sent: String(r.submitted), rejected: String(r.rejected) })
  if (row.action === 'upload_creative') return `${String(r.kind)} · ${String(r.file_name)}`
  if (row.action === 'test_event') return t('{{event}} en {{ids}}', { event: String(r.event), ids: row.target_ids.join(', ') })
  return row.target_ids.join(', ') || '—'
}

/** Bitácora de TODA escritura en TikTok Ads: quién, qué, cuándo y cómo terminó (también lo bloqueado y lo fallido). */
export function AdsActivity({ ctx }: { ctx: AdsContext }) {
  const [version, setVersion] = useState(0)
  const [filter, setFilter] = useState<'all' | ActionLogRow['status']>('all')
  const data = useAsync(() => tiktokAds.actions(ctx.advertiserId, 100), [ctx.advertiserId, version])
  const rows = (data.data ?? []).filter((r) => filter === 'all' || r.status === filter)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Mostrar')}</span>
          <select className={SELECT} value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
            <option value="all">{t('Todo')}</option>
            <option value="ok">{t('Hechos')}</option>
            <option value="error">{t('Rechazados por TikTok')}</option>
            <option value="blocked">{t('Bloqueados por la app')}</option>
          </select>
        </label>
        <Button type="button" variant="outline" size="sm" onClick={() => setVersion((v) => v + 1)} disabled={data.loading}>
          {t('Actualizar')}
        </Button>
      </div>
      <Callout tone="info">
        {t('Aquí queda cada intento de modificar TikTok Ads, sea manual o de una regla. «Bloqueado» significa que la app lo detuvo antes de enviarlo (tope de presupuesto, escrituras congeladas, datos inválidos).')}
      </Callout>
      <ErrorAlert message={data.error} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      {data.data && rows.length === 0 && <p className="text-muted-foreground text-sm">{t('Sin movimientos todavía.')}</p>}
      {rows.length > 0 && (
        <DataTable
          maxHeight="max-h-[34rem]"
          head={
            <>
              <th className={TH}>{t('Cuándo')}</th>
              <th className={TH}>{t('Quién')}</th>
              <th className={TH}>{t('Acción')}</th>
              <th className={TH}>{t('Detalle')}</th>
              <th className={TH}>{t('Resultado')}</th>
            </>
          }
        >
          {rows.map((r) => (
            <tr key={r.id} className="border-t align-top">
              <td className={TD}>{r.at.replace('T', ' ').slice(0, 19)}</td>
              <td className={TD}>
                {r.user ?? '—'}
                {r.source === 'rule' && <span className="text-muted-foreground ml-2 text-[10px]">{t('por regla')}</span>}
              </td>
              <td className={TD}>{t(ACTION_LABEL[r.action] ?? r.action)}</td>
              <td className={`${TD} max-w-96 truncate`} title={summary(r)}>
                {summary(r)}
              </td>
              <td className={TD}>
                <Pill label={STATUS_PILL[r.status].label} className={STATUS_PILL[r.status].className} />
                {r.error && (
                  <div className="mt-1 max-w-80 truncate text-red-700 dark:text-red-300" title={r.error}>
                    {r.error}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </DataTable>
      )}
    </div>
  )
}
