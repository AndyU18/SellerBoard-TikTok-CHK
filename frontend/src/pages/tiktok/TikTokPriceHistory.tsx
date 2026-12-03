import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Segmented } from '@/components/analytics/ui'
import { ChartCard, type CsvRow } from '@/components/charts/kit'
import { useCompareParams } from '@/components/scope/useCompareParams'
import {
  ChangesTable,
  DiscountDepth,
  PriceHeat,
  PriceLevels,
  PriceTimeline,
  PriceUnitsScatter,
  type TimelineShow,
} from '@/components/tiktok/price/PriceCharts'
import { Input } from '@/components/ui/input'
import { SELECT } from '@/lib/adsFormat'
import { count, money, percent } from '@/lib/format'
import type { GranularityChoice } from '@/lib/insights'
import { priceHistory, type PriceBasis, type PriceHistory, type PromoFilter } from '@/lib/priceHistory'
import { useAsync } from '@/lib/useAsync'
import { msg, t } from '@/i18n'

const GRANULARITY_OPTIONS: { value: GranularityChoice; label: string }[] = [
  { value: 'auto', label: msg('Auto') },
  { value: 'day', label: 'D' },
  { value: 'week', label: 'S' },
  { value: 'month', label: 'M' },
]
const STEPS = [0, 0.5, 1, 2, 5, 10]
const THRESHOLDS = [0.01, 0.03, 0.05, 0.1]

const SHOW_LABELS: { key: keyof TimelineShow; label: string }[] = [
  { key: 'avg', label: msg('Precio pagado') },
  { key: 'list', label: msg('Precio de lista') },
  { key: 'band', label: msg('Rango mín–máx') },
  { key: 'units', label: msg('Unidades') },
  { key: 'changes', label: msg('Cambios de precio') },
  { key: 'rolling', label: msg('Media móvil') },
]

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 dark:bg-slate-900">
      <div className="text-muted-foreground text-xs">{label}</div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
    </div>
  )
}

/** Cuánto pesan las promociones en lo que se está viendo y qué precio es, para no leer la gráfica a ciegas. */
function PromoNote({ d }: { d: PriceHistory }) {
  const p = d.promo
  const total = p.units_before_filter
  if (total === 0) return null
  const platform = p.platform_promo_units
  const seller = p.seller_promo_units
  return (
    <div className="rounded-md border bg-slate-50 p-3 text-sm dark:bg-slate-800" role="note">
      <strong>{d.basis === 'own' ? t('Tu precio') : t('Precio registrado')}:</strong>{' '}
      {d.basis === 'own'
        ? t('lo registrado más el descuento de TikTok, es decir, el precio de lista menos tus propios descuentos. Los cupones y campañas de TikTok no lo mueven.')
        : t('ya neto de todos los descuentos, incluidos los cupones y campañas de TikTok, que tú no decides.')}{' '}
      {t('De las {{total}} unidades, {{platform}} ({{platformPct}}) llevaron descuento de TikTok y {{seller}} ({{sellerPct}}) descuento tuyo.', {
        total: count(total),
        platform: count(platform),
        platformPct: percent(platform / total),
        seller: count(seller),
        sellerPct: percent(seller / total),
      })}
      {p.excluded_units > 0 && (
        <>
          {' '}
          <strong>{t('Se dejaron fuera {{n}} por el filtro de promociones.', { n: count(p.excluded_units) })}</strong>
        </>
      )}
      {p.tax_rate != null && ` ${t('El impuesto fue de {{rate}} sobre el subtotal y no está incluido en ningún precio.', { rate: percent(p.tax_rate) })}`}
    </div>
  )
}

/** Lecturas en palabras de lo que dicen los datos (solo hechos, sin atribuir causas). */
function readings(d: PriceHistory): string[] {
  const s = d.stats
  const out: string[] = []
  if (s.highest_day && s.lowest_day && s.best_day) {
    out.push(
      t('El día de precio medio más alto fue el {{high}} ({{highPrice}}, {{units}} unid.) y el más bajo el {{low}} ({{lowPrice}}).', {
        high: s.highest_day.day,
        highPrice: money(s.highest_day.avg_price),
        units: count(s.highest_day.units),
        low: s.lowest_day.day,
        lowPrice: money(s.lowest_day.avg_price),
      }),
    )
    out.push(t('El día con más unidades fue el {{day}}: {{units}} a un precio medio de {{price}}.', { day: s.best_day.day, units: count(s.best_day.units), price: money(s.best_day.avg_price) }))
  }
  const bestRate = d.levels.rows.find((r) => r.low === d.levels.best.units_per_day)
  if (bestRate) {
    out.push(
      t('El nivel con más unidades por día fue {{from}}–{{to}}: {{rate}} por día en {{days}} día(s) con ventas.', { from: money(bestRate.low), to: money(bestRate.high), rate: bestRate.units_per_day.toFixed(1), days: bestRate.days }),
    )
  }
  const last = d.changes[d.changes.length - 1]
  if (last) {
    out.push(
      t('El último cambio de precio fue el {{date}}: de {{from}} a {{to}} ({{pct}}).', {
        date: last.date,
        from: money(last.from_price),
        to: money(last.to_price),
        pct: `${last.change_pct > 0 ? '+' : ''}${(last.change_pct * 100).toFixed(1)}%`,
      }),
    )
  }
  return out
}

/**
 * Historial de precios de un producto de TikTok Shop: a cuánto se vendió, cuándo, cuántas unidades y qué cambió.
 * Sale de todas las órdenes reales (liquidadas o no; sin canceladas, sin pagar ni muestras). Usa el período y la tienda
 * de la barra superior; el producto, la granularidad, el tamaño de los niveles de precio y la sensibilidad de los
 * cambios se eligen aquí. Arrastra sobre la línea de tiempo para acercar un rango.
 */
export function TikTokPriceHistory() {
  const { params } = useCompareParams()
  const [zoom, setZoom] = useState<{ start: string; end: string } | null>(null)
  const [search, setSearch] = useState('')
  const [chosen, setChosen] = useState('')
  const [granularity, setGranularity] = useState<GranularityChoice>('auto')
  const [step, setStep] = useState(0)
  const [threshold, setThreshold] = useState(0.03)
  // Por defecto el precio que tú decides (antes del cupón de TikTok): es el que sirve para coordinar precios.
  const [basis, setBasis] = useState<PriceBasis>('own')
  const [promo, setPromo] = useState<PromoFilter>('all')
  const [show, setShow] = useState<TimelineShow>({ avg: true, list: true, band: true, units: true, changes: true, rolling: false })

  // El acercamiento solo vale dentro del período con el que se hizo: si la barra cambia de período, vuelve el original.
  const zoomValid = zoom != null && zoom.start >= params.start && zoom.end <= params.end
  const start = zoomValid ? zoom.start : params.start
  const end = zoomValid ? zoom.end : params.end

  const skus = useAsync(() => priceHistory.skus(params.start, params.end, params.account), [params.start, params.end, params.account])
  const list = useMemo(() => skus.data ?? [], [skus.data])
  const visible = useMemo(() => {
    const term = search.trim().toLowerCase()
    return term ? list.filter((s) => s.sku.toLowerCase().includes(term) || (s.name ?? '').toLowerCase().includes(term)) : list
  }, [list, search])
  const sku = list.some((s) => s.sku === chosen) ? chosen : (list[0]?.sku ?? '')

  const data = useAsync(
    () => (sku ? priceHistory.get({ sku, start, end, account: params.account, granularity, step: step || undefined, threshold, basis, promo }) : Promise.resolve(null)),
    [sku, start, end, params.account, granularity, step, threshold, basis, promo],
  )
  const d = data.data
  const picked = list.find((s) => s.sku === sku)
  const productName = picked?.name ?? d?.name
  const csv: CsvRow[] = (d?.series ?? []).map((p) => ({
    periodo: p.period,
    unidades: p.units,
    precio_medio: p.avg_price,
    mediana: p.median_price,
    minimo: p.min_price,
    maximo: p.max_price,
    precio_lista: p.list_price,
    descuento: p.discount_pct,
    ventas: p.revenue,
  }))

  return (
    <div className="space-y-4">
      <Hint>
        {t('A cuánto se vendió cada producto y cuándo, con las unidades de cada fecha. Usa todas las órdenes reales de TikTok Shop (también las aún no liquidadas; sin canceladas, sin pagar ni muestras). Las unidades de $0 (regalos o piezas de paquete) se dejan fuera de los promedios.')}{' '}
        {t('Los precios son antes de impuestos: TikTok registra el impuesto aparte, así que no hay nada que descontar.')}
      </Hint>

      <div className="space-y-3 rounded-lg border bg-white p-3 dark:bg-slate-900">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Buscar producto')}</span>
            <Input className="w-48" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('SKU o nombre')} aria-label={t('Buscar producto')} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Producto')} ({visible.length})</span>
            <select
              className={`${SELECT} max-w-80`}
              aria-label={t('Producto')}
              value={visible.some((s) => s.sku === sku) ? sku : ''}
              onChange={(e) => {
                setChosen(e.target.value)
                setZoom(null)
              }}
            >
              {!visible.some((s) => s.sku === sku) && <option value="">{sku ? t('{{sku}} (fuera de la búsqueda)', { sku }) : t('Sin productos')}</option>}
              {visible.map((s) => (
                <option key={s.sku} value={s.sku}>
                  {s.sku} · {t('{{n}} unid.', { n: count(s.units) })}
                  {s.name ? ` · ${s.name.slice(0, 36)}` : ''}
                </option>
              ))}
            </select>
          </label>
          <div className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Granularidad')}</span>
            <Segmented label={t('Granularidad')} value={granularity} options={GRANULARITY_OPTIONS} onChange={setGranularity} />
          </div>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Precio que se muestra')}</span>
            <select className={SELECT} aria-label={t('Base del precio')} value={basis} onChange={(e) => setBasis(e.target.value as PriceBasis)}>
              <option value="own">{t('Tu precio (antes del cupón de TikTok)')}</option>
              <option value="paid">{t('Registrado (neto de todo descuento)')}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Promociones')}</span>
            <select className={SELECT} aria-label={t('Promociones')} value={promo} onChange={(e) => setPromo(e.target.value as PromoFilter)}>
              <option value="all">{t('Todas las unidades')}</option>
              <option value="no_platform">{t('Sin descuento de TikTok')}</option>
              <option value="none">{t('Sin ningún descuento (precio limpio)')}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Nivel de precio')}</span>
            <select className={SELECT} aria-label={t('Ancho del nivel de precio')} value={step} onChange={(e) => setStep(Number(e.target.value))}>
              {STEPS.map((v) => (
                <option key={v} value={v}>
                  {v === 0 ? t('Automático') : `Cada $${v}`}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Cambio de precio desde')}</span>
            <select className={SELECT} aria-label={t('Sensibilidad de cambios')} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))}>
              {THRESHOLDS.map((v) => (
                <option key={v} value={v}>
                  {(v * 100).toFixed(0)} %
                </option>
              ))}
            </select>
          </label>
        </div>
        <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <legend className="text-muted-foreground mr-2 text-xs">{t('Mostrar en la línea de tiempo')}</legend>
          {SHOW_LABELS.map((o) => (
            <label key={o.key} className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={show[o.key]} onChange={(e) => setShow({ ...show, [o.key]: e.target.checked })} />
              {t(o.label)}
            </label>
          ))}
        </fieldset>
      </div>

      <ErrorAlert message={skus.error ?? data.error} />
      {skus.loading && !skus.data && <p className="text-muted-foreground text-sm">{t('Cargando productos…')}</p>}
      {!skus.loading && !skus.error && list.length === 0 && (
        <Callout tone="info">{t('No hay ventas de TikTok Shop en este período. Cambia el período de la barra de arriba o sincroniza las órdenes.')}</Callout>
      )}

      {d && (
        <>
          <PromoNote d={d} />
          {d.stats.units > 0 && (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Stat label={t('Precio pagado medio')} value={money(d.stats.avg_price)} hint={t('Mediana {{money}}', { money: money(d.stats.median_price) })} />
              <Stat label={t('Rango de precios')} value={`${money(d.stats.min_price)} – ${money(d.stats.max_price)}`} hint={t('Variación típica {{percent}}', { percent: percent(d.stats.volatility) })} />
              <Stat label={t('Descuento medio vs. lista')} value={d.stats.avg_discount_pct == null ? '—' : percent(d.stats.avg_discount_pct)} hint={t('Cupones y promociones')} />
              <Stat
                label={t('Unidades vendidas')}
                value={count(d.stats.units)}
                hint={t('{{money}} en {{count}} días con ventas{{v}}', { money: money(d.stats.revenue), count: count(d.stats.days_with_sales), v: d.stats.free_units ? t(' · {{free_units}} de $0 aparte', { free_units: d.stats.free_units }) : '' })}
              />
            </div>
          )}

          {readings(d).length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {readings(d).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}

          <ChartCard
            title={`${d.sku}${productName ? ` · ${productName}` : ''}`}
            subtitle={t('{{start}} a {{end}} · por {{v}} · arrastra sobre la gráfica para acercar', { start: d.start, end: d.end, v: d.granularity === 'day' ? t('día') : d.granularity === 'week' ? t('semana') : d.granularity === 'month' ? t('mes') : t('trimestre') })}
            csv={csv}
            filename={`precios-${d.sku}`}
            actions={
              zoomValid ? (
                <button type="button" className="rounded border px-2 py-0.5 text-xs hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setZoom(null)}>
                  {t('Quitar zoom')}
                </button>
              ) : undefined
            }
          >
            <PriceTimeline data={d} show={show} onZoom={(s, e) => setZoom({ start: s, end: e })} />
          </ChartCard>

          <div className="grid gap-4 xl:grid-cols-2">
            <ChartCard title={t('¿A qué precio se vendió más?')} subtitle={t('Unidades, ventas o margen por nivel de precio')}>
              <PriceLevels data={d} />
            </ChartCard>
            <ChartCard title={t('Precio contra unidades por día')} subtitle={t('Cada punto es un día; más oscuro = más reciente')}>
              <PriceUnitsScatter data={d} />
            </ChartCard>
            <ChartCard title={t('Profundidad del descuento')} subtitle={t('Cuánto por debajo del precio de lista se vendió')}>
              <DiscountDepth data={d} />
            </ChartCard>
            <ChartCard title={t('Mapa de calor: precio × tiempo')} subtitle={t('Qué niveles de precio se vendieron en cada período')}>
              <PriceHeat data={d} />
            </ChartCard>
          </div>

          <ChartCard title={t('Cambios de precio detectados')} subtitle={t('Movimientos de {{toFixed}} % o más que duraron al menos dos días', { toFixed: (d.threshold * 100).toFixed(0) })}>
            <ChangesTable changes={d.changes} threshold={d.threshold} />
          </ChartCard>
        </>
      )}
    </div>
  )
}
