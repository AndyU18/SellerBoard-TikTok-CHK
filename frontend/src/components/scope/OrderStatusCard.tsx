import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { ChartCard, type CsvRow } from '@/components/charts/kit'
import { useCompareParams } from '@/components/scope/useCompareParams'
import { count, money, percent } from '@/lib/format'
import { insights, type OrderStatusRow } from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const COLOR: Record<OrderStatusRow['key'], string> = {
  delivered: '#10b981',
  in_transit: '#3b82f6',
  to_ship: '#06b6d4',
  unpaid: '#f59e0b',
  cancelled: '#ef4444',
  sample: '#8b5cf6',
  other: '#94a3b8',
}

/**
 * Estado de las órdenes de TikTok Shop (entregadas, en tránsito, por enviar, sin pagar, canceladas y muestras).
 * Sale de la foto de todas las órdenes, no de las ya liquidadas, por eso es un panel aparte y solo de TikTok Shop:
 * no responde a la familia ni al SKU de la barra, pero sí al período y a la tienda.
 */
export function OrderStatusCard() {
  const scope = useScope()
  const { params } = useCompareParams()
  const otherChannel = scope.channel !== 'all' && scope.channel !== 'tiktok_shop'
  const data = useAsync(
    () => (otherChannel ? Promise.resolve(null) : insights.orderStatus(params.start, params.end, scope.account || undefined)),
    [params.start, params.end, scope.account, otherChannel],
  )
  const d = data.data
  const csv: CsvRow[] = (d?.rows ?? []).map((r) => ({ estado: r.label, ordenes: r.orders, gmv: r.gmv, porcentaje_ordenes: r.share }))

  return (
    <ChartCard
      title={t('Estado de las órdenes (TikTok Shop)')}
      subtitle={d ? t('{{start}} a {{end}} · {{count}} órdenes', { start: d.start, end: d.end, count: count(d.total_orders) }) : t('Incluye canceladas, sin pagar y muestras')}
      csv={csv}
      filename="estado-ordenes"
    >
      <div className="space-y-3">
        <ErrorAlert message={data.error} />
        {otherChannel && <Callout tone="info">{t('Este panel solo existe para TikTok Shop. Cambia el canal a «Todos» o a TikTok Shop para verlo.')}</Callout>}
        {d && d.rows.length === 0 && <p className="text-muted-foreground text-sm">{t('No hay órdenes en este período.')}</p>}
        {d && d.rows.length > 0 && (
          <>
            <div className="flex h-5 w-full overflow-hidden rounded" role="img" aria-label={t('Reparto de órdenes por estado')}>
              {d.rows.map((r) => (
                <div key={r.key} style={{ width: `${r.share * 100}%`, background: COLOR[r.key] }} title={`${r.label}: ${count(r.orders)} (${percent(r.share)})`} />
              ))}
            </div>
            <table className="w-full text-sm">
              <thead className="text-muted-foreground text-xs">
                <tr>
                  <th className="py-1 text-left font-medium">{t('Estado')}</th>
                  <th className="py-1 text-right font-medium">{t('Órdenes')}</th>
                  <th className="py-1 text-right font-medium">%</th>
                  <th className="py-1 text-right font-medium">GMV</th>
                </tr>
              </thead>
              <tbody>
                {d.rows.map((r) => (
                  <tr
                    key={r.key}
                    className="border-t"
                    title={Object.entries(r.statuses)
                      .map(([s, n]) => `${s}: ${n}`)
                      .join(' · ')}
                  >
                    <td className="py-1">
                      <span className="mr-2 inline-block size-2.5 rounded-sm align-middle" style={{ background: COLOR[r.key] }} />
                      {t(r.label)}
                    </td>
                    <td className="py-1 text-right tabular-nums">{count(r.orders)}</td>
                    <td className="py-1 text-right tabular-nums">{percent(r.share)}</td>
                    <td className="py-1 text-right tabular-nums">{r.key === 'sample' ? '—' : money(r.gmv)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs">
              {t('GMV vivo (sin canceladas ni muestras): {{value}}', { value: money(d.live_gmv) })}
              {d.cancel_rate != null && (
                <>
                  {' '}
                  <span className={d.cancel_rate > 0.1 ? 'font-medium text-red-700 dark:text-red-300' : ''}>{t('· tasa de cancelación: {{value}}', { value: percent(d.cancel_rate) })}</span>
                </>
              )}
            </p>
            <p className="text-muted-foreground text-xs">{t('Pasa el cursor sobre un estado para ver el detalle de TikTok. Las muestras no cuentan como venta.')}</p>
          </>
        )}
      </div>
    </ChartCard>
  )
}
