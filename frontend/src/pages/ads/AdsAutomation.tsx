import { useState } from 'react'

import { ConfirmDialog, DataTable, Problems, ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { SELECT, TD, TH, formatMetric, formatMoney } from '@/lib/adsFormat'
import {
  tiktokAds,
  type AdsContext,
  type ApplyResult,
  type EvaluateResponse,
  type Level,
  type Proposal,
  type Rule,
  type RuleAction,
  type RuleCondition,
  type RuleInput,
} from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { msg, t } from '@/i18n'

const ACTION_LABEL: Record<RuleAction, string> = {
  pause: msg('Pausar'),
  enable: msg('Encender'),
  budget_pct: msg('Cambiar presupuesto (%)'),
  notify: msg('Solo avisar'),
}
const LEVEL_LABEL: Record<Level, string> = { campaign: msg('Campañas'), adgroup: msg('Grupos de anuncios'), ad: msg('Anuncios') }
const OPS: RuleCondition['op'][] = ['>', '>=', '<', '<=', '==']

const blank = (): RuleInput => ({
  name: '',
  description: '',
  level: 'campaign',
  lookback_days: 3,
  min_spend: 20,
  conditions: [{ metric: 'spend', op: '>=', value: 20 }],
  action: 'pause',
  action_value: null,
  max_budget: null,
  enabled: true,
})

const keyOf = (p: { rule_id: number; entity_id: string }) => `${p.rule_id}:${p.entity_id}`

/** Reglas de optimización. Evalúan con datos de ahora y PROPONEN cambios; nada se aplica sin tu confirmación. */
export function AdsAutomation({ ctx }: { ctx: AdsContext }) {
  const [version, setVersion] = useState(0)
  const rules = useAsync(() => tiktokAds.rules(), [version])
  const [form, setForm] = useState<RuleInput | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [evaluation, setEvaluation] = useState<EvaluateResponse | null>(null)
  const [evaluating, setEvaluating] = useState(false)
  const [evalError, setEvalError] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [confirm, setConfirm] = useState(false)
  const [results, setResults] = useState<ApplyResult[] | null>(null)

  const metricLabel = (id: string) => ctx.status.metrics.find((m) => m.id === id)?.label ?? id
  const metricKind = (id: string) => ctx.status.metrics.find((m) => m.id === id)?.kind
  const list = rules.data ?? []
  const proposals = evaluation?.proposals ?? []
  const actionable = proposals.filter((p) => p.action !== 'notify')
  const chosen = actionable.filter((p) => selected.has(keyOf(p)))
  const manage = ctx.status.can_manage

  async function evaluate() {
    setEvaluating(true)
    setEvalError(null)
    setResults(null)
    try {
      const out = await tiktokAds.evaluate(ctx.advertiserId)
      setEvaluation(out)
      setSelected(new Set())
    } catch (e) {
      setEvalError(e instanceof Error ? e.message : String(e))
    } finally {
      setEvaluating(false)
    }
  }

  async function saveRule() {
    if (!form) return
    setFormError(null)
    try {
      const body: RuleInput = {
        ...form,
        name: form.name.trim(),
        description: form.description?.trim() || null,
        action_value: form.action === 'budget_pct' ? form.action_value : null,
        max_budget: form.action === 'budget_pct' ? form.max_budget : null,
      }
      if (editing) await tiktokAds.updateRule(editing, body)
      else await tiktokAds.createRule(body)
      setForm(null)
      setEditing(null)
      setVersion((v) => v + 1)
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e))
    }
  }

  async function removeRule(r: Rule) {
    if (!window.confirm(t('¿Borrar la regla «{{name}}»?', { name: r.name }))) return
    try {
      await tiktokAds.deleteRule(r.id)
      setVersion((v) => v + 1)
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e))
    }
  }

  async function toggleRule(r: Rule) {
    try {
      await tiktokAds.updateRule(r.id, { ...toInput(r), enabled: !r.enabled })
      setVersion((v) => v + 1)
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e))
    }
  }

  async function apply() {
    const out = await tiktokAds.applyRules(
      ctx.advertiserId,
      chosen.map((p) => ({ rule_id: p.rule_id, entity_id: p.entity_id })),
    )
    setResults(out.results)
    setSelected(new Set())
    setEvaluation(null)
  }

  const setCondition = (i: number, patch: Partial<RuleCondition>) =>
    form && setForm({ ...form, conditions: form.conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)) })

  const describe = (p: Proposal) =>
    p.action === 'budget_pct'
      ? `${formatMoney(Number(p.from))} → ${formatMoney(Number(p.to))}`
      : p.action === 'notify'
        ? t('Aviso')
        : `${p.from === 'ENABLE' ? t('Activa') : t('Pausada')} → ${p.to === 'ENABLE' ? t('Activa') : t('Pausada')}`

  return (
    <div className="space-y-4">
      <ReadOnlyNote canManage={ctx.status.can_manage} readOnly={ctx.status.read_only} />
      <Callout tone="info">
        {t('Las reglas no se ejecutan solas. Evalúas con los datos de ahora, revisas lo que propondrían y confirmas lo que quieres aplicar; el servidor vuelve a calcular cada cambio justo antes de enviarlo, respeta el tope de presupuesto y cada cambio queda en la bitácora.')}
      </Callout>
      <ErrorAlert message={rules.error} />

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">{t('Reglas ({{length}})', { length: list.length })}</CardTitle>
          <Button
            type="button"
            size="sm"
            disabled={!manage}
            title={manage ? undefined : t('Requiere el permiso ads.manage')}
            onClick={() => {
              setForm(blank())
              setEditing(null)
              setFormError(null)
            }}
          >
            {t('Nueva regla')}
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {list.length === 0 && !rules.loading ? (
            <p className="text-muted-foreground text-sm">
              {t('Aún no hay reglas. Ejemplos útiles: «pausar un anuncio que gastó $20 sin conversiones en 3 días», «subir 20 % el presupuesto si el costo por conversión es menor a $8».')}
            </p>
          ) : (
            <ul className="divide-y rounded-md border text-sm">
              {list.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 p-2">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">
                      {r.name} {!r.enabled && <Pill label={t('Apagada')} className={PILL.slate} />}
                    </div>
                    <div className="text-muted-foreground text-xs">
                      {t('{{v}} · últimos {{lookback_days}} día(s) · gasto mínimo {{formatMoney}} · {{join}} → {{v2}}{{v3}}', { v: t(LEVEL_LABEL[r.level]), lookback_days: r.lookback_days, formatMoney: formatMoney(r.min_spend), join: r.conditions.map((c) => `${metricLabel(c.metric)} ${c.op} ${c.value}`).join(' y '), v2: t(ACTION_LABEL[r.action]), v3: r.action === 'budget_pct' && r.action_value != null ? ` ${r.action_value > 0 ? '+' : ''}${r.action_value}%` : '' })}
                    </div>
                  </div>
                  {manage && (
                    <>
                      <Button type="button" size="sm" variant="outline" onClick={() => toggleRule(r)}>
                        {r.enabled ? t('Apagar') : t('Encender')}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setForm(toInput(r))
                          setEditing(r.id)
                          setFormError(null)
                        }}
                      >
                        {t('Editar')}
                      </Button>
                      <Button type="button" size="sm" variant="outline" onClick={() => removeRule(r)}>
                        {t('Borrar')}
                      </Button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {form && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{editing ? t('Editar regla') : t('Nueva regla')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Nombre')}</span>
                <Input className="w-72" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Aplica a')}</span>
                <select className={SELECT} value={form.level} onChange={(e) => setForm({ ...form, level: e.target.value as Level })}>
                  {(['campaign', 'adgroup', 'ad'] as const).map((l) => (
                    <option key={l} value={l} disabled={l === 'ad' && form.action === 'budget_pct'}>
                      {t(LEVEL_LABEL[l])}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Mirar los últimos (días)')}</span>
                <Input
                  className="w-24"
                  type="number"
                  min={1}
                  max={30}
                  value={form.lookback_days}
                  onChange={(e) => setForm({ ...form, lookback_days: Number(e.target.value) })}
                />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Gasto mínimo para juzgar ($)')}</span>
                <Input
                  className="w-28"
                  type="number"
                  min={0}
                  step="0.01"
                  value={form.min_spend}
                  onChange={(e) => setForm({ ...form, min_spend: Number(e.target.value) })}
                />
              </label>
            </div>

            <fieldset className="space-y-2 rounded-md border p-3">
              <legend className="px-1 text-xs font-medium">{t('Condiciones (todas deben cumplirse)')}</legend>
              {form.conditions.map((c, i) => (
                <div key={i} className="flex flex-wrap items-center gap-2">
                  <select className={SELECT} aria-label={t('Métrica')} value={c.metric} onChange={(e) => setCondition(i, { metric: e.target.value })}>
                    {ctx.status.metrics.map((m) => (
                      <option key={m.id} value={m.id}>
                        {t(m.label)}
                      </option>
                    ))}
                  </select>
                  <select
                    className={SELECT}
                    aria-label={t('Operador')}
                    value={c.op}
                    onChange={(e) => setCondition(i, { op: e.target.value as RuleCondition['op'] })}
                  >
                    {OPS.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                  <Input
                    className="w-28"
                    type="number"
                    step="any"
                    aria-label={t('Valor')}
                    value={c.value}
                    onChange={(e) => setCondition(i, { value: Number(e.target.value) })}
                  />
                  {form.conditions.length > 1 && (
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      aria-label={t('Quitar condición')}
                      onClick={() => setForm({ ...form, conditions: form.conditions.filter((_, j) => j !== i) })}
                    >
                      ×
                    </Button>
                  )}
                </div>
              ))}
              {form.conditions.length < 5 && (
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() => setForm({ ...form, conditions: [...form.conditions, { metric: 'conversion', op: '<=', value: 0 }] })}
                >
                  {t('+ Condición')}
                </Button>
              )}
            </fieldset>

            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-muted-foreground text-xs">{t('Entonces')}</span>
                <select
                  className={SELECT}
                  value={form.action}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      action: e.target.value as RuleAction,
                      level: e.target.value === 'budget_pct' && form.level === 'ad' ? 'adgroup' : form.level,
                    })
                  }
                >
                  {(Object.keys(ACTION_LABEL) as RuleAction[]).map((a) => (
                    <option key={a} value={a}>
                      {t(ACTION_LABEL[a])}
                    </option>
                  ))}
                </select>
              </label>
              {form.action === 'budget_pct' && (
                <>
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-muted-foreground text-xs">{t('Cambio % (−50 a 50)')}</span>
                    <Input
                      className="w-28"
                      type="number"
                      min={-50}
                      max={50}
                      value={form.action_value ?? ''}
                      onChange={(e) => setForm({ ...form, action_value: e.target.value === '' ? null : Number(e.target.value) })}
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-muted-foreground text-xs">{t('Tope al subir (opcional, $)')}</span>
                    <Input
                      className="w-32"
                      type="number"
                      min={1}
                      value={form.max_budget ?? ''}
                      onChange={(e) => setForm({ ...form, max_budget: e.target.value === '' ? null : Number(e.target.value) })}
                    />
                  </label>
                </>
              )}
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
                {t('Activa')}
              </label>
            </div>
            {formError && <Callout tone="danger">{formError}</Callout>}
            <div className="flex gap-2">
              <Button type="button" disabled={!form.name.trim()} onClick={saveRule}>
                {t('Guardar regla')}
              </Button>
              <Button type="button" variant="outline" onClick={() => setForm(null)}>
                {t('Cancelar')}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
      {!form && formError && <Callout tone="danger">{formError}</Callout>}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">{t('Evaluar ahora')}</CardTitle>
          <Button type="button" onClick={evaluate} disabled={evaluating || list.length === 0}>
            {evaluating ? t('Evaluando…') : t('Evaluar reglas activas')}
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          <ErrorAlert message={evalError} />
          {evaluation && (
            <>
              <Problems list={evaluation.problems} />
              <p className="text-muted-foreground text-sm">
                {t('{{rules_evaluated}} regla(s) evaluada(s) · {{length}} propuesta(s) · tope de presupuesto {{formatMoney}}', { rules_evaluated: evaluation.rules_evaluated, length: proposals.length, formatMoney: formatMoney(evaluation.budget_cap) })}
              </p>
              {proposals.length === 0 ? (
                <Callout tone="info">{t('Ninguna regla propone cambios con los datos de ahora.')}</Callout>
              ) : (
                <>
                  <DataTable
                    maxHeight="max-h-[26rem]"
                    head={
                      <>
                        <th className={TH}>
                          <span className="sr-only">{t('Elegir')}</span>
                        </th>
                        <th className={TH}>{t('Regla')}</th>
                        <th className={TH}>{t('Elemento')}</th>
                        <th className={TH}>{t('Acción')}</th>
                        <th className={TH}>{t('Cambio')}</th>
                        <th className={TH}>{t('Por qué')}</th>
                        <th className={`${TH} text-right`}>{t('Gasto')}</th>
                      </>
                    }
                  >
                    {proposals.map((p) => (
                      <tr key={keyOf(p)} className="border-t">
                        <td className={TD}>
                          {p.action !== 'notify' && (
                            <input
                              type="checkbox"
                              aria-label={t('Elegir {{v}}', { v: p.entity_name ?? p.entity_id })}
                              checked={selected.has(keyOf(p))}
                              onChange={(e) => {
                                const next = new Set(selected)
                                if (e.target.checked) next.add(keyOf(p))
                                else next.delete(keyOf(p))
                                setSelected(next)
                              }}
                            />
                          )}
                        </td>
                        <td className={TD}>{p.rule_name}</td>
                        <td className={TD}>
                          <div className="font-medium">{p.entity_name ?? p.entity_id}</div>
                          <div className="text-muted-foreground font-mono text-[10px]">{p.entity_id}</div>
                        </td>
                        <td className={TD}>{t(ACTION_LABEL[p.action])}</td>
                        <td className={TD}>{describe(p)}</td>
                        <td className={`${TD} max-w-72 truncate`} title={p.reason}>
                          {p.reason}
                        </td>
                        <td className={`${TD} text-right tabular-nums`}>{formatMetric(metricKind('spend'), p.metrics.spend)}</td>
                      </tr>
                    ))}
                  </DataTable>
                  <Button type="button" disabled={!ctx.canWrite || chosen.length === 0} onClick={() => setConfirm(true)}>{t('Aplicar seleccionadas ({{length}})', { length: chosen.length })}</Button>
                </>
              )}
            </>
          )}
          {results && (
            <div className="space-y-1 text-sm">
              <div className="font-medium">{t('Resultado: {{length}} aplicado(s), {{length2}} omitido(s), {{length3}} con error', { length: results.filter((r) => r.status === 'applied').length, length2: results.filter((r) => r.status === 'skipped').length, length3: results.filter((r) => r.status === 'failed').length })}</div>
              <ul className="list-disc pl-5">
                {results.map((r) => (
                  <li key={keyOf(r)} className={r.status === 'failed' ? 'text-red-700' : ''}>
                    {r.entity_id}: {r.status === 'applied' ? 'aplicado' : r.message}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirm}
        title={t('Aplicar cambios de las reglas')}
        danger
        lines={chosen.map((p) => ({ label: p.entity_name ?? p.entity_id, value: `${t(ACTION_LABEL[p.action])}: ${describe(p)}` }))}
        note={t('El servidor vuelve a evaluar cada regla con datos frescos: solo se ejecuta lo que sigue cumpliéndose en este momento.')}
        confirmLabel={t('Aplicar {{length}} cambio(s) en TikTok', { length: chosen.length })}
        onConfirm={apply}
        onClose={() => setConfirm(false)}
      />
    </div>
  )
}

/** Los campos editables de una regla guardada (sin id, dueño ni fechas). */
function toInput(r: Rule): RuleInput {
  return {
    name: r.name,
    description: r.description ?? '',
    level: r.level,
    lookback_days: r.lookback_days,
    min_spend: r.min_spend,
    conditions: r.conditions.map((c) => ({ ...c })),
    action: r.action,
    action_value: r.action_value,
    max_budget: r.max_budget,
    enabled: r.enabled,
  }
}
