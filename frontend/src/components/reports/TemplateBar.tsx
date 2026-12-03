// Plantillas del reporte mensual de TikTok: aplicar, guardar como nueva, actualizar y borrar.
import { useState } from 'react'

import { Callout } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  tiktokReportApi,
  type PeriodMode,
  type ReportTemplate,
  type TemplateConfig,
  type TemplateInput,
} from '@/lib/tiktokMonthlyReport'
import { msg, t } from '@/i18n'

const SELECT = 'h-9 rounded-md border bg-white px-2 text-sm dark:bg-slate-900'

const PERIOD_LABEL: Record<PeriodMode, string> = {
  previous_month: t('Mes anterior (se recalcula cada mes)'),
  current_month: t('Mes en curso hasta hoy'),
  custom: t('Fechas fijas (las de ahora)'),
}

type Group = 'builtin' | 'mine' | 'shared'

function groupOf(tt: ReportTemplate): Group {
  if (tt.builtin) return 'builtin'
  return tt.can_edit ? 'mine' : 'shared'
}

const GROUPS: { key: Group; label: string }[] = [
  { key: 'builtin', label: msg('De fábrica') },
  { key: 'mine', label: msg('Mis plantillas') },
  { key: 'shared', label: msg('Compartidas por otros') },
]

type FormState = { name: string; description: string; shared: boolean; period: PeriodMode }

export function TemplateBar({
  templates,
  loading,
  error,
  selectedId,
  onSelect,
  onApply,
  buildConfig,
  suggestedPeriod,
  onSaved,
}: {
  templates: ReportTemplate[] | null
  loading: boolean
  error: string | null
  selectedId: string
  onSelect: (id: string) => void
  onApply: (tpl: ReportTemplate) => void
  /** Config con los filtros y la selección actuales, y el periodo elegido. */
  buildConfig: (period: PeriodMode) => TemplateConfig
  suggestedPeriod: PeriodMode
  /** Después de guardar o borrar: recargar la lista y seleccionar `id` ('' si se borró). */
  onSaved: (id: string) => void
}) {
  const [form, setForm] = useState<FormState | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ tone: 'info' | 'danger'; text: string } | null>(null)
  const selected = templates?.find((tt) => tt.id === selectedId) ?? null

  async function run(action: () => Promise<string>, done: string) {
    setBusy(true)
    setMessage(null)
    try {
      onSaved(await action())
      setMessage({ tone: 'info', text: done })
      setForm(null)
    } catch (e) {
      setMessage({ tone: 'danger', text: e instanceof Error ? e.message : t('No se pudo guardar') })
    } finally {
      setBusy(false)
    }
  }

  const saveNew = (f: FormState) => {
    const body: TemplateInput = {
      name: f.name.trim(),
      description: f.description.trim() || null,
      is_shared: f.shared,
      config: buildConfig(f.period),
    }
    void run(async () => (await tiktokReportApi.createTemplate(body)).id, `Plantilla «${body.name}» guardada.`)
  }

  const saveChanges = (tt: ReportTemplate) => {
    const body: TemplateInput = {
      name: tt.name,
      description: tt.description,
      is_shared: tt.is_shared,
      config: buildConfig(tt.config.period),
    }
    void run(async () => (await tiktokReportApi.updateTemplate(tt.id, body)).id, `«${tt.name}» actualizada.`)
  }

  const remove = (tt: ReportTemplate) => {
    if (!window.confirm(t('¿Borrar la plantilla «{{name}}»? No se puede deshacer.', { name: tt.name }))) return
    void run(async () => {
      await tiktokReportApi.deleteTemplate(tt.id)
      return ''
    }, `«${tt.name}» borrada.`)
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Plantilla')}</span>
          <select
            className={`${SELECT} min-w-72`}
            value={selectedId}
            disabled={loading || !templates}
            onChange={(e) => onSelect(e.target.value)}
          >
            <option value="">{loading ? t('Cargando…') : t('— Elige una plantilla —')}</option>
            {GROUPS.map((g) => {
              const items = (templates ?? []).filter((tt) => groupOf(tt) === g.key)
              if (!items.length) return null
              return (
                <optgroup key={g.key} label={g.label}>
                  {items.map((tt) => (
                    <option key={tt.id} value={tt.id}>
                      {tt.name}
                      {g.key === 'mine' && tt.is_shared ? t('(compartida)') : ''}
                    </option>
                  ))}
                </optgroup>
              )
            })}
          </select>
        </label>
        <Button type="button" variant="outline" disabled={!selected} onClick={() => selected && onApply(selected)}>
          {t('Aplicar')}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          onClick={() => setForm(form ? null : { name: '', description: '', shared: false, period: suggestedPeriod })}
        >
          {t('Guardar como nueva…')}
        </Button>
        {selected?.can_edit && (
          <>
            <Button type="button" variant="outline" disabled={busy} onClick={() => saveChanges(selected)}>
              {t('Guardar cambios en la plantilla')}
            </Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => remove(selected)}>
              {t('Borrar')}
            </Button>
          </>
        )}
      </div>
      {selected && (
        <p className="text-muted-foreground text-xs">
          {t('{{v}}Periodo: {{v2}} → {{v3}} a {{v4}}{{v5}}', { v: selected.description ? `${selected.description} · ` : '', v2: PERIOD_LABEL[selected.config.period], v3: selected.window[0], v4: selected.window[1], v5: selected.owner_email && !selected.builtin ? t(' · de {{owner_email}}', { owner_email: selected.owner_email }) : '' })}
        </p>
      )}
      {error && <Callout tone="danger">{error}</Callout>}

      {form && (
        <form
          className="grid gap-3 rounded-md border p-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault()
            saveNew(form)
          }}
        >
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Nombre')}</span>
            <Input required maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Periodo que guarda')}</span>
            <select
              className={SELECT}
              value={form.period}
              onChange={(e) => setForm({ ...form, period: e.target.value as PeriodMode })}
            >
              {(Object.keys(PERIOD_LABEL) as PeriodMode[]).map((p) => (
                <option key={p} value={p}>
                  {PERIOD_LABEL[p]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm sm:col-span-2">
            <span className="text-muted-foreground text-xs">{t('Descripción (opcional)')}</span>
            <Input
              maxLength={500}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.shared} onChange={(e) => setForm({ ...form, shared: e.target.checked })} />
            {t('Compartir con el equipo (la ven, pero solo tú la cambias)')}
          </label>
          <div className="flex gap-2 sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setForm(null)}>
              {t('Cancelar')}
            </Button>
            <Button type="submit" disabled={busy || !form.name.trim()}>
              {busy ? t('Guardando…') : t('Guardar plantilla')}
            </Button>
          </div>
          <p className="text-muted-foreground text-xs sm:col-span-2">
            {t('Guarda los filtros, las hojas, las tablas y las métricas elegidas en este momento.')}
          </p>
        </form>
      )}
      {message && <Callout tone={message.tone}>{t(message.text)}</Callout>}
    </div>
  )
}
