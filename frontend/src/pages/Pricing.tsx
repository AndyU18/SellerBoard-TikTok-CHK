import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { PriceAdvicePanel } from '@/components/analytics/PriceAdvicePanel'
import { Callout, ErrorAlert, Hint, Kpi, NumberField, PILL, Pill, Segmented, pct1 } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { HBarChart, type HBarRow } from '@/components/analytics/HBarChart'
import { BubbleChart, type BubblePoint } from '@/components/charts/BubbleChart'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { ChartCard, COLOR, EmptyChart, PALETTE, axisMoney, axisPct } from '@/components/charts/kit'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { CHANNEL_LABEL, CHANNELS } from '@/lib/api'
import { analytics, type FloorStatus } from '@/lib/analytics'
import { count, money, tone } from '@/lib/format'
import { rangeDays } from '@/lib/periodDays'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const STATUS: Record<FloorStatus, { label: string; pill: string }> = {
  loss: { label: t('Pierde dinero'), pill: PILL.red },
  below_target: { label: t('Bajo la meta'), pill: PILL.amber },
  ok: { label: t('En la meta'), pill: PILL.green },
  headroom: { label: t('Margen de sobra'), pill: PILL.blue },
  no_cost: { label: t('Sin costo'), pill: PILL.slate },
  insufficient: { label: t('Pocas ventas'), pill: PILL.slate },
}

export function Pricing() {
  const scope = useScope()
  const [tab, setTab] = useState<'floor' | 'parity' | 'advice'>('floor')
  const days = rangeDays(scope.range)
  const [selected, setSelected] = useState<string | null>(null)
  const [margin, setMargin] = useState(0.15)
  const [status, setStatus] = useState<FloorStatus | 'all'>('all')
  const [search, setSearch] = useState('')

  const sc = useMemo(
    () => ({ channel: scope.channelParam, account: scope.account }),
    [scope.channelParam, scope.account],
  )
  const floor = useAsync(
    () => (tab === 'floor' ? analytics.priceFloor(sc, { days, targetMargin: margin }) : Promise.resolve(null)),
    [tab, sc, days, margin],
  )
  const parity = useAsync(() => (tab === 'parity' ? analytics.parity(days, 0.1) : Promise.resolve(null)), [tab, days])

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (floor.data?.rows ?? []).filter(
      (r) =>
        (status === 'all' || r.status === status) &&
        (!q || `${r.sku} ${r.product_name ?? ''}`.toLowerCase().includes(q)),
    )
  }, [floor.data, status, search])
  const sm = floor.data?.summary

  const bubbles = useMemo<BubblePoint[]>(
    () =>
      (floor.data?.rows ?? [])
        .filter((r) => r.realized_price != null && r.margin != null && r.units > 0)
        .map((r) => ({
          id: `${r.channel}-${r.sku}`,
          label: `${r.product_name ?? r.sku} (${CHANNEL_LABEL[r.channel]})`,
          x: r.realized_price as number,
          y: r.margin as number,
          z: r.units * (r.realized_price as number),
          group: CHANNEL_LABEL[r.channel],
        })),
    [floor.data],
  )
  const gaps = useMemo<HBarRow[]>(
    () =>
      (floor.data?.rows ?? [])
        .filter((r) => r.realized_price != null && r.break_even_price != null)
        .map((r) => ({
          id: `${r.channel}-${r.sku}`,
          label: `${r.product_name ?? r.sku}`.slice(0, 28),
          gap: (r.realized_price as number) - (r.break_even_price as number),
        }))
        .sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap))
        .slice(0, 15),
    [floor.data],
  )
  const picked = (floor.data?.rows ?? []).find((r) => `${r.channel}-${r.sku}` === selected) ?? null
  const parityRows = useMemo(
    () =>
      (parity.data?.rows ?? []).slice(0, 12).map((r) => ({
        name: (r.product_name ?? r.base_sku).slice(0, 18),
        ...Object.fromEntries(r.channels.map((c) => [c.channel, c.realized_price])),
      })),
    [parity.data],
  )
  const parityChannels = CHANNELS.filter((c) => (parity.data?.rows ?? []).some((r) => r.channels.some((x) => x.channel === c)))
  const paritySeries: ComboSeries[] = parityChannels.map((c) => ({
    key: c,
    label: CHANNEL_LABEL[c],
    type: 'bar',
    color: PALETTE[CHANNELS.indexOf(c) % PALETTE.length],
    format: money,
  }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Precios')}</h1>
          <p className="text-muted-foreground text-xs">{t('Período del filtro de arriba: últimos {{days}} días.', { days })}</p>
        </div>
        <div className="flex flex-wrap items-end gap-4">
          {(tab === 'floor' || tab === 'advice') && (
            <NumberField
              label={t('Margen meta')}
              value={Math.round(margin * 100)}
              min={0}
              max={80}
              suffix="%"
              onCommit={(v) => setMargin(v / 100)}
            />
          )}
        </div>
      </div>

      <Segmented
        label={t('Sección')}
        value={tab}
        options={[
          { value: 'floor', label: t('Piso rentable por producto') },
          { value: 'parity', label: t('Paridad entre canales') },
          { value: 'advice', label: t('Recomendaciones') },
        ]}
        onChange={setTab}
      />

      {tab === 'advice' && <PriceAdvicePanel days={days} margin={margin} />}

      {tab === 'floor' && (
        <>
          <ErrorAlert message={floor.error} />
          {(sm?.loss ?? 0) > 0 && (
            <Callout tone="danger">
              <strong>{t('{{count}} productos se venden por debajo de su precio de equilibrio.', { count: count(sm?.loss ?? 0) })}</strong> {t('Cada unidad que venden pierde dinero con las comisiones, el envío y el costo de los últimos {{days}} días.', { days })}
            </Callout>
          )}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <Kpi
              title={t('Pierden dinero')}
              value={count(sm?.loss ?? 0)}
              hint={t('precio cobrado menor al equilibrio')}
              className={(sm?.loss ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''}
            />
            <Kpi
              title={t('Bajo la meta')}
              value={count(sm?.below_target ?? 0)}
              hint={t('ganan menos de {{round}}%', { round: Math.round(margin * 100) })}
            />
            <Kpi title={t('Margen de sobra')} value={count(sm?.headroom ?? 0)} hint={t('pueden bajar precio o subir descuento')} />
            <Kpi
              title={t('Utilidad que dejas de ganar')}
              value={money(sm?.profit_gap_total ?? 0)}
              hint={t('si todos llegaran a la meta, con las unidades vendidas')}
              className={(sm?.profit_gap_total ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
            />
          </div>

          <div className="grid gap-4 xl:grid-cols-2">
            <ChartCard
              title={t('Precio cobrado vs. margen por producto')}
              subtitle={t('Tamaño = ventas, color = canal. La línea marca el margen meta ({{round}} %). Clic en una burbuja para ver el detalle.', { round: Math.round(margin * 100) })}
              filename="precio-vs-margen"
              csv={bubbles.map((b) => ({ producto: b.label, precio_cobrado: b.x, margen: b.y, ventas: b.z }))}
            >
              {floor.loading && !floor.data ? (
                <EmptyChart>{t('Cargando…')}</EmptyChart>
              ) : (
                <BubbleChart
                  points={bubbles}
                  xLabel={t('Precio cobrado')}
                  yLabel={t('Margen')}
                  zLabel={t('Ventas')}
                  xFormat={axisMoney}
                  yFormat={axisPct}
                  zFormat={money}
                  yRef={margin}
                  onPointClick={(p) => setSelected(p.id)}
                />
              )}
            </ChartCard>
            <ChartCard
              title={t('Brecha entre precio cobrado y precio mínimo')}
              subtitle={t('Por unidad: verde = sobra sobre el equilibrio, rojo = se vende por debajo. Clic en una barra para ver el detalle.')}
              filename="brecha-precio-minimo"
              csv={gaps.map((g) => ({ producto: g.label, brecha_por_unidad: g.gap }))}
            >
              {floor.loading && !floor.data ? (
                <EmptyChart>{t('Cargando…')}</EmptyChart>
              ) : (
                <HBarChart
                  rows={gaps}
                  series={[{ key: 'gap', label: t('Precio cobrado − equilibrio') }]}
                  format={money}
                  refLine={0}
                  rowColor={(r) => (Number(r.gap) < 0 ? COLOR.bad : COLOR.good)}
                  selectedId={selected}
                  onRowClick={(r) => setSelected(r.id)}
                />
              )}
            </ChartCard>
          </div>
          {picked && (
            <Card>
              <CardContent className="space-y-2 pt-4 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong>{picked.product_name ?? picked.sku}</strong>
                    <span className="text-muted-foreground text-xs">{picked.sku}</span>
                    <ChannelBadge channel={picked.channel} />
                    <Pill label={STATUS[picked.status].label} className={STATUS[picked.status].pill} />
                  </div>
                  <button type="button" className="text-muted-foreground text-xs underline" onClick={() => setSelected(null)}>
                    {t('Cerrar')}
                  </button>
                </div>
                <div className="grid gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-4">
                  <span>{t('Precio de lista:')} <strong>{money(picked.list_price)}</strong></span>
                  <span>{t('Precio cobrado:')} <strong>{money(picked.realized_price)}</strong></span>
                  <span>{t('Equilibrio:')} <strong>{money(picked.break_even_price)}</strong></span>
                  <span>{t('Precio meta:')} <strong>{money(picked.target_price)}</strong></span>
                  <span>{t('Costo unitario:')} <strong>{money(picked.cogs_unit)}</strong></span>
                  <span>{t('Envío por unidad:')} <strong>{money(picked.shipping_unit)}</strong></span>
                  <span>{t('Comisión:')} <strong>{pct1(picked.fee_rate)}</strong></span>
                  <span>{t('Utilidad por unidad:')} <strong className={tone(picked.unit_profit)}>{money(picked.unit_profit)}</strong></span>
                </div>
              </CardContent>
            </Card>
          )}

          <div className="flex flex-wrap items-end gap-4">
            <Input
              placeholder={t('Buscar por SKU o nombre')}
              aria-label={t('Buscar producto')}
              className="w-64"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Segmented
              label={t('Estado')}
              value={status}
              options={[
                { value: 'all', label: t('Todos') },
                { value: 'loss', label: t('Pierden'), count: sm?.loss },
                { value: 'below_target', label: t('Bajo la meta'), count: sm?.below_target },
                { value: 'ok', label: t('En la meta'), count: sm?.ok },
                { value: 'headroom', label: t('Margen de sobra'), count: sm?.headroom },
              ]}
              onChange={setStatus}
            />
          </div>

          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Producto')}</TableHead>
                    <TableHead className="text-right">{t('Unid.')}</TableHead>
                    <TableHead className="text-right">{t('Precio cobrado')}</TableHead>
                    <TableHead className="text-right">{t('Equilibrio')}</TableHead>
                    <TableHead className="text-right">{t('Precio meta')}</TableHead>
                    <TableHead className="text-right">{t('Lista sugerida')}</TableHead>
                    <TableHead className="text-right">{t('Descuento máx.')}</TableHead>
                    <TableHead className="text-right">{t('Margen')}</TableHead>
                    <TableHead>{t('Estado')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                        {floor.loading ? t('Cargando…') : t('Sin productos con este filtro.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {rows.map((r) => (
                    <TableRow key={`${r.channel}-${r.sku}`}>
                      <TableCell>
                        <div className="flex min-w-56 flex-col">
                          <span className="font-medium">{r.product_name ?? r.sku}</span>
                          <span className="text-muted-foreground flex items-center gap-2 text-xs">
                            {r.sku} <ChannelBadge channel={r.channel} />
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">{count(r.units)}</TableCell>
                      <TableCell className="text-right">{money(r.realized_price)}</TableCell>
                      <TableCell className="text-right">{money(r.break_even_price)}</TableCell>
                      <TableCell className="text-right">{money(r.target_price)}</TableCell>
                      <TableCell className="text-right font-medium">{money(r.suggested_list_price)}</TableCell>
                      <TableCell className={`text-right ${tone(r.max_discount_break_even)}`}>
                        {pct1(r.max_discount_break_even)}
                      </TableCell>
                      <TableCell className={`text-right ${tone(r.margin)}`}>{pct1(r.margin)}</TableCell>
                      <TableCell>
                        <Pill label={STATUS[r.status].label} className={STATUS[r.status].pill} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Hint>{t('Precio cobrado = lo que realmente paga el cliente después de tus promociones. Equilibrio = precio con el que no ganas ni pierdes, con la comisión, los reembolsos, el envío y el costo reales de los últimos {{days}} días. Precio meta = el que deja el margen elegido. Lista sugerida = precio de lista que lo logra manteniendo tu promoción actual. Descuento máximo = cuánto puedes bajar la lista antes de llegar al equilibrio. Sin costo cargado o con menos de 3 unidades no se calcula un veredicto.', { days })}</Hint>
        </>
      )}

      {tab === 'parity' && (
        <>
          <ErrorAlert message={parity.error} />
          <Callout tone="info">
            {t('La paridad compara el mismo producto entre canales (se unen variantes como -1PK), así que ignora el filtro de canal de arriba.')}
          </Callout>
          <div className="grid gap-4 md:grid-cols-2">
            <Kpi title={t('Productos en 2 canales o más')} value={count(parity.data?.summary.products ?? 0)} />
            <Kpi
              title={t('Con brecha de precio (10 % o más)')}
              value={count(parity.data?.summary.with_gap ?? 0)}
              hint={t('mismo producto, precio muy distinto')}
              className={(parity.data?.summary.with_gap ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
            />
          </div>

          <ChartCard
            title={t('Precio cobrado por canal (mismo producto)')}
            subtitle={t('Los 12 productos con mayor brecha. Apaga canales con la leyenda.')}
            filename="paridad-precios"
            csv={(parity.data?.rows ?? []).flatMap((r) =>
              r.channels.map((c) => ({
                producto: r.product_name ?? r.base_sku,
                canal: CHANNEL_LABEL[c.channel],
                precio_cobrado: c.realized_price,
                utilidad_por_unidad: c.unit_profit,
                unidades: c.units,
              })),
            )}
          >
            {parity.loading && !parity.data ? (
              <EmptyChart>{t('Cargando…')}</EmptyChart>
            ) : (
              <ComboChart data={parityRows} xKey="name" series={paritySeries} leftFormat={axisMoney} height={300} />
            )}
          </ChartCard>
          <Card>
            <CardContent className="overflow-x-auto pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t('Producto')}</TableHead>
                    <TableHead>{t('Precio por canal')}</TableHead>
                    <TableHead>{t('Utilidad por unidad')}</TableHead>
                    <TableHead className="text-right">{t('Brecha')}</TableHead>
                    <TableHead>{t('Conviene vender en')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(parity.data?.rows.length ?? 0) === 0 && (
                    <TableRow>
                      <TableCell colSpan={5} className="text-muted-foreground py-10 text-center">
                        {parity.loading ? t('Cargando…') : t('Ningún producto se vende todavía en dos canales.')}
                      </TableCell>
                    </TableRow>
                  )}
                  {(parity.data?.rows ?? []).map((r) => (
                    <TableRow key={r.base_sku}>
                      <TableCell>
                        <div className="flex min-w-48 flex-col">
                          <span className="font-medium">{r.product_name ?? r.base_sku}</span>
                          <span className="text-muted-foreground text-xs">{r.base_sku}</span>
                          {!r.complete_costs && <span className="text-xs text-amber-700 dark:text-amber-300">{t('falta costo en algún canal')}</span>}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col gap-0.5 text-sm">
                          {r.channels.map((c) => (
                            <span key={c.channel}>
                              {CHANNEL_LABEL[c.channel]}: <strong>{money(c.realized_price)}</strong>
                              <span className="text-muted-foreground">{t(' · {{count}} unid.', { count: count(c.units) })}</span>
                            </span>
                          ))}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col gap-0.5 text-sm">
                          {r.channels.map((c) => (
                            <span key={c.channel} className={tone(c.unit_profit)}>
                              {CHANNEL_LABEL[c.channel]}: {money(c.unit_profit)}
                            </span>
                          ))}
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <Pill label={pct1(r.price_gap)} className={r.flag === 'gap' ? PILL.amber : PILL.slate} />
                      </TableCell>
                      <TableCell>{CHANNEL_LABEL[r.best_profit_channel]}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Hint>
            {t('Brecha = diferencia entre el precio más alto y el más bajo que realmente se cobró. “Conviene vender en” es el canal con más utilidad por unidad en este periodo; no considera inventario disponible por canal.')}
          </Hint>
        </>
      )}
    </div>
  )
}
