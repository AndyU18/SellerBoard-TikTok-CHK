import { useState } from 'react'
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { DataTable, Problems } from '@/components/ads/common'
import { Callout, ErrorAlert, Kpi, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { CHIP, TD, TH, formatInt, formatMetric } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext, type HealthRow } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const RANGES = [7, 14, 30, 90]
const COUNT_LABEL = { campaigns: t('Campañas'), adgroups: t('Grupos de anuncios'), ads: t('Anuncios') } as const

/** Panorama de la cuenta: gasto y resultados del periodo, qué hay creado y qué módulos de la API responden. */
export function AdsOverview({ ctx }: { ctx: AdsContext }) {
  const [days, setDays] = useState(30)
  const data = useAsync(() => tiktokAds.overview(ctx.advertiserId, days), [ctx.advertiserId, days])
  const [health, setHealth] = useState<HealthRow[] | null>(null)
  const [checking, setChecking] = useState(false)
  const [healthError, setHealthError] = useState<string | null>(null)

  const kind = (id: string) => ctx.status.metrics.find((m) => m.id === id)?.kind
  const d = data.data
  const tot = d?.totals ?? {}
  const empty = d && Object.values(tot).every((v) => v === null)

  async function probe() {
    setChecking(true)
    setHealthError(null)
    try {
      setHealth(await tiktokAds.health(ctx.advertiserId))
    } catch (e) {
      setHealthError(e instanceof Error ? e.message : String(e))
    } finally {
      setChecking(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground text-sm">{t('Periodo:')}</span>
        {RANGES.map((r) => (
          <button
            key={r}
            type="button"
            aria-pressed={days === r}
            onClick={() => setDays(r)}
            className={`${CHIP} ${days === r ? 'bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900' : ''}`}
          >
            {t('{{r}} días', { r })}</button>
        ))}
        {d && (
          <span className="text-muted-foreground text-xs">
            {t('{{start}} a {{end}}', { start: d.window.start, end: d.window.end })}
          </span>
        )}
      </div>
      <ErrorAlert message={data.error} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      <Problems list={d?.problems} />

      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <Kpi title={t('Gasto')} value={formatMetric('money', tot.spend)} />
            <Kpi title={t('Impresiones')} value={formatInt(tot.impressions)} />
            <Kpi title={t('Clics')} value={formatInt(tot.clicks)} hint={t('CTR {{formatMetric}}', { formatMetric: formatMetric(kind('ctr'), tot.ctr) })} />
            <Kpi title="CPC" value={formatMetric('money', tot.cpc)} />
            <Kpi title={t('Conversiones')} value={formatInt(tot.conversion)} />
            <Kpi title={t('Costo por conversión')} value={formatMetric('money', tot.cost_per_conversion)} />
          </div>

          {empty && (
            <Callout tone="info">{t('No hay gasto ni entrega en este periodo. {{v}}', { v: d.counts.campaigns.total === 0
                ? t('La cuenta todavía no tiene campañas: crea una en la pestaña Campañas (siempre se crea apagada).')
                : t('Hay campañas, pero ninguna entregó anuncios en estos días.') })}
            </Callout>
          )}

          <div className="grid gap-4 lg:grid-cols-3">
            {(['campaigns', 'adgroups', 'ads'] as const).map((k) => (
              <Card key={k}>
                <CardHeader>
                  <CardTitle className="text-sm font-medium">{COUNT_LABEL[k]}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-1 text-sm">
                  <div className="text-2xl font-semibold">{d.counts[k].total}</div>
                  <div className="text-muted-foreground">
                    {t('{{enabled}} activos · {{paused}} pausados', { enabled: d.counts[k].enabled, paused: d.counts[k].paused })}</div>
                </CardContent>
              </Card>
            ))}
          </div>

          {d.series.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t('Gasto y clics por día')}</CardTitle>
              </CardHeader>
              <CardContent className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={d.series}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="stat_time_day" tick={{ fontSize: 11 }} />
                    <YAxis yAxisId="spend" tick={{ fontSize: 11 }} tickFormatter={(v: number) => `$${v}`} />
                    <YAxis yAxisId="clicks" orientation="right" tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar yAxisId="spend" dataKey="spend" name="Gasto ($)" fill="#2563eb" />
                    <Line yAxisId="clicks" dataKey="clicks" name="Clics" stroke="#f59e0b" dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t('Cuenta publicitaria')}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm">
                {d.advertiser ? (
                  <>
                    <div>
                      <span className="text-muted-foreground">{t('Nombre:')} </span>
                      {String(d.advertiser.name ?? '—')}
                    </div>
                    <div>
                      <span className="text-muted-foreground">{t('Estado:')} </span>
                      {String(d.advertiser.status ?? '—')} · {String(d.advertiser.currency ?? '')} · {String(d.advertiser.timezone ?? '')}
                    </div>
                  </>
                ) : (
                  <p className="text-muted-foreground">{t('No se pudo leer la ficha del anunciante.')}</p>
                )}
                <div>
                  <span className="text-muted-foreground">{t('Activos:')} </span>
                  {t('{{pixels}} píxeles · {{audiences}} audiencias · {{videos}} videos', { pixels: d.assets.pixels, audiences: d.assets.audiences, videos: d.assets.videos })}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <CardTitle className="text-base">{t('Permisos de la API')}</CardTitle>
                <Button type="button" variant="outline" size="sm" onClick={probe} disabled={checking}>
                  {checking ? t('Probando…') : t('Probar módulos')}
                </Button>
              </CardHeader>
              <CardContent>
                <ErrorAlert message={healthError} />
                {!health && <p className="text-muted-foreground text-sm">{t('Comprueba qué módulos de la Marketing API acepta tu token.')}</p>}
                {health && (
                  <DataTable
                    maxHeight="max-h-72"
                    head={
                      <>
                        <th className={TH}>{t('Módulo')}</th>
                        <th className={TH}>{t('Estado')}</th>
                        <th className={TH}>{t('Total')}</th>
                      </>
                    }
                  >
                    {health.map((h) => (
                      <tr key={h.module} className="border-t" title={h.error ?? h.endpoint}>
                        <td className={TD}>{h.module}</td>
                        <td className={TD}>
                          <Pill label={h.ok ? t('Responde') : t('Rechazado')} className={h.ok ? PILL.green : PILL.red} />
                          {h.error && <span className="ml-2 text-red-700 dark:text-red-300">{h.error}</span>}
                        </td>
                        <td className={TD}>{h.count ?? '—'}</td>
                      </tr>
                    ))}
                  </DataTable>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
