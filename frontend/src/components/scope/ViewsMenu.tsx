import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { SELECT } from '@/lib/adsFormat'
import { insights, type SavedView } from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

/** Vistas guardadas: combinaciones de filtros con nombre que se aplican de un clic y se pueden compartir. */
export function ViewsMenu() {
  const scope = useScope()
  const [version, setVersion] = useState(0)
  const views = useAsync(() => insights.views(), [version])
  const [selected, setSelected] = useState('')
  const [saving, setSaving] = useState(false)
  const [name, setName] = useState('')
  const [shared, setShared] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const list = views.data ?? []
  const current = list.find((v) => v.id === selected) ?? null

  async function run(task: () => Promise<void>) {
    setMessage(null)
    try {
      await task()
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e))
    }
  }

  const apply = (v: SavedView) => scope.applyConfig(v.config)

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-muted-foreground text-xs font-medium uppercase">{t('Vistas')}</span>
      <select
        className={SELECT}
        aria-label={t('Vistas guardadas')}
        value={selected}
        onChange={(e) => {
          setSelected(e.target.value)
          const v = list.find((x) => x.id === e.target.value)
          if (v) apply(v)
        }}
      >
        <option value="">{list.length ? t('Elegir una vista…') : t('Sin vistas guardadas')}</option>
        {list.map((v) => (
          <option key={v.id} value={v.id}>
            {v.name}
            {v.is_shared ? t('(compartida)') : ''}
          </option>
        ))}
      </select>
      <Button type="button" variant="outline" size="sm" onClick={() => setSaving(!saving)}>
        {t('Guardar vista')}
      </Button>
      {current?.can_edit && (
        <>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              run(async () => {
                await insights.updateView(current.id, { name: current.name, description: current.description, is_shared: current.is_shared, config: scope.toConfig() })
                setVersion((n) => n + 1)
                setMessage(t('Vista actualizada con los filtros de ahora.'))
              })
            }
          >
            {t('Actualizar')}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              run(async () => {
                if (!window.confirm(t('¿Borrar la vista «{{name}}»?', { name: current.name }))) return
                await insights.deleteView(current.id)
                setSelected('')
                setVersion((n) => n + 1)
              })
            }
          >
            {t('Borrar')}
          </Button>
        </>
      )}
      {saving && (
        <span className="flex flex-wrap items-center gap-2">
          <Input className="w-56" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder={t('Nombre de la vista')} aria-label={t('Nombre de la vista')} />
          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} /> {t('Compartir')}
          </label>
          <Button
            type="button"
            size="sm"
            disabled={!name.trim()}
            onClick={() =>
              run(async () => {
                const created = await insights.createView({ name: name.trim(), is_shared: shared, config: scope.toConfig() })
                setSaving(false)
                setName('')
                setSelected(created.id)
                setVersion((n) => n + 1)
              })
            }
          >
            {t('Guardar')}
          </Button>
        </span>
      )}
      {(message || views.error) && <span className="text-xs text-red-700 dark:text-red-300">{message ?? views.error}</span>}
    </div>
  )
}
