// Canibalización entre SKU, del laboratorio del simulador: cuánto vende un producto a costa de otro cuando se promociona.
// Importado por SimulatorLab. API: GET /api/inventory-simulator/cannibalization (backend: inventory_simulator_cannibalization.py).
// Es observacional (historial con descuento >= 10 %): sugiere, no prueba. Solo lectura.
import { useMemo, useState } from 'react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { inventorySimulator, type CannibalSku, type CannibalVerdict } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const perDay = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}`
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })
const PAGE = 25

const verdictText = (v: CannibalVerdict): string =>
  ({
    cannibal: t('Le quita ventas'),
    halo: t('Le suma ventas'),
    none: t('Sin efecto claro'),
    unclear: t('Poco claro'),
    insufficient: t('Pocos datos'),
  })[v]

const verdictClass = (v: CannibalVerdict) =>
  v === 'cannibal' ? 'text-red-600 dark:text-red-400' : v === 'halo' ? 'text-emerald-600 dark:text-emerald-400' : 'text-muted-foreground'

function skuLine(s: CannibalSku): string {
  if (s.rate == null) return t('{{sku}}: su alza propia en promoción no se distingue del ruido, así que no se estima cuánto quita a otros.', { sku: s.sku })
  return t('{{sku}}: por cada 100 unidades extra que vende en promoción, quita unas {{n}} a otros productos y suma {{m}} por efecto halo.', {
    sku: s.sku,
    n: Math.round(s.rate * 100),
    m: s.own_extra_per_day > 0 ? Math.round((s.halo_per_day / s.own_extra_per_day) * 100) : 0,
  })
}

export function SimulatorCannibalization({ sku }: { sku: string }) {
  const q = useAsync(() => inventorySimulator.cannibalization(), [])
  const [onlyThis, setOnlyThis] = useState(false)
  const [limit, setLimit] = useState(PAGE)
  const d = q.data
  const pairs = useMemo(() => (d ? d.pairs.filter((p) => !onlyThis || p.from === sku || p.to === sku) : []), [d, onlyThis, sku])
  const mine = d?.skus.find((s) => s.sku === sku)

  return (
    <div className="space-y-4">
      <Hint>
        {t('Cuando un producto se vende con descuento, ¿los demás venden menos? Se compara cada día en promoción (precio al menos {{d}} abajo del habitual de su canal) contra los días normales de alrededor, descontando lo que se movió todo el catálogo. Es una lectura del historial: sugiere, no prueba.', {
          d: pct0(d?.params.discount ?? 0.1),
        })}
      </Hint>
      <ErrorAlert message={q.error} />
      {q.loading && <p className="text-muted-foreground text-sm">{t('Calculando…')}</p>}
      {d && (
        <>
          {mine ? (
            <Callout tone={mine.rate != null && mine.rate >= 0.3 ? 'warning' : 'info'}>{skuLine(mine)}</Callout>
          ) : (
            sku !== 'ALL' && <Callout tone="info">{t('{{sku}} no tiene suficientes días en promoción para estimar su efecto sobre otros productos.', { sku })}</Callout>
          )}

          <Card>
            <CardContent className="space-y-3 overflow-x-auto pt-4">
              <div>
                <h3 className="text-sm font-semibold">{t('Productos que se promocionaron')}</h3>
                <p className="text-muted-foreground text-xs">
                  {t('Se revisaron {{n}} productos y {{p}} pares; aquí los que tienen al menos {{min}} días en promoción. Ordenados por las unidades que quitan a otros por día de promoción.', {
                    n: count(d.skus_total),
                    p: count(d.pairs_tested),
                    min: d.params.min_promo_days,
                  })}
                </p>
              </div>
              {d.skus.length === 0 ? (
                <Hint>{t('Ningún producto tiene suficientes días con descuento en el historial.')}</Hint>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Producto')}</TableHead>
                      <TableHead className="text-right">{t('Días en promoción')}</TableHead>
                      <TableHead className="text-right">{t('Descuento típico')}</TableHead>
                      <TableHead className="text-right">{t('Alza propia')}</TableHead>
                      <TableHead className="text-right">{t('Unidades extra por día')}</TableHead>
                      <TableHead className="text-right">{t('Quita a otros por día')}</TableHead>
                      <TableHead className="text-right">{t('Suma a otros por día')}</TableHead>
                      <TableHead className="text-right">{t('Neto por día')}</TableHead>
                      <TableHead className="text-right">{t('Quita por cada 100 extra')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {d.skus.map((s) => (
                      <TableRow key={s.sku} className={s.sku === sku ? 'bg-blue-50 font-medium dark:bg-slate-800' : ''}>
                        <TableCell>{s.sku}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.promo_days}</TableCell>
                        <TableCell className="text-right tabular-nums">{pct0(s.discount_mean)}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.own_uplift_pct == null ? '—' : `${s.own_uplift_pct > 0 ? '+' : ''}${pct0(s.own_uplift_pct)}`}</TableCell>
                        <TableCell className="text-right tabular-nums">{perDay(s.own_extra_per_day)}</TableCell>
                        <TableCell className={`text-right tabular-nums ${s.cannibalized_per_day > 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{s.cannibalized_per_day > 0 ? `−${s.cannibalized_per_day.toFixed(1)}` : '—'}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.halo_per_day > 0 ? `+${s.halo_per_day.toFixed(1)}` : '—'}</TableCell>
                        <TableCell className="text-right tabular-nums">{perDay(s.net_per_day)}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.rate == null ? '—' : count(Math.round(s.rate * 100))}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              <Hint>{t('«Quita por cada 100 extra» solo se calcula si el alza propia se distingue del ruido. Con ese número puedes estimar cuánto de lo que agrega un evento propio sale de otros productos.')}</Hint>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="space-y-3 overflow-x-auto pt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">{t('Efectos entre productos')}</h3>
                  <p className="text-muted-foreground text-xs">{t('Solo los pares con un efecto claro (la diferencia pasa el umbral de ruido t ≥ {{t}}). Las unidades son por día de promoción.', { t: d.params.t_min })}</p>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant={onlyThis ? 'outline' : 'default'} onClick={() => setOnlyThis(false)}>
                    {t('Todos')}
                  </Button>
                  <Button size="sm" variant={onlyThis ? 'default' : 'outline'} disabled={sku === 'ALL'} onClick={() => setOnlyThis(true)}>
                    {t('Con {{sku}}', { sku })}
                  </Button>
                </div>
              </div>
              {pairs.length === 0 ? (
                <Hint>{t('No hay pares con un efecto distinguible del ruido.')}</Hint>
              ) : (
                <>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t('Se promociona')}</TableHead>
                        <TableHead>{t('Producto afectado')}</TableHead>
                        <TableHead>{t('Efecto')}</TableHead>
                        <TableHead className="text-right">{t('Unidades por día')}</TableHead>
                        <TableHead className="text-right">{t('Cambio')}</TableHead>
                        <TableHead className="text-right">{t('Días comparados')}</TableHead>
                        <TableHead className="text-right">{t('Venta normal por día')}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {pairs.slice(0, limit).map((p) => (
                        <TableRow key={`${p.from}-${p.to}`}>
                          <TableCell>{p.from}</TableCell>
                          <TableCell>{p.to}</TableCell>
                          <TableCell className={verdictClass(p.verdict)}>{verdictText(p.verdict)}</TableCell>
                          <TableCell className="text-right tabular-nums">{perDay(p.units_per_day)}</TableCell>
                          <TableCell className="text-right tabular-nums">{`${p.effect_pct > 0 ? '+' : ''}${pct0(p.effect_pct)}`}</TableCell>
                          <TableCell className="text-right tabular-nums">{p.days}</TableCell>
                          <TableCell className="text-right tabular-nums">{p.base_per_day.toFixed(1)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  {pairs.length > limit && (
                    <Button variant="outline" size="sm" onClick={() => setLimit((n) => n + PAGE)}>
                      {t('Ver más ({{n}})', { n: pairs.length - limit })}
                    </Button>
                  )}
                </>
              )}
              <Callout tone="info">
                {t('Si dos productos se promocionaron el mismo día, sus efectos se confunden; los días con cambios fuertes de temporada se descartan. Para confirmarlo, prueba una promoción de un solo producto y compara.')}
              </Callout>
              <p className="text-muted-foreground text-xs">{t('Historial hasta {{date}}.', { date: day(d.as_of) })}</p>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
