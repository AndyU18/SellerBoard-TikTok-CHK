// Selector de la cuenta de TikTok orgánico que se analiza. Se muestra en el hub, encima de las pantallas de
// TikTok orgánico; solo aparece si hay más de una cuenta con datos.
import { useEffect } from 'react'

import { tiktokOrganic } from '@/lib/tiktokOrganic'
import { setSelectedOrganicAccount, useSelectedOrganicAccount } from '@/lib/tiktokOrganicAccount'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const SELECT = 'h-9 rounded-md border bg-white px-2 text-sm dark:bg-slate-900'
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })

export function OrganicAccountPicker() {
  const accounts = useAsync(() => tiktokOrganic.accounts(), [])
  const selected = useSelectedOrganicAccount()
  const list = accounts.data ?? []

  // Una cuenta recordada que ya no existe (se desconectó o cambió de nombre) vuelve a "automática".
  useEffect(() => {
    if (accounts.data && selected && !accounts.data.some((a) => a.account_key === selected)) {
      setSelectedOrganicAccount('')
    }
  }, [accounts.data, selected])

  if (list.length < 2) return null
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-6 py-2 text-sm">
      <label htmlFor="organic-account" className="text-muted-foreground">
        {t('Cuenta de TikTok')}
      </label>
      <select
        id="organic-account"
        className={SELECT}
        value={selected}
        onChange={(e) => setSelectedOrganicAccount(e.target.value)}
      >
        <option value="">{t('Automática (la de más seguidores)')}</option>
        {list.map((a) => (
          <option key={a.account_key} value={a.account_key}>{t('@{{v}}{{v2}} · {{videos_tracked}} videos', { v: a.username ?? a.account_key, v2: a.followers != null ? t(' · {{n}} seguidores', { n: compact.format(a.followers) }) : '', videos_tracked: a.videos_tracked })}</option>
        ))}
      </select>
    </div>
  )
}
