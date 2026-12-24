// Desvío del pronóstico por canal: ¿lo vendido las últimas semanas cayó dentro del rango que el simulador esperaba? Un canal que se sale
// del rango genera una alerta (categoría inventario). Solo lectura. Importado por App.tsx. API: GET /api/inventory-simulator/deviation
// (backend: inventory_simulator_deviation.py).
import { useState } from 'react'
import { Loader2, RefreshCw } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { DeviationChannelCard } from '@/components/inventory/DeviationChannelCard'
import { Kpi } from '@/components/inventory/SimulatorPlan'
import { Button } from '@/components/ui/button'
import { count } from '@/lib/format'
import { inventorySimulator } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

export function InventoryDeviation() {
  const [fresh, setFresh] = useState(0) // cada pulsación recalcula en el servidor en vez de usar lo guardado en memoria
  const res = useAsync(() => inventorySimulator.deviation(fresh > 0), [fresh])
  const d = res.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('Desvío del pronóstico por canal')}</h1>
          <p className="text-muted-foreground text-sm">
            {t('Compara lo que cada canal vendió las últimas semanas con el rango de 10 % a 90 % que el simulador esperaba con lo que se sabía entonces. Si un canal se sale del rango, avisa en Alertas.')}
          </p>
        </div>
        <Button type="button" variant="outline" size="sm" disabled={res.loading} onClick={() => setFresh((n) => n + 1)}>
          <RefreshCw className={`mr-1 size-3.5 ${res.loading ? 'animate-spin' : ''}`} />
          {t('Recalcular')}
        </Button>
      </div>

      {res.error && <ErrorAlert message={res.error} />}
      {res.loading && !d && (
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin" /> {t('Calculando… puede tardar unos segundos.')}
        </p>
      )}

      {d && d.channels.length === 0 && <Callout tone="info">{t('Todavía no hay ventas por canal para comparar.')}</Callout>}

      {d && d.channels.length > 0 && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi title={t('Canales')} value={count(d.summary.channels)} />
            <Kpi title={t('Fuera del rango')} value={count(d.summary.off_track)} tone={d.summary.off_track > 0 ? 'bad' : 'good'} />
            <Kpi title={t('Dentro de lo esperado')} value={count(d.summary.within)} />
            <Kpi title={t('Datos atrasados')} value={count(d.summary.stale)} />
          </div>

          {d.channels.map((c) => (
            <DeviationChannelCard key={c.channel} c={c} />
          ))}

          <Hint>
            {t('Una semana cuenta como desvío si queda fuera del rango y además la diferencia es de al menos {{u}} unidades y {{p}} % del pronóstico. Dos semanas seguidas en el mismo sentido son una alerta de advertencia; una sola, un aviso. Un canal con datos atrasados no se juzga.', {
              u: d.limits.min_gap_units,
              p: Math.round(d.limits.min_gap_pct * 100),
            })}
          </Hint>
        </>
      )}
    </div>
  )
}
