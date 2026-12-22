import { useState } from 'react'

import { ErrorAlert, Hint, pct1 } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { ForecastCharts } from '@/components/inventory/ForecastCharts'
import { ForecastActions } from '@/components/inventory/ForecastActions'
import { ForecastAccuracy } from '@/components/inventory/ForecastAccuracy'
import { ForecastTracking } from '@/components/inventory/ForecastTracking'
import { ForecastWeekly } from '@/components/inventory/ForecastWeekly'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { SCENARIOS, seasonForecast, seasonTracking, type Scenario, type SeasonForecastFilter } from '@/lib/seasonForecast'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const scenarioLabel = (s: Scenario) => (s === 'low' ? t('Bajo') : s === 'base' ? t('Base') : t('Alto'))
const SCENARIO_COLOR: Record<Scenario, string> = { low: COLOR.neutral, base: COLOR.blue, high: COLOR.good }
const YEAR_COLOR = ['#cbd5e1', '#64748b', '#334155']

const monthNames = () => [t('Ene'), t('Feb'), t('Mar'), t('Abr'), t('May'), t('Jun'), t('Jul'), t('Ago'), t('Sep'), t('Oct'), t('Nov'), t('Dic')]

function csvCell(v: string | number | null | undefined): string {
  const s = v == null ? '' : String(v)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

function Kpi({ title, value, tone = 'plain', hint }: { title: string; value: string; tone?: 'good' | 'bad' | 'plain'; hint?: string }) {
  const color = tone === 'good' ? 'text-emerald-600 dark:text-emerald-400' : tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function SeasonForecast() {
  const [scenario, setScenario] = useState<Scenario>('base')
  const [draft, setDraft] = useState({ lead: '', safety: '', fob: '' })
  const [filter, setFilter] = useState<SeasonForecastFilter>({})
  const report = useAsync(() => seasonForecast.report(filter), [filter])
  const tracking = useAsync(() => seasonTracking.report(undefined, filter.lead_days), [filter.lead_days])
  const accuracy = useAsync(() => seasonTracking.accuracy(), [])
  const weekly = useAsync(() => seasonTracking.weekly(), [])
  const [xlsx, setXlsx] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null })
  const d = report.data
  const a = d?.assumptions
  const sum = d?.summary[scenario]
  const none = t('Todavía no hay historial de ventas cargado.')

  const apply = () =>
    setFilter({
      lead_days: draft.lead === '' ? undefined : Number(draft.lead),
      safety_days: draft.safety === '' ? undefined : Number(draft.safety),
      fob_days_before: draft.fob === '' ? undefined : Number(draft.fob),
    })

  const names = monthNames()
  const years = (a?.history_years ?? []).map(String)
  const curveData = (d?.curve ?? []).map((p) => ({
    label: names[p.month - 1],
    low: p.low,
    base: p.base,
    high: p.high,
    ...Object.fromEntries(years.map((y) => [`y${y}`, p.history[y] ?? 0])),
  }))
  const cashData = (sum?.cash_by_month ?? []).map((m) => ({ label: m.month, amount: m.amount }))
  const rows = (d?.rows ?? []).filter((r) => r.buy[scenario] > 0 || r.demand[scenario] > 0)

  const downloadXlsx = async () => {
    setXlsx({ busy: true, error: null })
    try {
      await seasonTracking.downloadExcel(filter, tracking.data?.target_year)
      setXlsx({ busy: false, error: null })
    } catch (e) {
      setXlsx({ busy: false, error: e instanceof Error ? e.message : String(e) })
    }
  }

  const download = () => {
    const header = ['SKU', t('Producto'), ...years.map((y) => `${t('Unidades')} ${y}`), t('TikTok temporada anterior'), t('Disponible'), t('Demanda'), t('Comprar'), t('Costo unitario'), t('Efectivo')]
    const line = (r: (typeof rows)[number]) => [
      r.sku, r.name, ...years.map((y) => r.history[y] ?? 0), r.new_channel_units, r.available,
      r.demand[scenario], r.buy[scenario], r.unit_cost.toFixed(2), r.cash[scenario].toFixed(2),
    ]
    const body = [header, ...rows.map(line)].map((l) => l.map(csvCell).join(',')).join('\r\n')
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const el = document.createElement('a')
    el.href = url
    el.download = `pronostico-${d?.target_year ?? 'temporada'}-${scenario}.csv`
    el.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Pronóstico de temporada')}{d ? ` ${d.target_year}` : ''}</h1>
      <Hint>
        {t('Cuánto comprar para Navidad, cuándo pedirlo y cuánto efectivo sale. Parte de las ventas de las temporadas anteriores (Amazon, Walmart y Wix) más lo que vendió TikTok Shop, descuenta lo que ya hay en bodega, canales, tránsito y producción, y usa los costos de aterrizaje. Es una proyección con los supuestos de abajo, no una orden de compra.')}
      </Hint>
      <ErrorAlert message={report.error ?? xlsx.error} />

      <ForecastActions forecast={d} tracking={tracking.data} weekly={weekly.data} accuracy={accuracy.data} />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3 pt-4">
          <div className="flex gap-1" role="group" aria-label={t('Escenario')}>
            {SCENARIOS.map((s) => (
              <Button key={s} variant={scenario === s ? 'default' : 'outline'} onClick={() => setScenario(s)}>
                {scenarioLabel(s)}
              </Button>
            ))}
          </div>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Tiempo de entrega (días)')}</span>
            <Input className="h-9 w-32" type="number" min={0} value={draft.lead} placeholder={a ? String(a.lead_days) : ''} onChange={(e) => setDraft({ ...draft, lead: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Colchón de seguridad (días)')}</span>
            <Input className="h-9 w-32" type="number" min={0} value={draft.safety} placeholder={a ? String(a.safety_days) : ''} onChange={(e) => setDraft({ ...draft, safety: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('FOB se paga (días antes de llegar)')}</span>
            <Input className="h-9 w-32" type="number" min={0} value={draft.fob} placeholder={a ? String(a.fob_days_before) : ''} onChange={(e) => setDraft({ ...draft, fob: e.target.value })} />
          </label>
          <Button variant="outline" onClick={apply}>{t('Recalcular')}</Button>
          <Button variant="outline" onClick={download} disabled={rows.length === 0} className="sm:ml-auto">{t('Descargar (CSV)')}</Button>
          <Button onClick={downloadXlsx} disabled={!d || xlsx.busy}>{xlsx.busy ? t('Generando…') : t('Descargar Excel (con seguimiento)')}</Button>
        </CardContent>
      </Card>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Demanda de la temporada')} value={sum ? count(sum.demand) : '—'} hint={a ? t('{{pct}} sobre la base', { pct: pct1(a.growth[scenario]) }) : undefined} />
        <Kpi title={t('Unidades a comprar')} value={sum ? count(sum.buy) : '—'} hint={sum ? t('{{count}} SKU', { count: count(sum.skus_to_buy) }) : undefined} />
        <Kpi title={t('Efectivo necesario')} value={sum ? money(sum.cash) : '—'} tone="bad" hint={sum ? t('FOB {{fob}} · llegada {{landed}}', { fob: money(sum.cash_fob), landed: money(sum.cash_landed) }) : undefined} />
        <Kpi
          title={t('Hacer el pedido antes del')}
          value={d ? d.dates.order_by : '—'}
          tone={d ? (d.dates.late ? 'bad' : 'good') : 'plain'}
          hint={d ? (d.dates.late ? t('ya pasó la fecha: el pedido llegaría tarde') : t('faltan {{count}} días', { count: count(d.dates.days_to_order) })) : undefined}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Unidades por mes: historial y escenarios')}
          subtitle={t('Barras: lo vendido en cada temporada anterior. Líneas: lo que se espera vender en la próxima.')}
          filename="pronostico-curva"
          csv={(d?.curve ?? []).map((p) => ({ Mes: p.month, Bajo: p.low, Base: p.base, Alto: p.high, ...Object.fromEntries(years.map((y) => [y, p.history[y] ?? 0])) }))}
        >
          {curveData.length === 0 || years.length === 0 ? (
            <EmptyChart>{report.loading ? t('Cargando…') : none}</EmptyChart>
          ) : (
            <ComboChart
              data={curveData}
              xKey="label"
              height={260}
              leftFormat={(v) => String(v)}
              series={[
                ...years.map((y, i) => ({ key: `y${y}`, label: y, type: 'bar' as const, color: YEAR_COLOR[i % YEAR_COLOR.length], format: count })),
                ...SCENARIOS.map((s) => ({ key: s, label: scenarioLabel(s), type: 'line' as const, color: SCENARIO_COLOR[s], format: count })),
              ]}
            />
          )}
        </ChartCard>
        <ChartCard
          title={t('Efectivo por mes — escenario {{scenario}}', { scenario: scenarioLabel(scenario) })}
          subtitle={t('El FOB sale antes de que llegue la mercancía; arancel y flete, al llegar.')}
          filename="pronostico-efectivo"
          csv={(sum?.cash_by_month ?? []).map((m) => ({ Mes: m.month, Monto: m.amount }))}
        >
          {cashData.length === 0 ? (
            <EmptyChart>{report.loading ? t('Cargando…') : t('No hay compras que pagar en este escenario.')}</EmptyChart>
          ) : (
            <ComboChart data={cashData} xKey="label" height={260} series={[{ key: 'amount', label: t('Efectivo'), type: 'bar', color: COLOR.bad, format: money }]} />
          )}
        </ChartCard>
      </div>

      {d && d.rows.length > 0 && <ForecastCharts d={d} scenario={scenario} />}

      <ForecastTracking d={tracking.data} loading={tracking.loading} />
      <ForecastWeekly d={weekly.data} loading={weekly.loading} />
      <ForecastAccuracy d={accuracy.data} loading={accuracy.loading} />

      {d && (
        <Card>
          <CardContent className="grid gap-x-6 gap-y-1 pt-4 text-sm sm:grid-cols-2">
            <div><span className="text-muted-foreground">{t('Inicio de la temporada')}:</span> {d.dates.season_start}</div>
            <div><span className="text-muted-foreground">{t('Debe estar en bodega')}:</span> {d.dates.arrive_by}</div>
            <div><span className="text-muted-foreground">{t('Pagar el FOB')}:</span> {d.dates.pay_fob}</div>
            <div><span className="text-muted-foreground">{t('Crecimiento observado')}:</span> {a ? `${a.growth.years.join(' → ')}: ${pct1(a.growth.observed)}` : '—'}</div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>SKU</TableHead>
                {years.map((y) => (
                  <TableHead key={y} className="text-right">{y}</TableHead>
                ))}
                <TableHead className="text-right">{t('TikTok temporada anterior')}</TableHead>
                <TableHead className="text-right">{t('Disponible')}</TableHead>
                <TableHead className="text-right">{t('Demanda')}</TableHead>
                <TableHead className="text-right">{t('Comprar')}</TableHead>
                <TableHead className="text-right">{t('Costo unitario')}</TableHead>
                <TableHead className="text-right">{t('Efectivo')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7 + years.length} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.sku}>
                  <TableCell>
                    <div className="font-mono text-xs">{r.sku}</div>
                    {r.name && <div className="text-muted-foreground max-w-56 truncate text-xs" title={r.name}>{r.name}</div>}
                  </TableCell>
                  {years.map((y) => (
                    <TableCell key={y} className="text-right tabular-nums">{r.history[y] ? count(r.history[y]) : '—'}</TableCell>
                  ))}
                  <TableCell className="text-right tabular-nums">{r.new_channel_units ? count(r.new_channel_units) : '—'}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.available)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.demand[scenario])}</TableCell>
                  <TableCell className="text-right font-semibold tabular-nums">{count(r.buy[scenario])}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">
                    {r.no_cost ? <span className="text-amber-700 dark:text-amber-300">{t('Sin costo')}</span> : money(r.unit_cost)}
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{r.no_cost ? '—' : money(r.cash[scenario])}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {d && d.totals.no_cost_skus > 0 && (
        <Hint>{t('{{count}} SKU a comprar no tienen costo cargado: el efectivo no los incluye.', { count: d.totals.no_cost_skus })}</Hint>
      )}
      {a && (
        <Hint>
          {t('Supuestos: la base de cada SKU son sus unidades del último año con historial; el crecimiento observado se aplica una vez (bajo 0 %, base la mitad con tope 50 %, alto todo con tope 100 %); las unidades de TikTok de la temporada anterior se suman x {{low}} / {{base}} / {{high}}; el colchón es {{pct}} de la demanda. No incluye ventas de enero a septiembre y toma las existencias de hoy como disponibles para la temporada.', {
            low: a.new_channel_factor.low, base: a.new_channel_factor.base, high: a.new_channel_factor.high, pct: pct1(a.safety_pct),
          })}
          {a.new_channel_partial && ' ' + t('La temporada anterior de TikTok aún no termina: sus unidades son parciales.')}
        </Hint>
      )}
    </div>
  )
}
