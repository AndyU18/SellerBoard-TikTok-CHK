import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { PromoEffect } from '@/components/analytics/PromoEffect'
import { useScope } from '@/lib/scope'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type Filters, type PromoChannelRow, type PromoChannelSource } from '@/lib/api'
import { count, money, percent, tone } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-semibold">{value}</div>
        {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
      </CardContent>
    </Card>
  )
}

const SOURCE_LABEL: Record<PromoChannelSource, string> = {
  recorded: 'Registrado',
  implied: 'Estimado',
  missing: 'Sin dato',
}

function PromoChannels({ rows, loading }: { rows: PromoChannelRow[]; loading: boolean }) {
  const dash = '—'
  const amazon = rows.find((r) => r.channel === 'amazon')
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t('Comparación por canal')}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Canal')}</TableHead>
              <TableHead className="text-right">{t('Unid.')}</TableHead>
              <TableHead className="text-right">{t('Ventas')}</TableHead>
              <TableHead className="text-right">{t('Desc. vendedor')}</TableHead>
              <TableHead className="text-right">{t('Subsidio plataforma')}</TableHead>
              <TableHead className="text-right">{t('Comisiones de promoción')}</TableHead>
              <TableHead className="text-right">{t('Profundidad')}</TableHead>
              <TableHead>{t('Origen del dato')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} className="text-muted-foreground py-6 text-center">
                  {loading ? t('Cargando…') : t('Sin datos para este filtro.')}
                </TableCell>
              </TableRow>
            )}
            {rows.map((r) => (
              <TableRow key={r.channel}>
                <TableCell>
                  <ChannelBadge channel={r.channel} />
                </TableCell>
                <TableCell className="text-right">{count(r.units)}</TableCell>
                <TableCell className="text-right">{money(r.gross_sales)}</TableCell>
                <TableCell className="text-right">{r.seller_discount == null ? dash : money(r.seller_discount)}</TableCell>
                <TableCell className="text-right">{r.platform_subsidy == null ? dash : money(r.platform_subsidy)}</TableCell>
                <TableCell className="text-right">{r.platform_fees == null ? dash : money(r.platform_fees)}</TableCell>
                <TableCell className="text-right">{r.discount_rate == null ? dash : percent(r.discount_rate)}</TableCell>
                <TableCell>{t(SOURCE_LABEL[r.source])}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-muted-foreground max-w-3xl text-xs">
          {t('TikTok Shop informa descuento del vendedor, subsidio propio y comisiones de Smart Promotion (solo existe en TikTok). Walmart no informa descuentos: se estima comparando el precio cobrado con el precio publicado hoy, así que es aproximado. Amazon trae cupones y ofertas en su reporte de órdenes: se guardan desde que se activó esta captura y no incluyen subsidio ni comisiones de promoción.')}
        </p>
        {amazon?.covered_from && (
          <p className="text-muted-foreground max-w-3xl text-xs">
            {t('Descuento de Amazon registrado del {{from}} al {{to}}; antes de esa fecha no hay dato.', {
              from: amazon.covered_from,
              to: amazon.covered_to ?? '',
            })}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

export function Promotions() {
  const scope = useScope()
  const [onlyAlerts, setOnlyAlerts] = useState(false)

  const filters = useMemo<Filters>(
    () => ({ ...scope.range, channel: scope.channelParam, account: scope.account }),
    [scope.range, scope.channelParam, scope.account],
  )
  const data = useAsync(() => api.promotions(filters), [filters])
  const channels = useAsync(() => api.promotionChannels(filters), [filters])

  const totals = data.data?.totals ?? null
  const all = data.data?.rows ?? []
  const rows = onlyAlerts ? all.filter((r) => r.loses_money || r.deep_discount) : all
  const losers = all.filter((r) => r.loses_money).length
  const unknownList = all.some((r) => r.list_amount === 0 && r.promo > 0)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Auditoría de promociones y subsidios')}</h1>
      </div>

      {data.error && (
        <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-3 text-sm text-red-800 dark:text-red-300">{t('No se pudo cargar: {{error}}', { error: data.error })}
        </div>
      )}

      <PromoChannels rows={channels.data?.channels ?? []} loading={channels.loading} />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi
          title={t('Descuento del vendedor')}
          value={money(totals?.promo ?? 0)}
          hint={t('{{percent}} de las ventas · resta de tu utilidad', { percent: percent(totals?.promo_rate) })}
        />
        <Kpi
          title={t('Subsidio de la plataforma')}
          value={money(totals?.platform_discount ?? 0)}
          hint={t('{{percent}} del descuento total · no resta utilidad', { percent: percent(totals?.subsidy_share) })}
        />
        <Kpi
          title={t('Profundidad del descuento')}
          value={percent(totals?.discount_depth)}
          hint={t('(vendedor + plataforma) / precio de lista')}
        />
        <Kpi
          title={t('Productos con promo que pierden')}
          value={String(losers)}
          hint={t('utilidad negativa y descuento del vendedor')}
        />
      </div>

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={onlyAlerts} onChange={(e) => setOnlyAlerts(e.target.checked)} />
        {t('Solo con alertas (pierden dinero o descuento ≥ 30%)')}
      </label>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead className="text-right">{t('Unid.')}</TableHead>
                <TableHead className="text-right">{t('Ventas')}</TableHead>
                <TableHead className="text-right">{t('Desc. vendedor')}</TableHead>
                <TableHead className="text-right">{t('% de ventas')}</TableHead>
                <TableHead className="text-right">{t('Subsidio plataforma')}</TableHead>
                <TableHead className="text-right">{t('Profundidad')}</TableHead>
                <TableHead className="text-right">{t('Utilidad neta')}</TableHead>
                <TableHead>{t('Alerta')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={10} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Sin datos para este filtro.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={`${r.channel}-${r.sku}`}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground text-xs">{r.sku}</span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <ChannelBadge channel={r.channel} />
                  </TableCell>
                  <TableCell className="text-right">{count(r.units)}</TableCell>
                  <TableCell className="text-right">{money(r.gross_sales)}</TableCell>
                  <TableCell className="text-right">{money(r.promo)}</TableCell>
                  <TableCell className="text-right">{percent(r.promo_rate)}</TableCell>
                  <TableCell className="text-right">{money(r.platform_discount)}</TableCell>
                  <TableCell className="text-right">{percent(r.discount_depth)}</TableCell>
                  <TableCell className={`text-right font-medium ${tone(r.net_profit)}`}>
                    {money(r.net_profit)}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {r.loses_money && (
                        <span className="rounded bg-red-100 dark:bg-red-950 px-2 py-0.5 text-xs text-red-800 dark:text-red-300">{t('Pierde dinero')}</span>
                      )}
                      {r.deep_discount && (
                        <span className="rounded bg-amber-100 dark:bg-amber-950 px-2 py-0.5 text-xs text-amber-800 dark:text-amber-300">
                          {t('Descuento agresivo')}
                        </span>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <PromoEffect />

      <p className="text-muted-foreground max-w-3xl text-xs">{t('El subsidio y el precio de lista solo los informa TikTok Shop, y solo en las órdenes que se sincronizaron después de esta versión; en Walmart y en los CSV aparecen como —. Para completar el histórico vuelve a sincronizar TikTok desde Importar.{{v}}', { v: unknownList ? t(' Hay productos con descuento sin precio de lista: su profundidad no se puede calcular.') : '' })}
      </p>
    </div>
  )
}
