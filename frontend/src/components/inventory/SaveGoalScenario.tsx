// "Guardar escenario con metas": el plan que se acaba de correr en una herramienta nueva del simulador (punto óptimo conjunto, casos
// extremos o simulador base), con un nombre y las metas que debe cumplir. El servidor vuelve a correr la herramienta con esos
// parámetros y guarda la foto de las cifras. Importado por InventoryJoint, InventoryExtremes e InventoryBase. API: GET y POST
// /api/inventory-simulator/goal-scenarios (backend: inventory_simulator_goals_api.py). Guardar exige el permiso de edición.
import { useState } from 'react'
import { BookmarkPlus, Check, Loader2 } from 'lucide-react'
import { Callout, ErrorAlert } from '@/components/analytics/ui'
import { goalsFromRows, GoalsEditor, type GoalRow } from '@/components/inventory/GoalsEditor'
import { Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { toolName } from '@/lib/goalMetrics'
import { inventorySimulator, type GoalScenario, type GoalTool } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const NAME_MAX = 80

export function SaveGoalScenario({ tool, params, onNavigate }: { tool: GoalTool; params: (object & { sku?: string }) | null; onNavigate?: (page: string) => void }) {
  const [open, setOpen] = useState(false)
  const [saved, setSaved] = useState<GoalScenario | null>(null)

  if (!params) return null
  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            <BookmarkPlus className="mr-2 size-4" />
            {t('Guardar escenario con metas')}
          </Button>
          <span className="text-muted-foreground text-[11px]">{t('Guarda este plan con sus cifras y las metas que debe cumplir, para volver a evaluarlo con datos nuevos.')}</span>
        </div>
        {open && (
          <Panel
            tool={tool}
            params={params}
            onSaved={(s) => {
              setSaved(s)
              setOpen(false)
            }}
          />
        )}
        {saved && (
          <Callout tone="info">
            <span className="inline-flex flex-wrap items-center gap-2">
              <Check className="size-4" />
              {t('Escenario “{{name}}” guardado.', { name: saved.name })}
              {onNavigate && (
                <Button variant="link" size="sm" className="h-auto p-0" onClick={() => onNavigate('inventoryGoals')}>
                  {t('Ver escenarios con metas')}
                </Button>
              )}
            </span>
          </Callout>
        )}
      </CardContent>
    </Card>
  )
}

function Panel({ tool, params, onSaved }: { tool: GoalTool; params: object & { sku?: string }; onSaved: (s: GoalScenario) => void }) {
  const [name, setName] = useState('')
  const [rows, setRows] = useState<GoalRow[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const meta = useAsync(() => inventorySimulator.goalScenarios.list({ tool, sku: params.sku }), [tool, params.sku])

  const save = async () => {
    const { goals, error: bad } = goalsFromRows(rows)
    if (!name.trim()) return setError(t('Ponle un nombre al escenario.'))
    if (bad) return setError(bad)
    setBusy(true)
    setError(null)
    try {
      onSaved(await inventorySimulator.goalScenarios.save({ name: name.trim(), tool, params, goals }))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }

  const list = meta.data
  const used = list?.scenarios.length ?? 0
  return (
    <div className="space-y-3 border-t pt-3">
      <p className="text-muted-foreground text-xs">
        {t('{{tool}} · {{n}} de {{max}} escenarios guardados de este producto.', { tool: toolName(tool), n: used, max: list?.limit ?? '…' })}
      </p>
      <label className="block max-w-md space-y-1">
        <Label>{t('Nombre del escenario')}</Label>
        <Input value={name} maxLength={NAME_MAX} placeholder={t('Por ejemplo: lote de 600 con anuncios altos')} onChange={(e) => setName(e.target.value)} />
      </label>
      {list ? <GoalsEditor meta={list.tools[tool]} max={list.max_goals} rows={rows} onChange={setRows} /> : <Loader2 className="size-4 animate-spin" />}
      <ErrorAlert message={error ?? meta.error} />
      <Button size="sm" disabled={busy || !list} onClick={save}>
        {busy && <Loader2 className="mr-2 size-4 animate-spin" />}
        {t('Guardar')}
      </Button>
    </div>
  )
}
