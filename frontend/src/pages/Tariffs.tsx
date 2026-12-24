import { useMemo, useRef, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, pct1 } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { Donut } from '@/components/charts/Donut'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { ChartCard, COLOR, EmptyChart, axisMoney } from '@/components/charts/kit'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { analytics, type LandedImportResult } from '@/lib/analytics'
import { count, money, tone } from '@/lib/format'
import { rangeDays } from '@/lib/periodDays'
import type { AggregateSpec } from '@/lib/timeSeries'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

function ImportCard({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [apply, setApply] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<LandedImportResult | null>(null)

  async function submit() {
    const file = input.current?.files?.[0]
    if (!file) {
      setError(t('Elige primero un archivo .xlsx'))
      return
    }
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(await analytics.importLanded(file, apply))
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('No se pudo importar el archivo'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Cargar landed cost (Excel)')}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-muted-foreground max-w-3xl text-sm">
          {t('Acepta el reporte por contenedor (hoja «{{sheet}}»: precio de fábrica, aranceles y flete por unidad) o una lista plana con las columnas «ITEM» y «{{col}}». Volver a cargar un archivo no duplica nada.', { sheet: 'BY CONTAINER', col: 'LANDED UNIT COST' })}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <input ref={input} type="file" accept=".xlsx,.xls" aria-label={t('Archivo de landed cost')} className="text-sm" />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={apply} onChange={(e) => setApply(e.target.checked)} />
            {t('Actualizar también el costo (COGS) de los productos')}
          </label>
          <Button size="sm" onClick={submit} disabled={busy}>
            {busy ? t('Importando…') : t('Importar')}
          </Button>
        </div>
        {error && (
          <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-3 text-sm text-red-800 dark:text-red-300">
            {error}
          </div>
        )}
        {result && (
          <div role="status" className="rounded-md border border-green-300 dark:border-green-800 bg-green-50 dark:bg-green-950/60 p-3 text-sm text-green-900 dark:text-green-300">
            <strong>{result.kind === 'container_report' ? t('Reporte por contenedor') : t('Lista plana')}:</strong>{' '}
            {t('{{n}} filas leídas', { n: count(result.rows_read) })}
            {result.receipts_inserted != null &&
              t(', {{a}} recepciones nuevas y {{b}} actualizadas', { a: count(result.receipts_inserted), b: count(result.receipts_updated ?? 0) })}
            {result.products_costed != null &&
              t('. {{count}} productos con costo ({{count2}} cambios)', { count: count(result.products_costed), count2: count(result.cost_changes ?? 0) })}
            .
            {(result.skus_without_product ?? 0) > 0 && (
              <span className="text-muted-foreground">
                {t(' {{count}} SKU del archivo no son productos tuyos todavía (no se crearon).', { count: count(result.skus_without_product ?? 0) })}</span>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

type TariffDay = { day: string; goods: number; duties: number; freight: number; duty_rate: number | null; freight_rate: number | null }
// Los porcentajes se recalculan sobre el período agrupado (aranceles / valor de fábrica), no se promedian.
const TARIFF_SPEC: AggregateSpec<TariffDay> = {
  dateKey: 'day',
  sum: ['goods', 'duties', 'freight'],
  derive: (b) => ({
    duty_rate: b.goods > 0 ? +((b.duties / b.goods) * 100).toFixed(2) : null,
    freight_rate: b.goods > 0 ? +((b.freight / b.goods) * 100).toFixed(2) : null,
  }),
}

export function Tariffs() {
  const [extra, setExtra] = useState(0.1)
  const scope = useScope()
  const days = rangeDays(scope.range)
  const [version, setVersion] = useState(0)
  const data = useAsync(() => analytics.tariffs(extra, days), [extra, days, version])
  const sm = data.data?.summary

  const dayRows = useMemo<TariffDay[]>(
    () => (data.data?.by_day ?? []).map((d) => ({ ...d, duty_rate: null, freight_rate: null })),
    [data.data],
  )
  const timeline = usePeriodSeries(dayRows, TARIFF_SPEC)
  const monthly = timeline.data
  const monthlySeries: ComboSeries[] = [
    { key: 'duties', label: t('Aranceles ($)'), type: 'bar', stack: 'c', color: COLOR.bad, format: money },
    { key: 'freight', label: t('Flete ($)'), type: 'bar', stack: 'c', color: COLOR.blue, format: money },
    { key: 'duty_rate', label: t('Aranceles (% de fábrica)'), type: 'line', axis: 'right', color: '#b91c1c', format: (v) => `${v.toFixed(1)}%` },
    { key: 'freight_rate', label: t('Flete (% de fábrica)'), type: 'line', axis: 'right', color: '#1d4ed8', format: (v) => `${v.toFixed(1)}%` },
  ]
  // Costo por unidad de los productos con más ventas: fábrica + arancel + flete (un SKU una sola vez).
  const stacked = useMemo(() => {
    const seen = new Set<string>()
    return (data.data?.rows ?? [])
      .filter((r) => (seen.has(r.sku) ? false : (seen.add(r.sku), true)))
      .sort((a, b) => b.units * b.landed_unit - a.units * a.landed_unit)
      .slice(0, 12)
      .map((r) => ({
        name: (r.product_name ?? r.sku).slice(0, 18),
        sku: r.sku,
        fob: r.fob,
        duty: r.fob * r.duty_rate,
        freight: r.fob * r.freight_rate,
      }))
  }, [data.data])
  const stackedSeries: ComboSeries[] = [
    { key: 'fob', label: t('Producto (fábrica)'), type: 'bar', stack: 'u', color: '#3b82f6', format: money },
    { key: 'duty', label: t('Arancel'), type: 'bar', stack: 'u', color: COLOR.bad, format: money },
    { key: 'freight', label: t('Flete'), type: 'bar', stack: 'u', color: COLOR.amber, format: money },
  ]
  const totals = useMemo(() => {
    const m = data.data?.monthly ?? []
    return {
      goods: m.reduce((a, x) => a + x.goods, 0),
      duties: m.reduce((a, x) => a + x.duties, 0),
      freight: m.reduce((a, x) => a + x.freight, 0),
    }
  }, [data.data])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Aranceles y costos de importación')}</h1>
          <p className="text-muted-foreground text-xs">{t('Ventas del período del filtro de arriba: últimos {{days}} días.', { days })}</p>
        </div>
        <div className="flex flex-wrap items-end gap-4">
          <NumberField
            label={t('Simular arancel extra')}
            value={Math.round(extra * 100)}
            min={0}
            max={200}
            suffix={t('puntos')}
            onCommit={(v) => setExtra(v / 100)}
          />
        </div>
      </div>

      <ErrorAlert message={data.error} />
      {data.data && !data.data.has_receipts && (
        <Callout tone="warning">
          <strong>{t('Aún no hay recepciones de contenedores.')}</strong>{' '}
          {t('Carga abajo el reporte de landed cost para ver cuánto pagas de aranceles y flete y simular su efecto.')}
        </Callout>
      )}
      {(sm?.turn_negative ?? 0) > 0 && (
        <Callout tone="danger">
          <strong>
            {t('{{count}} productos pasarían a perder dinero con +{{round}} puntos de arancel.', { count: count(sm?.turn_negative ?? 0), round: Math.round(extra * 100) })}</strong>
        </Callout>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Productos analizados')} value={count(sm?.skus ?? 0)} hint={t('con costo de contenedor y ventas')} />
        <Kpi
          title={t('Utilidad hoy')}
          value={money(sm?.profit_now ?? 0)}
          hint={t('ventas de los últimos {{days}} días', { days })}
          className={tone(sm?.profit_now)}
        />
        <Kpi
          title={t('Con +{{round}} puntos', { round: Math.round(extra * 100) })}
          value={money(sm?.profit_new ?? 0)}
          hint={t('mismas unidades, mismo precio')}
          className={tone(sm?.profit_new)}
        />
        <Kpi
          title={t('Cambio')}
          value={money(sm?.profit_change ?? 0)}
          hint={t('lo que costaría el arancel extra')}
          className={(sm?.profit_change ?? 0) < 0 ? 'text-red-600 dark:text-red-400' : ''}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Costo por unidad de los productos principales')}
          subtitle={t('Producto + arancel + flete por unidad (último contenedor recibido). Apaga componentes con la leyenda.')}
          filename="costo-por-producto"
          csv={stacked.map((r) => ({ producto: r.name, sku: r.sku, fabrica: r.fob, arancel: r.duty, flete: r.freight }))}
        >
          {data.loading && !data.data ? (
            <EmptyChart>{t('Cargando…')}</EmptyChart>
          ) : (
            <ComboChart data={stacked} xKey="name" series={stackedSeries} leftFormat={axisMoney} height={300} />
          )}
        </ChartCard>
        <ChartCard
          title={t('Composición del costo total importado')}
          subtitle={t('Mercancía, aranceles y flete de todos los contenedores cargados.')}
          filename="composicion-costo-importado"
          csv={[
            { componente: t('Mercancía (fábrica)'), monto: totals.goods },
            { componente: t('Aranceles'), monto: totals.duties },
            { componente: t('Flete'), monto: totals.freight },
          ]}
        >
          {data.loading && !data.data ? (
            <EmptyChart>{t('Cargando…')}</EmptyChart>
          ) : (
            <Donut
              centerLabel={t('costo total')}
              format={money}
              slices={[
                { id: 'goods', label: t('Mercancía (fábrica)'), value: totals.goods },
                { id: 'duties', label: t('Aranceles'), value: totals.duties },
                { id: 'freight', label: t('Flete'), value: totals.freight },
              ]}
            />
          )}
        </ChartCard>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t('Efecto por producto')}</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead className="text-right">{t('Unid.')}</TableHead>
                <TableHead className="text-right">{t('Fábrica')}</TableHead>
                <TableHead className="text-right">{t('Arancel')}</TableHead>
                <TableHead className="text-right">{t('Costo puesto')}</TableHead>
                <TableHead className="text-right">{t('+ por unidad')}</TableHead>
                <TableHead className="text-right">{t('Margen hoy → nuevo')}</TableHead>
                <TableHead className="text-right">{t('Subir precio')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(data.data?.rows.length ?? 0) === 0 && (
                <TableRow>
                  <TableCell colSpan={8} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('Ningún producto vendido tiene costo de contenedor todavía.')}
                  </TableCell>
                </TableRow>
              )}
              {(data.data?.rows ?? []).map((r) => (
                <TableRow key={`${r.channel}-${r.sku}`}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground flex items-center gap-2 text-xs">
                        {r.sku} <ChannelBadge channel={r.channel} />
                      </span>
                    </div>
                  </TableCell>
                  <TableCell className="text-right">{count(r.units)}</TableCell>
                  <TableCell className="text-right">{money(r.fob)}</TableCell>
                  <TableCell className="text-right">{pct1(r.duty_rate)}</TableCell>
                  <TableCell className="text-right">{money(r.landed_unit)}</TableCell>
                  <TableCell className="text-right">{money(r.delta_unit)}</TableCell>
                  <TableCell className="text-right">
                    <span className={tone(r.margin_now)}>{pct1(r.margin_now)}</span> →{' '}
                    <span className={tone(r.margin_new)}>{pct1(r.margin_new)}</span>{' '}
                    {r.turns_negative && <Pill label={t('pierde')} className={PILL.red} />}
                  </TableCell>
                  <TableCell className="text-right">
                    {r.price_increase == null ? '—' : `+${money(r.price_increase)}`}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Aranceles y flete en el tiempo')}
          subtitle={t('Barras: dólares pagados (eje izquierdo). Líneas: porcentaje del valor de fábrica (eje derecho).')}
          filename="aranceles-flete-en-el-tiempo"
          actions={timeline.controls}
          csv={monthly.map((m) => ({ periodo: timeline.titleFormat(m.day), aranceles: m.duties, flete: m.freight, aranceles_pct: m.duty_rate, flete_pct: m.freight_rate }))}
        >
          {data.loading && !data.data ? (
            <EmptyChart>{t('Cargando…')}</EmptyChart>
          ) : (
            <ComboChart data={monthly} xKey="day" xFormat={timeline.xFormat} titleFormat={timeline.titleFormat} series={monthlySeries} leftFormat={axisMoney} rightFormat={(v) => `${v}%`} height={300} />
          )}
        </ChartCard>
        <Card>
          <CardHeader>
            <CardTitle>{t('Contenedores por mes')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Mes')}</TableHead>
                  <TableHead className="text-right">{t('Contenedores')}</TableHead>
                  <TableHead className="text-right">{t('Mercancía')}</TableHead>
                  <TableHead className="text-right">{t('Aranceles')}</TableHead>
                  <TableHead className="text-right">{t('Flete')}</TableHead>
                  <TableHead className="text-right">{t('Recargo total')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {[...(data.data?.monthly ?? [])].reverse().map((m) => (
                  <TableRow key={m.month}>
                    <TableCell>{m.month}</TableCell>
                    <TableCell className="text-right">{count(m.containers)}</TableCell>
                    <TableCell className="text-right">{money(m.goods)}</TableCell>
                    <TableCell className="text-right">{money(m.duties)}</TableCell>
                    <TableCell className="text-right">{money(m.freight)}</TableCell>
                    <TableCell className="text-right">{pct1(m.landed_rate)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      <ImportCard onDone={() => setVersion((v) => v + 1)} />

      <Hint>
        {t('El arancel extra se calcula sobre el valor de fábrica (FOB) por unidad, igual que el porcentaje de aranceles del reporte, y se resta de la utilidad de las unidades vendidas en la ventana. “Subir precio” es lo que habría que sumar al precio cobrado para conservar la utilidad por unidad, descontando comisión y reembolsos. El costo de producto que usa el resto de la aplicación sale de estas mismas recepciones (cada contenedor rige desde su fecha de llegada).')}
      </Hint>
    </div>
  )
}
