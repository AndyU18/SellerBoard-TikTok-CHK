import { useState } from 'react'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, percent } from '@/lib/format'
import { priceElasticity, type DepthBucket, type ElasticityDecision, type ElasticityEffect, type ElasticityReason } from '@/lib/priceElasticity'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const FEE_OPTIONS = [0.05, 0.1, 0.15, 0.2, 0.25]
const LOW_WEEKS = 5 // tramos con menos semanas que esto se atenúan: un promedio de 2 semanas no es una curva

const effectLabel = (e: ElasticityEffect) => ({ responds: t('Responde'), no_response: t('Sin señal'), inverse: t('Inversa (confusión)') })[e]
const decisionLabel = (d: ElasticityDecision) => ({ pays: t('Conviene descontar'), loses: t('No compensa'), no_cost: t('Falta costo') })[d]
const reasonLabel = (r: ElasticityReason) =>
  ({ few_weeks: t('Pocas semanas'), few_units: t('Pocas unidades'), no_variation: t('Descuento sin variación'), singular: t('No estimable') })[r]

const effectClass = (e: ElasticityEffect) =>
  e === 'responds' ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300' : e === 'inverse' ? 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300' : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200'
const decisionClass = (d: ElasticityDecision) => (d === 'pays' ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300' : d === 'loses' ? 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300' : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200')

const bucketLabel = (b: DepthBucket) => (b.hi == null ? t('{{lo}}+ pts', { lo: b.lo }) : t('{{lo}}–{{hi}} pts', { lo: b.lo, hi: b.hi }))
const num = (v: number | null | undefined, digits = 2) => (v == null ? '—' : v.toFixed(digits))

function Kpi({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-slate-100">{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function PriceElasticity() {
  const { range, account } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''
  const [fee, setFee] = useState(0.15)

  const report = useAsync(() => priceElasticity.report({ start, end, account, fee_rate: fee }), [start, end, account, fee])
  const d = report.data
  const sm = d?.summary
  const pooled = d?.pooled
  const rows = d?.skus ?? []
  const curve = pooled?.curve ?? []
  const maxIndex = Math.max(1, ...curve.map((b) => b.index ?? 0))
  const none = t('No hay ventas en este periodo.')

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Elasticidad de precio')}</h1>
        <label className="text-muted-foreground flex items-center gap-2 text-sm">
          {t('Comisión supuesta')}
          <select className="bg-background rounded-md border px-2 py-1 text-sm" value={fee} onChange={(e) => setFee(Number(e.target.value))}>
            {FEE_OPTIONS.map((f) => (
              <option key={f} value={f}>
                {percent(f)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Hint>
        {t('Cuánto cambian las unidades por cada punto de descuento del vendedor, comparando cada SKU semana a semana contra el resto del catálogo (así se separa la temporada) y controlando el subsidio de la plataforma. Un SKU se mide con {{weeks}} semanas, {{units}} unidades y variación real del descuento; el efecto es fiable con |t| de {{t}} o más. Es observacional: sirve para ordenar pruebas de precio, no como prueba.', {
          weeks: sm?.min_weeks ?? 6,
          units: sm?.min_units ?? 30,
          t: sm?.t_reliable ?? 2,
        })}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi
          title={t('Unidades por punto de descuento')}
          value={pooled?.uplift_per_point == null ? '—' : `${pooled.uplift_per_point > 0 ? '+' : ''}${percent(pooled.uplift_per_point)}`}
          hint={pooled ? (pooled.reliable ? t('Efecto global fiable') : t('Sin señal clara en el conjunto')) : undefined}
        />
        <Kpi
          title={t('Elasticidad implícita')}
          value={num(pooled?.elasticity)}
          hint={pooled ? t('t {{t}} · R² {{r2}} · {{n}} semanas-SKU', { t: num(pooled.t), r2: num(pooled.r2, 2), n: count(pooled.observations) }) : undefined}
        />
        <Kpi title={t('SKU medidos')} value={sm ? `${count(sm.measured)} / ${count(sm.skus)}` : '—'} hint={sm ? t('{{n}} responden al descuento', { n: sm.responds }) : undefined} />
        <Kpi title={t('Descuento que compensa')} value={sm ? count(sm.pays) : '—'} hint={sm ? t('{{n}} no compensan con la comisión supuesta', { n: sm.loses }) : undefined} />
      </div>

      <Card>
        <CardContent className="pt-4">
          <h2 className="mb-1 text-sm font-semibold">{t('Unidades relativas por nivel de descuento')}</h2>
          <p className="text-muted-foreground mb-3 text-xs">{t('1.00 = el promedio de cada SKU. Los tramos con pocas semanas se atenúan: son ruido más que curva.')}</p>
          {curve.every((b) => b.index == null) ? (
            <p className="text-muted-foreground py-6 text-center text-sm">{report.loading ? t('Cargando…') : none}</p>
          ) : (
            <div className="space-y-1.5">
              {curve.map((b) => (
                <div key={b.lo} className={`flex items-center gap-3 text-sm ${b.weeks < LOW_WEEKS ? 'opacity-50' : ''}`}>
                  <span className="w-24 shrink-0 text-right tabular-nums">{bucketLabel(b)}</span>
                  <div className="relative h-5 flex-1 rounded bg-slate-100 dark:bg-slate-800">
                    <div className="absolute h-5 rounded bg-blue-500" style={{ width: `${((b.index ?? 0) / maxIndex) * 100}%` }} />
                    <div className="absolute h-5 border-r-2 border-slate-900/60" style={{ width: `${(1 / maxIndex) * 100}%` }} />
                  </div>
                  <span className="w-14 text-right tabular-nums">{b.index == null ? '—' : b.index.toFixed(2)}</span>
                  <span className="text-muted-foreground w-24 text-xs">{t('{{n}} semanas', { n: b.weeks })}</span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Por SKU')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('SKU')}</TableHead>
                <TableHead className="text-right">{t('Semanas')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
                <TableHead className="text-right">{t('Descuento medio')}</TableHead>
                <TableHead className="text-right">{t('Unidades por punto')}</TableHead>
                <TableHead className="text-right">{'t'}</TableHead>
                <TableHead className="text-right">{t('Elasticidad')}</TableHead>
                <TableHead className="text-right">{t('Equilibrio por punto')}</TableHead>
                <TableHead>{t('Efecto')}</TableHead>
                <TableHead>{t('Decisión')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={10} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.sku} className={r.status === 'ok' ? undefined : 'text-muted-foreground'}>
                  <TableCell className="max-w-64">
                    <div className="font-medium whitespace-nowrap">{r.sku}</div>
                    {r.name && <div className="text-muted-foreground truncate text-xs">{r.name}</div>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.weeks)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(r.units)}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.seller_depth == null ? '—' : `${num(r.seller_depth, 1)} pts`}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.uplift_per_point == null ? '—' : `${r.uplift_per_point > 0 ? '+' : ''}${percent(r.uplift_per_point)}`}</TableCell>
                  <TableCell className="text-right tabular-nums">{num(r.t)}</TableCell>
                  <TableCell className="text-right tabular-nums">{num(r.elasticity)}</TableCell>
                  <TableCell className="text-right tabular-nums" title={r.cost == null ? undefined : t('Costo {{cost}}', { cost: money(r.cost) })}>
                    {r.breakeven == null ? '—' : `+${percent(r.breakeven)}`}
                  </TableCell>
                  <TableCell className="whitespace-nowrap">
                    {r.effect ? (
                      <span className={`rounded-full px-1.5 text-[10px] font-medium ${effectClass(r.effect)}`}>{effectLabel(r.effect)}</span>
                    ) : (
                      r.reason && <span className="text-xs">{reasonLabel(r.reason)}</span>
                    )}
                  </TableCell>
                  <TableCell className="whitespace-nowrap">
                    {r.decision && <span className={`rounded-full px-1.5 text-[10px] font-medium ${decisionClass(r.decision)}`}>{decisionLabel(r.decision)}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">
            {t('"Equilibrio por punto" es la subida de unidades que cada punto de descuento necesita para no restar utilidad (con el costo del producto y la comisión supuesta). "Inversa" significa que las ventas bajaron cuando subió el descuento: casi siempre es una campaña, un lanzamiento o el stock, no el precio. Semanas sin ventas no se pueden medir porque no tienen precio.')}
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
