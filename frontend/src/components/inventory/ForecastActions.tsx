// Resumen "qué hacer esta semana" del pronóstico de temporada. Importado por pages/SeasonForecast.tsx.
// No llama a la API: junta lo que ya cargó la pantalla (ver lib/seasonActions.ts, que decide qué acciones y en qué orden).
import { Card, CardContent } from '@/components/ui/card'
import { count, money } from '@/lib/format'
import { seasonActions, type ActionTone, type SeasonAction, type SeasonActionInputs } from '@/lib/seasonActions'
import { dl, t } from '@/i18n'

const day = (iso: string) => (iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' }) : '—')
const pct0 = (v: number) => `${(v * 100).toFixed(0)} %`

const BORDER: Record<ActionTone, string> = {
  danger: 'border-l-red-500',
  warning: 'border-l-amber-500',
  info: 'border-l-blue-500',
}

function text(a: SeasonAction): { title: string; detail?: string } {
  switch (a.code) {
    case 'order_late':
      return {
        title: t('El pedido de la temporada ya va tarde'),
        detail: t('Debía hacerse el {{date}}, hace {{n}} días. Cada día de retraso acerca la llegada a la temporada.', { date: day(a.date), n: count(a.days) }),
      }
    case 'order_soon':
      return {
        title: t('Haz el pedido de la temporada'),
        detail: t('Hay que pedir antes del {{date}} (en {{n}} días) para que llegue a tiempo.', { date: day(a.date), n: count(a.days) }),
      }
    case 'reorder':
      return {
        title: t('Repón {{units}} u. en {{skus}} productos', { units: count(a.units), skus: count(a.skus) }),
        detail: t('Las ventas van a {{pace}} de lo esperado; la reposición cuesta {{cash}}. Revisa el detalle en Seguimiento.', { pace: pct0(a.pace), cash: money(a.cash) }),
      }
    case 'reorder_too_late':
      return {
        title: t('Reponer ya no llega a tiempo'),
        detail: t('Las ventas van a {{pace}} de lo esperado, pero un pedido de hoy llegaría el {{date}}, con la temporada terminada.', { pace: pct0(a.pace), date: day(a.date) }),
      }
    case 'sku_deviation':
      return {
        title: t('{{n}} productos se desvían mucho del pronóstico', { n: count(a.count) }),
        detail: a.skus.join(', ') + (a.count > a.skus.length ? t(' y {{n}} más', { n: count(a.count - a.skus.length) }) : ''),
      }
    case 'no_cost':
      return {
        title: t('{{n}} productos a comprar no tienen costo', { n: count(a.count) }),
        detail: t('El efectivo del pronóstico está subestimado hasta que tengan costo de aterrizaje.'),
      }
    case 'week_off':
      return {
        title: a.ratio > 1 ? t('La última semana se vendió {{pct}} más de lo esperado', { pct: pct0(a.ratio - 1) }) : t('La última semana se vendió {{pct}} menos de lo esperado', { pct: pct0(1 - a.ratio) }),
        detail: t('Semana del {{a}} al {{b}}. Puede ser un pico o un valle del calendario (el pronóstico reparte cada mes de forma pareja), no necesariamente un cambio de tendencia.', { a: day(a.first), b: day(a.last) }),
      }
    case 'forecast_error':
      return {
        title: t('El pronóstico de {{year}} se equivocó {{pct}}', { year: a.year, pct: pct0(a.wape) }),
        detail: t('Toma la compra sugerida con cautela y apóyate en el escenario alto o bajo según el ritmo real.'),
      }
    case 'all_clear':
      return { title: t('Nada urgente esta semana'), detail: t('El ritmo va dentro de lo esperado y no hay pedidos por hacer.') }
  }
}

export function ForecastActions(props: SeasonActionInputs) {
  const actions = seasonActions(props)
  return (
    <Card>
      <CardContent className="space-y-3 pt-4">
        <h2 className="text-lg font-semibold">{t('Qué hacer esta semana')}</h2>
        <ol className="space-y-2">
          {actions.map((a) => {
            const { title, detail } = text(a)
            return (
              <li key={a.code} className={`rounded-md border border-l-4 p-3 ${BORDER[a.tone]}`}>
                <div className="text-sm font-semibold">{title}</div>
                {detail && <p className="text-muted-foreground mt-0.5 text-xs">{detail}</p>}
              </li>
            )
          })}
        </ol>
      </CardContent>
    </Card>
  )
}
