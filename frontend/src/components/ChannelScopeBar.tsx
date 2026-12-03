import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { CHANNEL_COLOR, CHANNEL_LABEL, type Channel } from '@/lib/api'
import { PRESETS, type Preset } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { t } from '@/i18n'

// Estas barras no tienen selectores de fecha: «Fechas a elegir…» solo existe en la barra global.
const periodItems = () => PRESETS.filter((p) => p.value !== 'custom').map((p) => ({ value: p.value, label: t(p.label) }))

/**
 * Barra de filtros de un espacio de canal (TikTok, Walmart...): el canal está fijo (se ve, pero no se puede
 * cambiar) y solo se elige la tienda y el período. Debe usarse dentro de `ForcedChannel`.
 */
export function ChannelScopeBar({ channel }: { channel: Channel }) {
  const scope = useScope()
  const label = CHANNEL_LABEL[channel]
  const storeItems = [{ value: '__all__', label: t('Todas las tiendas de {{label}}', { label }) }, ...scope.accounts.map((a) => ({ value: a.name, label: a.name }))]

  return (
    <div className="flex flex-wrap items-center gap-3 border-b bg-white px-6 py-2 text-sm dark:bg-slate-900">
      <span className="text-muted-foreground text-xs font-medium uppercase">{t('Vista')}</span>
      <span
        className="inline-flex items-center gap-2 rounded-md border px-3 py-1.5 font-medium"
        title={t('En este espacio todo se ve filtrado a {{label}}', { label })}
        style={{ borderColor: CHANNEL_COLOR[channel], color: CHANNEL_COLOR[channel] }}
      >
        <span className="inline-block size-2 rounded-full" style={{ background: CHANNEL_COLOR[channel] }} />
        {label}
      </span>
      {scope.accounts.length > 0 && (
        <Select items={storeItems} value={scope.account || '__all__'} onValueChange={(v) => v && scope.setAccount(v === '__all__' ? '' : v)}>
          <SelectTrigger className="w-60" aria-label={t('Tienda de {{label}}', { label })}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {storeItems.map((s) => (
              <SelectItem key={s.value} value={s.value}>
                {t(s.label)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      <span className="text-muted-foreground ml-2 text-xs font-medium uppercase">{t('Período')}</span>
      <Select items={periodItems()} value={scope.preset} onValueChange={(v) => v && scope.setPreset(v as Preset)}>
        <SelectTrigger className="w-44" aria-label={t('Período')}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {periodItems().map((p) => (
            <SelectItem key={p.value} value={p.value}>
              {t(p.label)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}
