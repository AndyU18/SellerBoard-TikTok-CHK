// Filtros avanzados del reporte mensual de TikTok: SKU (con búsqueda) y canal de atribución.
import { useMemo, useState } from 'react'

import { Input } from '@/components/ui/input'
import { formatCell, tiktokReportApi, type ChannelId, type ReportCatalog, type SkuOption } from '@/lib/tiktokMonthlyReport'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const MAX_VISIBLE = 60

/** Selector de SKU: lista los vendidos en la ventana (por GMV), con búsqueda; vacío = todos los SKU. */
export function SkuFilter({
  start,
  end,
  selected,
  onChange,
}: {
  start: string
  end: string
  selected: string[]
  onChange: (skus: string[]) => void
}) {
  const valid = Boolean(start && end && start <= end)
  const options = useAsync<SkuOption[]>(
    () => (valid ? tiktokReportApi.skus(start, end) : Promise.resolve([])),
    [start, end, valid],
  )
  const [search, setSearch] = useState('')
  const chosen = useMemo(() => new Set(selected), [selected])

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    const all = options.data ?? []
    const hit = q ? all.filter((o) => `${o.sku} ${o.product ?? ''} ${o.family}`.toLowerCase().includes(q)) : all
    return hit.slice(0, MAX_VISIBLE)
  }, [options.data, search])
  // SKU elegidos sin ventas en esta ventana (p. ej. vienen de una plantilla): se respetan y se avisan.
  const missing = options.loading ? [] : selected.filter((s) => !(options.data ?? []).some((o) => o.sku === s))

  const toggle = (sku: string, on: boolean) => {
    const next = new Set(chosen)
    if (on) next.add(sku)
    else next.delete(sku)
    onChange([...next].sort())
  }

  return (
    <fieldset className="space-y-2 rounded-md border p-3">
      <legend className="px-1 text-xs font-medium">SKU</legend>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          className="h-8 w-56"
          placeholder={t('Buscar SKU o producto…')}
          value={search}
          aria-label={t('Buscar SKU')}
          onChange={(e) => setSearch(e.target.value)}
        />
        <span className="text-muted-foreground text-xs">
          {selected.length ? `${selected.length} elegido(s)` : t('Todos los SKU')}
        </span>
        {selected.length > 0 && (
          <button
            type="button"
            className="text-xs text-blue-700 hover:underline dark:text-blue-300"
            onClick={() => onChange([])}
          >
            {t('Quitar filtro')}
          </button>
        )}
      </div>
      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {selected.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => toggle(s, false)}
              className="rounded-full bg-blue-100 px-2 py-0.5 text-xs text-blue-900 hover:bg-blue-200 dark:bg-blue-900/40 dark:text-blue-100"
              aria-label={t('Quitar {{s}}', { s })}
            >
              {s} ×
            </button>
          ))}
        </div>
      )}
      {options.error && <p className="text-xs text-red-700 dark:text-red-300">{options.error}</p>}
      {options.loading ? (
        <p className="text-muted-foreground text-xs">{t('Cargando SKU vendidos…')}</p>
      ) : (
        <div className="max-h-56 overflow-auto rounded border">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-slate-100 dark:bg-slate-800">
              <tr className="text-left">
                <th scope="col" className="w-6 px-2 py-1">
                  <span className="sr-only">{t('Elegir')}</span>
                </th>
                <th scope="col" className="px-2 py-1">SKU</th>
                <th scope="col" className="px-2 py-1">{t('Producto')}</th>
                <th scope="col" className="px-2 py-1">{t('Familia')}</th>
                <th scope="col" className="px-2 py-1 text-right">{t('Órdenes')}</th>
                <th scope="col" className="px-2 py-1 text-right">GMV</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((o) => (
                <tr key={o.sku} className="border-t">
                  <td className="px-2 py-1">
                    <input
                      type="checkbox"
                      aria-label={t('Filtrar por {{sku}}', { sku: o.sku })}
                      checked={chosen.has(o.sku)}
                      onChange={(e) => toggle(o.sku, e.target.checked)}
                    />
                  </td>
                  <td className="px-2 py-1 font-mono whitespace-nowrap">{o.sku}</td>
                  <td className="max-w-64 truncate px-2 py-1" title={o.product ?? ''}>
                    {o.product}
                  </td>
                  <td className="px-2 py-1 whitespace-nowrap">{o.family}</td>
                  <td className="px-2 py-1 text-right tabular-nums">{formatCell('orders', o.orders)}</td>
                  <td className="px-2 py-1 text-right tabular-nums">${formatCell('gmv', o.gmv)}</td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={6} className="text-muted-foreground px-2 py-2">
                    {t('Sin SKU vendidos que coincidan en esta ventana.')}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      {missing.length > 0 && (
        <p className="text-xs text-amber-800 dark:text-amber-200">{t('Sin ventas en esta ventana: {{join}} (se mantienen en el filtro).', { join: missing.join(', ') })}</p>
      )}
    </fieldset>
  )
}

/** Canales de atribución. `null` = todos (sin filtro); lista vacía = ninguno (inválido). */
export function ChannelFilter({
  cat,
  selected,
  onChange,
}: {
  cat: ReportCatalog
  selected: ChannelId[] | null
  onChange: (channels: ChannelId[] | null) => void
}) {
  const all = cat.channels.map((c) => c.id)
  const current = new Set(selected ?? all)
  const set = (id: ChannelId, on: boolean) => {
    const next = new Set(current)
    if (on) next.add(id)
    else next.delete(id)
    onChange(next.size === all.length ? null : all.filter((c) => next.has(c)))
  }
  return (
    <fieldset className="space-y-2 rounded-md border p-3">
      <legend className="px-1 text-xs font-medium">{t('Canal de atribución')}</legend>
      <div className="grid gap-1 sm:grid-cols-2">
        {cat.channels.map((c) => (
          <label key={c.id} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={current.has(c.id)} onChange={(e) => set(c.id, e.target.checked)} />
            {tb(c.label)}
          </label>
        ))}
      </div>
      <p className="text-muted-foreground text-xs">
        {t('Se infiere por la tasa de comisión del afiliado. Una orden entra si alguno de sus afiliados está en los canales marcados; sin afiliado cuenta como “sin creador”.')}
      </p>
    </fieldset>
  )
}
