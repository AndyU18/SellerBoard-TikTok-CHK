import { useState } from 'react'

import { usePersistedState } from '@/lib/persistedState'

import { ReadOnlyNote } from '@/components/ads/common'
import { Callout, ErrorAlert, Hint, Pill, PILL } from '@/components/analytics/ui'
import { CHIP, SELECT } from '@/lib/adsFormat'
import { tiktokAds, type AdsContext } from '@/lib/tiktokAds'
import { useAsync } from '@/lib/useAsync'
import { AdsActivity } from '@/pages/ads/AdsActivity'
import { AdsAudiences } from '@/pages/ads/AdsAudiences'
import { AdsAutomation } from '@/pages/ads/AdsAutomation'
import { AdsCampaigns } from '@/pages/ads/AdsCampaigns'
import { AdsCreatives } from '@/pages/ads/AdsCreatives'
import { AdsHistory } from '@/pages/ads/AdsHistory'
import { AdsLive } from '@/pages/ads/AdsLive'
import { AdsLeads } from '@/pages/ads/AdsLeads'
import { AdsOverview } from '@/pages/ads/AdsOverview'
import { AdsPixels } from '@/pages/ads/AdsPixels'
import { AdsReports } from '@/pages/ads/AdsReports'
import { t } from '@/i18n'

type TabId = 'overview' | 'live' | 'campaigns' | 'history' | 'reports' | 'audiences' | 'creatives' | 'pixels' | 'leads' | 'automation' | 'activity'

const TABS: { id: TabId; label: string; Screen: (props: { ctx: AdsContext }) => React.ReactNode }[] = [
  { id: 'overview', label: t('Resumen'), Screen: AdsOverview },
  { id: 'live', label: t('En vivo'), Screen: AdsLive },
  { id: 'campaigns', label: t('Campañas'), Screen: AdsCampaigns },
  { id: 'history', label: t('Historial de campañas'), Screen: AdsHistory },
  { id: 'reports', label: t('Reportes'), Screen: AdsReports },
  { id: 'audiences', label: t('Audiencias'), Screen: AdsAudiences },
  { id: 'creatives', label: t('Creatividades'), Screen: AdsCreatives },
  { id: 'pixels', label: t('Píxeles y eventos'), Screen: AdsPixels },
  { id: 'leads', label: t('Leads'), Screen: AdsLeads },
  { id: 'automation', label: t('Automatización'), Screen: AdsAutomation },
  { id: 'activity', label: t('Bitácora'), Screen: AdsActivity },
]

const ACTIVE = 'bg-slate-900 text-white hover:bg-slate-900 dark:bg-slate-100 dark:text-slate-900'

/**
 * Apartado TikTok Ads (Marketing API de TikTok for Business): campañas, reportes, audiencias, creatividades,
 * píxeles y eventos, leads y automatización. Leer exige `profit.view`; modificar exige `ads.manage` y siempre
 * pasa por un cuadro de confirmación que muestra qué cambia.
 */
const TAB_IDS = TABS.map((tb) => tb.id)

export function TikTokAdsHub() {
  const status = useAsync(() => tiktokAds.status(), [])
  const [tab, setTab] = usePersistedState<TabId>('adsTab', TAB_IDS, 'overview')
  const [chosen, setChosen] = useState<string>('')
  const s = status.data
  const advertiserId = chosen || s?.advertisers[0]?.id || ''
  const advertiser = s?.advertisers.find((a) => a.id === advertiserId)
  const ctx: AdsContext | null = s && advertiserId ? { advertiserId, status: s, canWrite: s.can_manage && !s.read_only } : null
  const Current = TABS.find((tb) => tb.id === tab)?.Screen

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">{t('TikTok Ads')}</h1>
        <Hint>
          {t('Campañas, reportes, audiencias, creatividades, píxeles y leads de tu cuenta publicitaria (Marketing API de TikTok for Business). Lo que modifica TikTok pide confirmación y queda en la bitácora.')}
        </Hint>
      </div>
      <ErrorAlert message={status.error} />
      {status.loading && <p className="text-muted-foreground text-sm">{t('Cargando…')}</p>}

      {s && !s.configured && (
        <Callout tone="warning">
          {t('TikTok Ads no está configurado en el servidor. Agrega TTADS_ACCESS_TOKEN y TTADS_ADVERTISER_IDS en backend/.env y reinicia el backend.')}
        </Callout>
      )}

      {s && ctx && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            {s.advertisers.length > 1 ? (
              <label className="flex items-center gap-2 text-sm">
                <span className="text-muted-foreground">{t('Anunciante')}</span>
                <select className={SELECT} value={advertiserId} onChange={(e) => setChosen(e.target.value)}>
                  {s.advertisers.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name ?? a.id}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <span className="text-sm font-medium">{advertiser?.name ?? advertiserId}</span>
            )}
            {advertiser?.currency && (
              <span className="text-muted-foreground text-xs">
                {advertiser.currency} · {advertiser.timezone}
              </span>
            )}
            <Pill
              label={ctx.canWrite ? t('Puede modificar') : s.read_only ? t('Solo lectura (congelado)') : t('Solo lectura')}
              className={ctx.canWrite ? PILL.green : PILL.slate}
            />
            {s.budget_cap != null && <span className="text-muted-foreground text-xs">{t('Tope de presupuesto: ${{budget_cap}}', { budget_cap: s.budget_cap })}</span>}
          </div>
          {advertiser?.error && <Callout tone="danger">{t('No se pudo leer la ficha del anunciante: {{error}}', { error: advertiser.error })}</Callout>}
          {!ctx.canWrite && tab !== 'overview' && <ReadOnlyNote canManage={s.can_manage} readOnly={s.read_only} />}

          <div className="flex flex-wrap gap-1 border-b pb-2" role="tablist" aria-label={t('Secciones de TikTok Ads')}>
            {TABS.map((tb) => (
              <button
                key={tb.id}
                type="button"
                role="tab"
                aria-selected={tab === tb.id}
                className={`${CHIP} ${tab === tb.id ? ACTIVE : ''}`}
                onClick={() => setTab(tb.id)}
              >
                {t(tb.label)}
              </button>
            ))}
          </div>
          {/* La llave incluye el anunciante: al cambiarlo cada pestaña vuelve a montarse y a pedir sus datos. */}
          {Current && <Current key={`${tab}:${advertiserId}`} ctx={ctx} />}
        </>
      )}
    </div>
  )
}
