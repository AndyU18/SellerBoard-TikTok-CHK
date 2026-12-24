import { useMemo, useState, type ReactNode } from 'react'

import { Input } from '@/components/ui/input'
import { aggregate, bucketLabel, bucketTitle, clipRange, GRAINS, spanDays, suggestGrain, type AggregateSpec, type Grain } from '@/lib/timeSeries'
import { t } from '@/i18n'

const GRAIN_NAME: Record<Grain, string> = { day: t('Día'), week: t('Semana'), month: t('Mes'), quarter: t('Trimestre'), year: t('Año') }

type Choice = Grain | 'auto'

/** Controles de una gráfica: rango de fechas y agrupación por día, semana o mes. Es presentación pura. */
export function PeriodControls({
  grain,
  autoGrain,
  choice,
  onChoice,
  from,
  to,
  onFrom,
  onTo,
  min,
  max,
  filtered,
  onReset,
  invalid,
}: {
  grain: Grain
  autoGrain: Grain
  choice: Choice
  onChoice: (c: Choice) => void
  from: string
  to: string
  onFrom: (v: string) => void
  onTo: (v: string) => void
  min?: string
  max?: string
  filtered: boolean
  onReset: () => void
  invalid: boolean
}) {
  const options: { value: Choice; label: string; title: string }[] = [
    { value: 'auto', label: t('Auto'), title: t('Automática (hoy: {{v}})', { v: GRAIN_NAME[autoGrain] }) },
    ...GRAINS.map((g) => ({ value: g as Choice, label: GRAIN_NAME[g], title: GRAIN_NAME[g] })),
  ]
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <div role="group" aria-label={t('Rango de fechas')} className="flex items-center gap-1">
        <Input
          type="date"
          className="h-7 w-36 px-2 text-xs"
          aria-label={t('Desde')}
          aria-invalid={invalid}
          value={from}
          min={min}
          max={to || max}
          onChange={(e) => onFrom(e.target.value)}
        />
        <span className="text-muted-foreground">–</span>
        <Input
          type="date"
          className="h-7 w-36 px-2 text-xs"
          aria-label={t('Hasta')}
          aria-invalid={invalid}
          value={to}
          min={from || min}
          max={max}
          onChange={(e) => onTo(e.target.value)}
        />
      </div>
      <div role="group" aria-label={t('Agrupar por')} className="flex items-center gap-1">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            aria-pressed={choice === o.value}
            title={o.title}
            onClick={() => onChoice(o.value)}
            className={`rounded border px-2 py-0.5 ${choice === o.value ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
          >
            {o.label}
            {o.value === 'auto' && choice === 'auto' ? ` · ${GRAIN_NAME[grain]}` : ''}
          </button>
        ))}
      </div>
      {filtered && (
        <button type="button" className="text-foreground underline" onClick={onReset}>
          {t('Restablecer')}
        </button>
      )}
      {invalid && <span className="text-red-700 dark:text-red-300">{t('La fecha inicial es posterior a la final.')}</span>}
    </div>
  )
}

export interface PeriodSeries<R> {
  /** Filas ya recortadas al rango y agrupadas. */
  data: R[]
  grain: Grain
  /** Para `xFormat` de `ComboChart` y ejes de Recharts. */
  xFormat: (v: string | number) => string
  /** Rótulo largo de un cubo (tooltip, CSV). */
  titleFormat: (v: string | number) => string
  /** Pásalo a `actions` de `ChartCard`. */
  controls: ReactNode
}

/**
 * Da a una serie diaria su propio rango de fechas y su agrupación (día · semana · mes), sin volver a pedir datos:
 * recorta y reagrupa en el navegador. El rango solo puede estrechar lo que la pantalla ya cargó (el período global).
 *
 * `spec` debe ser estable (una constante del módulo): define cómo se combinan los campos al agrupar.
 */
export function usePeriodSeries<R extends object>(rows: R[], spec: AggregateSpec<R>): PeriodSeries<R> {
  const [choice, setChoice] = useState<Choice>('auto')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')

  const key = spec.dateKey
  const bounds = useMemo(() => {
    const days = rows.map((r) => String(r[key] ?? '').slice(0, 10)).filter(Boolean).sort()
    return { min: days[0], max: days[days.length - 1] }
  }, [rows, key])

  const invalid = Boolean(from && to && from > to)
  const clipped = useMemo(() => clipRange(rows, key, from || undefined, to || undefined), [rows, key, from, to])

  const first = from || bounds.min
  const last = to || bounds.max
  const autoGrain: Grain = first && last && first <= last ? suggestGrain(spanDays(first, last)) : 'day'
  const grain: Grain = choice === 'auto' ? autoGrain : choice

  const data = useMemo(() => aggregate(clipped, spec, grain), [clipped, spec, grain])
  const reset = () => {
    setFrom('')
    setTo('')
    setChoice('auto')
  }

  const controls = (
    <PeriodControls
      grain={grain}
      autoGrain={autoGrain}
      choice={choice}
      onChoice={setChoice}
      from={from}
      to={to}
      onFrom={setFrom}
      onTo={setTo}
      min={bounds.min}
      max={bounds.max}
      filtered={Boolean(from || to || choice !== 'auto')}
      onReset={reset}
      invalid={invalid}
    />
  )
  return {
    data,
    grain,
    xFormat: (v) => bucketLabel(v, grain),
    titleFormat: (v) => bucketTitle(v, grain),
    controls,
  }
}
