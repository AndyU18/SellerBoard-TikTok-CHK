import { useState } from 'react'

import { ActivePills } from '@/components/scope/ActivePills'
import { ComparePicker } from '@/components/scope/ComparePicker'
import { SkuPicker } from '@/components/scope/SkuPicker'
import { ViewsMenu } from '@/components/scope/ViewsMenu'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { CHANNEL_LABEL, CHANNELS, type Channel } from '@/lib/api'
import { PRESETS, type Preset } from '@/lib/format'
import type { Family } from '@/lib/insights'
import { useScope, type ChannelFilter } from '@/lib/scope'

const PERIOD_ITEMS = PRESETS.map((p) => ({ value: p.value, label: p.label }))

const CHANNEL_ITEMS = [
  { value: 'all', label: 'Todos los canales' },
  ...CHANNELS.map((c) => ({ value: c, label: CHANNEL_LABEL[c] })),
]

const FAMILY_ITEMS = [
  { value: '__all__', label: 'Todas las familias' },
  { value: 'victoria', label: 'Victoria Cast Iron' },
  { value: 'navidad', label: 'Navidad (XMAS)' },
]

/**
 * Barra global: canal, tienda, período (con fechas libres), familia y producto, comparación y vistas guardadas.
 * Los filtros activos se resumen en píldoras que se quitan una a una. Es fija arriba al desplazarse.
 */
export function ScopeBar() {
  const scope = useScope()
  const [more, setMore] = useState(false)
  const stores = scope.accounts.filter((a) => scope.channel === 'all' || a.channel === scope.channel)
  const storeItems = [
    { value: '__all__', label: 'Todas las tiendas' },
    ...stores.map((a) => ({
      value: a.name,
      label: scope.channel === 'all' ? `${CHANNEL_LABEL[a.channel]} · ${a.name}` : a.name,
    })),
  ]
  const productFilterOn = Boolean(scope.family || scope.skus.length)
  const showMore = more || scope.compare !== 'none' || scope.rolling > 0
  const badRange = scope.preset === 'custom' && scope.start !== '' && scope.end !== '' && scope.start > scope.end

  return (
    <div className="sticky top-0 z-20 space-y-2 border-b bg-white px-6 py-2 text-sm dark:bg-slate-900">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-muted-foreground text-xs font-medium uppercase">Vista</span>
        <Select items={CHANNEL_ITEMS} value={scope.channel} onValueChange={(v) => v && scope.setChannel(v as ChannelFilter)}>
          <SelectTrigger className="w-48" aria-label="Canal">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {CHANNEL_ITEMS.map((c) => (
              <SelectItem key={c.value} value={c.value}>
                {c.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select items={storeItems} value={scope.account || '__all__'} onValueChange={(v) => v && scope.setAccount(v === '__all__' ? '' : v)}>
          <SelectTrigger className="w-60" aria-label="Tienda">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {storeItems.map((s) => (
              <SelectItem key={s.value} value={s.value}>
                {s.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="text-muted-foreground ml-2 text-xs font-medium uppercase">Período</span>
        <Select items={PERIOD_ITEMS} value={scope.preset} onValueChange={(v) => v && scope.setPreset(v as Preset)}>
          <SelectTrigger className="w-52" aria-label="Período">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PERIOD_ITEMS.map((p) => (
              <SelectItem key={p.value} value={p.value}>
                {p.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {scope.preset === 'custom' && (
          <>
            <Input type="date" className="w-36" aria-label="Desde" aria-invalid={badRange} value={scope.start} onChange={(e) => scope.update({ start: e.target.value })} />
            <Input type="date" className="w-36" aria-label="Hasta" aria-invalid={badRange} value={scope.end} onChange={(e) => scope.update({ end: e.target.value })} />
            {badRange && <span className="text-xs text-red-700">La fecha final es anterior a la inicial.</span>}
          </>
        )}
        <span className="text-muted-foreground ml-2 text-xs font-medium uppercase">Producto</span>
        <Select
          items={FAMILY_ITEMS}
          value={scope.family || '__all__'}
          onValueChange={(v) => v && scope.update({ family: v === '__all__' ? '' : (v as Family) })}
        >
          <SelectTrigger className="w-48" aria-label="Familia">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {FAMILY_ITEMS.map((f) => (
              <SelectItem key={f.value} value={f.value}>
                {f.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <SkuPicker value={scope.skus} family={scope.family} onChange={(skus) => scope.update({ skus })} />
        <button type="button" className="ml-auto text-xs underline" aria-expanded={showMore} onClick={() => setMore(!showMore)}>
          {showMore ? 'Menos opciones' : 'Comparar y vistas'}
        </button>
      </div>
      {showMore && (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <ComparePicker />
          <ViewsMenu />
        </div>
      )}
      {productFilterOn && (
        <p className="text-muted-foreground text-xs">
          La familia y los productos recortan los indicadores, el Resumen, el Pareto, Versus, Productos y el Análisis visual. El Estado de resultados y el
          Flujo de caja son contables y no se reparten por producto; el estado de las órdenes tampoco.
        </p>
      )}
      <ActivePills />
    </div>
  )
}

/** Aviso para pantallas cuyos datos solo existen en ciertos canales (hoy: TikTok Shop). */
export function ChannelOnlyNotice({ channels, what }: { channels: Channel[]; what: string }) {
  const scope = useScope()
  if (scope.channel === 'all' || channels.includes(scope.channel)) return null
  return (
    <div role="status" className="rounded-md border border-slate-300 bg-slate-50 p-3 text-sm text-slate-800">
      <strong>
        {what} solo tiene datos de {channels.map((c) => CHANNEL_LABEL[c]).join(', ')}.
      </strong>{' '}
      Para {CHANNEL_LABEL[scope.channel]} no hay información todavía; cambia a “Todos los canales” o a ese canal para
      verla.
    </div>
  )
}
