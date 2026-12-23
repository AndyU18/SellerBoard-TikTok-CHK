// Escenarios con metas: los planes guardados desde Punto óptimo conjunto, Casos extremos y Simulador base, cada uno con la foto de
// sus cifras y las metas que debe cumplir. Se puede volver a evaluar con los datos de hoy (cuánto cambió cada cifra y si las
// metas se siguen cumpliendo), cambiar las metas, comparar de 2 a 6 de la misma herramienta con el mejor marcado y borrar.
// Importado por App.tsx. API: /api/inventory-simulator/goal-scenarios (backend: inventory_simulator_goals_api.py). Volver a
// evaluar no escribe nada; guardar metas y borrar exigen el permiso de edición.
import { useState } from 'react'
import { GitCompare, Loader2, RefreshCw, Trash2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { channelLabel } from '@/components/inventory/ChannelBreakdown'
import { goalsFromRows, GoalsEditor, rowsFromGoals, type GoalRow } from '@/components/inventory/GoalsEditor'
import { Label } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { fmtChange, fmtMetric, metricName, statusName, TOOL_PAGE, toolName } from '@/lib/goalMetrics'
import { inventorySimulator, type GoalCompare, type GoalRefresh, type GoalScenario, type GoalStatus, type GoalTool } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const TOOLS: GoalTool[] = ['optimal', 'extremes', 'base']
const CHANNELS = ['amazon', 'tiktok_shop', 'walmart'] as const
const COMPARE_MIN = 2
const COMPARE_MAX = 6

const STATUS_CLASS: Record<GoalStatus, string> = {
  met: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  partial: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  unmet: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
  none: 'bg-muted text-muted-foreground',
}
const day = (iso: string | null) => (iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }) : '—')
const tone = (v: number | null) => (v == null || v === 0 ? '' : v > 0 ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-700 dark:text-red-400')

function StatusBadge({ status }: { status: GoalStatus }) {
  return <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${STATUS_CLASS[status]}`}>{statusName(status)}</span>
}

export function InventoryGoals({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const [tool, setTool] = useState<GoalTool | null>(null)
  const [channel, setChannel] = useState('') // '' = todos, 'general' = mezcla de canales
  const [sku, setSku] = useState('')
  const [version, setVersion] = useState(0)
  const list = useAsync(() => inventorySimulator.goalScenarios.list({ tool: tool ?? undefined }), [tool, version])
  const [fresh, setFresh] = useState<Record<number, GoalRefresh>>({})
  const [params, setParams] = useState<Record<number, Record<string, unknown>>>({})
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)
  const [edit, setEdit] = useState<{ id: number; rows: GoalRow[] } | null>(null)
  const [picked, setPicked] = useState<number[]>([])
  const [cmp, setCmp] = useState<{ data: GoalCompare | null; loading: boolean; error: string | null }>({ data: null, loading: false, error: null })

  const all = list.data?.scenarios ?? []
  const skus = [...new Set(all.map((s) => s.sku))].sort()
  const rows = all.filter((s) => (!channel || (channel === 'general' ? !s.channel : s.channel === channel)) && (!sku || s.sku === sku))
  const pickedTool = all.find((s) => s.id === picked[0])?.tool

  const reload = () => setVersion((v) => v + 1)
  const guard = async (id: number, fn: () => Promise<void>) => {
    setBusy(id)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const open = (s: GoalScenario) => {
    const next = openId === s.id ? null : s.id
    setOpenId(next)
    setEdit(null)
    if (next !== null && !params[s.id]) void inventorySimulator.goalScenarios.get(s.id).then((full) => setParams((p) => ({ ...p, [s.id]: full.params ?? {} })), () => undefined)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Escenarios con metas')}</h1>
      <Hint>
        {t('Los planes que guardaste desde Punto óptimo conjunto, Casos extremos y Simulador base, con sus cifras y las metas que debe cumplir cada uno. Vuelve a evaluarlos con los datos de hoy, cambia las metas o compara varios de la misma herramienta. Nada se envía a los marketplaces.')}
      </Hint>

      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist">
        <Button role="tab" aria-selected={tool === null} size="sm" variant={tool === null ? 'default' : 'outline'} onClick={() => setTool(null)}>
          {t('Todas las herramientas')}
        </Button>
        {TOOLS.map((k) => (
          <Button key={k} role="tab" aria-selected={tool === k} size="sm" variant={tool === k ? 'default' : 'outline'} onClick={() => setTool(k)}>
            {toolName(k)}
          </Button>
        ))}
      </div>

      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="block space-y-1">
              <Label>{t('Canal')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={channel} onChange={(e) => setChannel(e.target.value)}>
                <option value="">{t('Todos los canales')}</option>
                <option value="general">{t('General')}</option>
                {CHANNELS.map((c) => (
                  <option key={c} value={c}>
                    {channelLabel(c)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1">
              <Label>{t('Producto')}</Label>
              <select className="bg-background w-full rounded-md border px-2 py-1.5 text-sm" value={sku} onChange={(e) => setSku(e.target.value)}>
                <option value="">{t('Todos los productos')}</option>
                {skus.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex items-end gap-2 sm:col-span-2">
              <Button
                size="sm"
                disabled={picked.length < COMPARE_MIN || cmp.loading}
                onClick={async () => {
                  setCmp({ data: null, loading: true, error: null })
                  try {
                    setCmp({ data: await inventorySimulator.goalScenarios.compare(picked), loading: false, error: null })
                  } catch (e) {
                    setCmp({ data: null, loading: false, error: e instanceof Error ? e.message : String(e) })
                  }
                }}
              >
                {cmp.loading ? <Loader2 className="mr-2 size-4 animate-spin" /> : <GitCompare className="mr-2 size-4" />}
                {t('Comparar ({{n}})', { n: picked.length })}
              </Button>
              {picked.length > 0 && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setPicked([])
                    setCmp({ data: null, loading: false, error: null })
                  }}
                >
                  {t('Quitar la selección')}
                </Button>
              )}
            </div>
          </div>
          <p className="text-muted-foreground text-[11px]">{t('Marca de {{a}} a {{b}} escenarios de la misma herramienta para compararlos lado a lado.', { a: COMPARE_MIN, b: COMPARE_MAX })}</p>
          <ErrorAlert message={error ?? list.error ?? cmp.error} />
        </CardContent>
      </Card>

      {cmp.data && <CompareTable d={cmp.data} />}

      {list.loading && !list.data && (
        <Card>
          <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-12 text-sm">
            <Loader2 className="size-4 animate-spin" />
            {t('Cargando…')}
          </CardContent>
        </Card>
      )}
      {list.data && rows.length === 0 && (
        <Card>
          <CardContent className="text-muted-foreground py-12 text-center text-sm">
            {all.length === 0
              ? t('Todavía no hay escenarios con metas. Corre Punto óptimo conjunto, Casos extremos o Simulador base y usa Guardar escenario con metas.')
              : t('Ningún escenario coincide con los filtros.')}
          </CardContent>
        </Card>
      )}

      {rows.length > 0 && (
        <Card>
          <CardContent className="pt-6">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-8" />
                  <TableHead>{t('Escenario')}</TableHead>
                  <TableHead>{t('Herramienta')}</TableHead>
                  <TableHead>{t('Producto')}</TableHead>
                  <TableHead>{t('Canal')}</TableHead>
                  <TableHead>{t('Metas')}</TableHead>
                  <TableHead>{t('Guardado')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((s) => {
                  const f = fresh[s.id]
                  const status = f ? f.current.status : s.status
                  const mixed = picked.length > 0 && pickedTool !== s.tool
                  const isPicked = picked.includes(s.id)
                  return (
                    <ScenarioRows
                      key={s.id}
                      s={s}
                      f={f}
                      status={status}
                      isOpen={openId === s.id}
                      isPicked={isPicked}
                      pickDisabled={!isPicked && (mixed || picked.length >= COMPARE_MAX)}
                      busy={busy === s.id}
                      params={params[s.id]}
                      meta={list.data?.tools[s.tool]}
                      maxGoals={list.data?.max_goals ?? 6}
                      edit={edit?.id === s.id ? edit.rows : null}
                      onEdit={(r) => setEdit(r ? { id: s.id, rows: r } : null)}
                      onToggle={() => open(s)}
                      onPick={() => setPicked((p) => (p.includes(s.id) ? p.filter((x) => x !== s.id) : [...p, s.id]))}
                      onRefresh={() =>
                        guard(s.id, async () => {
                          const r = await inventorySimulator.goalScenarios.refresh(s.id)
                          setFresh((x) => ({ ...x, [s.id]: r }))
                        })
                      }
                      onSaveGoals={(r) =>
                        guard(s.id, async () => {
                          const { goals, error: bad } = goalsFromRows(r)
                          if (bad) throw new Error(bad)
                          await inventorySimulator.goalScenarios.setGoals(s.id, goals)
                          setEdit(null)
                          setFresh((x) => {
                            const { [s.id]: _drop, ...rest } = x
                            return rest
                          })
                          reload()
                        })
                      }
                      onDelete={() =>
                        window.confirm(t('¿Borrar el escenario “{{name}}”?', { name: s.name })) &&
                        guard(s.id, async () => {
                          await inventorySimulator.goalScenarios.remove(s.id)
                          setPicked((p) => p.filter((x) => x !== s.id))
                          setOpenId(null)
                          reload()
                        })
                      }
                      onOpenTool={onNavigate ? () => onNavigate(TOOL_PAGE[s.tool]) : undefined}
                    />
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      {list.data && (
        <p className="text-muted-foreground text-[11px]">
          {t('Hasta {{n}} escenarios por herramienta y producto. Volver a evaluar usa los datos de hoy y no cambia lo guardado.', { n: list.data.limit })}
        </p>
      )}
    </div>
  )
}

function ScenarioRows(p: {
  s: GoalScenario
  f: GoalRefresh | undefined
  status: GoalStatus
  isOpen: boolean
  isPicked: boolean
  pickDisabled: boolean
  busy: boolean
  params: Record<string, unknown> | undefined
  meta: { goals: { metric: string; higher_is_better: boolean }[]; info: string[] } | undefined
  maxGoals: number
  edit: GoalRow[] | null
  onEdit: (rows: GoalRow[] | null) => void
  onToggle: () => void
  onPick: () => void
  onRefresh: () => void
  onSaveGoals: (rows: GoalRow[]) => void
  onDelete: () => void
  onOpenTool?: () => void
}) {
  const { s, f } = p
  const met = (f ? f.current.evaluation : s.evaluation).filter((e) => e.met).length
  const total = s.goals.length
  return (
    <>
      <TableRow className={p.isOpen ? 'bg-muted/40' : undefined}>
        <TableCell>
          <input type="checkbox" aria-label={t('Elegir para comparar')} checked={p.isPicked} disabled={p.pickDisabled} onChange={p.onPick} />
        </TableCell>
        <TableCell>
          <button type="button" className="text-left font-medium hover:underline" aria-expanded={p.isOpen} onClick={p.onToggle}>
            {s.name}
          </button>
        </TableCell>
        <TableCell className="text-xs">{toolName(s.tool)}</TableCell>
        <TableCell className="text-xs">{s.sku === 'ALL' ? t('Todos los productos') : s.sku}</TableCell>
        <TableCell className="text-xs">{s.channel ? channelLabel(s.channel) : t('General')}</TableCell>
        <TableCell>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={p.status} />
            {total > 0 && (
              <span className="text-muted-foreground text-[11px]">
                {met}/{total}
              </span>
            )}
            {f && <span className="text-muted-foreground text-[11px]">{t('con datos de hoy')}</span>}
          </div>
        </TableCell>
        <TableCell className="text-muted-foreground text-xs">{day(s.created_at)}</TableCell>
      </TableRow>
      {p.isOpen && (
        <TableRow>
          <TableCell colSpan={7} className="space-y-4 bg-muted/20 whitespace-normal">
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="outline" disabled={p.busy} onClick={p.onRefresh}>
                {p.busy ? <Loader2 className="mr-2 size-4 animate-spin" /> : <RefreshCw className="mr-2 size-4" />}
                {t('Volver a evaluar con datos de hoy')}
              </Button>
              {p.onOpenTool && (
                <Button size="sm" variant="outline" onClick={p.onOpenTool}>
                  {t('Abrir la herramienta')}
                </Button>
              )}
              {p.meta && !p.edit && (
                <Button size="sm" variant="outline" onClick={() => p.onEdit(rowsFromGoals(s.goals))}>
                  {t('Cambiar metas')}
                </Button>
              )}
              <Button size="sm" variant="ghost" disabled={p.busy} onClick={p.onDelete}>
                <Trash2 className="mr-2 size-4" />
                {t('Borrar')}
              </Button>
              <span className="text-muted-foreground text-[11px]">
                {t('Guardado el {{d}} con datos hasta el {{c}}.', { d: day(s.created_at), c: day(s.cutoff) })}
              </span>
            </div>

            {p.edit && p.meta && (
              <div className="space-y-2 rounded-md border p-3">
                <GoalsEditor meta={p.meta} max={p.maxGoals} rows={p.edit} onChange={p.onEdit} />
                <div className="flex gap-2">
                  <Button size="sm" disabled={p.busy} onClick={() => p.onSaveGoals(p.edit!)}>
                    {t('Guardar metas')}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => p.onEdit(null)}>
                    {t('Cancelar')}
                  </Button>
                </div>
              </div>
            )}

            {f && <FreshNote f={f} />}
            <Figures s={s} f={f} infoKeys={p.meta?.info ?? []} />
            {p.params && <ParamsLine params={p.params} />}
          </TableCell>
        </TableRow>
      )}
    </>
  )
}

function FreshNote({ f }: { f: GoalRefresh }) {
  const was = f.scenario.status
  const now = f.current.status
  return (
    <Callout tone={now === 'unmet' || (now === 'partial' && was === 'met') ? 'warning' : 'info'}>
      {was === now
        ? t('Con los datos de hoy el estado de las metas sigue igual: {{s}}.', { s: statusName(now).toLowerCase() })
        : t('Con los datos de hoy el estado de las metas cambió: de {{a}} a {{b}}.', { a: statusName(was).toLowerCase(), b: statusName(now).toLowerCase() })}
    </Callout>
  )
}

function Figures({ s, f, infoKeys }: { s: GoalScenario; f: GoalRefresh | undefined; infoKeys: string[] }) {
  const now = f?.current.evaluation ?? []
  return (
    <div className="space-y-3">
      {s.evaluation.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Cifra')}</TableHead>
              <TableHead className="text-right">{t('Meta')}</TableHead>
              <TableHead className="text-right">{t('Guardado')}</TableHead>
              {f && <TableHead className="text-right">{t('Hoy')}</TableHead>}
              {f && <TableHead className="text-right">{t('Cambio')}</TableHead>}
              <TableHead>{t('Estado')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {s.evaluation.map((e) => {
              const n = now.find((x) => x.metric === e.metric)
              const shown = n ?? e
              return (
                <TableRow key={e.metric}>
                  <TableCell>{metricName(e.metric)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtMetric(e.metric, e.target)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtMetric(e.metric, e.value)}</TableCell>
                  {f && <TableCell className="text-right tabular-nums">{fmtMetric(e.metric, n?.value)}</TableCell>}
                  {f && <TableCell className={`text-right tabular-nums ${tone(f.change[e.metric] ?? null)}`}>{fmtChange(e.metric, f.change[e.metric])}</TableCell>}
                  <TableCell className="text-xs">
                    {shown.unknown ? (
                      <span className="text-muted-foreground">{t('Sin cifra')}</span>
                    ) : shown.met ? (
                      <span className="text-emerald-700 dark:text-emerald-400">
                        {t('Cumplida')}
                        {shown.near && ` · ${t('por poco')}`}
                      </span>
                    ) : (
                      <span className="text-red-700 dark:text-red-400">{t('Falta {{n}}', { n: fmtChange(e.metric, Math.abs(shown.gap ?? 0)).replace(/^[+-]/, '') })}</span>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      )}
      <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs sm:grid-cols-3">
        {infoKeys.map((k) => (
          <div key={k} className="flex justify-between gap-2 border-b py-1">
            <span className="text-muted-foreground">{metricName(k)}</span>
            <span className="tabular-nums">{fmtMetric(k, s.metrics[k])}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function ParamsLine({ params }: { params: Record<string, unknown> }) {
  const parts = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')
  return (
    <p className="text-muted-foreground text-[11px]">
      {t('Parámetros guardados')}: {parts.map(([k, v]) => `${k}=${String(v)}`).join(' · ')}
    </p>
  )
}

function CompareTable({ d }: { d: GoalCompare }) {
  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <h2 className="text-lg font-semibold">
          {t('Comparación')} · {toolName(d.tool)}
        </h2>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Cifra')}</TableHead>
              {d.scenarios.map((s) => (
                <TableHead key={s.id} className="text-right">
                  {s.name}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow>
              <TableCell className="text-muted-foreground text-xs">{t('Producto y canal')}</TableCell>
              {d.scenarios.map((s) => (
                <TableCell key={s.id} className="text-muted-foreground text-right text-xs">
                  {s.sku === 'ALL' ? t('Todos los productos') : s.sku} · {s.channel ? channelLabel(s.channel) : t('General')}
                </TableCell>
              ))}
            </TableRow>
            <TableRow>
              <TableCell className="text-muted-foreground text-xs">{t('Metas')}</TableCell>
              {d.scenarios.map((s) => (
                <TableCell key={s.id} className="text-right">
                  <StatusBadge status={s.status} />
                </TableCell>
              ))}
            </TableRow>
            {d.metrics.map((m) => (
              <TableRow key={m.key}>
                <TableCell className={m.info ? 'text-muted-foreground' : ''}>{metricName(m.key)}</TableCell>
                {m.values.map((v, i) => (
                  <TableCell key={d.scenarios[i].id} className={`text-right tabular-nums ${m.best === i ? 'font-semibold text-emerald-700 dark:text-emerald-400' : m.info ? 'text-muted-foreground' : ''}`}>
                    {fmtMetric(m.key, v)}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-muted-foreground text-[11px]">{t('En verde, el mejor de cada cifra (donde hay un sentido claro y no hay empate). Las cifras en gris solo informan.')}</p>
      </CardContent>
    </Card>
  )
}
