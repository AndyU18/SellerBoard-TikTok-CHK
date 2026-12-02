import { Input } from '@/components/ui/input'
import { SELECT } from '@/lib/adsFormat'
import { COMPARE_LABEL, insights, type CompareMode, type Rolling } from '@/lib/insights'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'

const MODES = Object.keys(COMPARE_LABEL) as CompareMode[]
const THIS_YEAR = new Date().getFullYear() // fuera del render: el año no cambia mientras la pantalla está abierta

/** Cómo comparar el período elegido (por día de la semana, mismo tramo del mes, rango libre o evento) y la media móvil. */
export function ComparePicker() {
  const scope = useScope()
  const year = scope.range.end ? Number(scope.range.end.slice(0, 4)) : THIS_YEAR
  const events = useAsync(() => (scope.compare === 'event' ? insights.events(year) : Promise.resolve(null)), [scope.compare, year])

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-muted-foreground text-xs font-medium uppercase">Comparar</span>
      <select
        className={SELECT}
        aria-label="Comparar contra"
        value={scope.compare}
        onChange={(e) => scope.update({ compare: e.target.value as CompareMode })}
      >
        {MODES.map((m) => (
          <option key={m} value={m}>
            {COMPARE_LABEL[m]}
          </option>
        ))}
      </select>
      {scope.compare === 'custom' && (
        <>
          <Input type="date" className="w-36" aria-label="Comparar desde" value={scope.cmpStart} onChange={(e) => scope.update({ cmpStart: e.target.value })} />
          <Input type="date" className="w-36" aria-label="Comparar hasta" value={scope.cmpEnd} onChange={(e) => scope.update({ cmpEnd: e.target.value })} />
        </>
      )}
      {scope.compare === 'event' && (
        <select className={SELECT} aria-label="Evento" value={scope.event} onChange={(e) => scope.update({ event: e.target.value })}>
          <option value="">Elige un evento…</option>
          {(events.data?.events ?? []).map((ev) => (
            <option key={ev.key} value={ev.key}>
              {ev.label} · {ev.date}
            </option>
          ))}
        </select>
      )}
      <select
        className={SELECT}
        aria-label="Media móvil"
        value={scope.rolling}
        onChange={(e) => scope.update({ rolling: Number(e.target.value) as Rolling })}
      >
        <option value={0}>Sin media móvil</option>
        <option value={7}>Media móvil 7 días</option>
        <option value={28}>Media móvil 28 días</option>
        <option value={90}>Media móvil 90 días</option>
      </select>
    </div>
  )
}
