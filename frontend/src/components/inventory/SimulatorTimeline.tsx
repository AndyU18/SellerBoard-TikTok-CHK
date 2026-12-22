// Línea de tiempo de inventario por SKU, del laboratorio del simulador: día a día cuándo entra stock, cuánto queda,
// cuándo se agota y cuánto se pierde por quiebre. Importado por SimulatorLab. API: POST /api/inventory-simulator/timeline
// (backend: inventory_simulator_timeline.py). Solo calcula: no guarda nada.
import { useMemo, useState } from 'react'
import { Loader2, Play, Plus, Trash2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { axisPct, ChartCard, COLOR } from '@/components/charts/kit'
import { addDays, stagedWarning, type RestockRow } from '@/components/inventory/SimulatorSupply'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { ALL_CHANNELS, inventorySimulator, MAX_RESTOCKS, type SimulateBody, type TimelineResponse, type TimelineRow } from '@/lib/inventorySimulator'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const day = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—'
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))
const toInt = (s: string) => Math.max(0, Math.round(Number(s) || 0))

/** Días que se muestran por defecto en la tabla: cuando llega stock o hay riesgo real de quiebre. */
const notable = (r: TimelineRow) => r.arrivals > 0 || r.p_out >= 0.05 || r.lost_mean >= 0.5

export function InventoryTimeline({ body }: { body: SimulateBody | null }) {
  const [rows, setRows] = useState<RestockRow[]>([])
  const [delay, setDelay] = useState('')
  const [initialDelay, setInitialDelay] = useState('')
  const [run, setRun] = useState<{ data: TimelineResponse | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })
  const [allDays, setAllDays] = useState(false)
  const set = (i: number, patch: Partial<RestockRow>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  const go = async () => {
    if (!body) return
    const restocks = rows.map((r) => ({ day: r.day, units: Math.round(Number(r.units)) }))
    if (restocks.some((r) => !r.day || !(r.units >= 1))) {
      setRun({ data: null, loading: false, error: t('Cada reposición necesita fecha y unidades (al menos 1).') })
      return
    }
    setRun({ data: null, loading: true, error: null })
    try {
      setRun({ data: await inventorySimulator.timeline({ ...body, restocks, delay_days: toInt(delay), initial_delay_days: toInt(initialDelay) }), loading: false, error: null })
    } catch (e) {
      setRun({ data: null, loading: false, error: message(e) })
    }
  }

  const d = run.data
  const s = d?.summary
  const chart = useMemo(
    () =>
      d
        ? d.rows.map((r) => ({
            label: shortDay(r.date),
            p10: Math.round(r.inv_p10),
            p50: Math.round(r.inv_p50),
            p90: Math.round(r.inv_p90),
            arrivals: r.arrivals,
            lost: Number(r.lost_mean.toFixed(1)),
            p_out: Number(r.p_out.toFixed(3)),
          }))
        : [],
    [d],
  )
  const shown = d ? (allDays ? d.rows : d.rows.filter(notable)) : []
  const firstOut = s?.first_stockout

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <p className="text-muted-foreground text-xs">
            {t('Día a día de la temporada con el plan que armaste: cuándo llega cada lote, cuánto inventario queda al cerrar cada día (con su rango), qué probabilidad hay de que falte producto y cuánta venta se pierde por eso. Sin reposiciones muestra solo el lote inicial.')}
          </p>
          {body?.sku === ALL_CHANNELS && <Callout tone="info">{t('Con toda la marca, las reposiciones se reparten igual que el lote entre los canales.')}</Callout>}
          <div className="space-y-2">
            {rows.map((r, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2 sm:max-w-md">
                <label className="block space-y-1">
                  <Label>{t('Llega el')}</Label>
                  <Input type="date" value={r.day} onChange={(e) => set(i, { day: e.target.value })} />
                </label>
                <label className="block space-y-1">
                  <Label>{t('Unidades')}</Label>
                  <Input inputMode="numeric" value={r.units} onChange={(e) => set(i, { units: e.target.value })} />
                </label>
                <Button variant="outline" size="icon" aria-label={t('Quitar reposición')} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:max-w-md">
            <label className="block space-y-1">
              <Label>{t('Retraso del lote inicial (días)')}</Label>
              <Input inputMode="numeric" value={initialDelay} placeholder="0" onChange={(e) => setInitialDelay(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Retraso de cada reposición (días)')}</Label>
              <Input inputMode="numeric" value={delay} placeholder="0" onChange={(e) => setDelay(e.target.value)} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" disabled={rows.length >= MAX_RESTOCKS} onClick={() => setRows((rs) => [...rs, { day: addDays(rs.at(-1)?.day ?? body?.start, 30), units: '' }])}>
              <Plus className="mr-2 size-4" />
              {t('Agregar reposición')}
            </Button>
            <Button disabled={!body || run.loading} onClick={go}>
              {run.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <Play className="mr-2 size-4" />}
              {run.loading ? t('Calculando…') : t('Ver día a día')}
            </Button>
          </div>
          <ErrorAlert message={run.error} />
        </CardContent>
      </Card>

      {d && s && (
        <>
          {d.warnings.map((w, i) => (
            <Callout key={i}>{stagedWarning(w)}</Callout>
          ))}
          {s.p_stockout < 0.01 ? (
            <Callout tone="info">{t('Con este plan casi nunca falta producto en la temporada.')}</Callout>
          ) : (
            <Callout tone={s.p_stockout >= 0.5 ? 'danger' : 'warning'}>
              {t('Hay {{p}} de probabilidad de quedarte sin stock en algún día; en promedio faltan {{n}} días y se pierden {{units}} unidades ({{money}} de venta neta).', {
                p: pct0(s.p_stockout),
                n: s.days_out.mean.toFixed(1),
                units: count(Math.round(s.lost_units.mean)),
                money: money(s.lost_revenue.mean),
              })}
            </Callout>
          )}

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi title={t('Probabilidad de quedarte sin stock')} value={pct0(s.p_stockout)} tone={s.p_stockout >= 0.5 ? 'bad' : undefined} hint={t('en algún día de la temporada')} />
            <Kpi
              title={t('Primer faltante típico')}
              value={firstOut ? day(firstOut.p50) : t('Casi nunca')}
              hint={firstOut ? t('rango {{a}} a {{b}}', { a: shortDay(firstOut.p10), b: shortDay(firstOut.p90) }) : undefined}
            />
            <Kpi title={t('Venta perdida por quiebre')} value={money(s.lost_revenue.mean)} tone={s.lost_revenue.mean > 0 ? 'bad' : 'good'} hint={t('{{n}} unidades; mala racha (90 %): {{m}}', { n: count(Math.round(s.lost_units.mean)), m: money(s.lost_revenue.p90) })} />
            <Kpi title={t('Inventario al cierre del plazo')} value={count(Math.round(s.stock_at_deadline))} hint={t('máximo típico {{n}} u.', { n: count(Math.round(s.peak_stock)) })} />
          </div>

          <ChartCard
            title={t('Inventario día a día')}
            subtitle={t('Línea azul: inventario típico al cierre del día, con su rango de 10 % a 90 %. Barras: unidades que llegan ese día (eje derecho).')}
            filename="simulador-linea-de-tiempo"
            csv={d.rows.map((r) => ({
              fecha: r.date,
              llegan: r.arrivals,
              demanda: Number(r.demand.toFixed(2)),
              vendidas: Number(r.sold_mean.toFixed(2)),
              perdidas: Number(r.lost_mean.toFixed(2)),
              venta_perdida: Number(r.lost_revenue_mean.toFixed(2)),
              inv_p10: Math.round(r.inv_p10),
              inv_mediana: Math.round(r.inv_p50),
              inv_p90: Math.round(r.inv_p90),
              prob_quiebre: Number(r.p_out.toFixed(3)),
              precio: Number(r.price.toFixed(2)),
            }))}
          >
            <ComboChart
              data={chart}
              xKey="label"
              height={300}
              leftFormat={(v) => count(v)}
              rightFormat={(v) => count(v)}
              series={[
                { key: 'arrivals', label: t('Llegan'), type: 'bar', axis: 'right', color: COLOR.amber, format: count },
                { key: 'p90', label: t('Inventario alto (90 %)'), type: 'line', color: '#93c5fd', format: count },
                { key: 'p50', label: t('Inventario típico'), type: 'line', color: COLOR.blue, format: count },
                { key: 'p10', label: t('Inventario bajo (10 %)'), type: 'line', color: '#bfdbfe', format: count },
              ]}
            />
          </ChartCard>

          <ChartCard
            title={t('Cuándo y cuánto se pierde')}
            subtitle={t('Barras: unidades que se pierden cada día por falta de stock (promedio). Línea roja: probabilidad de que ese día falte producto (eje derecho).')}
            filename="simulador-quiebre-diario"
          >
            <ComboChart
              data={chart}
              xKey="label"
              height={260}
              leftFormat={(v) => count(v)}
              rightFormat={axisPct}
              series={[
                { key: 'lost', label: t('Unidades perdidas'), type: 'bar', color: COLOR.bad, format: (v) => v.toFixed(1) },
                { key: 'p_out', label: t('Prob. de quiebre'), type: 'line', axis: 'right', color: '#b91c1c', format: (v) => pct0(v) },
              ]}
            />
          </ChartCard>

          <div className="grid gap-4 xl:grid-cols-[1fr_2fr]">
            <Card>
              <CardContent className="space-y-3 overflow-x-auto pt-4">
                <h3 className="text-sm font-semibold">{t('Llegadas de inventario')}</h3>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Llega el')}</TableHead>
                      <TableHead className="text-right">{t('Unidades')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {d.lots.map((l, i) => (
                      <TableRow key={`${l.date}-${i}`}>
                        <TableCell>
                          {day(l.date)}
                          {i === 0 && <span className="text-muted-foreground ml-2 text-xs">{t('lote inicial')}</span>}
                          {l.planned !== l.date && <span className="text-muted-foreground ml-2 text-xs">{t('planeado {{date}}', { date: day(l.planned) })}</span>}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{count(l.units)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="space-y-3 overflow-x-auto pt-4">
                <h3 className="text-sm font-semibold">{t('Ventanas sin stock')}</h3>
                {s.windows.length === 0 ? (
                  <Hint>{t('Ningún tramo de días tiene más de 50 % de probabilidad de quedarse sin stock.')}</Hint>
                ) : (
                  <>
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{t('Desde')}</TableHead>
                          <TableHead>{t('Hasta')}</TableHead>
                          <TableHead className="text-right">{t('Días')}</TableHead>
                          <TableHead className="text-right">{t('Unidades perdidas')}</TableHead>
                          <TableHead className="text-right">{t('Venta perdida')}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {s.windows.map((w) => (
                          <TableRow key={w.start}>
                            <TableCell>{day(w.start)}</TableCell>
                            <TableCell>{day(w.end)}</TableCell>
                            <TableCell className="text-right tabular-nums">{w.days}</TableCell>
                            <TableCell className="text-right tabular-nums">{count(Math.round(w.lost_units))}</TableCell>
                            <TableCell className="text-right tabular-nums text-red-600 dark:text-red-400">{money(w.lost_revenue)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    <Hint>{t('Una ventana es una racha de días seguidos en que lo más probable (50 % o más) es no tener producto.')}</Hint>
                  </>
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardContent className="space-y-3 overflow-x-auto pt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">{t('Detalle por día')}</h3>
                <Button variant="outline" size="sm" onClick={() => setAllDays((v) => !v)}>
                  {allDays ? t('Solo días con llegadas o riesgo') : t('Ver todos los días ({{n}})', { n: d.rows.length })}
                </Button>
              </div>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Día')}</TableHead>
                    <TableHead className="text-right">{t('Llegan')}</TableHead>
                    <TableHead className="text-right">{t('Demanda')}</TableHead>
                    <TableHead className="text-right">{t('Inventario al cierre')}</TableHead>
                    <TableHead className="text-right">{t('Prob. de quiebre')}</TableHead>
                    <TableHead className="text-right">{t('Unidades perdidas')}</TableHead>
                    <TableHead className="text-right">{t('Venta perdida')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((r) => (
                    <TableRow key={r.date} className={r.p_out >= 0.5 ? 'bg-red-50 dark:bg-slate-800' : ''}>
                      <TableCell>{day(r.date)}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.arrivals ? `+${count(r.arrivals)}` : '—'}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.demand.toFixed(1)}</TableCell>
                      <TableCell className="text-right tabular-nums">{`${count(Math.round(r.inv_p50))} (${count(Math.round(r.inv_p10))}–${count(Math.round(r.inv_p90))})`}</TableCell>
                      <TableCell className={`text-right tabular-nums ${r.p_out >= 0.5 ? 'font-semibold text-red-600 dark:text-red-400' : ''}`}>{pct0(r.p_out)}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.lost_mean >= 0.05 ? r.lost_mean.toFixed(1) : '—'}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.lost_revenue_mean >= 0.5 ? money(r.lost_revenue_mean) : '—'}</TableCell>
                    </TableRow>
                  ))}
                  {shown.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={7} className="text-muted-foreground text-center text-sm">
                        {t('Ningún día tiene llegadas ni riesgo de quiebre.')}
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
              {d.configured_events.length > 0 && <Hint>{t('Incluye tus {{n}} eventos propios: sus fechas cambian la demanda de esos días.', { n: d.configured_events.length })}</Hint>}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
