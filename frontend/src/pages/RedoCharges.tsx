import { useMemo, useState } from 'react'

import { ErrorAlert, Hint } from '@/components/analytics/ui'
import { ComboChart } from '@/components/charts/ComboChart'
import { usePeriodSeries } from '@/components/charts/PeriodControls'
import { Donut } from '@/components/charts/Donut'
import { ChartCard, EmptyChart } from '@/components/charts/kit'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { redo } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'
import type { AggregateSpec } from '@/lib/timeSeries'
import { tb } from '@/i18n/backendText'

const PAGE = 50

function csvCell(v: string | number | null | undefined): string {
  const s = v == null ? '' : String(v)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

/** Por semana o mes el monto se suma. */
const DAY_SPEC: AggregateSpec<{ date: string; amount: number }> = { dateKey: 'date', sum: ['amount'] }

export function RedoCharges() {
  const [subtype, setSubtype] = useState('')
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  // El período lo da el filtro global; al cambiarlo la paginación vuelve a la primera página.
  const { range } = useScope()
  const start = range.start ?? ''
  const end = range.end ?? ''
  const scopeKey = `${start}|${end}`
  const [pageState, setPageState] = useState({ key: scopeKey, page: 0 })
  const page = pageState.key === scopeKey ? pageState.page : 0
  const setPage = (v: number | ((p: number) => number)) =>
    setPageState({ key: scopeKey, page: typeof v === 'function' ? v(page) : v })

  const filters = useMemo(
    () => ({ subtype, q, start, end, limit: PAGE, offset: page * PAGE }),
    [subtype, q, start, end, page],
  )
  const data = useAsync(() => redo.charges(filters), [filters])
  const d = data.data
  const period = usePeriodSeries(d?.by_day ?? [], DAY_SPEC)
  const rows = d?.rows ?? []
  const total = d?.total ?? 0
  const slices = (d?.by_subtype ?? []).map((x) => ({ id: x.subtype, label: tb(x.label), value: x.amount }))
  const pages = Math.max(1, Math.ceil(total / PAGE))

  const apply = <T,>(set: (v: T) => void) => (v: T) => {
    set(v)
    setPage(0)
  }

  const download = () => {
    const header = [t('Fecha'), t('Orden'), t('Tipo'), t('Monto'), t('Nota')]
    const lines = [header, ...rows.map((r) => [r.created_at.slice(0, 10), r.order, r.label, r.amount.toFixed(2), r.note])]
    const body = lines.map((l) => l.map(csvCell).join(',')).join('\r\n')
    const blob = new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `redo-cargos-pagina-${page + 1}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Redo: libro de cargos')}</h1>
      <ErrorAlert message={data.error} />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3 pt-4">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground text-xs">{t('Tipo')}</span>
            <select
              className="border-input bg-background h-9 rounded-md border px-2 text-sm"
              value={subtype}
              onChange={(e) => apply(setSubtype)(e.target.value)}
            >
              <option value="">{t('Todos')}</option>
              {(d?.subtypes ?? []).map((s) => (
                <option key={s.value} value={s.value}>
                  {tb(s.label)}
                </option>
              ))}
            </select>
          </label>
          <form
            className="flex flex-col gap-1 text-sm"
            onSubmit={(e) => {
              e.preventDefault()
              apply(setQ)(text.trim())
            }}
          >
            <span className="text-muted-foreground text-xs">{t('Orden o nota (Enter para buscar)')}</span>
            <Input
              className="h-9 w-56"
              value={text}
              placeholder={t('Ej. 5774…')}
              onChange={(e) => setText(e.target.value)}
              onBlur={() => text.trim() !== q && apply(setQ)(text.trim())}
            />
          </form>
          <Button
            variant="outline"
            onClick={() => {
              setSubtype('')
              setText('')
              setQ('')
              setPage(0)
            }}
          >
            {t('Limpiar')}
          </Button>
          <Button onClick={download} disabled={rows.length === 0} className="sm:ml-auto">
            {t('Descargar lo visible (CSV)')}
          </Button>
        </CardContent>
      </Card>

      <div className="text-muted-foreground text-xs">{t('Período global: {{v}} (se cambia arriba, en la barra de período).', { v: start ? `${start} a ${end}` : t('todo el historial') })}</div>

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard
          title={t('Por tipo de cargo (filtro actual)')}
          subtitle={t('Suma de los cargos de todo el filtro, no solo de la página. Clic en una porción para filtrar por ese tipo.')}
          filename="redo-cargos-por-tipo"
          csv={(d?.by_subtype ?? []).map((x) => ({ Tipo: x.label, Cargos: x.count, Monto: x.amount }))}
        >
          {slices.length === 0 ? (
            <EmptyChart>{data.loading ? t('Cargando…') : t('No hay cargos con estos filtros.')}</EmptyChart>
          ) : (
            <Donut slices={slices} format={money} centerLabel="monto" onSliceClick={(sl) => apply(setSubtype)(subtype === sl.id ? '' : sl.id)} />
          )}
        </ChartCard>
        <ChartCard
          title={t('Cargos (filtro actual)')}
          actions={period.controls}
          subtitle={t('Monto de todo el filtro, por día, semana o mes.')}
          filename="redo-cargos-por-dia"
          csv={period.data.map((x) => ({ Fecha: x.date, Monto: x.amount }))}
        >
          {period.data.length === 0 ? (
            <EmptyChart>{data.loading ? t('Cargando…') : t('No hay cargos con estos filtros.')}</EmptyChart>
          ) : (
            <ComboChart
              data={period.data}
              xKey="date"
              height={240}
              xFormat={period.xFormat}
              series={[{ key: 'amount', label: t('Monto'), type: 'bar', color: '#2563eb', format: money }]}
            />
          )}
        </ChartCard>
      </div>

      <div className="text-sm">
        <strong>{count(total)}</strong> {t('cargos · total filtrado')}{' '}
        <strong className={(d?.amount ?? 0) < 0 ? 'text-green-700 dark:text-green-300' : ''}>{money(d?.amount ?? 0)}</strong>
      </div>

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Fecha')}</TableHead>
                <TableHead>{t('Orden')}</TableHead>
                <TableHead>{t('Tipo')}</TableHead>
                <TableHead className="text-right">{t('Monto')}</TableHead>
                <TableHead>{t('Nota')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-muted-foreground py-10 text-center">
                    {data.loading ? t('Cargando…') : t('No hay cargos con estos filtros.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="whitespace-nowrap">{r.created_at.slice(0, 10)}</TableCell>
                  <TableCell className="font-mono text-xs">{r.order ?? '—'}</TableCell>
                  <TableCell>
                    {tb(r.label)}
                    {!r.is_cost && <span className="text-muted-foreground ml-1 text-xs">{t('(no es costo)')}</span>}
                  </TableCell>
                  <TableCell className={`text-right whitespace-nowrap ${r.amount < 0 ? 'text-green-700 dark:text-green-300' : ''}`}>
                    {money(r.amount)}
                  </TableCell>
                  <TableCell className="text-muted-foreground max-w-sm text-xs break-words whitespace-normal">
                    {r.note ?? ''}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <span className="text-muted-foreground">{t('Página {{v}} de {{pages}}', { v: page + 1, pages })}
        </span>
        <div className="flex gap-2">
          <Button variant="outline" disabled={page === 0 || data.loading} onClick={() => setPage((p) => p - 1)}>
            {t('Anterior')}
          </Button>
          <Button variant="outline" disabled={page + 1 >= pages || data.loading} onClick={() => setPage((p) => p + 1)}>
            {t('Siguiente')}
          </Button>
        </div>
      </div>

      <Hint>
        {t('Los créditos (anulaciones, reclamos pagados) aparecen en verde porque reducen tu gasto. El CSV incluye solo los 50 cargos de la página que estás viendo.')}
      </Hint>
    </div>
  )
}
