import { useMemo } from 'react'

import { ChannelOnlyNotice } from '@/components/ScopeBar'
import { ErrorAlert } from '@/components/analytics/ui'
import { Donut } from '@/components/charts/Donut'
import { ChartCard } from '@/components/charts/kit'
import { AsyncBody, HBars } from '@/components/operacion/shared'
import { SellerPerformance } from '@/components/SellerPerformance'
import { ShippingProfit } from '@/components/analytics/ShippingProfit'
import { useScope } from '@/lib/scope'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type Filters } from '@/lib/api'
import { count, percent } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS_LABEL: Record<string, string> = {
  DELIVERED: t('Entregada'),
  COMPLETED: t('Completada'),
  IN_TRANSIT: t('En tránsito'),
  CANCELLED: t('Cancelada'),
  AWAITING_SHIPMENT: t('Por enviar'),
  AWAITING_COLLECTION: t('Esperando recolección'),
  ON_HOLD: t('En espera'),
}

const hours = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(1)} h`)
const days = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(1)} d`)

function Kpi({ title, value, hint, className = '' }: { title: string; value: string; hint?: string; className?: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className={`text-2xl font-semibold ${className}`}>{value}</div>
        {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
      </CardContent>
    </Card>
  )
}

export function Logistics() {
  const scope = useScope()
  const { start, end } = scope.range
  const filters = useMemo<Filters>(
    () => ({ start, end, channel: scope.channelParam, account: scope.account }),
    [start, end, scope.channelParam, scope.account],
  )
  const data = useAsync(() => api.logistics(filters), [filters])
  const sm = data.data?.summary
  const carriers = data.data?.by_carrier ?? []
  const statusSlices = (data.data?.by_status ?? []).map((s) => ({ id: s.status, label: STATUS_LABEL[s.status] ?? s.status, value: s.orders }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Logística y entregas')}</h1>
      </div>
      <ChannelOnlyNotice channels={['tiktok_shop']} what={t('Los tiempos de envío y transportistas')} />
      <SellerPerformance />

      <ErrorAlert message={data.error} />

      {(sm?.overdue_now ?? 0) > 0 && (
        <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-3 text-sm text-red-800 dark:text-red-300">
          <strong>{t('{{count}} órdenes por enviar ya pasaron su fecha límite.', { count: count(sm?.overdue_now ?? 0) })}</strong>{' '}
          {t('La plataforma puede cancelarlas y penalizarte.')}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Tiempo de manejo')}
          value={hours(sm?.handling_hours_median)}
          hint={t('mediana, de pago a listo para enviar · promedio {{hours}}', { hours: hours(sm?.handling_hours_avg) })}
        />
        <Kpi
          title={t('Tiempo en tránsito')}
          value={days(sm?.transit_days_median)}
          hint={t('mediana, de recolección a entrega · promedio {{days}}', { days: days(sm?.transit_days_avg) })}
        />
        <Kpi
          title={t('Envíos a tiempo')}
          value={percent(sm?.on_time_rate)}
          hint={t('{{count}} a tiempo · {{count2}} tarde', { count: count(sm?.shipped_on_time ?? 0), count2: count(sm?.shipped_late ?? 0) })}
          className={(sm?.shipped_late ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
        <Kpi
          title={t('Órdenes de muestra')}
          value={count(sm?.sample_orders ?? 0)}
          hint={t('de {{count}} órdenes en el periodo', { count: count(sm?.shipments ?? 0) })}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Tránsito promedio por transportista')}
          subtitle={t('Días de la recolección a la entrega; al pasar el cursor se ven los envíos.')}
          csv={carriers.map((c) => ({ transportista: c.carrier, envios: c.shipments, entregados: c.delivered, transito_dias: c.transit_days_avg }))}
          filename="transito-por-transportista"
        >
          <AsyncBody state={data} empty={carriers.length === 0}>
            <HBars
              data={carriers.map((c) => ({ id: c.carrier, label: c.carrier, value: c.transit_days_avg ?? 0, extra: t('{{count}} envíos · {{count2}} entregados', { count: count(c.shipments), count2: count(c.delivered) }) }))}
              format={(v) => `${v.toFixed(1)} d`}
              valueLabel={t('Tránsito')}
            />
          </AsyncBody>
        </ChartCard>
        <ChartCard
          title={t('Estado de las órdenes')}
          csv={statusSlices.map((s) => ({ estado: s.label, ordenes: s.value }))}
          filename="estado-de-ordenes"
        >
          <AsyncBody state={data} empty={statusSlices.length === 0}>
            <Donut slices={statusSlices} format={count} centerLabel={t('órdenes')} />
          </AsyncBody>
        </ChartCard>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t('Transportistas')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Transportista')}</TableHead>
                  <TableHead className="text-right">{t('Envíos')}</TableHead>
                  <TableHead className="text-right">{t('Entregados')}</TableHead>
                  <TableHead className="text-right">{t('Tránsito prom.')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(data.data?.by_carrier ?? []).map((c) => (
                  <TableRow key={c.carrier}>
                    <TableCell>{c.carrier}</TableCell>
                    <TableCell className="text-right">{count(c.shipments)}</TableCell>
                    <TableCell className="text-right">{count(c.delivered)}</TableCell>
                    <TableCell className="text-right">{days(c.transit_days_avg)}</TableCell>
                  </TableRow>
                ))}
                {(data.data?.by_carrier.length ?? 0) === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-muted-foreground py-8 text-center">
                      {data.loading ? t('Cargando…') : t('Sin envíos. Sincroniza TikTok Shop desde Importar.')}
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

      </div>

      <ShippingProfit />

      <p className="text-muted-foreground max-w-3xl text-xs">
        {t('Los tiempos de envío y transportistas solo los informa TikTok Shop. Para Walmart se muestra su desempeño de entregas (arriba), que la propia plataforma calcula. “A tiempo” compara el momento en que la orden quedó lista para enviar con la fecha límite de la plataforma. Las órdenes de muestra (regalos a creadores) se cuentan aparte para la sección de Muestras.')}
      </p>
    </div>
  )
}
