import { useMemo, useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, Segmented, pct1 } from '@/components/analytics/ui'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money, tone } from '@/lib/format'
import { priceAdvice, type AdviceAction, type AdviceRow } from '@/lib/priceAdvice'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const ACTION: Record<AdviceAction, { label: string; pill: string }> = {
  raise_to_floor: { label: t('Subir al piso'), pill: PILL.red },
  raise: { label: t('Subir'), pill: PILL.amber },
  lower: { label: t('Bajar'), pill: PILL.blue },
  hold_at_floor: { label: t('Sin espacio para bajar'), pill: PILL.slate },
}

const d0 = (v: number | null) => (v == null ? '—' : Math.round(v))

// El porqué de cada recomendación se arma aquí con los números que manda el backend (así sale en ES y EN).
function reason(r: AdviceRow): string {
  switch (r.action) {
    case 'raise_to_floor':
      return t('El precio cobrado ({{price}}) está bajo el piso con margen mínimo ({{floor}}).', {
        price: money(r.realized_price),
        floor: money(r.target_price),
      })
    case 'raise':
      return t('Quedan {{days}} días de stock entre canales y bodega: conviene vender más caro lo que se agota.', {
        days: d0(r.network_days),
      })
    case 'lower':
      return t('Hay {{days}} días de inventario en total: bajar un poco ayuda a rotarlo sin pasar del piso.', {
        days: d0(r.total_days),
      })
    default:
      return t('Sobra inventario ({{days}} días) pero el precio ya está en el piso con margen mínimo: no hay de dónde bajar.', {
        days: d0(r.total_days),
      })
  }
}

export function PriceAdvicePanel({ days, margin }: { days: number; margin: number }) {
  const [action, setAction] = useState<AdviceAction | 'all'>('all')
  const advice = useAsync(() => priceAdvice.get({ days, marginFloor: margin }), [days, margin])
  const sm = advice.data?.summary
  const rows = useMemo(
    () => (advice.data?.rows ?? []).filter((r) => action === 'all' || r.action === action),
    [advice.data, action],
  )

  return (
    <>
      <ErrorAlert message={advice.error} />
      <Callout tone="info">
        {t('Solo recomienda: no cambia ningún precio. Nunca baja del piso con el margen mínimo, y no estima cuántas ventas se pierden o se ganan al mover el precio: prueba un paso y mide.')}
      </Callout>
      {advice.data && !advice.data.has_plan_data && (
        <Callout tone="warning">
          {t('Aún no hay datos de inventario (Excel del tracker o stock de los canales): sin ellos solo se puede subir al piso.')}
        </Callout>
      )}
      <div className="grid gap-4 md:grid-cols-4">
        <Kpi title={t('Subir al piso')} value={count(sm?.raise_to_floor ?? 0)} hint={t('cobran menos de lo necesario')} className={(sm?.raise_to_floor ?? 0) > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Subir por poco stock')} value={count(sm?.raise ?? 0)} hint={t('menos de {{days}} días', { days: advice.data?.params.low_days ?? 14 })} />
        <Kpi title={t('Bajar por exceso')} value={count(sm?.lower ?? 0)} hint={t('más de {{days}} días', { days: advice.data?.params.high_days ?? 60 })} />
        <Kpi title={t('Sin recomendación')} value={count(sm?.skipped ?? 0)} hint={t('sin costo o con pocas ventas')} />
      </div>

      <Segmented
        label={t('Acción')}
        value={action}
        options={[
          { value: 'all', label: t('Todas') },
          { value: 'raise_to_floor', label: ACTION.raise_to_floor.label },
          { value: 'raise', label: ACTION.raise.label },
          { value: 'lower', label: ACTION.lower.label },
          { value: 'hold_at_floor', label: ACTION.hold_at_floor.label },
        ]}
        onChange={setAction}
      />

      <Card>
        <CardContent className="overflow-x-auto pt-4">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Producto')}</TableHead>
                <TableHead>{t('Canal')}</TableHead>
                <TableHead>{t('Acción')}</TableHead>
                <TableHead className="text-right">{t('Precio de lista')}</TableHead>
                <TableHead className="text-right">{t('Propuesto')}</TableHead>
                <TableHead className="text-right">{t('Margen')}</TableHead>
                <TableHead>{t('Por qué')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="text-muted-foreground py-10 text-center">
                    {advice.loading ? t('Cargando…') : t('No hay recomendaciones con estos filtros.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={`${r.channel}-${r.sku}`}>
                  <TableCell>
                    <div className="flex min-w-48 flex-col">
                      <span className="font-medium">{r.product_name ?? r.sku}</span>
                      <span className="text-muted-foreground text-xs">{r.sku}</span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <ChannelBadge channel={r.channel} />
                  </TableCell>
                  <TableCell>
                    <Pill label={ACTION[r.action].label} className={ACTION[r.action].pill} />
                  </TableCell>
                  <TableCell className="text-right">{money(r.list_price)}</TableCell>
                  <TableCell className="text-right">
                    <strong>{money(r.suggested_list_price)}</strong>
                    {r.change_pct !== 0 && (
                      <span className={`ml-1 text-xs ${tone(r.change_pct)}`}>
                        {r.change_pct > 0 ? '+' : ''}
                        {pct1(r.change_pct)}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap">
                    <span className={tone(r.current.margin)}>{pct1(r.current.margin)}</span>
                    {r.change_pct !== 0 && (
                      <>
                        {' → '}
                        <span className={tone(r.projected.margin)}>{pct1(r.projected.margin)}</span>
                      </>
                    )}
                  </TableCell>
                  <TableCell className="text-muted-foreground max-w-sm text-xs">{reason(r)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      <Hint>
        {t('El piso usa comisión, reembolsos, envío, costo y publicidad reales del periodo. Los días de stock salen del Planificador (canales + bodega para subir; todo el inventario para bajar). El paso de ajuste es de {{step}}.', {
          step: pct1(advice.data?.params.step ?? 0.05),
        })}
      </Hint>
    </>
  )
}
