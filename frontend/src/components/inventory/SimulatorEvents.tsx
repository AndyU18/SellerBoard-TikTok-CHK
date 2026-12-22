// Eventos propios del simulador: editor del formulario y tarjeta con lo que agrega cada uno. Importado por pages/InventorySimulator.tsx.
// API: el campo `events` de POST /api/inventory-simulator/run y su `event_impact` (backend: inventory_simulator_events.py).
// El efecto (demanda y descuento) es un SUPUESTO del usuario, no una medición: se dice en pantalla.
import { Plus, X } from 'lucide-react'
import { Callout, Hint } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { MAX_EVENTS, type EventImpact } from '@/lib/inventorySimulator'
import { DISCOUNT_PCT_MAX, emptyEvent, eventDays, eventProblem, LIFT_PCT_MAX, LIFT_PCT_MIN, NAME_MAX, type EventProblem, type EventRow } from '@/lib/simEvents'
import { dl, t } from '@/i18n'

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${count(Math.abs(Math.round(v)))}`

const problemText = (p: EventProblem): string =>
  ({
    dates: t('Pon la fecha de inicio y la de fin (el fin no puede ser antes que el inicio).'),
    lift: t('El efecto en la demanda va de {{min}} % a +{{max}} %.', { min: LIFT_PCT_MIN, max: LIFT_PCT_MAX }),
    discount: t('El descuento va de 0 % a {{max}} %.', { max: DISCOUNT_PCT_MAX }),
    name: t('El nombre admite hasta {{n}} letras.', { n: NAME_MAX }),
  })[p]

export function EventsEditor({ rows, onChange, start }: { rows: EventRow[]; onChange: (rows: EventRow[]) => void; start?: string }) {
  const patch = (i: number, p: Partial<EventRow>) => onChange(rows.map((x, j) => (j === i ? { ...x, ...p } : x)))
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">{t('Eventos propios')}</span>
        <Button type="button" variant="ghost" size="sm" disabled={rows.length >= MAX_EVENTS} onClick={() => onChange([...rows, emptyEvent(rows.at(-1)?.end || start || '')])}>
          <Plus className="mr-1 size-3.5" />
          {t('Agregar')}
        </Button>
      </div>
      {rows.length === 0 ? (
        <p className="text-muted-foreground text-[11px]">
          {t('Opcional: define una promoción, un pico o una caída con fechas y efecto (por ejemplo, un día de TikTok Shop con +80 % de demanda) y mira cuántas unidades agrega y cómo cambia el resultado. Hasta {{n}} eventos.', { n: MAX_EVENTS })}
        </p>
      ) : (
        <Hint>{t('El efecto es un supuesto tuyo: el simulador no lo mide. Demanda +50 % = vende una vez y media lo normal esos días; el descuento baja el precio y la demanda responde con la elasticidad.')}</Hint>
      )}
      {rows.map((r, i) => {
        const problem = eventProblem(r)
        const days = eventDays(r)
        return (
          <div key={i} className="space-y-1.5 rounded-md border p-2">
            <div className="flex items-center gap-2">
              <Input aria-label={t('Nombre del evento')} placeholder={t('Nombre (opcional)')} maxLength={NAME_MAX + 20} value={r.name} onChange={(e) => patch(i, { name: e.target.value })} />
              <Button type="button" variant="ghost" size="icon" aria-label={t('Quitar')} onClick={() => onChange(rows.filter((_, j) => j !== i))}>
                <X className="size-4" />
              </Button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="block space-y-1">
                <span className="text-muted-foreground text-[11px]">{t('Desde')}</span>
                <Input type="date" value={r.start} onChange={(e) => patch(i, { start: e.target.value, end: r.end && r.end >= e.target.value ? r.end : e.target.value })} />
              </label>
              <label className="block space-y-1">
                <span className="text-muted-foreground text-[11px]">{t('Hasta')}</span>
                <Input type="date" value={r.end} min={r.start || undefined} onChange={(e) => patch(i, { end: e.target.value })} />
              </label>
              <label className="block space-y-1">
                <span className="text-muted-foreground text-[11px]">{t('Efecto en la demanda (%)')}</span>
                <Input inputMode="decimal" placeholder="+50" value={r.lift} onChange={(e) => patch(i, { lift: e.target.value })} />
              </label>
              <label className="block space-y-1">
                <span className="text-muted-foreground text-[11px]">{t('Descuento de precio (%)')}</span>
                <Input inputMode="decimal" placeholder="0" value={r.discount} onChange={(e) => patch(i, { discount: e.target.value })} />
              </label>
            </div>
            {problem ? (
              <p className="text-[11px] text-red-600 dark:text-red-400">{problemText(problem)}</p>
            ) : (
              days > 0 && <p className="text-muted-foreground text-[11px]">{t('{{n}} días', { n: days })}</p>
            )}
          </div>
        )
      })}
      {rows.some((r) => eventProblem(r)) && <Callout tone="warning">{t('Los eventos con errores no se incluyen en la simulación hasta que los corrijas.')}</Callout>}
    </div>
  )
}

/** Lo que agrega cada evento propio contra el mismo plan sin él. */
export function EventImpactCard({ impact }: { impact: EventImpact[] }) {
  if (impact.length === 0) return null
  const total = impact.reduce((s, e) => s + e.extra_units, 0)
  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <div>
          <h2 className="text-lg font-semibold">{t('Tus eventos')}</h2>
          <p className="text-muted-foreground text-xs">
            {t('Unidades y venta que agrega cada evento frente al mismo plan sin él. Es el efecto que tú pusiste, no una medición; los eventos que se traslapan se miden uno por uno, así que no suman exacto.')}
          </p>
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Evento')}</TableHead>
              <TableHead>{t('Fechas')}</TableHead>
              <TableHead className="text-right">{t('Días dentro del horizonte')}</TableHead>
              <TableHead className="text-right">{t('Unidades extra')}</TableHead>
              <TableHead className="text-right">{t('Venta extra')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {impact.map((e, i) => (
              <TableRow key={`${e.start}-${i}`}>
                <TableCell className="font-medium">{e.name || t('Evento propio')}</TableCell>
                <TableCell>{e.start === e.end ? day(e.start) : `${day(e.start)} – ${day(e.end)}`}</TableCell>
                <TableCell className="text-right tabular-nums">{e.in_horizon_days}</TableCell>
                <TableCell className={`text-right tabular-nums ${e.extra_units < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{signed(e.extra_units)}</TableCell>
                <TableCell className={`text-right tabular-nums ${e.extra_revenue < 0 ? 'text-red-600 dark:text-red-400' : ''}`}>{e.extra_revenue < 0 ? `−${money(-e.extra_revenue)}` : money(e.extra_revenue)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {impact.length > 1 && <p className="text-muted-foreground text-xs">{t('Suma de unidades extra: {{n}}.', { n: signed(total) })}</p>}
        {impact.some((e) => e.in_horizon_days === 0) && <Callout tone="info">{t('Un evento fuera de las fechas de la simulación no cambia nada.')}</Callout>}
      </CardContent>
    </Card>
  )
}
