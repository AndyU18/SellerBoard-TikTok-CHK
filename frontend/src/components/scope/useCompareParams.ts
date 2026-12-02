import { useMemo } from 'react'

import { isoDate } from '@/lib/format'
import type { CompareParams } from '@/lib/insights'
import { useScope } from '@/lib/scope'

const DAY_MS = 86_400_000
// Fuera del render: la fecha de hoy no cambia mientras la pantalla está abierta.
const TODAY = isoDate(new Date())

/**
 * Parámetros de los endpoints de análisis (`/api/insights/*`) a partir de la barra global de filtros.
 * `incomplete` avisa cuando la comparación elegida aún no tiene todos sus datos (rango libre sin fechas, evento sin elegir):
 * en ese caso se pide sin comparación en lugar de fallar.
 */
export function useCompareParams(): { params: CompareParams; incomplete: boolean } {
  const scope = useScope()
  const incomplete = (scope.compare === 'custom' && !(scope.cmpStart && scope.cmpEnd)) || (scope.compare === 'event' && !scope.event)
  const compare = incomplete ? 'none' : scope.compare

  const params = useMemo<CompareParams>(() => {
    const end = scope.range.end ?? TODAY
    // "Todo" no tiene fecha de inicio: se usan los últimos 12 meses para que el eje siga legible.
    const start = scope.range.start ?? isoDate(new Date(new Date(`${end}T00:00:00`).getTime() - 364 * DAY_MS))
    return {
      start,
      end,
      channel: scope.channelParam || undefined,
      account: scope.account || undefined,
      skus: scope.filters.skus,
      family: scope.family,
      granularity: scope.granularity,
      compare,
      cmpStart: scope.cmpStart || undefined,
      cmpEnd: scope.cmpEnd || undefined,
      event: scope.event || undefined,
      eventYear: Number(end.slice(0, 4)),
      rolling: scope.rolling || undefined,
    }
  }, [
    scope.range.start,
    scope.range.end,
    scope.channelParam,
    scope.account,
    scope.filters.skus,
    scope.family,
    scope.granularity,
    compare,
    scope.cmpStart,
    scope.cmpEnd,
    scope.event,
    scope.rolling,
  ])

  return { params, incomplete }
}
