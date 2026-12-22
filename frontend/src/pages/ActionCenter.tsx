import { RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill } from '@/components/analytics/ui'
import { ChartCard, COLOR, EmptyChart, TipBox, axisMoney } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  actions,
  SNOOZE_OPTIONS,
  setActionStatus,
  type ActionEffort,
  type ActionItem,
  type ActionKindTotal,
  type ActionStatus,
  type SetStatusInput,
} from '@/lib/actions'
import { count, isoDate, money } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const DONE_WINDOW_DAYS = 7 // mismo criterio que el backend para "resueltas esta semana"
const DAY_MS = 86_400_000
const MAX_NOTE = 500

const EFFORT: Record<ActionEffort, { label: string; pill: string }> = {
  low: { label: t('Esfuerzo bajo'), pill: PILL.green },
  medium: { label: t('Esfuerzo medio'), pill: PILL.amber },
  high: { label: t('Esfuerzo alto'), pill: PILL.red },
}

type Tab = ActionStatus
const TABS: { value: Tab; label: string }[] = [
  { value: 'open', label: t('Abiertas') },
  { value: 'snoozed', label: t('Pospuestas') },
  { value: 'done', label: t('Hechas') },
  { value: 'dismissed', label: t('Descartadas') },
]

const EMPTY_TEXT: Record<Tab, string> = {
  open: t('Sin acciones pendientes, buen trabajo.'),
  snoozed: t('No hay acciones pospuestas.'),
  done: t('Aún no marcas acciones como hechas.'),
  dismissed: t('No hay acciones descartadas.'),
}

/** Cambios que una actualización optimista aplica sobre la acción mientras la API responde. */
type Override = Pick<ActionItem, 'status' | 'note' | 'snoozed_until' | 'updated_at'>

// ---------------------------------------------------------------- cálculo (puro)
function applyOverrides(items: ActionItem[], overrides: Record<string, Override>): ActionItem[] {
  return items.map((i) => (overrides[i.key] ? { ...i, ...overrides[i.key] } : i))
}

function isRecentlyDone(item: ActionItem, now: number): boolean {
  if (item.status !== 'done' || !item.updated_at) return false
  const at = Date.parse(item.updated_at)
  return !Number.isNaN(at) && now - at <= DONE_WINDOW_DAYS * DAY_MS
}

function sumImpact(items: ActionItem[]): number {
  return items.reduce((s, i) => s + i.impact_usd, 0)
}

function totalsByKind(open: ActionItem[]): ActionKindTotal[] {
  const m = new Map<string, ActionKindTotal>()
  for (const i of open) {
    const tt = m.get(i.kind) ?? { kind: i.kind, label: i.kind_label, count: 0, impact_usd: 0 }
    tt.count += 1
    tt.impact_usd += i.impact_usd
    m.set(i.kind, tt)
  }
  return [...m.values()].sort((a, b) => b.impact_usd - a.impact_usd)
}

function snoozeUntil(days: number): string {
  return isoDate(new Date(Date.now() + days * DAY_MS))
}

function overrideFor(input: SetStatusInput): Override {
  return {
    status: input.status,
    note: input.note?.trim() || null,
    snoozed_until: input.status === 'snoozed' && input.snooze_days ? snoozeUntil(input.snooze_days) : null,
    updated_at: new Date().toISOString(),
  }
}

// ---------------------------------------------------------------- piezas de la pantalla
function KindChips({
  totals,
  selected,
  onSelect,
}: {
  totals: ActionKindTotal[]
  selected: string | null
  onSelect: (kind: string | null) => void
}) {
  return (
    <div role="group" aria-label={t('Filtrar por área')} className="flex flex-wrap gap-2">
      <button
        type="button"
        aria-pressed={selected === null}
        onClick={() => onSelect(null)}
        className={`rounded-full border px-3 py-1 text-sm ${selected === null ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
      >
        {t('Todas')}
      </button>
      {totals.map((tt) => (
        <button
          key={tt.kind}
          type="button"
          aria-pressed={selected === tt.kind}
          onClick={() => onSelect(selected === tt.kind ? null : tt.kind)}
          className={`rounded-full border px-3 py-1 text-sm ${selected === tt.kind ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
        >
          {tb(tt.label)} · {count(tt.count)} · {money(tt.impact_usd)}
        </button>
      ))}
    </div>
  )
}

function KindChart({
  totals,
  selected,
  onSelect,
}: {
  totals: ActionKindTotal[]
  selected: string | null
  onSelect: (kind: string | null) => void
}) {
  return (
    <ChartCard
      title={t('Dinero en juego por área')}
      subtitle={t('Estimación a 30 días de las acciones abiertas. Clic en una barra para filtrar la lista.')}
      filename="acciones-dinero-por-area"
      csv={totals.map((tt) => ({ area: tb(tt.label), acciones: tt.count, dinero_en_juego: Math.round(tt.impact_usd * 100) / 100 }))}
    >
      {totals.length === 0 ? (
        <EmptyChart>{t('Sin acciones abiertas.')}</EmptyChart>
      ) : (
        <ResponsiveContainer width="100%" height={Math.max(160, totals.length * 40)}>
          <BarChart data={totals} layout="vertical" margin={{ top: 4, right: 16, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" tickFormatter={axisMoney} tick={{ fontSize: 11 }} />
            <YAxis type="category" dataKey="label" width={130} tick={{ fontSize: 11 }} />
            <Tooltip
              cursor={{ fill: 'rgba(148,163,184,0.15)' }}
              content={({ active, payload }) => {
                const p = active ? (payload?.[0]?.payload as ActionKindTotal | undefined) : undefined
                return p ? (
                  <TipBox
                    title={tb(p.label)}
                    rows={[
                      { label: t('Dinero en juego'), value: money(p.impact_usd), color: COLOR.bad },
                      { label: t('Acciones abiertas'), value: count(p.count) },
                    ]}
                  />
                ) : null
              }}
            />
            <Bar
              dataKey="impact_usd"
              radius={[0, 3, 3, 0]}
              cursor="pointer"
              onClick={(row: unknown) => {
                const kind = (row as { payload?: ActionKindTotal }).payload?.kind
                if (kind) onSelect(selected === kind ? null : kind)
              }}
            >
              {totals.map((tt) => (
                <Cell key={tt.kind} fill={COLOR.bad} fillOpacity={selected && selected !== tt.kind ? 0.3 : 1} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </ChartCard>
  )
}

/** Panel para confirmar un cambio de estado con nota opcional (y plazo si se pospone). */
function StatusComposer({
  status,
  busy,
  onConfirm,
  onCancel,
}: {
  status: Exclude<ActionStatus, 'open'>
  busy: boolean
  onConfirm: (input: SetStatusInput) => void
  onCancel: () => void
}) {
  const [note, setNote] = useState('')
  const [days, setDays] = useState<number>(SNOOZE_OPTIONS[1])
  const label = { done: t('Marcar como hecha'), dismissed: t('Descartar'), snoozed: t('Posponer') }[status]
  return (
    <div className="bg-muted/40 space-y-3 rounded-md border p-3" role="group" aria-label={label}>
      {status === 'snoozed' && (
        <div role="group" aria-label={t('Posponer por')} className="flex flex-wrap items-center gap-1">
          <span className="text-muted-foreground mr-1 text-xs">{t('Posponer')}</span>
          {SNOOZE_OPTIONS.map((d) => (
            <button
              key={d}
              type="button"
              aria-pressed={days === d}
              onClick={() => setDays(d)}
              className={`rounded-md border px-2.5 py-1 text-xs ${days === d ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
            >
              {t('{{d}} días', { d })}</button>
          ))}
        </div>
      )}
      <label className="flex flex-col gap-1 text-sm">
        <span className="text-muted-foreground text-xs">{t('Nota (opcional)')}</span>
        <textarea
          value={note}
          maxLength={MAX_NOTE}
          rows={2}
          onChange={(e) => setNote(e.target.value)}
          className="border-input bg-background w-full rounded-md border px-2 py-1.5 text-sm"
          placeholder={t('Qué se hizo o por qué')}
        />
      </label>
      <div className="flex gap-2">
        <Button
          size="sm"
          disabled={busy}
          onClick={() => onConfirm({ status, note: note.trim() || undefined, snooze_days: status === 'snoozed' ? days : undefined })}
        >
          {t('Confirmar')}
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          {t('Cancelar')}
        </Button>
      </div>
    </div>
  )
}

function ActionCard({
  item,
  maxImpact,
  busy,
  onNavigate,
  onChange,
}: {
  item: ActionItem
  maxImpact: number
  busy: boolean
  onNavigate?: (page: string) => void
  onChange: (key: string, input: SetStatusInput) => void
}) {
  const [composing, setComposing] = useState<Exclude<ActionStatus, 'open'> | null>(null)
  const effort = EFFORT[item.effort]
  const width = maxImpact > 0 ? Math.max(2, Math.round((item.impact_usd / maxImpact) * 100)) : 0

  const confirm = (input: SetStatusInput) => {
    setComposing(null)
    onChange(item.key, input)
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-medium">{tb(item.title)}</h3>
              <Pill label={tb(item.kind_label)} className={PILL.slate} />
              <Pill label={effort.label} className={effort.pill} />
            </div>
            <p className="text-muted-foreground text-sm">{tb(item.detail)}</p>
          </div>
          <div className="text-right">
            <div className="text-xl font-semibold tabular-nums">{money(item.impact_usd)}</div>
            <div className="text-muted-foreground text-xs">{t('estimado')}</div>
          </div>
        </div>

        <div
          className="h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800"
          role="img"
          aria-label={t('Impacto relativo: {{width}}% de la acción más grande', { width })}
        >
          <div className="h-full rounded-full bg-red-400" style={{ width: `${width}%` }} />
        </div>

        <details className="text-xs">
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer">{t('Cómo se calculó')}</summary>
          <p className="text-muted-foreground mt-1">{tb(item.impact_basis)}</p>
        </details>

        {item.status === 'snoozed' && item.snoozed_until && (
          <p className="text-xs text-amber-700 dark:text-amber-300">{t('Pospuesta hasta el {{snoozed_until}}.', { snoozed_until: item.snoozed_until })}</p>
        )}
        {item.status !== 'open' && item.note && <p className="text-xs italic">{t('Nota: {{note}}', { note: item.note })}</p>}
        {item.status !== 'open' && item.updated_by && (
          <p className="text-muted-foreground text-xs">{t('Por {{updated_by}}', { updated_by: item.updated_by })}</p>
        )}

        {composing ? (
          <StatusComposer status={composing} busy={busy} onConfirm={confirm} onCancel={() => setComposing(null)} />
        ) : (
          <div className="flex flex-wrap gap-2">
            {onNavigate && (
              <Button size="sm" variant="outline" onClick={() => onNavigate(item.target)}>
                {t('Ir a la pantalla')}
              </Button>
            )}
            {item.status === 'open' ? (
              <>
                <Button size="sm" disabled={busy} onClick={() => setComposing('done')}>
                  {t('Hecha')}
                </Button>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => setComposing('snoozed')}>
                  {t('Posponer')}
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => setComposing('dismissed')}>
                  {t('Descartar')}
                </Button>
              </>
            ) : (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => onChange(item.key, { status: 'open' })}>
                {t('Reabrir')}
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function TabBar({ value, counts, onChange }: { value: Tab; counts: Record<Tab, number>; onChange: (tab: Tab) => void }) {
  return (
    <div role="tablist" aria-label={t('Estado de las acciones')} className="flex flex-wrap gap-1">
      {TABS.map((tt) => (
        <button
          key={tt.value}
          type="button"
          role="tab"
          aria-selected={value === tt.value}
          onClick={() => onChange(tt.value)}
          className={`rounded-md border px-3 py-1.5 text-sm ${value === tt.value ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
        >
          {t(tt.label)} <span className="opacity-70">({counts[tt.value]})</span>
        </button>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- pantalla
export function ActionCenter({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const description = useScopeDescription()
  const [reload, setReload] = useState(0)
  const [now, setNow] = useState(() => Date.now()) // reloj fijo por carga: el render se mantiene puro
  const [tab, setTab] = useState<Tab>('open')
  const [kind, setKind] = useState<string | null>(null)
  const [overrides, setOverrides] = useState<Record<string, Override>>({})
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set())
  const [saveError, setSaveError] = useState<string | null>(null)

  const data = useAsync(() => actions.list('all'), [reload])
  const d = data.data

  const items = useMemo(() => applyOverrides(d?.items ?? [], overrides), [d, overrides])
  const byStatus = useMemo(() => {
    const m: Record<Tab, ActionItem[]> = { open: [], snoozed: [], done: [], dismissed: [] }
    for (const i of items) m[i.status].push(i)
    return m
  }, [items])
  const totals = useMemo(() => totalsByKind(byStatus.open), [byStatus.open])
  const doneThisWeek = useMemo(() => byStatus.done.filter((i) => isRecentlyDone(i, now)), [byStatus.done, now])

  const visible = useMemo(
    () =>
      byStatus[tab]
        .filter((i) => !kind || i.kind === kind)
        .sort((a, b) => b.impact_usd - a.impact_usd || a.key.localeCompare(b.key)),
    [byStatus, tab, kind],
  )
  const maxImpact = visible[0]?.impact_usd ?? 0
  const counts: Record<Tab, number> = {
    open: byStatus.open.length,
    snoozed: byStatus.snoozed.length,
    done: byStatus.done.length,
    dismissed: byStatus.dismissed.length,
  }

  const refresh = () => {
    setOverrides({})
    setSaveError(null)
    setNow(Date.now())
    setReload((n) => n + 1)
  }

  /** Aplica el cambio al instante y lo revierte si la API lo rechaza. */
  const change = (key: string, input: SetStatusInput) => {
    setSaveError(null)
    setOverrides((o) => ({ ...o, [key]: overrideFor(input) }))
    setBusy((b) => new Set(b).add(key))
    setActionStatus(key, input)
      .catch((e: unknown) => {
        setOverrides((o) => {
          const { [key]: _failed, ...rest } = o
          return rest
        })
        setSaveError(t('No se pudo guardar el cambio: {{v}}', { v: e instanceof Error ? e.message : String(e) }))
      })
      .finally(() =>
        setBusy((b) => {
          const next = new Set(b)
          next.delete(key)
          return next
        }),
      )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Centro de acciones')}</h1>
          <p className="text-muted-foreground text-sm">{description}</p>
        </div>
        <Button size="sm" variant="outline" onClick={refresh} disabled={data.loading}>
          <RefreshCw className={data.loading ? 'animate-spin' : ''} /> {t('Actualizar')}
        </Button>
      </div>
      <Hint>
        {t('Lo que conviene hacer ahora, ordenado por dinero en juego. Los importes son estimaciones a 30 días (cada acción explica cómo se calculó) y las acciones cubren todo el negocio, sin importar los filtros de arriba.')}
      </Hint>

      <ErrorAlert message={data.error} />
      {saveError && (
        <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-3 text-sm text-red-800 dark:text-red-300">
          {saveError}
        </div>
      )}
      {d && d.errors.length > 0 && (
        <Callout>
          <strong>{t('Algunas áreas no se pudieron calcular:')}</strong>{' '}
          {d.errors.map((e) => tb(e.label)).join(', ')}{t('. Las demás acciones sí están al día.')}
        </Callout>
      )}
      {data.loading && !d && <p className="text-muted-foreground text-sm">{t('Calculando acciones…')}</p>}

      {d && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi title={t('Acciones abiertas')} value={count(byStatus.open.length)} />
            <Kpi title={t('Dinero en juego')} value={money(sumImpact(byStatus.open))} hint={t('Estimado a 30 días')} className="text-red-600 dark:text-red-400" />
            <Kpi
              title={t('Resueltas esta semana')}
              value={count(doneThisWeek.length)}
              hint={t('{{money}} de impacto', { money: money(sumImpact(doneThisWeek)) })}
              className="text-emerald-600 dark:text-emerald-400"
            />
            <Kpi title={t('Pospuestas')} value={count(byStatus.snoozed.length)} hint={t('{{money}} en espera', { money: money(sumImpact(byStatus.snoozed)) })} />
          </div>

          <KindChips totals={totals} selected={kind} onSelect={setKind} />
          <KindChart totals={totals} selected={kind} onSelect={setKind} />

          <section className="space-y-3">
            <TabBar value={tab} counts={counts} onChange={setTab} />
            <div role="tabpanel" aria-label={TABS.find((tt) => tt.value === tab)?.label} className="space-y-3">
              {visible.length === 0 ? (
                <p className="text-muted-foreground rounded-md border border-dashed p-6 text-center text-sm">
                  {kind && byStatus[tab].length > 0 ? t('Ninguna acción de esta área en esta pestaña.') : EMPTY_TEXT[tab]}
                </p>
              ) : (
                visible.map((item) => (
                  <ActionCard
                    key={item.key}
                    item={item}
                    maxImpact={maxImpact}
                    busy={busy.has(item.key)}
                    onNavigate={onNavigate}
                    onChange={change}
                  />
                ))
              )}
            </div>
          </section>
        </>
      )}
    </div>
  )
}
