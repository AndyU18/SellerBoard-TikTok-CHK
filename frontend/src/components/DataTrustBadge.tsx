// Insignia de confianza de una cifra y los textos de cada problema (ES/EN, armados aquí con códigos y cifras del servidor).
// Importado por components/PageHeader.tsx y pages/DataTrust.tsx. Datos: lib/dataTrust.ts.
import { CircleAlert, Info, TriangleAlert } from 'lucide-react'

import { CHANNEL_LABEL, type Channel } from '@/lib/api'
import type { TrustCode, TrustIssue, TrustLevel } from '@/lib/dataTrust'
import { money, percent } from '@/lib/format'
import { t } from '@/i18n'

const channelName = (c: string) => CHANNEL_LABEL[c as Channel] ?? c

export const LEVEL_LABEL: Record<TrustLevel, () => string> = {
  ok: () => t('Dato confiable'),
  info: () => t('Dato con matices'),
  warning: () => t('Dato parcial'),
  danger: () => t('Dato poco confiable'),
}

export const LEVEL_STYLE: Record<TrustLevel, string> = {
  ok: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  info: 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300',
  warning: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  danger: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
}

/** Título corto de cada problema. */
export function issueTitle(code: TrustCode): string {
  switch (code) {
    case 'stale':
      return t('Datos atrasados')
    case 'gaps':
      return t('Días sin datos')
    case 'today_partial':
      return t('Hoy está incompleto')
    case 'missing_cost':
      return t('SKU sin costo')
    case 'zero_fees':
      return t('Ventas sin comisión')
    case 'ads_missing':
      return t('Publicidad sin registrar')
    case 'refunds_open':
      return t('Reembolsos por llegar')
  }
}

/** Frase completa de cada problema. */
export function issueText(i: TrustIssue): string {
  switch (i.code) {
    case 'stale':
      return i.channels
        .map((c) =>
          t('{{channel}}: último dato el {{day}} ({{days}} d de atraso).', { channel: channelName(c.channel), day: c.last_day ?? '—', days: c.days }),
        )
        .join(' ')
    case 'gaps':
      return t('Hay días sin información dentro del rango en {{channels}}.', {
        channels: i.channels.map((c) => t('{{channel}} ({{n}} d)', { channel: channelName(c.channel), n: c.days })).join(', '),
      })
    case 'today_partial':
      return t('El rango incluye hoy ({{day}}), que aún está incompleto.', { day: i.day })
    case 'missing_cost':
      return t('El {{share}} de las unidades vendidas ({{units}}) es de {{n}} SKU sin costo: la ganancia sale inflada.', {
        share: percent(i.share),
        units: i.units,
        n: i.sku_count,
      })
    case 'zero_fees':
      return t('El {{share}} de las ventas ({{sales}}) no tiene comisión registrada: las tarifas salen subestimadas.', {
        share: percent(i.share),
        sales: money(i.sales),
      })
    case 'ads_missing':
      return t('{{channels}} vende pero no tiene gasto de publicidad registrado (la API de TikTok no entrega GMV Max): la ganancia sale inflada.', {
        channels: i.channels.map(channelName).join(', '),
      })
    case 'refunds_open':
      return t('Los últimos {{days}} días aún pueden recibir reembolsos: la cifra puede empeorar.', { days: i.days })
  }
}

const ICON: Record<Exclude<TrustLevel, 'ok'>, typeof Info> = { info: Info, warning: TriangleAlert, danger: CircleAlert }

/** Aviso junto a una cifra; no se dibuja si el dato es confiable. El detalle va en el tooltip y para lectores de pantalla. */
export function TrustBadge({ level, issues }: { level: TrustLevel; issues: TrustIssue[] }) {
  if (level === 'ok') return null
  const Icon = ICON[level]
  const detail = issues.map((i) => `${issueTitle(i.code)}: ${issueText(i)}`).join('\n')
  const label = `${LEVEL_LABEL[level]()}\n${detail}`
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      className={`inline-flex cursor-help items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium normal-case ${LEVEL_STYLE[level]}`}
    >
      <Icon className="size-3" aria-hidden="true" />
      {LEVEL_LABEL[level]()}
    </span>
  )
}
