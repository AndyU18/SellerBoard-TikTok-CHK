// Por qué cada promoción de TikTok se pudo medir o no, con su efecto cuando sí. Importado por pages/InventoryPromoEvents.tsx.
// Datos: `activities` y `summary.by_verdict` de GET /api/inventory-simulator/promo-events (backend: inventory_simulator_promo_events.py).
import { useMemo, useState } from 'react'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { PromoActivity, PromoVerdict } from '@/lib/inventorySimulator'
import { dl, t } from '@/i18n'

const ORDER: PromoVerdict[] = ['measured', 'overlap', 'thin_base', 'no_history', 'too_long', 'too_short', 'open_ended', 'not_started']

export const verdictName = (v: PromoVerdict): string =>
  ({
    measured: t('Medida'),
    overlap: t('Se cruza con otra'),
    thin_base: t('Pocas ventas previas'),
    no_history: t('Sin ventas previas'),
    too_long: t('Dura meses'),
    too_short: t('Muy corta'),
    open_ended: t('Sin fin definido'),
    not_started: t('Aún no empieza'),
  })[v]

export const verdictReason = (v: PromoVerdict): string =>
  ({
    measured: t('Tiene ventas suficientes antes, una duración acotada y ninguna otra promoción cambió a la vez: su efecto es creíble.'),
    overlap: t('Otra promoción de los mismos productos empezó o terminó en esa ventana: no se puede separar el efecto de cada una.'),
    thin_base: t('Los 14 días previos tuvieron muy pocas ventas: cualquier cambio parecería enorme.'),
    no_history: t('No hay ventas de esos productos antes de la promoción: no hay con qué compararla.'),
    too_long: t('Dura meses: es parte del precio de siempre, no un pico que se pueda separar.'),
    too_short: t('Dura menos de 3 días: el ruido diario pesa más que el efecto.'),
    open_ended: t('No tiene una fecha de fin real.'),
    not_started: t('Todavía no empieza.'),
  })[v]

const VERDICT_CLASS: Record<PromoVerdict, string> = {
  measured: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  overlap: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  thin_base: 'bg-muted text-muted-foreground',
  no_history: 'bg-muted text-muted-foreground',
  too_long: 'bg-muted text-muted-foreground',
  too_short: 'bg-muted text-muted-foreground',
  open_ended: 'bg-muted text-muted-foreground',
  not_started: 'bg-muted text-muted-foreground',
}

const day = (iso: string | null) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' }) : '—')
const signedPct = (v: number | null) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(0)} %`)

export function PromoVerdictTable({ activities, byVerdict }: { activities: PromoActivity[]; byVerdict: Record<PromoVerdict, number> }) {
  const [filter, setFilter] = useState<PromoVerdict | null>(null)
  const rows = useMemo(() => (filter ? activities.filter((a) => a.verdict === filter) : activities), [activities, filter])
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2" role="group" aria-label={t('Filtrar por veredicto')}>
        {ORDER.filter((v) => byVerdict[v] > 0).map((v) => (
          <button
            key={v}
            type="button"
            aria-pressed={filter === v}
            onClick={() => setFilter(filter === v ? null : v)}
            className={`rounded-full border px-3 py-1 text-xs ${filter === v ? 'border-primary bg-primary/10 font-semibold' : 'text-muted-foreground'}`}
          >
            {verdictName(v)} · {byVerdict[v]}
          </button>
        ))}
      </div>
      {filter && <p className="text-muted-foreground text-xs">{verdictReason(filter)}</p>}
      <div className="max-h-[28rem] overflow-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('Promoción')}</TableHead>
              <TableHead>{t('Tipo')}</TableHead>
              <TableHead>{t('Fechas')}</TableHead>
              <TableHead className="text-right">{t('Días')}</TableHead>
              <TableHead>{t('Veredicto')}</TableHead>
              <TableHead className="text-right">{t('Efecto medido')}</TableHead>
              <TableHead className="text-right">{t('Efecto sin la temporada')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((a) => (
              <TableRow key={a.activity_id}>
                <TableCell className="max-w-64 truncate font-medium" title={a.title}>
                  {a.title || a.activity_id}
                </TableCell>
                <TableCell className="text-muted-foreground text-xs">{a.type || '—'}</TableCell>
                <TableCell className="whitespace-nowrap text-xs">{a.begin ? `${day(a.begin)} – ${a.end && a.end < '2100' ? day(a.end) : '…'}` : '—'}</TableCell>
                <TableCell className="text-right tabular-nums">{a.days != null && a.days < 400 ? a.days : '—'}</TableCell>
                <TableCell>
                  <span title={verdictReason(a.verdict)} className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${VERDICT_CLASS[a.verdict]}`}>
                    {verdictName(a.verdict)}
                  </span>
                </TableCell>
                <TableCell className="text-right tabular-nums">{signedPct(a.raw_uplift)}</TableCell>
                <TableCell className="text-right tabular-nums">{a.lift == null ? '—' : signedPct(a.lift - 1)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}
