import { useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, NumberField, Pill, PILL, Segmented } from '@/components/analytics/ui'
import { EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { t } from '@/i18n'
import {
  affiliatePlan,
  DEFAULT_PLAN_QUERY,
  type PlanAction,
  type PlanItem,
  type PlanReason,
  type ShowcaseIssue,
  type ShowcaseReviewRow,
} from '@/lib/affiliatePlan'
import { count, money } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'

import { CsvButton, PageTitle } from '../walmart/walmartUi'
import { clip } from './tiktokCatalogFormat'
import { ProductImage } from './tiktokCatalogUi'
import { PAGE_SIZE } from './tiktokCreatorFormat'
import { Pager, ScoreBar } from './tiktokCreatorUi'
import { NO_VALUE } from './tiktokFormat'

const TITLE_MAX = 60
const SHARE_MAX_PCT = 25
const SHOWCASE_LISTED = 8

const REASON_LABEL: Record<PlanReason, string> = {
  no_inventory: t('Sin inventario'),
  overlap: t('Ya vendemos algo equivalente'),
  low_commission: t('Comisión por unidad baja'),
  low_score: t('Puntaje bajo'),
  no_fit: t('No encaja con nuestro negocio'),
  unproven_demand: t('Demanda sin probar'),
}

const REASON_HINT: Record<PlanReason, string> = {
  no_inventory: t('TikTok no tiene unidades para surtir pedidos.'),
  overlap: t('Promoverlo competiría con un producto nuestro.'),
  low_commission: t('Cada venta deja menos que el mínimo.'),
  low_score: t('Queda por debajo del puntaje mínimo para vigilarlo.'),
  no_fit: t('No se parece a lo que vendemos.'),
  unproven_demand: t('Se ha vendido muy poco para fiarse del estimado.'),
}

const ISSUE_LABEL: Record<ShowcaseIssue, string> = {
  out_of_stock: t('Sin inventario'),
  rejected: t('Rechazado por TikTok'),
  hidden: t('Oculto'),
  commission_drop: t('Bajó la comisión'),
}

const actionOptions = (summary: { promote: number; watch: number; skip: number } | undefined): { value: PlanAction; label: string; count?: number }[] => [
  { value: 'promote', label: t('Promover'), count: summary?.promote },
  { value: 'watch', label: t('Vigilar'), count: summary?.watch },
  { value: 'skip', label: t('Descartar'), count: summary?.skip },
]

const ACTION_NOTE: Record<PlanAction, string> = {
  promote: t('Tienen inventario, comisión suficiente, demanda probada y no compiten con nada nuestro. Ordenados por comisión mensual estimada.'),
  watch: t('Prometen, pero aún no cumplen todo: poca demanda probada o un puntaje intermedio. Revísalos cada semana.'),
  skip: t('No conviene promoverlos ahora. El motivo decisivo aparece en cada fila.'),
}

const pctText = (rate: number | null) => (rate == null ? NO_VALUE : `${(rate * 100).toFixed(1)}%`)

function IssuePills({ issues, dropPct }: { issues: ShowcaseIssue[]; dropPct: number | null }) {
  return (
    <span className="flex flex-wrap gap-1">
      {issues.map((i) => (
        <Pill
          key={i}
          className={i === 'commission_drop' ? PILL.amber : PILL.red}
          label={i === 'commission_drop' && dropPct != null ? t('Comisión −{{pct}} %', { pct: Math.round(dropPct) }) : ISSUE_LABEL[i]}
        />
      ))}
    </span>
  )
}

function ShowcaseReview({ rows, total }: { rows: ShowcaseReviewRow[]; total: number }) {
  const shown = rows.slice(0, SHOWCASE_LISTED)
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Vitrina: qué revisar ({{n}} de {{total}})', { n: count(rows.length), total: count(total) })}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {rows.length === 0 ? (
          <p className="text-muted-foreground text-sm">{total === 0 ? t('Aún no hay productos en la vitrina.') : t('Todo en orden: ningún producto de la vitrina necesita atención.')}</p>
        ) : (
          <ul className="divide-y">
            {shown.map((r) => (
              <li key={r.product_id} className="flex items-center gap-3 py-2">
                <ProductImage src={r.image_url} title={r.title} className="size-10 shrink-0" />
                <span className="min-w-0 flex-1 space-y-1">
                  <span className="block truncate text-sm">{clip(r.title ?? r.product_id, TITLE_MAX)}</span>
                  <IssuePills issues={r.issues} dropPct={r.commission_drop_pct} />
                </span>
                <span className="text-muted-foreground text-xs whitespace-nowrap">{pctText(r.commission_rate)}</span>
              </li>
            ))}
          </ul>
        )}
        {rows.length > SHOWCASE_LISTED && <p className="text-muted-foreground text-xs">{t('Y {{n}} más. Ábrelos en la sección Vitrina.', { n: count(rows.length - SHOWCASE_LISTED) })}</p>}
      </CardContent>
    </Card>
  )
}

function PlanTable({ rows, action }: { rows: PlanItem[]; action: PlanAction }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t('Producto')}</TableHead>
            <TableHead>{t('Categoría')}</TableHead>
            <TableHead className="text-right">{t('Comisión')}</TableHead>
            <TableHead className="text-right">{t('Unidades al mes')}</TableHead>
            <TableHead className="text-right">{t('Estimado al mes')}</TableHead>
            <TableHead>{t('Puntaje')}</TableHead>
            {action !== 'promote' && <TableHead>{t('Motivo')}</TableHead>}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((p) => (
            <TableRow key={p.product_id}>
              <TableCell>
                <span className="flex items-center gap-2">
                  <ProductImage src={p.image_url} title={p.title} className="size-10" />
                  <span className="space-y-1">
                    {p.detail_link ? (
                      <a href={p.detail_link} target="_blank" rel="noreferrer" className="block hover:underline">
                        {clip(p.title ?? p.product_id, TITLE_MAX)}
                      </a>
                    ) : (
                      <span className="block">{clip(p.title ?? p.product_id, TITLE_MAX)}</span>
                    )}
                    {p.is_new && <Pill className={PILL.blue} label={t('Nuevo')} />}
                  </span>
                </span>
              </TableCell>
              <TableCell>{clip(p.category_leaf, TITLE_MAX) || NO_VALUE}</TableCell>
              <TableCell className="text-right">
                {pctText(p.commission_rate)}
                <span className="text-muted-foreground block text-xs">{t('{{v}} / unidad', { v: money(p.commission_per_unit) })}</span>
              </TableCell>
              <TableCell className="text-right">{count(p.monthly_units)}</TableCell>
              <TableCell className="text-right font-medium">{money(p.estimated_monthly_commission)}</TableCell>
              <TableCell className="min-w-32">
                <ScoreBar score={p.score} />
              </TableCell>
              {action !== 'promote' && (
                <TableCell>
                  {p.reasons[0] ? (
                    <span title={REASON_HINT[p.reasons[0]]}>
                      <Pill className={action === 'watch' ? PILL.amber : PILL.slate} label={REASON_LABEL[p.reasons[0]]} />
                    </span>
                  ) : (
                    NO_VALUE
                  )}
                  {p.reasons[0] === 'overlap' && p.equivalent && <span className="text-muted-foreground block text-xs">{clip(p.equivalent.title, TITLE_MAX)}</span>}
                </TableCell>
              )}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

const csvRow = (p: PlanItem) => ({
  Producto: p.title,
  ID: p.product_id,
  Categoría: p.category_leaf,
  'Comisión (%)': p.commission_rate == null ? null : Number((p.commission_rate * 100).toFixed(2)),
  'Comisión por unidad': p.commission_per_unit,
  Precio: p.price,
  'Unidades vendidas': p.units_sold,
  'Unidades al mes': p.monthly_units,
  'Estimado al mes': p.estimated_monthly_commission,
  Puntaje: p.score,
  Motivo: p.reasons[0] ? REASON_LABEL[p.reasons[0]] : null,
  Enlace: p.detail_link,
})

export function TikTokCreatorPlan() {
  const scope = useScopeDescription()
  const [action, setAction] = useState<PlanAction>('promote')
  const [page, setPage] = useState(0)
  const [sharePct, setSharePct] = useState<number>(DEFAULT_PLAN_QUERY.sharePct)
  const [minScore, setMinScore] = useState<number>(DEFAULT_PLAN_QUERY.minScore)
  const [minCommission, setMinCommission] = useState<number>(DEFAULT_PLAN_QUERY.minCommission)
  const [minUnits, setMinUnits] = useState<number>(DEFAULT_PLAN_QUERY.minUnits)

  const plan = useAsync(
    () => affiliatePlan.get({ action, sharePct, minScore, minCommission, minUnits, limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
    [action, sharePct, minScore, minCommission, minUnits, page],
  )
  const data = plan.data
  const summary = data?.summary
  const pages = Math.ceil((data?.total ?? 0) / PAGE_SIZE)
  const dirty = sharePct !== DEFAULT_PLAN_QUERY.sharePct || minScore !== DEFAULT_PLAN_QUERY.minScore || minCommission !== DEFAULT_PLAN_QUERY.minCommission || minUnits !== DEFAULT_PLAN_QUERY.minUnits

  // Cambiar un supuesto cambia quién entra en cada lista: se vuelve a la primera página.
  const assume = (set: (v: number) => void) => (v: number) => {
    set(v)
    setPage(0)
  }
  const reset = () => {
    setSharePct(DEFAULT_PLAN_QUERY.sharePct)
    setMinScore(DEFAULT_PLAN_QUERY.minScore)
    setMinCommission(DEFAULT_PLAN_QUERY.minCommission)
    setMinUnits(DEFAULT_PLAN_QUERY.minUnits)
    setPage(0)
  }

  return (
    <div className="space-y-6">
      <PageTitle title={t('Plan de afiliados')} scope={scope} note={t('Qué productos del catálogo de Creator conviene promover, vigilar o descartar. Solo lectura.')} />

      <ErrorAlert message={plan.error} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Para promover')} value={summary ? count(summary.promote) : NO_VALUE} hint={summary ? t('de {{n}} productos puntuados', { n: count(summary.products) }) : undefined} />
        <Kpi title={t('Comisión mensual estimada')} value={summary ? money(summary.promote_monthly_estimate) : NO_VALUE} hint={t('si promovemos toda la lista, con el supuesto de abajo')} />
        <Kpi title={t('Vitrina por revisar')} value={summary ? count(summary.showcase_issues) : NO_VALUE} hint={summary ? t('de {{n}} productos en la vitrina', { n: count(summary.showcase_products) }) : undefined} />
        <Kpi title={t('Comisión ganada ({{days}} días)', { days: summary?.earned_days ?? 90 })} value={summary ? money(summary.earned_commission) : NO_VALUE} hint={summary ? t('{{n}} pedidos de afiliado', { n: count(summary.earned_orders) }) : undefined} />
      </div>

      <Card>
        <CardHeader className="space-y-3">
          <CardTitle>{t('Supuestos del plan')}</CardTitle>
          <div className="flex flex-wrap items-end gap-3">
            <NumberField label={t('Parte de la demanda que lograríamos')} value={sharePct} onCommit={assume(setSharePct)} min={0.1} max={SHARE_MAX_PCT} step={0.5} suffix="%" />
            <NumberField label={t('Puntaje mínimo')} value={minScore} onCommit={assume(setMinScore)} min={0} max={100} />
            <NumberField label={t('Comisión mínima por unidad')} value={minCommission} onCommit={assume(setMinCommission)} min={0} step={0.5} suffix="USD" />
            <NumberField label={t('Unidades vendidas mínimas')} value={minUnits} onCommit={assume(setMinUnits)} min={0} />
            {dirty && (
              <button type="button" onClick={reset} className="text-muted-foreground hover:text-foreground rounded border px-2 py-1.5 text-xs hover:bg-slate-100 dark:hover:bg-slate-800">
                {t('Restablecer supuestos')}
              </button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <Callout tone="info">{t('El estimado es una suposición, no una promesa: comisión por unidad × unidades al mes × la parte de la demanda que lograríamos. Confirma estos valores con el equipo antes de decidir.')}</Callout>
        </CardContent>
      </Card>

      {data && <ShowcaseReview rows={data.showcase_review} total={data.summary.showcase_products} />}

      <Card>
        <CardHeader className="space-y-3">
          <CardTitle>{t('Productos ({{count}})', { count: count(data?.total) })}</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              value={action}
              options={actionOptions(summary)}
              onChange={(v) => {
                setAction(v)
                setPage(0)
              }}
              label={t('Decisión del plan')}
            />
            <CsvButton filename={`tiktok-creator-plan-${action}.csv`} rows={(data?.items ?? []).map(csvRow)} />
          </div>
          <Hint>{ACTION_NOTE[action]}</Hint>
        </CardHeader>
        <CardContent>
          {plan.loading && !data && <div className="text-muted-foreground text-sm">{t('Cargando…')}</div>}
          {data && data.items.length === 0 && <EmptyChart>{t('Ningún producto en esta lista con los supuestos actuales.')}</EmptyChart>}
          {data && data.items.length > 0 && (
            <div aria-busy={plan.loading}>
              <PlanTable rows={data.items} action={action} />
              <Pager page={page} pages={pages} onChange={setPage} />
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
