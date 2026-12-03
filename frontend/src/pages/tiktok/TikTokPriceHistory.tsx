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

const GRANULARITY_OPTIONS: { value: GranularityChoice; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'day', label: 'D' },
  { value: 'week', label: 'S' },
  { value: 'month', label: 'M' },
]
const STEPS = [0, 0.5, 1, 2, 5, 10]
const THRESHOLDS = [0.01, 0.03, 0.05, 0.1]

const SHOW_LABELS: { key: keyof TimelineShow; label: string }[] = [
  { key: 'avg', label: 'Precio pagado' },
  { key: 'list', label: 'Precio de lista' },
  { key: 'band', label: 'Rango mín–máx' },
  { key: 'units', label: 'Unidades' },
  { key: 'changes', label: 'Cambios de precio' },
  { key: 'rolling', label: 'Media móvil' },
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
      <strong>{d.basis === 'own' ? 'Tu precio' : 'Precio registrado'}:</strong>{' '}
      {d.basis === 'own'
        ? 'lo registrado más el descuento de TikTok, es decir, el precio de lista menos tus propios descuentos. Los cupones y campañas de TikTok no lo mueven.'
        : 'ya neto de todos los descuentos, incluidos los cupones y campañas de TikTok, que tú no decides.'}{' '}
      De las {count(total)} unidades, {count(platform)} ({percent(platform / total)}) llevaron descuento de TikTok y {count(seller)} ({percent(seller / total)}) descuento tuyo.
      {p.excluded_units > 0 && (
        <>
          {' '}
          <strong>Se dejaron fuera {count(p.excluded_units)} por el filtro de promociones.</strong>
        </>
      )}
      {p.tax_rate != null && ` El impuesto fue de ${percent(p.tax_rate)} sobre el subtotal y no está incluido en ningún precio.`}
    </div>
  )
}

/** Lecturas en palabras de lo que dicen los datos (solo hechos, sin atribuir causas). */
function readings(d: PriceHistory): string[] {
  const s = d.stats
  const out: string[] = []
  if (s.highest_day && s.lowest_day && s.best_day) {
    out.push(
      `El día de precio medio más alto fue el ${s.highest_day.day} (${money(s.highest_day.avg_price)}, ${count(s.highest_day.units)} unid.) y el más bajo el ${s.lowest_day.day} (${money(s.lowest_day.avg_price)}).`,
    )
    out.push(`El día con más unidades fue el ${s.best_day.day}: ${count(s.best_day.units)} a un precio medio de ${money(s.best_day.avg_price)}.`)
  }
  const bestRate = d.levels.rows.find((r) => r.low === d.levels.best.units_per_day)
  if (bestRate) {
    out.push(
      `El nivel con más unidades por día fue ${money(bestRate.low)}–${money(bestRate.high)}: ${bestRate.units_per_day.toFixed(1)} por día en ${bestRate.days} día(s) con ventas.`,
    )
  }
  const last = d.changes[d.changes.length - 1]
  if (last) {
    out.push(`El último cambio de precio fue el ${last.date}: de ${money(last.from_price)} a ${money(last.to_price)} (${last.change_pct > 0 ? '+' : ''}${(last.change_pct * 100).toFixed(1)}%).`)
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
        A cuánto se vendió cada producto y cuándo, con las unidades de cada fecha. Usa todas las órdenes reales de TikTok Shop (también las aún no liquidadas;
        sin canceladas, sin pagar ni muestras). Las unidades de $0 (regalos o piezas de paquete) se dejan fuera de los promedios. Los precios son{' '}
        <strong>antes de impuestos</strong>: TikTok registra el impuesto aparte, así que no hay nada que descontar.
      </Hint>

      <div className="space-y-3 rounded-lg border bg-white p-3 dark:bg-slate-900">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Buscar producto</span>
            <Input className="w-48" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="SKU o nombre" aria-label="Buscar producto" />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Producto ({visible.length})</span>
            <select
              className={`${SELECT} max-w-80`}
              aria-label="Producto"
              value={visible.some((s) => s.sku === sku) ? sku : ''}
              onChange={(e) => {
                setChosen(e.target.value)
                setZoom(null)
              }}
            >
              {!visible.some((s) => s.sku === sku) && <option value="">{sku ? `${sku} (fuera de la búsqueda)` : 'Sin productos'}</option>}
              {visible.map((s) => (
                <option key={s.sku} value={s.sku}>
                  {s.sku} · {count(s.units)} unid.
                  {s.name ? ` · ${s.name.slice(0, 36)}` : ''}
                </option>
              ))}
            </select>
          </label>
          <div className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Granularidad</span>
            <Segmented label="Granularidad" value={granularity} options={GRANULARITY_OPTIONS} onChange={setGranularity} />
          </div>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Precio que se muestra</span>
            <select className={SELECT} aria-label="Base del precio" value={basis} onChange={(e) => setBasis(e.target.value as PriceBasis)}>
              <option value="own">Tu precio (antes del cupón de TikTok)</option>
              <option value="paid">Registrado (neto de todo descuento)</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Promociones</span>
            <select className={SELECT} aria-label="Promociones" value={promo} onChange={(e) => setPromo(e.target.value as PromoFilter)}>
              <option value="all">Todas las unidades</option>
              <option value="no_platform">Sin descuento de TikTok</option>
              <option value="none">Sin ningún descuento (precio limpio)</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Nivel de precio</span>
            <select className={SELECT} aria-label="Ancho del nivel de precio" value={step} onChange={(e) => setStep(Number(e.target.value))}>
              {STEPS.map((v) => (
                <option key={v} value={v}>
                  {v === 0 ? 'Automático' : `Cada $${v}`}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">Cambio de precio desde</span>
            <select className={SELECT} aria-label="Sensibilidad de cambios" value={threshold} onChange={(e) => setThreshold(Number(e.target.value))}>
              {THRESHOLDS.map((v) => (
                <option key={v} value={v}>
                  {(v * 100).toFixed(0)} %
                </option>
              ))}
            </select>
          </label>
        </div>
        <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <legend className="text-muted-foreground mr-2 text-xs">Mostrar en la línea de tiempo</legend>
          {SHOW_LABELS.map((o) => (
            <label key={o.key} className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={show[o.key]} onChange={(e) => setShow({ ...show, [o.key]: e.target.checked })} />
              {o.label}
            </label>
          ))}
        </fieldset>
      </div>

      <ErrorAlert message={skus.error ?? data.error} />
      {skus.loading && !skus.data && <p className="text-muted-foreground text-sm">Cargando productos…</p>}
      {!skus.loading && !skus.error && list.length === 0 && (
        <Callout tone="info">No hay ventas de TikTok Shop en este período. Cambia el período de la barra de arriba o sincroniza las órdenes.</Callout>
      )}

      {d && (
        <>
          <PromoNote d={d} />
          {d.stats.units > 0 && (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Stat label="Precio pagado medio" value={money(d.stats.avg_price)} hint={`Mediana ${money(d.stats.median_price)}`} />
              <Stat label="Rango de precios" value={`${money(d.stats.min_price)} – ${money(d.stats.max_price)}`} hint={`Variación típica ${percent(d.stats.volatility)}`} />
              <Stat label="Descuento medio vs. lista" value={d.stats.avg_discount_pct == null ? '—' : percent(d.stats.avg_discount_pct)} hint="Cupones y promociones" />
              <Stat
                label="Unidades vendidas"
                value={count(d.stats.units)}
                hint={`${money(d.stats.revenue)} en ${count(d.stats.days_with_sales)} días con ventas${d.stats.free_units ? ` · ${d.stats.free_units} de $0 aparte` : ''}`}
              />
            </div>
          )}

          {readings(d).length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {readings(d).map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          )}

          <ChartCard
            title={`${d.sku}${productName ? ` · ${productName}` : ''}`}
            subtitle={`${d.start} a ${d.end} · por ${d.granularity === 'day' ? 'día' : d.granularity === 'week' ? 'semana' : d.granularity === 'month' ? 'mes' : 'trimestre'} · arrastra sobre la gráfica para acercar`}
            csv={csv}
            filename={`precios-${d.sku}`}
            actions={
              zoomValid ? (
                <button type="button" className="rounded border px-2 py-0.5 text-xs hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setZoom(null)}>
                  Quitar zoom
                </button>
              ) : undefined
            }
          >
            <PriceTimeline data={d} show={show} onZoom={(s, e) => setZoom({ start: s, end: e })} />
          </ChartCard>

          <div className="grid gap-4 xl:grid-cols-2">
            <ChartCard title="¿A qué precio se vendió más?" subtitle="Unidades, ventas o margen por nivel de precio">
              <PriceLevels data={d} />
            </ChartCard>
            <ChartCard title="Precio contra unidades por día" subtitle="Cada punto es un día; más oscuro = más reciente">
              <PriceUnitsScatter data={d} />
            </ChartCard>
            <ChartCard title="Profundidad del descuento" subtitle="Cuánto por debajo del precio de lista se vendió">
              <DiscountDepth data={d} />
            </ChartCard>
            <ChartCard title="Mapa de calor: precio × tiempo" subtitle="Qué niveles de precio se vendieron en cada período">
              <PriceHeat data={d} />
            </ChartCard>
          </div>

          <ChartCard title="Cambios de precio detectados" subtitle={`Movimientos de ${(d.threshold * 100).toFixed(0)} % o más que duraron al menos dos días`}>
            <ChangesTable changes={d.changes} threshold={d.threshold} />
          </ChartCard>
        </>
      )}
    </div>
  )
}
