import { useMemo, useState } from 'react'

import { ConfirmDialog, DataTable, Problems, StatusPill, type ConfirmLine } from '@/components/ads/common'
import { Callout, ErrorAlert, Kpi } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { BUDGET_MODE_LABEL, CHIP, OBJECTIVE_LABEL, SELECT, TD, TH, formatInt, formatMetric, formatMoney } from '@/lib/adsFormat'
import { tiktokAds, type AdStatus, type AdsContext, type Entity, type Level } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const LEVEL_LABEL: Record<Level, string> = { campaign: t('Campañas'), adgroup: t('Grupos de anuncios'), ad: t('Anuncios') }
const LEVEL_ONE: Record<Level, string> = { campaign: t('Campaña'), adgroup: t('Grupo de anuncios'), ad: t('Anuncio') }
const RANGES = [7, 14, 30]

type Pending =
  | { kind: 'status'; ids: string[]; names: string[]; operation: AdStatus }
  | { kind: 'budget'; entity: Entity; budget: number }
  | { kind: 'create'; name: string; objective: string; budgetMode: string; budget: number | null }

const ACTIVE = 'bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900'

/** Campañas, grupos y anuncios con sus métricas. Encender, pausar, presupuesto y crear campañas (siempre apagadas). */
export function AdsCampaigns({ ctx }: { ctx: AdsContext }) {
  const [level, setLevel] = useState<Level>('campaign')
  const [days, setDays] = useState(7)
  const [filter, setFilter] = useState<AdStatus | ''>('')
  const [search, setSearch] = useState('')
  const [reload, setReload] = useState(0)
  const data = useAsync(
    () => tiktokAds.structure(ctx.advertiserId, level, days, filter || undefined),
    [ctx.advertiserId, level, days, filter, reload],
  )
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [pending, setPending] = useState<Pending | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [budgetEdit, setBudgetEdit] = useState<{ id: string; value: string } | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState({ name: '', objective: 'TRAFFIC', budgetMode: 'BUDGET_MODE_DAY', budget: '' })

  const cap = ctx.status.budget_cap
  const metricKind = (id: string) => ctx.status.metrics.find((m) => m.id === id)?.kind
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    const items = data.data?.items ?? []
    return q ? items.filter((e) => `${e.name ?? ''} ${e.id}`.toLowerCase().includes(q)) : items
  }, [data.data, search])
  const tot = data.data?.totals ?? {}
  const metricIds = data.data?.metrics ?? []
  const canBudget = level !== 'ad'

  const toggleSel = (id: string, on: boolean) => {
    const next = new Set(selected)
    if (on) next.add(id)
    else next.delete(id)
    setSelected(next)
  }
  const chosen = rows.filter((r) => selected.has(r.id))
  const bulk = (operation: AdStatus): Pending => ({
    kind: 'status',
    ids: chosen.map((c) => c.id),
    names: chosen.map((c) => c.name ?? c.id),
    operation,
  })

  const lines = (p: Pending): ConfirmLine[] => {
    if (p.kind === 'status') {
      return [
        { label: t('Acción'), value: p.operation === 'ENABLE' ? 'ENCENDER (empieza a gastar)' : 'PAUSAR' },
        { label: LEVEL_LABEL[level], value: p.names.join(', ') },
      ]
    }
    if (p.kind === 'budget') {
      return [
        { label: LEVEL_ONE[level], value: p.entity.name ?? p.entity.id },
        { label: t('Presupuesto actual'), value: formatMoney(p.entity.budget) },
        { label: t('Presupuesto nuevo'), value: formatMoney(p.budget) },
        { label: t('Tope permitido'), value: formatMoney(cap) },
      ]
    }
    return [
      { label: t('Nombre'), value: p.name },
      { label: t('Objetivo'), value: t(OBJECTIVE_LABEL[p.objective] ?? p.objective) },
      { label: t('Presupuesto'), value: `${t(BUDGET_MODE_LABEL[p.budgetMode] ?? p.budgetMode)}${p.budget ? ` · ${formatMoney(p.budget)}` : ''}` },
      { label: t('Estado inicial'), value: 'APAGADA' },
    ]
  }

  async function execute() {
    if (!pending) return
    if (pending.kind === 'status') {
      await tiktokAds.setStatus(ctx.advertiserId, level, pending.ids, pending.operation)
      setSelected(new Set())
      const n = pending.ids.length
      setNotice(`${n} ${n === 1 ? 'elemento' : t('elementos')} ${pending.operation === 'ENABLE' ? 'encendido(s)' : 'pausado(s)'}.`)
    } else if (pending.kind === 'budget') {
      await tiktokAds.updateBudget(ctx.advertiserId, level as 'campaign' | 'adgroup', pending.entity.id, pending.budget)
      setBudgetEdit(null)
      setNotice(t('Presupuesto de «{{v}}» actualizado a {{formatMoney}}.', { v: pending.entity.name ?? pending.entity.id, formatMoney: formatMoney(pending.budget) }))
    } else {
      const out = await tiktokAds.createCampaign(ctx.advertiserId, {
        name: pending.name,
        objective: pending.objective,
        budget_mode: pending.budgetMode,
        budget: pending.budget,
      })
      setShowCreate(false)
      setForm({ name: '', objective: 'TRAFFIC', budgetMode: 'BUDGET_MODE_DAY', budget: '' })
      setNotice(out.note)
    }
    setReload((n) => n + 1)
  }

  const needsBudget = form.budgetMode !== 'BUDGET_MODE_INFINITE'
  const formBudget = Number(form.budget)
  const createInvalid = !form.name.trim() || (needsBudget && !(formBudget > 0)) || (cap != null && formBudget > cap)
  const writeTitle = ctx.canWrite ? undefined : t('No tienes permiso de escritura (o el servidor está congelado)')
  const dialogTitle =
    pending?.kind === 'create' ? t('Crear campaña') : pending?.kind === 'budget' ? t('Cambiar presupuesto') : pending?.operation === 'ENABLE' ? t('Encender') : t('Pausar')
  const enabling = pending?.kind === 'status' && pending.operation === 'ENABLE'

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex gap-1" role="group" aria-label={t('Nivel')}>
          {(['campaign', 'adgroup', 'ad'] as const).map((l) => (
            <button
              key={l}
              type="button"
              aria-pressed={level === l}
              className={`${CHIP} ${level === l ? ACTIVE : ''}`}
              onClick={() => {
                setLevel(l)
                setSelected(new Set())
              }}
            >
              {LEVEL_LABEL[l]}
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Métricas de')}</span>
          <select className={SELECT} value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {RANGES.map((r) => (
              <option key={r} value={r}>{t('últimos {{r}} días', { r })}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Estado')}</span>
          <select className={SELECT} value={filter} onChange={(e) => setFilter(e.target.value as AdStatus | '')}>
            <option value="">{t('Todos')}</option>
            <option value="ENABLE">{t('Activos')}</option>
            <option value="DISABLE">{t('Pausados')}</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted-foreground text-xs">{t('Buscar')}</span>
          <Input className="w-56" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Nombre o ID')} />
        </label>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" disabled={!ctx.canWrite || chosen.length === 0} title={writeTitle} onClick={() => setPending(bulk('DISABLE'))}>{t('Pausar ({{length}})', { length: chosen.length })}</Button>
          <Button type="button" variant="outline" size="sm" disabled={!ctx.canWrite || chosen.length === 0} title={writeTitle} onClick={() => setPending(bulk('ENABLE'))}>{t('Encender ({{length}})', { length: chosen.length })}</Button>
          <Button type="button" size="sm" disabled={!ctx.canWrite} title={writeTitle} onClick={() => setShowCreate(!showCreate)}>
            {t('Nueva campaña')}
          </Button>
        </div>
      </div>

      {showCreate && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t('Nueva campaña')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Callout tone="info">
              {t('La campaña se crea apagada y vacía. Los grupos de anuncios y anuncios se arman después; enciéndela cuando esté lista.')}
            </Callout>
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Nombre')}</span>
                <Input className="w-64" maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Objetivo')}</span>
                <select className={SELECT} value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })}>
                  {ctx.status.objectives.map((o) => (
                    <option key={o} value={o}>
                      {t(OBJECTIVE_LABEL[o] ?? o)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Presupuesto')}</span>
                <select className={SELECT} value={form.budgetMode} onChange={(e) => setForm({ ...form, budgetMode: e.target.value })}>
                  {ctx.status.budget_modes.map((m) => (
                    <option key={m} value={m}>
                      {t(BUDGET_MODE_LABEL[m] ?? m)}
                    </option>
                  ))}
                </select>
              </label>
              {needsBudget && (
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-muted-foreground text-xs">{t('Monto (máx. {{formatMoney}})', { formatMoney: formatMoney(cap) })}</span>
                  <Input
                    className="w-32"
                    type="number"
                    min={1}
                    step="0.01"
                    value={form.budget}
                    aria-invalid={form.budget !== '' && createInvalid}
                    onChange={(e) => setForm({ ...form, budget: e.target.value })}
                  />
                </label>
              )}
              <Button
                type="button"
                disabled={createInvalid}
                onClick={() => setPending({ kind: 'create', name: form.name.trim(), objective: form.objective, budgetMode: form.budgetMode, budget: needsBudget ? formBudget : null })}
              >
                {t('Revisar y crear')}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {notice && <Callout tone="info">{notice}</Callout>}
      <ErrorAlert message={data.error} />
      <Problems list={data.data?.problems} />
      {data.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}

      {data.data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi title={t('Gasto')} value={formatMoney(tot.spend)} />
            <Kpi title={t('Clics')} value={formatInt(tot.clicks)} hint={t('CTR {{formatMetric}}', { formatMetric: formatMetric('pct', tot.ctr) })} />
            <Kpi title={t('Conversiones')} value={formatInt(tot.conversion)} />
            <Kpi title={t('Costo por conversión')} value={formatMoney(tot.cost_per_conversion)} />
          </div>
          {rows.length === 0 ? (
            <Callout tone="info">
              {data.data.items.length === 0 ? t('Esta cuenta no tiene {{toLowerCase}} todavía.', { toLowerCase: LEVEL_LABEL[level].toLowerCase() }) : t('Ningún resultado con ese filtro.')}
            </Callout>
          ) : (
            <DataTable
              maxHeight="max-h-[32rem]"
              head={
                <>
                  <th className={TH}>
                    <input
                      type="checkbox"
                      aria-label={t('Elegir todo')}
                      checked={rows.every((r) => selected.has(r.id))}
                      onChange={(e) => setSelected(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())}
                    />
                  </th>
                  <th className={TH}>{t('Nombre')}</th>
                  <th className={TH}>{t('Estado')}</th>
                  {level === 'campaign' && <th className={TH}>{t('Objetivo')}</th>}
                  {canBudget && <th className={TH}>{t('Presupuesto')}</th>}
                  {metricIds.map((m) => (
                    <th key={m} className={`${TH} text-right`}>
                      {ctx.status.metrics.find((x) => x.id === m)?.label ?? m}
                    </th>
                  ))}
                </>
              }
            >
              {rows.map((e) => (
                <tr key={e.id} className="border-t">
                  <td className={TD}>
                    <input type="checkbox" aria-label={t('Elegir {{v}}', { v: e.name ?? e.id })} checked={selected.has(e.id)} onChange={(ev) => toggleSel(e.id, ev.target.checked)} />
                  </td>
                  <td className={TD}>
                    <div className="font-medium">{e.name ?? t('(sin nombre)')}</div>
                    <div className="text-muted-foreground font-mono text-[10px]">{e.id}</div>
                  </td>
                  <td className={TD}>
                    <StatusPill status={e.status} />
                  </td>
                  {level === 'campaign' && <td className={TD}>{t(OBJECTIVE_LABEL[e.objective ?? ''] ?? e.objective ?? '—')}</td>}
                  {canBudget && (
                    <td className={TD}>
                      {budgetEdit?.id === e.id ? (
                        <span className="flex items-center gap-1">
                          <Input
                            className="h-7 w-24"
                            type="number"
                            min={1}
                            step="0.01"
                            value={budgetEdit.value}
                            autoFocus
                            onChange={(ev) => setBudgetEdit({ id: e.id, value: ev.target.value })}
                          />
                          <Button
                            type="button"
                            size="xs"
                            disabled={!(Number(budgetEdit.value) > 0) || (cap != null && Number(budgetEdit.value) > cap)}
                            onClick={() => setPending({ kind: 'budget', entity: e, budget: Number(budgetEdit.value) })}
                          >
                            {t('Revisar')}
                          </Button>
                          <Button type="button" size="xs" variant="outline" aria-label={t('Cancelar')} onClick={() => setBudgetEdit(null)}>
                            ×
                          </Button>
                        </span>
                      ) : (
                        <span className="flex items-center gap-2">
                          {formatMoney(e.budget)}
                          <span className="text-muted-foreground text-[10px]">{e.budget_mode ? t(BUDGET_MODE_LABEL[e.budget_mode] ?? '') : ''}</span>
                          {ctx.canWrite && e.budget != null && (
                            <button type="button" className="text-blue-700 hover:underline dark:text-blue-300" onClick={() => setBudgetEdit({ id: e.id, value: String(e.budget) })}>
                              {t('Cambiar')}
                            </button>
                          )}
                        </span>
                      )}
                    </td>
                  )}
                  {metricIds.map((m) => (
                    <td key={m} className={`${TD} text-right tabular-nums`}>
                      {formatMetric(metricKind(m), e.metrics[m])}
                    </td>
                  ))}
                </tr>
              ))}
            </DataTable>
          )}
        </>
      )}

      <ConfirmDialog
        open={pending !== null}
        title={dialogTitle}
        lines={pending ? lines(pending) : []}
        danger={enabling}
        note={enabling ? t('Encender hace que TikTok empiece a gastar presupuesto.') : undefined}
        onConfirm={execute}
        onClose={() => setPending(null)}
      />
    </div>
  )
}
