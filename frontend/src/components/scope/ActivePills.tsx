import { CHANNEL_LABEL } from '@/lib/api'
import { PRESETS } from '@/lib/format'
import { COMPARE_LABEL, GRANULARITY_NAME } from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { t } from '@/i18n'

interface Pill {
  key: string
  label: string
  clear: () => void
}

/** Píldoras de filtros activos: nunca se olvida que se está viendo un recorte de los datos. */
export function ActivePills() {
  const scope = useScope()
  const pills: Pill[] = []
  if (scope.channel !== 'all') pills.push({ key: 'channel', label: t('Canal: {{v}}', { v: CHANNEL_LABEL[scope.channel] }), clear: () => scope.setChannel('all') })
  if (scope.account) pills.push({ key: 'account', label: t('Tienda: {{v}}', { v: scope.account }), clear: () => scope.setAccount('') })
  if (scope.preset !== 'all') {
    const label = t(PRESETS.find((p) => p.value === scope.preset)?.label ?? '')
    const text = scope.preset === 'custom' ? `${scope.start || '…'} a ${scope.end || '…'}` : label
    pills.push({ key: 'preset', label: t('Período: {{v}}', { v: text }), clear: () => scope.setPreset('all') })
  }
  if (scope.family) pills.push({ key: 'family', label: t('Familia: {{v}}', { v: scope.family === 'victoria' ? 'Victoria' : t('Navidad') }), clear: () => scope.update({ family: '' }) })
  if (scope.skus.length)
    pills.push({
      key: 'skus',
      label: scope.skus.length <= 2 ? `SKU: ${scope.skus.join(', ')}` : t('SKU: {{n}} productos', { n: scope.skus.length }),
      clear: () => scope.update({ skus: [] }),
    })
  if (scope.compare !== 'none') pills.push({ key: 'compare', label: t('Comparar: {{v}}', { v: t(COMPARE_LABEL[scope.compare]) }), clear: () => scope.update({ compare: 'none' }) })
  if (scope.rolling) pills.push({ key: 'rolling', label: t('Media móvil {{n}} d', { n: scope.rolling }), clear: () => scope.update({ rolling: 0 }) })
  if (scope.granularity !== 'auto')
    pills.push({ key: 'granularity', label: t('Granularidad: {{v}}', { v: t(GRANULARITY_NAME[scope.granularity]) }), clear: () => scope.update({ granularity: 'auto' }) })

  if (pills.length === 0) return null
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label={t('Filtros activos')}>
      {pills.map((p) => (
        <span key={p.key} className="inline-flex items-center gap-1 rounded-full border bg-slate-50 px-2 py-0.5 text-xs dark:bg-slate-800">
          {t(p.label)}
          <button type="button" aria-label={t('Quitar {{v}}', { v: p.label })} className="rounded px-1 hover:bg-slate-200 dark:hover:bg-slate-700" onClick={p.clear}>
            ✕
          </button>
        </span>
      ))}
      <button type="button" className="text-xs underline" onClick={scope.clearAll}>
        {t('Limpiar todo')}
      </button>
    </div>
  )
}
