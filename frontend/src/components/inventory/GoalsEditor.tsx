// Editor de metas de un escenario: una fila por cifra (cuál, y el valor a alcanzar), hasta el tope del servidor. Las cifras y su
// sentido (más es mejor o menos es mejor) vienen del servidor; los porcentajes se escriben en %. Usado por SaveGoalScenario e
// InventoryGoals. No llama a la API: devuelve las filas y quien lo usa las convierte con goalsFromRows.
import { Plus, X } from 'lucide-react'
import { Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { fromInput, metricName, metricUnit, toInput } from '@/lib/goalMetrics'
import type { GoalDef, GoalToolMeta } from '@/lib/inventorySimulator'
import { t } from '@/i18n'

export type GoalRow = { metric: string; target: string }

export const rowsFromGoals = (goals: GoalDef[]): GoalRow[] => goals.map((g) => ({ metric: g.metric, target: toInput(g.metric, g.target) }))

/** Las filas como metas para el servidor; el error es el texto para mostrar (ya traducido) o null. */
export function goalsFromRows(rows: GoalRow[]): { goals: GoalDef[]; error: string | null } {
  const goals: GoalDef[] = []
  for (const r of rows) {
    const target = fromInput(r.metric, r.target)
    if (target == null) return { goals: [], error: t('Cada meta necesita un número.') }
    goals.push({ metric: r.metric, target })
  }
  if (new Set(goals.map((g) => g.metric)).size !== goals.length) return { goals: [], error: t('Cada cifra lleva una sola meta.') }
  return { goals, error: null }
}

export function GoalsEditor({ meta, max, rows, onChange }: { meta: GoalToolMeta; max: number; rows: GoalRow[]; onChange: (rows: GoalRow[]) => void }) {
  const direction = (metric: string) => (meta.goals.find((g) => g.metric === metric)?.higher_is_better ? t('Al menos') : t('Como máximo'))
  const free = meta.goals.filter((g) => !rows.some((r) => r.metric === g.metric))
  const set = (i: number, patch: Partial<GoalRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))

  return (
    <div className="space-y-2">
      {rows.length === 0 && <p className="text-muted-foreground text-xs">{t('Sin metas: el escenario se guarda solo con sus cifras.')}</p>}
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[1fr_auto] items-end gap-2 sm:grid-cols-[2fr_1fr_auto]">
          <label className="block space-y-1">
            <Label>{t('Cifra')}</Label>
            <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={r.metric} onChange={(e) => set(i, { metric: e.target.value, target: '' })}>
              {meta.goals
                .filter((g) => g.metric === r.metric || free.some((f) => f.metric === g.metric))
                .map((g) => (
                  <option key={g.metric} value={g.metric}>
                    {metricName(g.metric)}
                  </option>
                ))}
            </select>
          </label>
          <label className="col-span-2 block space-y-1 sm:col-span-1">
            <Label>
              {direction(r.metric)} {metricUnit(r.metric) && `(${metricUnit(r.metric)})`}
            </Label>
            <Input inputMode="decimal" value={r.target} onChange={(e) => set(i, { target: e.target.value })} />
          </label>
          <Button variant="ghost" size="icon" aria-label={t('Quitar la meta')} onClick={() => onChange(rows.filter((_, j) => j !== i))}>
            <X className="size-4" />
          </Button>
        </div>
      ))}
      <Button variant="outline" size="sm" disabled={rows.length >= max || free.length === 0} onClick={() => onChange([...rows, { metric: free[0].metric, target: '' }])}>
        <Plus className="mr-1 size-4" />
        {t('Agregar meta')}
      </Button>
    </div>
  )
}
