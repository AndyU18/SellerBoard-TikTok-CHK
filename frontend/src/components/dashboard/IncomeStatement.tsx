import { useMemo, useState } from 'react'

import { ErrorAlert } from '@/components/analytics/ui'
import { useScopeDescription } from '@/components/PageHeader'
import { ChartCard, EmptyChart, type CsvRow } from '@/components/charts/kit'
import { ExpandableTable } from '@/components/charts/ExpandableTable'
import { buildRows } from '@/components/dashboard/statementRows'
import { api, type Filters } from '@/lib/api'
import { isoDate } from '@/lib/format'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

type PeriodId = 'today' | 'yesterday' | 'month' | 'lastMonth' | '12m' | 'global'

const TABS: { id: PeriodId; label: string }[] = [
  { id: 'today', label: t('Hoy') },
  { id: 'yesterday', label: t('Ayer') },
  { id: 'month', label: t('Este mes') },
  { id: 'lastMonth', label: t('Mes pasado') },
  { id: '12m', label: t('Últimos 12 meses') },
  { id: 'global', label: t('Período global') },
]

function rangeOf(id: PeriodId, global: { start?: string; end?: string }): { start?: string; end?: string } {
  const now = new Date()
  const day = (offset: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset)
  switch (id) {
    case 'today':
      return { start: isoDate(day(0)), end: isoDate(day(0)) }
    case 'yesterday':
      return { start: isoDate(day(-1)), end: isoDate(day(-1)) }
    case 'month':
      return {
        start: isoDate(new Date(now.getFullYear(), now.getMonth(), 1)),
        end: isoDate(day(0)),
      }
    case 'lastMonth':
      return {
        start: isoDate(new Date(now.getFullYear(), now.getMonth() - 1, 1)),
        end: isoDate(new Date(now.getFullYear(), now.getMonth(), 0)),
      }
    case '12m':
      return {
        start: isoDate(new Date(now.getFullYear(), now.getMonth() - 11, 1)),
        end: isoDate(day(0)),
      }
    default:
      return global
  }
}

/** Estado de resultados con pestañas de período (Hoy, Ayer, Este mes...), respetando canal y tienda globales. */
export function IncomeStatement({ className = '' }: { className?: string }) {
  const scope = useScope()
  const description = useScopeDescription()
  const [tab, setTab] = useState<PeriodId>('global')
  const range = rangeOf(tab, scope.range)

  const data = useAsync(() => {
    const f: Filters = {
      ...range,
      channel: scope.channelParam,
      account: scope.account,
    }
    return api.profit('channel', f)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, range.start, range.end, scope.channelParam, scope.account])

  const totals = data.data?.totals ?? null
  const rows = useMemo(() => (totals ? buildRows(totals, data.data?.rows ?? []) : []), [totals, data.data])
  const label = TABS.find((tt) => tt.id === tab)?.label ?? ''
  const csv: CsvRow[] = rows.flatMap((r) => [
    { concepto: r.label, monto: r.cells[0], porcentaje_ventas: r.cells[1] },
    ...(r.children ?? []).map((c) => ({
      concepto: `  ${c.label}`,
      monto: c.cells[0],
      porcentaje_ventas: c.cells[1],
    })),
  ])

  return (
    <ChartCard
      title={t('Estado de resultados — {{description}}', { description })}
      subtitle={t('{{label}}{{v}}. Toca Ventas para ver el desglose por canal.', { label, v: range.start ? ` · ${range.start} a ${range.end}` : t('· todo el historial') })}
      csv={csv}
      filename={`estado-de-resultados-${tab}`}
      className={className}
    >
      <div className="mb-3 flex flex-wrap gap-1" role="group" aria-label={t('Período del estado de resultados')}>
        {TABS.map((tt) => (
          <button
            key={tt.id}
            type="button"
            aria-pressed={tab === tt.id}
            onClick={() => setTab(tt.id)}
            className={`rounded border px-2 py-1 text-xs ${tab === tt.id ? 'bg-slate-900 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
          >
            {t(tt.label)}
          </button>
        ))}
      </div>
      <ErrorAlert message={data.error} />
      {data.loading && !data.data ? (
        <EmptyChart>{t('Cargando…')}</EmptyChart>
      ) : !totals ? (
        !data.error && <EmptyChart>{t('Sin ventas en este período.')}</EmptyChart>
      ) : (
        <ExpandableTable columns={[t('Monto'), t('% ventas')]} rows={rows} />
      )}
    </ChartCard>
  )
}
