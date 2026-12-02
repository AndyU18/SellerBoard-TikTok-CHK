import { CHANNEL_LABEL } from '@/lib/api'
import { PRESETS } from '@/lib/format'
import { COMPARE_LABEL, GRANULARITY_NAME } from '@/lib/insights'
import { useScope } from '@/lib/scope'

interface Pill {
  key: string
  label: string
  clear: () => void
}

/** Píldoras de filtros activos: nunca se olvida que se está viendo un recorte de los datos. */
export function ActivePills() {
  const scope = useScope()
  const pills: Pill[] = []
  if (scope.channel !== 'all') pills.push({ key: 'channel', label: `Canal: ${CHANNEL_LABEL[scope.channel]}`, clear: () => scope.setChannel('all') })
  if (scope.account) pills.push({ key: 'account', label: `Tienda: ${scope.account}`, clear: () => scope.setAccount('') })
  if (scope.preset !== 'all') {
    const label = PRESETS.find((p) => p.value === scope.preset)?.label ?? ''
    const text = scope.preset === 'custom' ? `${scope.start || '…'} a ${scope.end || '…'}` : label
    pills.push({ key: 'preset', label: `Período: ${text}`, clear: () => scope.setPreset('all') })
  }
  if (scope.family) pills.push({ key: 'family', label: `Familia: ${scope.family === 'victoria' ? 'Victoria' : 'Navidad'}`, clear: () => scope.update({ family: '' }) })
  if (scope.skus.length)
    pills.push({
      key: 'skus',
      label: scope.skus.length <= 2 ? `SKU: ${scope.skus.join(', ')}` : `SKU: ${scope.skus.length} productos`,
      clear: () => scope.update({ skus: [] }),
    })
  if (scope.compare !== 'none') pills.push({ key: 'compare', label: `Comparar: ${COMPARE_LABEL[scope.compare]}`, clear: () => scope.update({ compare: 'none' }) })
  if (scope.rolling) pills.push({ key: 'rolling', label: `Media móvil ${scope.rolling} d`, clear: () => scope.update({ rolling: 0 }) })
  if (scope.granularity !== 'auto')
    pills.push({ key: 'granularity', label: `Granularidad: ${GRANULARITY_NAME[scope.granularity]}`, clear: () => scope.update({ granularity: 'auto' }) })

  if (pills.length === 0) return null
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Filtros activos">
      {pills.map((p) => (
        <span key={p.key} className="inline-flex items-center gap-1 rounded-full border bg-slate-50 px-2 py-0.5 text-xs dark:bg-slate-800">
          {p.label}
          <button type="button" aria-label={`Quitar ${p.label}`} className="rounded px-1 hover:bg-slate-200 dark:hover:bg-slate-700" onClick={p.clear}>
            ✕
          </button>
        </span>
      ))}
      <button type="button" className="text-xs underline" onClick={scope.clearAll}>
        Limpiar todo
      </button>
    </div>
  )
}
