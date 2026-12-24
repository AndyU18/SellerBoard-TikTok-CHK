import { useMemo, useState } from 'react'

import { ErrorAlert, Kpi } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut } from '@/components/charts/Donut'
import { axisNumber, ChartCard, COLOR, EmptyChart } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { type AggregateSpec } from '@/lib/timeSeries'
import { type WithdrawalRow, tiktokMoney, withdrawalAmountByStatus } from '@/lib/tiktokMoney'
import { useAsync } from '@/lib/useAsync'

import type { SortState } from '../walmart/walmartSort'
import { compareValues, CsvButton, nextSort, PageTitle, SearchBox, SortHead } from '../walmart/walmartUi'
import { NUM_CELL, shortDate, statusLabel } from './tiktokMoneyFormat'
import { EmptyRows, StatusPill } from './tiktokMoneyUi'
import { t } from '@/i18n'

const NO_WITHDRAWALS = t('No hay retiros de TikTok Shop en este período.')

/** Un día de retiros: cuántos y cuánto. */
type WithdrawalDay = { day: string; count: number; amount: number }
const WITHDRAWAL_SPEC: AggregateSpec<WithdrawalDay> = { dateKey: 'day', sum: ['count', 'amount'] }

type SortKey = 'created_at' | 'withdrawal_id' | 'type' | 'status' | 'amount'
const TEXT_KEYS: readonly SortKey[] = ['withdrawal_id', 'type', 'status']

const sortValue = (w: WithdrawalRow, key: SortKey): string | number | null => (key === 'status' ? statusLabel(w.status) : w[key])

const csvRow = (w: WithdrawalRow) => ({
  'ID de retiro': w.withdrawal_id,
  Fecha: w.created_at ?? '',
  Tipo: w.type ?? '',
  Estado: statusLabel(w.status),
  Monto: w.amount.toFixed(2),
  Moneda: w.currency ?? '',
})

function WithdrawalsTable({ rows, sort, onSort }: { rows: WithdrawalRow[]; sort: SortState<SortKey>; onSort: (k: SortKey) => void }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <SortHead sortKey="created_at" label={t('Fecha')} sort={sort} onSort={onSort} right={false} />
          <SortHead sortKey="withdrawal_id" label={t('ID de retiro')} sort={sort} onSort={onSort} right={false} />
          <SortHead sortKey="type" label={t('Tipo')} sort={sort} onSort={onSort} right={false} />
          <SortHead sortKey="status" label={t('Estado')} sort={sort} onSort={onSort} right={false} />
          <SortHead sortKey="amount" label={t('Monto')} sort={sort} onSort={onSort} />
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((w) => (
          <TableRow key={w.withdrawal_id}>
            <TableCell className="whitespace-nowrap">{shortDate(w.created_at)}</TableCell>
            <TableCell className="font-mono text-xs">{w.withdrawal_id}</TableCell>
            <TableCell>{w.type ?? '—'}</TableCell>
            <TableCell>
              <StatusPill status={w.status} />
            </TableCell>
            <TableCell className={NUM_CELL}>
              {money(w.amount)} {w.currency && w.currency !== 'USD' && <span className="text-muted-foreground text-xs">{w.currency}</span>}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function TikTokWithdrawals() {
  const { preset } = useScope()
  const description = useScopeDescription()
  const days = daysFromPreset(preset)
  const report = useAsync(() => tiktokMoney.withdrawals(days), [days])
  const data = report.data
  const s = data?.summary

  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<SortState<SortKey>>({ key: 'created_at', dir: -1 })

  const all = useMemo(() => data?.withdrawals ?? [], [data])
  const withdrawalDays = useMemo<WithdrawalDay[]>(() => {
    const by = new Map<string, WithdrawalDay>()
    for (const w of all) {
      const day = w.created_at?.slice(0, 10)
      if (!day) continue
      const cur = by.get(day) ?? { day, count: 0, amount: 0 }
      cur.count += 1
      cur.amount += w.amount
      by.set(day, cur)
    }
    return [...by.values()]
  }, [all])
  const timeline = usePeriodSeries(withdrawalDays, WITHDRAWAL_SPEC)
  const months = timeline.data
  const slices = useMemo(
    () => withdrawalAmountByStatus(all).map((x) => ({ id: x.status, label: statusLabel(x.status), value: x.amount })),
    [all],
  )
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return all
      .filter((w) => !q || [w.withdrawal_id, w.type ?? '', statusLabel(w.status)].some((v) => v.toLowerCase().includes(q)))
      .sort((a, b) => compareValues(sortValue(a, sort.key), sortValue(b, sort.key), sort.dir))
  }, [all, search, sort])

  const statusCounts = Object.entries(s?.by_status ?? {})
  const empty = (msg: string) => <EmptyChart>{report.loading ? t('Cargando…') : msg}</EmptyChart>

  return (
    <div className="space-y-6">
      <PageTitle title={t('Retiros')} scope={description} note={t('Dinero que sacaste de tu saldo de TikTok Shop hacia tu banco.')} />
      <ErrorAlert message={report.error} />

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi title={t('Retirado')} value={s ? money(s.total_amount) : '—'} hint={s ? `${count(s.withdrawals)} retiros` : undefined} />
        {statusCounts.map(([status, n]) => (
          <Kpi key={status} title={t('Retiros {{toLowerCase}}', { toLowerCase: statusLabel(status).toLowerCase() })} value={count(n)} hint={t('cantidad de retiros en ese estado')} />
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Retiros en el tiempo — {{description}}', { description })}
          subtitle={t('Barras: monto retirado. Línea (eje derecho): cantidad de retiros.')}
          filename="tiktok-retiros-en-el-tiempo"
          csv={months.map((m) => ({ Período: timeline.titleFormat(m.day), Retiros: m.count, Monto: m.amount }))}
          actions={timeline.controls}
        >
          {months.length === 0 ? (
            empty(NO_WITHDRAWALS)
          ) : (
            <ComboChart
              data={months}
              xKey="day"
              xFormat={timeline.xFormat}
              titleFormat={timeline.titleFormat}
              height={260}
              rightFormat={axisNumber}
              series={[
                { key: 'amount', label: t('Monto'), type: 'bar', color: COLOR.blue, format: money },
                { key: 'count', label: t('Retiros'), type: 'line', axis: 'right', color: COLOR.amber, format: count },
              ]}
            />
          )}
        </ChartCard>
        <ChartCard
          title={t('Monto por estado — {{description}}', { description })}
          subtitle={t('Cómo se reparte lo retirado según el estado del retiro.')}
          filename="tiktok-retiros-por-estado"
          csv={slices.map((x) => ({ Estado: x.label, Monto: x.value }))}
        >
          {slices.length === 0 ? empty(NO_WITHDRAWALS) : <Donut slices={slices} format={money} centerLabel={t('retirado')} />}
        </ChartCard>
      </div>

      <Card>
        <CardContent className="space-y-3 overflow-x-auto pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-medium">{t('Detalle de retiros')}</span>
            <div className="flex items-center gap-2">
              <SearchBox value={search} onChange={setSearch} placeholder={t('Buscar por ID, tipo o estado')} />
              <CsvButton filename="tiktok-retiros.csv" rows={rows.map(csvRow)} />
            </div>
          </div>
          {rows.length > 0 ? (
            <WithdrawalsTable rows={rows} sort={sort} onSort={(k) => setSort((cur) => nextSort(cur, k, TEXT_KEYS))} />
          ) : (
            <EmptyRows loading={report.loading} message={all.length ? t('Ningún retiro coincide con la búsqueda.') : NO_WITHDRAWALS} />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
