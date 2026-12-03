// "Desempeño del vendedor" de Walmart: indicadores actuales contra su umbral + el componente con historial.
import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { useScopeDescription } from '@/components/PageHeader'
import { SellerPerformance } from '@/components/SellerPerformance'
import { Card, CardContent } from '@/components/ui/card'
import { api, type Filters, type PerformanceWindow } from '@/lib/api'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { PageTitle } from '@/pages/walmart/walmartUi'
import { msg, t } from '@/i18n'

type MetricKey = keyof Omit<PerformanceWindow, 'window_days'>
type Light = 'ok' | 'near' | 'bad' | 'info'

interface Indicator {
  key: MetricKey
  label: string
  explain: string
  /** 'min': debe estar sobre la meta; 'max': debe estar bajo la meta; sin meta: solo informativo. */
  goal?: { kind: 'min' | 'max'; target: string }
}

const DEFAULT_WINDOW_DAYS = 30
/** Puntos porcentuales de margen antes de que un indicador pase de ámbar a rojo. */
const NEAR_MARGIN_POINTS = 2

const INDICATORS: Indicator[] = [
  {
    key: 'ots',
    label: msg('Enviado a tiempo (OTS)'),
    explain: t('Porcentaje de pedidos que enviaste antes del plazo de envío que prometió Walmart.'),
    goal: { kind: 'min', target: 'ots' },
  },
  {
    key: 'otd',
    label: msg('Entregado a tiempo (OTD)'),
    explain: t('Porcentaje de pedidos que llegaron al cliente dentro de la fecha de entrega prometida.'),
    goal: { kind: 'min', target: 'otd' },
  },
  {
    key: 'vtr',
    label: msg('Guía válida (VTR)'),
    explain: t('Porcentaje de envíos con un número de rastreo válido que el transportista sí reconoce.'),
    goal: { kind: 'min', target: 'vtr' },
  },
  {
    key: 'cancellation_seller_fault',
    label: msg('Cancelaciones (tu culpa)'),
    explain: t('Pedidos que cancelaste tú, por ejemplo por falta de stock. Mientras más bajo, mejor.'),
    goal: { kind: 'max', target: 'cancellation_seller_fault' },
  },
  {
    key: 'refund_rate_seller_fault',
    label: msg('Reembolsos (tu culpa)'),
    explain: t('Reembolsos causados por tu envío o producto (dañado, equivocado). Informativo.'),
  },
  {
    key: 'cancellation_customer_fault',
    label: msg('Cancelaciones (cliente)'),
    explain: t('Pedidos cancelados por el cliente; normalmente no afectan tu calificación. Informativo.'),
  },
  {
    key: 'refund_rate_customer_fault',
    label: msg('Reembolsos (cliente)'),
    explain: t('Reembolsos por motivos del cliente, como cambio de opinión. Informativo.'),
  },
]

const LIGHT: Record<Light, { label: string; pill: string; border: string }> = {
  ok: { label: msg('En meta'), pill: PILL.green, border: 'border-l-emerald-500' },
  near: { label: msg('Cerca del límite'), pill: PILL.amber, border: 'border-l-amber-500' },
  bad: { label: msg('Fuera de meta'), pill: PILL.red, border: 'border-l-red-500' },
  info: { label: msg('Informativo'), pill: PILL.slate, border: 'border-l-slate-300' },
}

const pct = (v: number | null | undefined) => (v == null ? '—' : `${v.toFixed(1)}%`)

function traffic(indicator: Indicator, value: number | null, targets: Record<string, number>): Light {
  const target = indicator.goal ? targets[indicator.goal.target] : undefined
  if (value == null || !indicator.goal || target == null) return 'info'
  if (indicator.goal.kind === 'min') {
    if (value >= target) return 'ok'
    return value >= target - NEAR_MARGIN_POINTS ? 'near' : 'bad'
  }
  if (value <= target) return 'ok'
  return value <= target + NEAR_MARGIN_POINTS ? 'near' : 'bad'
}

function LightCard({ indicator, value, targets }: { indicator: Indicator; value: number | null; targets: Record<string, number> }) {
  const light = traffic(indicator, value, targets)
  const style = LIGHT[light]
  const target = indicator.goal ? targets[indicator.goal.target] : undefined
  return (
    <Card className={`border-l-4 ${style.border}`}>
      <CardContent className="space-y-1 pt-4">
        <div className="flex items-start justify-between gap-2">
          <span className="text-muted-foreground text-xs font-medium">{t(indicator.label)}</span>
          <Pill label={style.label} className={style.pill} />
        </div>
        <div className="text-2xl font-semibold tabular-nums">{pct(value)}</div>
        {indicator.goal && target != null && (
          <div className="text-muted-foreground text-xs">{t('Meta: {{v}}{{pct}}', { v: indicator.goal.kind === 'min' ? t('al menos') : t('máximo'), pct: pct(target) })}
          </div>
        )}
        <p className="text-muted-foreground text-xs">{indicator.explain}</p>
      </CardContent>
    </Card>
  )
}

export function WalmartPerformance() {
  const scope = useScope()
  const description = useScopeDescription()
  const filters = useMemo<Filters>(() => ({ channel: scope.channelParam, account: scope.account }), [scope.channelParam, scope.account])
  const data = useAsync(() => api.sellerPerformance(filters), [filters])
  const [picked, setPicked] = useState<number | null>(null)

  const targets = data.data?.targets ?? {}
  const accounts = useMemo(() => data.data?.accounts ?? [], [data.data])
  const windowDays = useMemo(() => [...new Set(accounts.flatMap((a) => a.windows.map((w) => w.window_days)))].sort((a, b) => a - b), [accounts])
  const activeWindow = picked != null && windowDays.includes(picked) ? picked : windowDays.includes(DEFAULT_WINDOW_DAYS) ? DEFAULT_WINDOW_DAYS : windowDays[0]

  return (
    <div className="space-y-6">
      <PageTitle
        title={t('Desempeño del vendedor')}
        scope={description}
        note={t('Indicadores que Walmart usa para calificar tu cuenta. El semáforo compara cada uno con su umbral de referencia.')}
      />
      <ErrorAlert message={data.error} />
      {data.loading && !data.data && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}
      {!data.loading && !data.error && accounts.length === 0 && (
        <Callout tone="info">
          {t('Todavía no hay una foto del desempeño de Walmart. Se guarda en cada sincronización de la cuenta.')}
        </Callout>
      )}

      {windowDays.length > 1 && (
        <Segmented
          label={t('Ventana de tiempo')}
          value={String(activeWindow)}
          options={windowDays.map((d) => ({ value: String(d), label: t('{{d}} días', { d }) }))}
          onChange={(v) => setPicked(Number(v))}
        />
      )}

      {accounts.map((a) => {
        const win = a.windows.find((w) => w.window_days === activeWindow)
        return (
          <section key={a.account} className="space-y-3" aria-label={t('Indicadores de {{account}}', { account: a.account })}>
            <h2 className="text-base font-semibold">
              {a.account}
              <span className="text-muted-foreground ml-2 text-xs font-normal">{t('al {{snapshot_date}}', { snapshot_date: a.snapshot_date })}</span>
            </h2>
            {win ? (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {INDICATORS.map((i) => (
                  <LightCard key={i.key} indicator={i} value={win[i.key]} targets={targets} />
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground text-sm">{t('Esta cuenta no tiene datos para {{activeWindow}} días.', { activeWindow })}</p>
            )}
          </section>
        )
      })}

      <SellerPerformance />
    </div>
  )
}
