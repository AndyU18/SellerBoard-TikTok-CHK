import { useState } from 'react'
import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, percent } from '@/lib/format'
import { promoEffect, type CouponFlag, type PromoReason, type PromoVerdict } from '@/lib/promoEffect'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const verdictLabel = (v: PromoVerdict) =>
  ({ paid_off: t('Dejó utilidad'), gave_away: t('Regaló margen'), neutral: t('Sin efecto claro'), insufficient: t('Sin datos suficientes') })[v]

const verdictTone: Record<PromoVerdict, string> = {
  paid_off: 'bg-emerald-100 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300',
  gave_away: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300',
  neutral: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200',
  insufficient: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400',
}

const reasonLabel = (r: PromoReason | null) =>
  r
    ? ({
        no_dates: t('Sin fechas'),
        not_started: t('Aún no empieza'),
        too_short: t('Dura menos de 3 días'),
        no_history: t('No hay ventas antes de la promoción'),
        low_volume: t('Muy pocas unidades'),
      })[r]
    : ''

const couponFlagLabel = (f: CouponFlag) => ({ unused: t('Nadie lo reclama'), low_redeem: t('Se canjea poco') })[f]

const typeLabel = (type: string | null) => {
  const known: Record<string, string> = {
    FIXED_PRICE: t('Precio fijo'),
    FLASHSALE: t('Oferta relámpago'),
    CREATOR_LIVE_FLASHSALE: t('Oferta relámpago en LIVE'),
    CREATOR_EXCLUSIVE_PRICE: t('Precio exclusivo de creador'),
    DIRECT_DISCOUNT: t('Descuento directo'),
    BUY_MORE_SAVE_MORE: t('Compra más, ahorra más'),
    SHIPPING_DISCOUNT: t('Descuento de envío'),
  }
  return (type && known[type]) || type || '—'
}

function Kpi({ title, value, tone = 'plain', hint }: { title: string; value: string; tone?: 'bad' | 'plain'; hint?: string }) {
  return (
    <div className="rounded-lg border bg-white p-3 shadow-xs dark:bg-slate-900">
      <div className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{title}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${tone === 'bad' ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-slate-100'}`}>{value}</div>
      {hint && <div className="text-muted-foreground mt-0.5 text-[11px]">{hint}</div>}
    </div>
  )
}

export function PromoEffect() {
  const report = useAsync(() => promoEffect.report(), [])
  const [filter, setFilter] = useState<PromoVerdict | 'all' | 'reliable'>('all')
  const d = report.data
  const sm = d?.summary
  const rows = (d?.promotions ?? []).filter((p) => (filter === 'all' ? true : filter === 'reliable' ? p.reliable : p.verdict === filter))
  const last = d?.by_month[d.by_month.length - 1]
  const none = t('No hay datos para mostrar.')

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Efecto de promociones y cupones')}</h1>
      <Hint>
        {t('Mide si cada promoción dejó utilidad o regaló margen: compara sus primeros 30 días contra los 30 previos y descuenta lo que le pasó al resto del catálogo. Es una comparación, no una prueba: la publicidad y los creadores de esos días también cuentan. "Fiable" quiere decir que ninguna otra promoción corría sobre los mismos productos; solo esas se suman.')}
      </Hint>
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Descuento sobre la venta bruta')} value={last ? percent(last.rate) : '—'} tone={last && (last.rate ?? 0) > 0.3 ? 'bad' : 'plain'} hint={last ? t('mes {{month}}: {{amount}} regalados', { month: last.month, amount: money(last.discount) }) : undefined} />
        <Kpi title={t('Promociones evaluadas')} value={sm ? `${count(sm.judged)} / ${count(sm.promotions)}` : '—'} hint={sm ? t('{{paid}} dejaron utilidad · {{gave}} regalaron margen', { paid: sm.paid_off, gave: sm.gave_away }) : undefined} />
        <Kpi title={t('Con efecto aislable')} value={sm ? count(sm.reliable) : '—'} hint={t('sin otras promociones encimadas')} />
        <Kpi title={t('Costo estimado de cupones')} value={sm ? money(sm.coupon_est_cost) : '—'} hint={sm ? t('{{redeemed}} canjes · {{flagged}} cupones a revisar', { redeemed: count(sm.coupon_redeemed), flagged: sm.coupon_flagged }) : undefined} />
      </div>

      {sm && sm.judged > 0 && sm.reliable === 0 && (
        <Hint>{t('Ninguna promoción se puede aislar con confianza: todas corrieron al mismo tiempo que otras sobre los mismos productos o sobre una tienda que apenas crecía. Los veredictos de abajo son orientativos y no se suman.')}</Hint>
      )}

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Descuento por mes')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Mes')}</TableHead>
                <TableHead className="text-right">{t('Venta bruta')}</TableHead>
                <TableHead className="text-right">{t('Descuento')}</TableHead>
                <TableHead className="text-right">{t('% de descuento')}</TableHead>
                <TableHead className="text-right">{t('Unidades')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_month ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-8 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {(d?.by_month ?? []).map((m) => (
                <TableRow key={m.month}>
                  <TableCell className="font-medium">{m.month}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(m.gross)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{money(m.discount)}</TableCell>
                  <TableCell className="text-right tabular-nums">{percent(m.rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(m.units)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Resumen por tipo de promoción')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead className="text-right">{t('Promociones')}</TableHead>
                <TableHead className="text-right">{t('Dejó utilidad')}</TableHead>
                <TableHead className="text-right">{t('Regaló margen')}</TableHead>
                <TableHead className="text-right">{t('Sin efecto claro')}</TableHead>
                <TableHead className="text-right">{t('Sin datos suficientes')}</TableHead>
                <TableHead className="text-right">{t('Utilidad incremental (fiables)')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.by_type ?? []).map((g) => (
                <TableRow key={g.type}>
                  <TableCell className="font-medium whitespace-nowrap">{typeLabel(g.type)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.promotions)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.paid_off)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.gave_away)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.neutral)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(g.insufficient)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{g.reliable > 0 ? money(g.incremental_profit) : '—'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">{t('Promociones')}</h2>
            <select className="bg-background rounded-md border px-2 py-1 text-sm" value={filter} onChange={(e) => setFilter(e.target.value as PromoVerdict | 'all' | 'reliable')}>
              <option value="all">{t('Todas')}</option>
              <option value="reliable">{t('Solo fiables')}</option>
              <option value="paid_off">{t('Dejó utilidad')}</option>
              <option value="gave_away">{t('Regaló margen')}</option>
              <option value="neutral">{t('Sin efecto claro')}</option>
              <option value="insufficient">{t('Sin datos suficientes')}</option>
            </select>
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Promoción')}</TableHead>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead>{t('Fechas')}</TableHead>
                <TableHead className="text-right">{t('Unidades antes → durante')}</TableHead>
                <TableHead className="text-right">{t('Ventas netas del control')}</TableHead>
                <TableHead className="text-right">{t('Utilidad esperada → real')}</TableHead>
                <TableHead className="text-right">{t('Efecto en utilidad')}</TableHead>
                <TableHead className="text-right">{t('Encimadas')}</TableHead>
                <TableHead>{t('Veredicto')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={9} className="text-muted-foreground py-10 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="max-w-xs truncate font-medium" title={p.title ?? p.id}>
                    {p.title ?? p.id}
                  </TableCell>
                  <TableCell className="text-muted-foreground text-xs whitespace-nowrap">{typeLabel(p.type)}</TableCell>
                  <TableCell className="text-xs whitespace-nowrap">
                    {p.begin ?? '—'} → {p.end ?? t('sin fin')}
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{p.verdict === 'insufficient' ? '—' : `${count(p.units_before)} → ${count(p.units_during)}`}</TableCell>
                  <TableCell className="text-right tabular-nums">{p.baseline_lift == null ? '—' : percent(p.baseline_lift)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{p.verdict === 'insufficient' ? '—' : `${money(p.profit_expected)} → ${money(p.profit_during)}`}</TableCell>
                  <TableCell className={`text-right whitespace-nowrap tabular-nums ${(p.incremental_profit ?? 0) < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{p.verdict === 'insufficient' ? '—' : money(p.incremental_profit)}</TableCell>
                  <TableCell className="text-right tabular-nums">{p.overlaps}</TableCell>
                  <TableCell className="whitespace-nowrap">
                    <span className={`rounded-full px-1.5 text-[10px] font-medium ${verdictTone[p.verdict]}`} title={p.reason ? reasonLabel(p.reason) : undefined}>
                      {verdictLabel(p.verdict)}
                    </span>
                    {p.verdict === 'insufficient' && p.reason && <span className="text-muted-foreground ml-1.5 text-[10px]">{reasonLabel(p.reason)}</span>}
                    {p.reliable && <span className="ml-1.5 rounded-full bg-blue-100 dark:bg-blue-950 px-1.5 text-[10px] font-medium text-blue-800 dark:text-blue-300">{t('Fiable')}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <h2 className="mb-2 text-sm font-semibold">{t('Cupones')}</h2>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Cupón')}</TableHead>
                <TableHead>{t('Descuento')}</TableHead>
                <TableHead>{t('Alcance')}</TableHead>
                <TableHead className="text-right">{t('Reclamados')}</TableHead>
                <TableHead className="text-right">{t('Canjeados')}</TableHead>
                <TableHead className="text-right">{t('Tasa de canje')}</TableHead>
                <TableHead className="text-right">{t('Costo estimado')}</TableHead>
                <TableHead>{t('Alerta')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(d?.coupons ?? []).length === 0 && (
                <TableRow>
                  <TableCell colSpan={8} className="text-muted-foreground py-8 text-center">
                    {report.loading ? t('Cargando…') : none}
                  </TableCell>
                </TableRow>
              )}
              {(d?.coupons ?? []).map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="max-w-xs truncate font-medium" title={c.title ?? c.id}>
                    {c.title ?? c.id}
                    {c.status && <span className="text-muted-foreground ml-1.5 text-[10px]">{c.status}</span>}
                  </TableCell>
                  <TableCell className="whitespace-nowrap tabular-nums">
                    {c.discount_type === 'PERCENT_OFF' ? `${c.percent ?? 0} %` : money(c.amount)}
                    {c.min_spend ? <span className="text-muted-foreground ml-1 text-xs">{t('desde {{amount}}', { amount: money(c.min_spend) })}</span> : null}
                  </TableCell>
                  <TableCell className="text-muted-foreground text-xs">{c.scope === 'FULL_SHOP' ? t('Toda la tienda') : t('Productos específicos')}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.claimed)}</TableCell>
                  <TableCell className="text-right tabular-nums">{count(c.redeemed)}</TableCell>
                  <TableCell className="text-right tabular-nums">{c.redemption_rate == null ? '—' : percent(c.redemption_rate)}</TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">{c.est_cost == null ? '—' : money(c.est_cost)}</TableCell>
                  <TableCell className="whitespace-nowrap">{c.flag && <span className="rounded-full bg-amber-100 dark:bg-amber-950 px-1.5 text-[10px] font-medium text-amber-800 dark:text-amber-300">{couponFlagLabel(c.flag)}</span>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-muted-foreground mt-2 text-xs">{t('El costo estimado es canjes por descuento fijo; en cupones de porcentaje depende del valor de cada orden y no se calcula. TikTok no dice qué ventas trajo cada cupón.')}</p>
        </CardContent>
      </Card>
    </div>
  )
}
