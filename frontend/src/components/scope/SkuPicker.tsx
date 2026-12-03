import { useMemo, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { insights, type Family } from '@/lib/insights'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const FAMILY_LABEL: Record<Family, string> = { victoria: t('Victoria Cast Iron'), navidad: t('Navidad (XMAS)') }
const MAX_SHOWN = 200

/** Selección múltiple de SKU con búsqueda. Si hay una familia elegida, solo muestra los de esa familia. */
export function SkuPicker({ value, family, onChange }: { value: string[]; family: Family | ''; onChange: (skus: string[]) => void }) {
  const options = useAsync(() => insights.filterOptions(), [])
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const chosen = useMemo(() => new Set(value), [value])

  const visible = useMemo(() => {
    const all = options.data?.skus ?? []
    const term = search.trim().toLowerCase()
    return all
      .filter((s) => !family || s.family === FAMILY_LABEL[family])
      .filter((s) => !term || s.sku.toLowerCase().includes(term) || (s.name ?? '').toLowerCase().includes(term))
  }, [options.data, family, search])

  const toggle = (sku: string) => onChange(chosen.has(sku) ? value.filter((v) => v !== sku) : [...value, sku])

  return (
    <div className="relative">
      <Button type="button" variant="outline" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
        {t('Productos')}{value.length ? ` (${value.length})` : ''}
      </Button>
      {open && (
        <div className="absolute z-30 mt-1 w-80 rounded-md border bg-white p-2 shadow-lg dark:bg-slate-900" role="dialog" aria-label={t('Elegir productos')}>
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Buscar SKU o nombre…')} aria-label={t('Buscar producto')} autoFocus />
          <div className="mt-2 flex items-center justify-between text-xs">
            <span className="text-muted-foreground">
              {options.loading ? t('Cargando…') : `${visible.length} producto(s)${visible.length > MAX_SHOWN ? t(' (se muestran {{MAX_SHOWN}})', { MAX_SHOWN }) : ''}`}
            </span>
            <span className="flex gap-2">
              <button type="button" className="underline" onClick={() => onChange(Array.from(new Set([...value, ...visible.slice(0, MAX_SHOWN).map((s) => s.sku)])))}>
                {t('Elegir los visibles')}
              </button>
              <button type="button" className="underline" onClick={() => onChange([])}>
                {t('Limpiar')}
              </button>
            </span>
          </div>
          <ul className="mt-1 max-h-64 overflow-auto text-sm">
            {visible.slice(0, MAX_SHOWN).map((s) => (
              <li key={s.sku}>
                <label className="flex cursor-pointer items-start gap-2 rounded px-1 py-1 hover:bg-slate-100 dark:hover:bg-slate-800">
                  <input type="checkbox" className="mt-1" checked={chosen.has(s.sku)} onChange={() => toggle(s.sku)} />
                  <span className="min-w-0">
                    <span className="font-medium">{s.sku}</span>
                    {s.name && <span className="text-muted-foreground block truncate text-xs">{s.name}</span>}
                  </span>
                </label>
              </li>
            ))}
            {!options.loading && visible.length === 0 && <li className="text-muted-foreground px-1 py-2 text-xs">{t('Ningún producto coincide.')}</li>}
          </ul>
          <div className="mt-2 flex justify-end">
            <Button type="button" size="sm" onClick={() => setOpen(false)}>
              {t('Listo')}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
