import { dl, t } from '@/i18n'
import { isoDate } from '@/lib/format'

/**
 * Series de tiempo en el navegador: recorta un rango de fechas y reagrupa datos diarios por día, semana o mes.
 * Es lógica pura (sin React): la usan `usePeriodSeries` y los controles de las gráficas.
 *
 * Las claves de fecha son ISO (`YYYY-MM-DD`). La semana empieza en lunes, igual que `weekKey` y el motor de períodos.
 */
export type Grain = 'day' | 'week' | 'month' | 'quarter' | 'year'
export const GRAINS: Grain[] = ['day', 'week', 'month', 'quarter', 'year']

/** Cómo se combinan los campos de varios días en un solo cubo. */
export interface AggregateSpec<R> {
  /** Campo con la fecha ISO de cada fila. */
  dateKey: keyof R & string
  /** Se suman (ventas, gasto, unidades…). */
  sum?: (keyof R & string)[]
  /** Se promedian entre los días con dato (tasas que no se pueden sumar). */
  mean?: (keyof R & string)[]
  /** Se queda el valor del último día del cubo (saldos, seguidores acumulados…). */
  last?: (keyof R & string)[]
  /** Campos calculados a partir de los ya agregados (ROAS = ventas / gasto), para que no se promedien mal. */
  derive?: (bucket: R) => Partial<R>
}

const parse = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`)
const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) ? v : 0)

/** Primer día del cubo al que pertenece `iso` (el propio día, el lunes de la semana, el día 1 del mes, del trimestre o del año). */
export function bucketStart(iso: string, grain: Grain): string {
  const day = iso.slice(0, 10)
  if (grain === 'day') return day
  const d = parse(day)
  if (grain === 'week') d.setDate(d.getDate() - ((d.getDay() + 6) % 7))
  else if (grain === 'month') d.setDate(1)
  else if (grain === 'quarter') d.setMonth(Math.floor(d.getMonth() / 3) * 3, 1)
  else d.setMonth(0, 1)
  return isoDate(d)
}

/** Días entre dos fechas ISO, contando ambos extremos. */
export function spanDays(start: string, end: string): number {
  return Math.round((parse(end).getTime() - parse(start).getTime()) / 86_400_000) + 1
}

/** Granularidad razonable para un rango: diaria hasta ~2 meses, semanal hasta ~1 año y mensual más allá. */
export function suggestGrain(days: number): Grain {
  if (days <= 62) return 'day'
  if (days <= 400) return 'week'
  return 'month'
}

/** Recorta las filas al rango [from, to] (cualquiera puede faltar). Con el rango invertido no se recorta nada. */
export function clipRange<R extends object>(rows: R[], dateKey: keyof R & string, from?: string, to?: string): R[] {
  if (from && to && from > to) return rows
  return rows.filter((r) => {
    const d = String(r[dateKey] ?? '').slice(0, 10)
    return d !== '' && (!from || d >= from) && (!to || d <= to)
  })
}

/** Reagrupa las filas por cubo y devuelve una fila por cubo, en orden cronológico. Con 'day' solo ordena. */
export function aggregate<R extends object>(rows: R[], spec: AggregateSpec<R>, grain: Grain): R[] {
  const key = spec.dateKey
  const sorted = [...rows].sort((a, b) => String(a[key]).localeCompare(String(b[key])))
  if (grain === 'day') return sorted

  const groups = new Map<string, R[]>()
  for (const r of sorted) {
    const k = bucketStart(String(r[key]), grain)
    const g = groups.get(k)
    if (g) g.push(r)
    else groups.set(k, [r])
  }

  return [...groups.entries()].map(([start, members]) => {
    // La base conserva los campos sin regla (etiquetas, banderas) del primer día del cubo.
    const out: Record<string, unknown> = { ...members[0], [key]: start }
    for (const f of spec.sum ?? []) out[f] = members.reduce((acc, r) => acc + num(r[f]), 0)
    for (const f of spec.mean ?? []) {
      const vals = members.map((r) => r[f]).filter((v): v is number & typeof v => typeof v === 'number' && Number.isFinite(v))
      out[f] = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null
    }
    for (const f of spec.last ?? []) out[f] = members[members.length - 1][f]
    const bucket = out as unknown as R
    return spec.derive ? { ...bucket, ...spec.derive(bucket) } : bucket
  })
}

const quarterLabel = (iso: string) => {
  const d = parse(iso)
  return t('T{{q}} {{year}}', { q: Math.floor(d.getMonth() / 3) + 1, year: d.getFullYear() })
}

/** Etiqueta corta del eje X para un cubo, en el idioma de la interfaz. */
export function bucketLabel(iso: string | number, grain: Grain): string {
  const s = String(iso).slice(0, 10)
  const locale = dl('es-MX')
  if (grain === 'month') return parse(s).toLocaleDateString(locale, { month: 'short', year: '2-digit' })
  if (grain === 'quarter') return quarterLabel(s)
  if (grain === 'year') return String(parse(s).getFullYear())
  const day = parse(s).toLocaleDateString(locale, { day: '2-digit', month: 'short' })
  return grain === 'week' ? t('Sem. {{day}}', { day }) : day
}

/** Rótulo largo (tooltip y CSV): el rango que cubre el cubo. */
export function bucketTitle(iso: string | number, grain: Grain): string {
  const s = String(iso).slice(0, 10)
  const locale = dl('es-MX')
  const d = parse(s)
  if (grain === 'day') return d.toLocaleDateString(locale, { dateStyle: 'medium' })
  if (grain === 'month') return d.toLocaleDateString(locale, { month: 'long', year: 'numeric' })
  if (grain === 'quarter') return quarterLabel(s)
  if (grain === 'year') return String(d.getFullYear())
  const end = new Date(d)
  end.setDate(end.getDate() + 6)
  return t('Semana del {{start}} al {{end}}', {
    start: d.toLocaleDateString(locale, { dateStyle: 'medium' }),
    end: end.toLocaleDateString(locale, { dateStyle: 'medium' }),
  })
}
