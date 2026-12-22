import { useMemo } from 'react'

import { Callout, ErrorAlert, Kpi } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut, type DonutSlice } from '@/components/charts/Donut'
import { axisNumber, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { count, money } from '@/lib/format'
import { tiktokService, type CsAgents, type CsOfficialTotals, type CsOverview } from '@/lib/tiktokService'
import { useAsync } from '@/lib/useAsync'

import { NO_VALUE } from './tiktokFormat'
import {
  categoryLabel,
  durationText,
  hoursText,
  pctText,
  secondsToMinutes,
  type CsTabId,
  useWindowDays,
  waitingCountTone,
} from './tiktokServiceFormat'
import { CoverageNotices, OfficialBadge, ServiceHeader } from './tiktokServiceUi'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'
import type { CsVolumeDay } from '@/lib/tiktokService'

const SHORTCUTS: { id: CsTabId; title: string; description: string }[] = [
  { id: 'csConversations', title: t('Conversaciones'), description: t('Lista con estado, categoría y espera.') },
  { id: 'csResponseTimes', title: t('Tiempos de respuesta'), description: t('Rangos, horas del día y mejores franjas.') },
  { id: 'csCategories', title: t('Categorías'), description: t('Qué preguntan y cuánto tardamos.') },
  { id: 'csBacklog', title: t('Pendientes'), description: t('Lo que sigue sin responder, por antigüedad.') },
]

const SERIES: ComboSeries[] = [
  { key: 'new_conversations', label: t('Conversaciones nuevas'), type: 'bar', color: COLOR.blue },
  { key: 'buyer_messages', label: t('Mensajes de compradores'), type: 'bar', color: COLOR.amber },
  { key: 'seller_messages', label: t('Mensajes del vendedor'), type: 'bar', color: COLOR.good },
  {
    key: 'median_response_minutes',
    label: t('Respuesta mediana (min)'),
    type: 'line',
    axis: 'right',
    color: COLOR.bad,
    format: (v) => `${v.toFixed(1)} min`,
  },
]

type VolumeDay = Pick<CsVolumeDay, keyof CsVolumeDay> & { median_response_minutes: number | null }
/** Por semana o mes se suman los mensajes; la respuesta mediana se promedia y los pendientes son el saldo al último día. */
const VOLUME_SPEC: AggregateSpec<VolumeDay> = {
  dateKey: 'date',
  sum: ['new_conversations', 'buyer_messages', 'seller_messages'],
  mean: ['median_response_minutes'],
  last: ['pending_at_close'],
}

const sharePct = (part: number, total: number) => (total ? t('{{toFixed}}% del total', { toFixed: ((part / total) * 100).toFixed(0) }) : undefined)

/** Tarjeta con título y la insignia de dato oficial: se distingue de las cifras que calcula la app. */
function OfficialTile({ title, value, hint }: { title: string; value: string; hint?: string }) {
  return (
    <div className="rounded-md border p-3">
      <div className="text-muted-foreground text-xs">{title}</div>
      <div className="text-xl font-semibold">{value}</div>
      {hint && <div className="text-muted-foreground text-xs">{hint}</div>}
    </div>
  )
}

function OfficialMetrics({ official }: { official: CsOfficialTotals }) {
  const hasData = official.days_with_data > 0
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle className="text-base">{t('Métricas oficiales de TikTok')}</CardTitle>
          <p className="text-muted-foreground mt-1 text-xs">
            {hasData ? t('Calculadas por TikTok en {{count}} días con sesiones; no son cifras de la app.', { count: count(official.days_with_data) }) : t('TikTok aún no entrega métricas para este período.')}
          </p>
        </div>
        <OfficialBadge />
      </CardHeader>
      {hasData && (
        <CardContent className="grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
          <OfficialTile title={t('Sesiones de servicio')} value={count(official.sessions)} />
          <OfficialTile title={t('% de respuesta')} value={pctText(official.response_percentage)} />
          <OfficialTile title={t('Tiempo de respuesta')} value={durationText(official.response_seconds)} />
          <OfficialTile title={t('% de satisfacción')} value={pctText(official.satisfaction_percentage)} />
          <OfficialTile title={t('Conversión')} value={pctText(official.conversion_percentage)} />
          <OfficialTile title={t('GMV guiado por servicio')} value={money(official.guided_gmv)} />
        </CardContent>
      )}
    </Card>
  )
}

function AgentCard({ agents, loading }: { agents: CsAgents | null; loading: boolean }) {
  const value = !agents ? (loading ? t('Cargando…') : NO_VALUE) : agents.status === 'accepting_chats' ? t('Aceptan chats') : agents.status === 'not_accepting_chats' ? t('No aceptan chats') : t('Sin información')
  const tone = agents?.status === 'accepting_chats' ? 'text-green-700 dark:text-green-300' : agents?.status === 'not_accepting_chats' ? 'text-red-700 dark:text-red-300' : ''
  return (
    <Kpi
      title={t('Estado de los agentes')}
      value={value}
      className={tone}
      hint={agents?.status === 'not_accepting_chats' ? t('TikTok no está asignando chats nuevos.') : t('Configuración de TikTok (solo lectura).')}
    />
  )
}

function Indicators({ overview, agents, agentsLoading }: { overview: CsOverview; agents: CsAgents | null; agentsLoading: boolean }) {
  const { response } = overview
  const oldest = agents?.oldest_wait_hours
  return (
    <>
      <section aria-label={t('Estado actual')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Conversaciones abiertas')} value={count(overview.open_conversations)} hint={t('{{count}} esperan al comprador', { count: count(overview.waiting_buyer) })} />
        <Kpi
          title={t('Esperan respuesta del vendedor')}
          value={count(overview.waiting_seller)}
          className={waitingCountTone(overview.waiting_seller)}
          hint={oldest != null ? t('La más antigua lleva {{hoursText}}', { hoursText: hoursText(oldest) }) : undefined}
        />
        <Kpi title={t('Mensajes no leídos')} value={count(overview.unread_total)} />
        <AgentCard agents={agents} loading={agentsLoading} />
      </section>

      <section aria-label={t('Respuesta')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Respuesta media')} value={durationText(response.avg_seconds)} hint={t('Mediana {{durationText}} · p90 {{durationText2}}', { durationText: durationText(response.median_seconds), durationText2: durationText(response.p90_seconds) })} />
        <Kpi title={t('Respondidas en 1 h')} value={pctText(response.within_1h_pct)} hint={t('Sobre conversaciones con mensaje de comprador')} />
        <Kpi title={t('Respondidas en 24 h')} value={pctText(response.within_24h_pct)} hint={t('Tasa de respuesta {{pctText}}', { pctText: pctText(response.response_rate_pct) })} />
        <Kpi
          title={t('Con mensaje de comprador')}
          value={count(response.conversations_with_buyer_message)}
          hint={t('{{count}} con respuesta humana · {{count2}} solo bot o sistema ({{v}})', { count: count(response.responded), count2: count(overview.bot_only_conversations), v: sharePct(overview.bot_only_conversations, overview.conversations_in_window) ?? '—' })}
        />
      </section>
    </>
  )
}

function Shortcuts({ onOpenTab }: { onOpenTab?: (id: CsTabId) => void }) {
  return (
    <nav aria-label={t('Más análisis de servicio al cliente')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {SHORTCUTS.map((s) => (
        <button
          key={s.id}
          type="button"
          onClick={() => onOpenTab?.(s.id)}
          className="rounded-lg border p-4 text-left hover:bg-slate-50 dark:hover:bg-slate-800 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none"
        >
          <div className="font-medium">{t(s.title)} →</div>
          <div className="text-muted-foreground text-xs">{t(s.description)}</div>
        </button>
      ))}
    </nav>
  )
}

/** Panorama del servicio al cliente de TikTok Shop: pendientes, tiempos de respuesta, volumen y métricas oficiales. */
export function TikTokCsOverview({ onOpenTab }: { onOpenTab?: (id: CsTabId) => void }) {
  const days = useWindowDays()
  const overviewData = useAsync(() => tiktokService.overview(days), [days])
  const agentsData = useAsync(() => tiktokService.agents(), [])
  const overview = overviewData.data

  const volumeRaw = useMemo<VolumeDay[]>(
    () => (overview?.volume_by_day ?? []).map((d) => ({ ...d, median_response_minutes: secondsToMinutes(d.median_response_seconds) })),
    [overview],
  )
  const period = usePeriodSeries(volumeRaw, VOLUME_SPEC)
  const volume = period.data
  const slices = useMemo<DonutSlice[]>(
    () => (overview?.categories ?? []).map((c) => ({ id: c.category, label: categoryLabel(c.category), value: c.conversations })),
    [overview],
  )

  const loading = overviewData.loading && !overview

  return (
    <div className="space-y-6 p-6">
      <ServiceHeader
        title={t('Servicio al cliente de TikTok Shop')}
        note={t('Últimos {{days}} días (las cifras de "abiertas" y "pendientes" son de hoy). Cuenta como atención la respuesta humana del vendedor; el bot automático de TikTok no resuelve dudas.', { days })}
      />

      <ErrorAlert message={overviewData.error} />
      {loading && <EmptyChart>{t('Cargando…')}</EmptyChart>}
      {overview && !overview.available && <Callout tone="info">{t('Todavía no hay conversaciones sincronizadas.')}</Callout>}

      {overview?.available && (
        <>
          <CoverageNotices sync={overview.sync} windowDays={days} firstDay={overview.volume_by_day[0]?.date ?? null} generatedAt={overview.generated_at} />
          <Indicators overview={overview} agents={agentsData.data} agentsLoading={agentsData.loading} />
          <OfficialMetrics official={overview.official} />

          <div className="grid gap-4 xl:grid-cols-3">
            <ChartCard
              className="xl:col-span-2"
              title={t('Volumen de conversaciones')}
              actions={period.controls}
              subtitle={t('Conversaciones nuevas y mensajes por quién escribe, con la respuesta mediana del día.')}
              csv={volume.map((d) => ({
                fecha: d.date,
                conversaciones_nuevas: d.new_conversations,
                mensajes_compradores: d.buyer_messages,
                mensajes_vendedor: d.seller_messages,
                respuesta_mediana_min: d.median_response_minutes,
                pendientes_al_cierre: d.pending_at_close,
              }))}
              filename="tiktok-servicio-volumen-por-dia"
            >
              <ComboChart
                data={volume}
                xKey="date"
                series={SERIES}
                leftFormat={axisNumber}
                rightFormat={(v) => `${v} min`}
                xFormat={period.xFormat}
                height={300}
              />
            </ChartCard>

            <ChartCard
              title={t('Conversaciones por categoría')}
              subtitle={t('Solo conversaciones con mensaje de comprador.')}
              csv={slices.map((s) => ({ categoria: s.label, conversaciones: s.value }))}
              filename="tiktok-servicio-categorias"
            >
              <Donut slices={slices} format={count} centerLabel={t('conversaciones')} height={220} />
            </ChartCard>
          </div>

          <Shortcuts onOpenTab={onOpenTab} />
        </>
      )}
    </div>
  )
}
