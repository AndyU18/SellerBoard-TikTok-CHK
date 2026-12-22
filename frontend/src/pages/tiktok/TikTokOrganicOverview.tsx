import { BadgeCheck } from 'lucide-react'
import { useState } from 'react'

import { Kpi } from '@/components/analytics/ui'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { Card, CardContent } from '@/components/ui/card'
import { count } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { tiktokOrganicData, type OrganicAccount, type OrganicGrowth, type OrganicOverview, type OrganicPerformance, type OrganicVideo } from '@/lib/tiktokOrganicData'
import { useAsync } from '@/lib/useAsync'

import { OrganicVideoPanel } from './OrganicVideoPanel'
import { avgViews, longDate, pct, signed } from './tiktokOrganicHelpers'
import { OrganicGrowthCharts } from './tiktokOrganicCharts'
import { OrganicPage, TrackingNote, VideoCover, VideoRankList, type OrganicTabProps } from './tiktokOrganicUi'
import { t } from '@/i18n'

const TOP_VIDEOS = 5
const GROWTH_WINDOWS = [7, 30]

interface OverviewData {
  overview: OrganicOverview
  performance: OrganicPerformance
}


function growthText(growth: OrganicGrowth | null | undefined): string {
  return growth ? `${signed(growth.delta)}${growth.pct == null ? '' : ` (${growth.pct > 0 ? '+' : ''}${growth.pct.toFixed(1)}%)`}` : t('sin historial')
}

function ProfileCard({ account }: { account: OrganicAccount }) {
  const name = account.display_name || account.username || t('Cuenta de TikTok')
  return (
    <Card>
      <CardContent className="flex items-start gap-4">
        <VideoCover url={account.avatar_url} alt={t('Foto de {{name}}', { name })} className="size-16 shrink-0 rounded-full" />
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">{name}</h2>
            {account.is_verified && <BadgeCheck className="size-4 text-blue-600 dark:text-blue-400" aria-label={t('Cuenta verificada')} />}
          </div>
          {account.username &&
            (account.profile_url ? (
              <a href={account.profile_url} target="_blank" rel="noopener noreferrer" className="text-sm text-blue-700 hover:underline dark:text-blue-400">
                @{account.username}
              </a>
            ) : (
              <span className="text-muted-foreground text-sm">@{account.username}</span>
            ))}
          {account.bio && <p className="text-sm whitespace-pre-line">{account.bio}</p>}
          <p className="text-muted-foreground text-xs">{t('Última foto de la cuenta: {{longDate}}', { longDate: longDate(account.snapshot_date) })}</p>
        </div>
      </CardContent>
    </Card>
  )
}

function KpiGrid({ o }: { o: OrganicOverview }) {
  const growthByDays = new Map(o.growth.map((g) => [g.days, g.followers]))
  const followersHint = GROWTH_WINDOWS.map((d) => `${d} d: ${growthText(growthByDays.get(d))}`).join(' · ')
  const lastPost = o.posting.days_since_last_post
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Kpi title={t('Seguidores')} value={count(o.followers)} hint={followersHint} />
      <Kpi title={t('Siguiendo')} value={count(o.following)} />
      <Kpi title={t('Likes totales de la cuenta')} value={count(o.likes_total)} />
      <Kpi title={t('Videos')} value={count(o.videos_tracked)} hint={o.videos_reported == null ? undefined : t('{{count}} reportados por TikTok', { count: count(o.videos_reported) })} />
      <Kpi title={t('Vistas totales')} value={count(o.total_views)} hint={t('{{count}} likes · {{count2}} comentarios · {{count3}} compartidos', { count: count(o.total_likes), count2: count(o.total_comments), count3: count(o.total_shares) })} />
      <Kpi title={t('Engagement')} value={pct(o.engagement)} hint={t('(likes + comentarios + compartidos) / vistas')} />
      <Kpi title={t('Vistas: mediana y promedio')} value={avgViews(o.median_views)} hint={t('promedio {{avgViews}} por video', { avgViews: avgViews(o.avg_views) })} />
      <Kpi
        title={t('Publicaciones por semana')}
        value={o.posting.posts_per_week.toFixed(1)}
        hint={t('{{count}} videos en {{days}} d{{v}}', { count: count(o.posting.videos_published), days: o.posting.days, v: lastPost == null ? '' : t(' · último hace {{lastPost}} d', { lastPost }) })}
      />
    </div>
  )
}

function TopVideos({ videos, onSelect }: { videos: OrganicVideo[]; onSelect: (v: OrganicVideo) => void }) {
  return (
    <ChartCard title={t('Tus 5 mejores videos')} subtitle={t('Por vistas, dentro del período elegido. Un clic abre el detalle.')} filename="tiktok-organico-mejores-videos">
      {videos.length ? <VideoRankList videos={videos} onSelect={onSelect} /> : <EmptyChart>{t('Sin videos publicados en el período.')}</EmptyChart>}
    </ChartCard>
  )
}

/** Resumen de la cuenta orgánica de TikTok: perfil, indicadores, series de seguidores y vistas y mejores videos. */
export function TikTokOrganicOverview({ onOpenTab }: OrganicTabProps) {
  const { preset } = useScope()
  const days = daysFromPreset(preset)
  const state = useAsync<OverviewData>(async () => {
    const [overview, performance] = await Promise.all([tiktokOrganicData.overview(days), tiktokOrganicData.performance(days)])
    return { overview, performance }
  }, [days])
  const [selected, setSelected] = useState<OrganicVideo | null>(null)

  return (
    <OrganicPage
      title={t('TikTok orgánico · Resumen')}
      note={t('La cuenta de contenido propia de CHK (no TikTok Shop)')}
      state={state}
      isEmpty={(d) => !d.overview.has_data}
      onOpenTab={onOpenTab}
    >
      {({ overview, performance }) => (
        <>
          <TrackingNote since={performance.tracking_since} />
          {overview.account && <ProfileCard account={overview.account} />}
          <KpiGrid o={overview} />
          <OrganicGrowthCharts
            followers={performance.followers_series}
            views={performance.views_series}
            filenamePrefix="tiktok-organico"
            viewsSubtitle={t('Vistas ganadas entre fotos y total acumulado de todos los videos')}
          />
          <TopVideos videos={performance.top_videos.slice(0, TOP_VIDEOS)} onSelect={setSelected} />
          {selected && <OrganicVideoPanel video={selected} onClose={() => setSelected(null)} />}
        </>
      )}
    </OrganicPage>
  )
}
