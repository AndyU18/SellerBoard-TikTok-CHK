// Elasticidad de anuncios: resumen de campañas (gasto, venta y unidades atribuidas, CTR, CPC, conversión, ACOS, ROAS), cuánto
// responden las unidades al gasto (elasticidad entre campañas y saturación), la curva de gasto con su utilidad y retorno
// marginal, y el nivel de gasto que más utilidad deja. Una vista general (todos los canales) y una por canal. Importado por
// App.tsx. API: GET /api/inventory-simulator/ads-elasticity y GET /defaults (backend: inventory_simulator_ads.py). Solo lee.
import { useMemo, useState, type ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { ChartCard, COLOR } from '@/components/charts/kit'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { Kpi, Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { inventorySimulator, type AdsElasticityResponse, type AdsMetrics, type AdsNote, type HistoryGrain } from '@/lib/inventorySimulator'
import { seasonRange, seasonYears } from '@/lib/seasonRange'
import { bucketLabel } from '@/lib/timeSeries'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const ALL = 'ALL'
const TOP_SHORT = 25
const TOP_LONG = 100
const MIN_CAMPAIGNS = 15 // campañas con unidades que pide el servidor para medir la elasticidad

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const pct1 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)} %`)
const pct2 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(2)} %`)
const num = (v: number | null | undefined, d = 2) => (v == null ? '—' : v.toFixed(d))
const cents = (v: number | null | undefined) => (v == null ? '—' : `$${v.toFixed(2)}`)
const tone = (v: number | null) => (v == null ? '' : v > 0 ? 'text-emerald-700 dark:text-emerald-400' : v < 0 ? 'text-red-700 dark:text-red-400' : '')
const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const factorLabel = (f: number) => `${f}×`

function periodLabel(iso: string, grain: string): string {
  if (grain === 'quarter' || grain === 'year') return bucketLabel(iso, grain)
  const d = new Date(`${iso}T00:00:00`)
  return grain === 'month' ? d.toLocaleDateString(dl('es-MX'), { month: 'short', year: '2-digit' }) : d.toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
}
const grainName = (g: string) => (g === 'day' ? t('por día') : g === 'week' ? t('por semana') : g === 'quarter' ? t('por trimestre') : g === 'year' ? t('por año') : t('por mes'))

/** Texto de cada nota que devuelve el servidor (el servidor manda códigos; el texto se arma aquí en el idioma activo). */
function noteText(n: AdsNote): string {
  switch (n) {
    case 'unattributed_channel':
      return t('TikTok Shop no atribuye unidades ni venta a sus anuncios: su gasto cuenta en el resumen, pero no entra en la elasticidad ni en la curva.')
    case 'campaigns_without_product':
      return t('Algunas campañas no están ligadas a un producto (TikTok): no aparecen al elegir un producto.')
    case 'prior_elasticity':
      return t('Hay muy pocas campañas para medir la elasticidad: se usa el valor típico de la marca, no uno medido. La curva es solo una referencia.')
    case 'brand_elasticity':
      return t('Este producto tiene pocas campañas propias: la elasticidad es la medida con todas las campañas de Amazon de la marca.')
    case 'beta_not_saturating':
      return t('La elasticidad medida es de 1 o más: sin saturación, la curva siempre pediría gastar más. Desconfía de ese tramo.')
    case 'no_margin':
      return t('El margen por unidad es cero o negativo: ningún nivel de gasto deja utilidad, y lo menos malo es gastar lo mínimo.')
    case 'cost_missing':
      return t('Falta el costo de parte de las unidades: el margen sale inflado y la utilidad de la curva también.')
    case 'no_units_attributed':
      return t('Las campañas de este período no tienen unidades atribuidas: no hay elasticidad ni curva.')
    case 'no_attribution':
      return t('Este canal no atribuye unidades a sus anuncios: solo se puede ver el gasto, no cuánto vendió.')
  }
}

export function InventoryAds() {
  const [channel, setChannel] = useState<string | null>(null) // null = general
  const [sku, setSku] = useState(ALL)
  const [range, setRange] = useState({ start: '', end: '' }) // vacío = todo el período con campañas
  const [applied, setApplied] = useState({ start: '', end: '' })
  const [grain, setGrain] = useState<HistoryGrain>('auto')
  const [top, setTop] = useState(TOP_SHORT)

  const defs = useAsync(() => inventorySimulator.defaults(ALL, channel ?? undefined), [channel])
  const skus = defs.data?.skus ?? []
  const res = useAsync(() => inventorySimulator.adsElasticity({ start: applied.start || undefined, end: applied.end || undefined, sku, channel, grain, top }), [channel, sku, applied, grain, top])

  const pickChannel = (c: string | null) => {
    setChannel(c)
    setSku(ALL)
  }
  const apply = (r: { start: string; end: string }) => {
    setRange(r)
    setApplied(r)
  }
  const d = res.data

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Elasticidad de anuncios')}</h1>
      <Hint>
        {t('Cuánto suben las unidades cuando sube el gasto en anuncios, qué rinde cada dólar extra y qué nivel de gasto deja más utilidad. Cada canal tiene su propia vista y hay una general que junta todos; pulsa un producto de la tabla para ver solo ese.')}
      </Hint>

      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist">
        <Button role="tab" aria-selected={channel === null} size="sm" variant={channel === null ? 'default' : 'outline'} onClick={() => pickChannel(null)}>
          {t('General')}
        </Button>
        {CHANNELS.map((c) => (
          <Button key={c} role="tab" aria-selected={channel === c} size="sm" variant={channel === c ? 'default' : 'outline'} onClick={() => pickChannel(c)}>
            {channelLabel(c)}
          </Button>
        ))}
      </div>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Período')}</span>
            <Button variant="outline" size="sm" onClick={() => apply({ start: '', end: '' })}>
              {t('Todo el período con campañas')}
            </Button>
            {seasonYears().map((y) => (
              <Button key={y} variant="outline" size="sm" onClick={() => apply(seasonRange(y))}>
                {t('Temporada {{year}}', { year: y })}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <label className="block space-y-1">
              <Label>{t('Desde')}</Label>
              <Input type="date" value={range.start} onChange={(e) => setRange((r) => ({ ...r, start: e.target.value }))} />
            </label>
            <label className="block space-y-1">
              <Label>{t('Hasta')}</Label>
              <Input type="date" value={range.end} onChange={(e) => setRange((r) => ({ ...r, end: e.target.value }))} />
            </label>
            <label className="col-span-2 block space-y-1 sm:col-span-1">
              <Label>{t('Producto')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku} onChange={(e) => setSku(e.target.value)}>
                <option value={ALL}>{t('Todos los productos')}</option>
                {skus.map((s) => (
                  <option key={s.sku} value={s.sku}>
                    {s.sku}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <Label>{t('Nivel')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={grain} onChange={(e) => setGrain(e.target.value as HistoryGrain)}>
                <option value="auto">{t('Automático')}</option>
                <option value="day">{t('Por día')}</option>
                <option value="week">{t('Por semana')}</option>
                <option value="month">{t('Por mes')}</option>
                <option value="quarter">{t('Por trimestre')}</option>
                <option value="year">{t('Por año')}</option>
              </select>
            </label>
            <div className="flex items-end">
              <Button disabled={res.loading} onClick={() => setApplied(range)}>
                {res.loading && <Loader2 className="mr-2 size-4 animate-spin" />}
                {t('Consultar')}
              </Button>
            </div>
          </div>
          <ErrorAlert message={res.error} />
          <ErrorAlert message={defs.error} />
        </CardContent>
      </Card>

      {res.loading && !d && (
        <Card>
          <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
            <Loader2 className="size-4 animate-spin" />
            {t('Calculando…')}
          </CardContent>
        </Card>
      )}
      {d && <Results d={d} top={top} setTop={setTop} setSku={setSku} />}
    </div>
  )
}

function Results({ d, top, setTop, setSku }: { d: AdsElasticityResponse; top: number; setTop: (n: number) => void; setSku: (s: string) => void }) {
  const { totals: tt, range: r, elasticity: e, economics: eco, best, curve } = d
  const general = d.scope.channel === null

  const seriesChart = useMemo(() => d.series.map((x) => ({ label: periodLabel(x.start, r.grain), spend: Math.round(x.spend), sales: Math.round(x.sales), acos: x.acos == null ? null : Number((x.acos * 100).toFixed(1)) })), [d.series, r.grain])
  const curveChart = useMemo(() => curve.map((p) => ({ label: factorLabel(p.factor), profit: Math.round(p.profit), units: Math.round(p.units) })), [curve])

  // Lectura sencilla de la elasticidad: qué pasa con las unidades si el gasto sube 10 %
  const plus10 = e ? Math.exp(e.beta * Math.log(1.1) + e.curvature * Math.log(1.1) ** 2) - 1 : null

  return (
    <>
      <Callout tone="info">
        {t('Del {{a}} al {{b}}, {{grain}}. Las unidades y la venta son las que reporta cada campaña: no se prueba que los anuncios las causaran ni se separan las orgánicas, y la temporada mueve gasto y demanda a la vez. Tómalo como una guía.', { a: day(r.start), b: day(r.end), grain: grainName(r.grain) })}
      </Callout>
      {d.notes.map((n) => (
        <Callout key={n} tone={n === 'no_margin' || n === 'cost_missing' || n === 'beta_not_saturating' ? 'warning' : undefined}>
          {noteText(n)}
        </Callout>
      ))}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <Kpi title={t('Gasto')} value={money(tt.spend)} hint={t('{{n}} campañas', { n: tt.campaigns })} />
        <Kpi title={t('Venta atribuida')} value={money(tt.sales)} hint={t('{{n}} unidades', { n: count(Math.round(tt.units)) })} />
        <Kpi
          title={t('ACOS')}
          value={pct1(tt.acos)}
          hint={eco ? t('equilibrio {{n}}', { n: pct1(eco.breakeven_acos) }) : t('gasto entre venta atribuida')}
          tone={tt.acos != null && eco && eco.breakeven_acos > 0 ? (tt.acos < eco.breakeven_acos ? 'good' : 'bad') : undefined}
        />
        <Kpi title={t('ROAS')} value={tt.roas == null ? '—' : `${num(tt.roas)}×`} hint={t('venta atribuida por cada dólar')} />
        <Kpi title={t('Costo por unidad')} value={cents(tt.cost_per_unit)} hint={eco ? t('margen por unidad {{n}}', { n: cents(eco.unit_margin) }) : t('gasto entre unidades atribuidas')} />
        <Kpi title={t('Clics')} value={count(Math.round(tt.clicks))} hint={t('CTR {{a}} · CPC {{b}} · conversión {{c}}', { a: pct2(tt.ctr), b: cents(tt.cpc), c: pct1(tt.conversion) })} />
      </div>

      {e && (
        <Card>
          <CardContent className="space-y-3 pt-4">
            <h3 className="text-sm font-semibold">{t('Elasticidad del gasto')}</h3>
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Kpi title={t('Elasticidad')} value={num(e.beta, 2)} hint={e.source === 'campaigns' ? t('medida entre {{n}} campañas', { n: e.n }) : t('valor típico, no medido')} />
              <Kpi title={t('Si el gasto sube 10 %')} value={plus10 == null ? '—' : `${plus10 > 0 ? '+' : ''}${(plus10 * 100).toFixed(1)} %`} hint={t('en unidades atribuidas')} tone={plus10 != null && plus10 > 0 ? 'good' : undefined} />
              <Kpi title={t('Intervalo (95 %)')} value={e.ci ? `${num(e.ci[0])} a ${num(e.ci[1])}` : '—'} hint={e.t == null ? undefined : t('t = {{n}}', { n: num(e.t, 1) })} />
              <Kpi title={t('Ajuste')} value={e.r2 == null ? '—' : pct0(e.r2)} hint={e.curvature_source === 'campaigns' ? t('saturación medida ({{n}})', { n: num(e.curvature, 3) }) : t('saturación típica ({{n}})', { n: num(e.curvature, 3) })} />
            </div>
            <p className="text-muted-foreground text-xs">
              {d.fit_scope === 'selection' && t('Se midió con las campañas de esta vista.')}
              {d.fit_scope === 'brand' && t('Se midió con las {{n}} campañas de Amazon de la marca; este producto solo tiene {{m}}.', { n: e.n, m: e.own_n ?? 0 })}
              {d.fit_scope === 'prior' && t('No hubo campañas suficientes para medirla (se piden {{n}} con unidades).', { n: MIN_CAMPAIGNS })}{' '}
              {t('Una elasticidad de 0.6 quiere decir que duplicar el gasto sube las unidades alrededor de 50 %, no 100 %.')}
            </p>
          </CardContent>
        </Card>
      )}

      {curve.length > 0 && eco && best && (
        <>
          <Callout tone={best.at_edge ? 'warning' : 'info'}>
            {best.factor === 1
              ? t('El gasto actual ya es el que más utilidad deja entre los niveles probados: {{n}} después de anuncios.', { n: money(best.profit) })
              : t('El nivel que más utilidad deja es {{f}} el gasto actual: {{a}} contra {{b}} hoy, después de anuncios.', { f: factorLabel(best.factor), a: money(best.profit), b: money(best.current_profit) })}{' '}
            {best.at_edge && t('Queda en el borde de lo probado (de 0.25× a 3×): la curva no alcanza para saber dónde está el punto exacto.')}
          </Callout>

          <ChartCard
            title={t('Utilidad según el gasto')}
            subtitle={t('Utilidad después de anuncios (barras) y unidades atribuidas (línea) a cada nivel de gasto, con 1× el gasto actual.')}
            filename="anuncios-curva"
            csv={curve.map((p) => ({ nivel: factorLabel(p.factor), gasto: Math.round(p.spend), unidades: Math.round(p.units), venta: Math.round(p.sales), utilidad: Math.round(p.profit), acos: p.acos == null ? '' : Number(p.acos.toFixed(3)), retorno_marginal: p.marginal == null ? '' : Number(p.marginal.toFixed(3)) }))}
          >
            <ComboChart
              data={curveChart}
              xKey="label"
              height={280}
              rightFormat={(v) => count(v)}
              series={[
                { key: 'profit', label: t('Utilidad'), type: 'bar', color: COLOR.good, format: money },
                { key: 'units', label: t('Unidades'), type: 'line', axis: 'right', color: COLOR.blue, format: count },
              ]}
            />
          </ChartCard>

          <Card>
            <CardContent className="space-y-3 overflow-x-auto pt-4">
              <h3 className="text-sm font-semibold">{t('Qué pasa a otros niveles de gasto')}</h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Nivel')}</TableHead>
                    <TableHead className="text-right">{t('Gasto')}</TableHead>
                    <TableHead className="text-right">{t('Unidades')}</TableHead>
                    <TableHead className="text-right">{t('Venta')}</TableHead>
                    <TableHead className="text-right">{t('ACOS')}</TableHead>
                    <TableHead className="text-right">{t('Utilidad')}</TableHead>
                    <TableHead className="text-right">{t('Retorno del dólar extra')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {curve.map((p) => (
                    <TableRow key={p.factor} className={p.factor === best.factor ? 'bg-emerald-50 dark:bg-emerald-950/30' : undefined}>
                      <TableCell className="font-medium">
                        {factorLabel(p.factor)}
                        {p.factor === 1 && <span className="text-muted-foreground ml-1 text-[11px]">{t('actual')}</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{money(p.spend)}</TableCell>
                      <TableCell className="text-right tabular-nums">{count(Math.round(p.units))}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(p.sales)}</TableCell>
                      <TableCell className="text-right tabular-nums">{pct1(p.acos)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${tone(p.profit)}`}>{money(p.profit)}</TableCell>
                      <TableCell className={`text-right tabular-nums ${tone(p.marginal)}`}>{p.marginal == null ? '—' : `${p.marginal > 0 ? '+' : '-'}${cents(Math.abs(p.marginal))}`}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <p className="text-muted-foreground text-[11px]">
                {t('El retorno del dólar extra es la utilidad que deja cada dólar adicional frente al nivel anterior: arriba de $0 conviene subir el gasto, abajo no. Precio {{p}}, comisiones {{f}}, reembolsos {{r}}, costo {{c}} por unidad.', { p: cents(eco.price), f: pct0(eco.fee_rate), r: pct1(eco.refund_rate), c: cents(eco.unit_cost) })}
              </p>
            </CardContent>
          </Card>
        </>
      )}

      <ChartCard
        title={t('Gasto, venta y ACOS')}
        subtitle={t('Gasto (barras) y venta atribuida (línea) de cada período, con el ACOS en %. Cada campaña se reparte entre sus días.')}
        filename="anuncios-serie"
        csv={d.series.map((x) => ({ periodo: x.start, gasto: Math.round(x.spend), venta_atribuida: Math.round(x.sales), unidades: Math.round(x.units), acos: x.acos == null ? '' : Number(x.acos.toFixed(3)) }))}
      >
        <ComboChart
          data={seriesChart}
          xKey="label"
          height={280}
          rightFormat={(v) => `${v} %`}
          series={[
            { key: 'spend', label: t('Gasto'), type: 'bar', color: COLOR.amber, format: money },
            { key: 'sales', label: t('Venta atribuida'), type: 'line', color: COLOR.blue, format: money },
            { key: 'acos', label: t('ACOS'), type: 'line', axis: 'right', color: '#b91c1c', format: (v) => `${v} %` },
          ]}
        />
      </ChartCard>

      {general && d.channels.length > 0 && <MetricsTable title={t('Canales')} first={t('Canal')} rows={d.channels.map((c) => ({ key: c.channel, label: channelLabel(c.channel), m: c }))} />}
      {d.products.length > 0 && (
        <MetricsTable
          title={t('Productos')}
          first={t('Producto')}
          rows={d.products.map((p) => ({ key: p.sku, label: p.sku, m: p }))}
          onPick={d.scope.sku === ALL ? setSku : undefined}
          footer={
            d.products_total > TOP_SHORT ? (
              <Button size="sm" variant="outline" onClick={() => setTop(top === TOP_SHORT ? TOP_LONG : TOP_SHORT)}>
                {top === TOP_SHORT ? t('Ver hasta {{n}}', { n: TOP_LONG }) : t('Ver menos')}
              </Button>
            ) : undefined
          }
        />
      )}
    </>
  )
}

function MetricsTable({ title, first, rows, onPick, footer }: { title: string; first: string; rows: { key: string; label: string; m: AdsMetrics }[]; onPick?: (k: string) => void; footer?: ReactNode }) {
  return (
    <Card>
      <CardContent className="space-y-3 overflow-x-auto pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{title}</h3>
          {footer}
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{first}</TableHead>
              <TableHead className="text-right">{t('Gasto')}</TableHead>
              <TableHead className="text-right">{t('Venta atribuida')}</TableHead>
              <TableHead className="text-right">{t('Unidades')}</TableHead>
              <TableHead className="text-right">{t('ACOS')}</TableHead>
              <TableHead className="text-right">{t('ROAS')}</TableHead>
              <TableHead className="text-right">{t('Costo por unidad')}</TableHead>
              <TableHead className="text-right">{t('CTR')}</TableHead>
              <TableHead className="text-right">{t('CPC')}</TableHead>
              <TableHead className="text-right">{t('Conversión')}</TableHead>
              <TableHead className="text-right">{t('Campañas')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(({ key, label, m }) => (
              <TableRow key={key} className={onPick ? 'cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-900/50' : undefined} onClick={onPick ? () => onPick(key) : undefined}>
                <TableCell className="font-medium">{label}</TableCell>
                <TableCell className="text-right tabular-nums">{money(m.spend)}</TableCell>
                <TableCell className="text-right tabular-nums">{money(m.sales)}</TableCell>
                <TableCell className="text-right tabular-nums">{count(Math.round(m.units))}</TableCell>
                <TableCell className="text-right tabular-nums">{pct1(m.acos)}</TableCell>
                <TableCell className="text-right tabular-nums">{m.roas == null ? '—' : `${num(m.roas)}×`}</TableCell>
                <TableCell className="text-right tabular-nums">{cents(m.cost_per_unit)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct2(m.ctr)}</TableCell>
                <TableCell className="text-right tabular-nums">{cents(m.cpc)}</TableCell>
                <TableCell className="text-right tabular-nums">{pct1(m.conversion)}</TableCell>
                <TableCell className="text-right tabular-nums">{m.campaigns}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {onPick && <p className="text-muted-foreground text-[11px]">{t('Pulsa un producto para ver solo sus campañas.')}</p>}
      </CardContent>
    </Card>
  )
}
