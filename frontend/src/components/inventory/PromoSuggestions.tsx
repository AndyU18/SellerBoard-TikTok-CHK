// Eventos que se pueden llevar al simulador desde las promociones reales de TikTok: los medidos y los típicos de su tipo. Una promoción
// que ya terminó es una plantilla: se elige la fecha en que se repetiría. Importado por pages/InventoryPromoEvents.tsx.
// Datos: `suggestions` de GET /api/inventory-simulator/promo-events. Los eventos elegidos se dejan en lib/simEventsHandoff.ts.
import { useState } from 'react'
import { ArrowRight, Check } from 'lucide-react'
import { Callout } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { MAX_EVENTS, type PromoSuggestion } from '@/lib/inventorySimulator'
import { queueEvent } from '@/lib/simEventsHandoff'
import { dl, t } from '@/i18n'

const addDays = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}
const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric' })
const effect = (lift: number) => `${lift >= 1 ? '+' : '−'}${Math.abs((lift - 1) * 100).toFixed(0)} %`

export function PromoSuggestions({ suggestions, today, onOpenSimulator }: { suggestions: PromoSuggestion[]; today: string; onOpenSimulator?: () => void }) {
  const [starts, setStarts] = useState<Record<string, string>>({})
  const [queued, setQueued] = useState(0)
  const [full, setFull] = useState(false)

  const add = (s: PromoSuggestion) => {
    const key = s.activity_id ?? s.name
    const start = s.template ? (starts[key] ?? addDays(today, 7)) : s.start
    if (!start) return
    const end = s.template ? addDays(start, Math.max(s.days, 1) - 1) : (s.end ?? start)
    const total = queueEvent({ name: s.name, start, end, lift: String(Number(((s.lift - 1) * 100).toFixed(1))), discount: '' })
    setQueued(total)
    setFull(total >= MAX_EVENTS)
  }

  return (
    <Card>
      <CardContent className="space-y-3 pt-6">
        <div>
          <h2 className="text-lg font-semibold">{t('Eventos listos para el simulador')}</h2>
          <p className="text-muted-foreground text-xs">
            {t('El efecto ya viene sin la temporada, porque el simulador la aplica aparte. Incluye el efecto de su descuento: no agregues otro descuento al evento.')}
          </p>
        </div>
        {suggestions.length === 0 ? (
          <Callout tone="info">
            {t('Todavía no hay ninguna promoción con una medición creíble ni un valor típico de su tipo, así que no se propone ningún evento. Aparecerán solos cuando haya promociones cortas, sin cruces y con ventas previas.')}
          </Callout>
        ) : (
          <ul className="divide-y">
            {suggestions.map((s) => {
              const key = s.activity_id ?? s.name
              return (
                <li key={key} className="flex flex-wrap items-center gap-3 py-2">
                  <div className="min-w-48 flex-1">
                    <p className="text-sm font-medium">{s.name}</p>
                    <p className="text-muted-foreground text-xs">
                      {s.source === 'measured' ? t('Medida en esta promoción') : t('Valor típico de su tipo')} · {effect(s.lift)} · {t('{{n}} días', { n: s.days })}
                    </p>
                  </div>
                  {s.template ? (
                    <label className="flex items-center gap-2 text-xs">
                      <span className="text-muted-foreground">{t('Repetir desde')}</span>
                      <Input type="date" className="w-40" value={starts[key] ?? addDays(today, 7)} min={today} onChange={(e) => setStarts((p) => ({ ...p, [key]: e.target.value }))} />
                    </label>
                  ) : (
                    <span className="text-muted-foreground text-xs">{s.start && s.end ? `${day(s.start)} – ${day(s.end)}` : ''}</span>
                  )}
                  <Button type="button" size="sm" variant="outline" disabled={full} onClick={() => add(s)}>
                    {t('Llevar al simulador')}
                  </Button>
                </li>
              )
            })}
          </ul>
        )}
        {queued > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-emerald-300/60 bg-emerald-50 p-3 text-sm dark:border-emerald-900 dark:bg-emerald-950/40">
            <span className="flex items-center gap-2">
              <Check className="size-4" />
              {t('{{n}} evento(s) esperan en el simulador.', { n: queued })} {full && t('Es el máximo que admite.')}
            </span>
            {onOpenSimulator && (
              <Button type="button" size="sm" onClick={onOpenSimulator}>
                {t('Abrir el simulador')}
                <ArrowRight className="ml-1 size-3.5" />
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
