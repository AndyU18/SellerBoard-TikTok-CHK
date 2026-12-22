import { t } from '@/i18n'
/**
 * Gráfico de bala (bullet): un solo vistazo al cumplimiento de una meta, ocupando una fila.
 *  - Fondo: tres tramos de la meta (hasta 90 %, de 90 a 100 %, más de 100 %).
 *  - Barra oscura: lo logrado hasta hoy.
 *  - Marca ámbar: proyección al cierre al ritmo actual.
 *  - Línea vertical negra: la meta.
 */
export type BulletStatus = 'on_track' | 'at_risk' | 'behind' | 'no_target'

const STATUS: Record<BulletStatus, { label: string; className: string }> = {
  on_track: { label: t('En camino'), className: 'bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-300' },
  at_risk: { label: t('En riesgo'), className: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300' },
  behind: { label: t('Atrasada'), className: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300' },
  no_target: { label: t('Sin meta'), className: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200' },
}

export function BulletChart({
  label,
  sublabel,
  actual,
  projected,
  target,
  format,
  status,
}: {
  label: string
  sublabel?: string
  actual: number
  projected?: number | null
  target: number
  format: (v: number) => string
  status?: BulletStatus
}) {
  const hasTarget = target > 0
  // La escala llega hasta lo más alto entre la meta, lo logrado y la proyección (con aire para la etiqueta).
  const max = Math.max(target * 1.25, actual, projected ?? 0, 1)
  const at = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`
  const pct = hasTarget ? actual / target : null
  const st = STATUS[status ?? (hasTarget ? 'on_track' : 'no_target')]

  return (
    <div className="space-y-1" role="img" aria-label={t('{{label}}: {{format}} de {{format2}}{{v}}', { label, format: format(actual), format2: format(target), v: projected != null ? t(', proyección {{format}}', { format: format(projected) }) : '' })}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">
          {label}
          {sublabel && <span className="text-muted-foreground ml-2 text-xs font-normal">{sublabel}</span>}
        </span>
        <span className="flex items-center gap-2">
          <span className="tabular-nums">
            {format(actual)} <span className="text-muted-foreground">/ {format(target)}</span>
            {pct != null && <span className="ml-1 font-semibold">({(pct * 100).toFixed(0)}%)</span>}
          </span>
          {status && <span className={`rounded px-2 py-0.5 text-xs ${st.className}`}>{t(st.label)}</span>}
        </span>
      </div>
      <div className="relative h-6 overflow-hidden rounded bg-slate-100 dark:bg-slate-800">
        {hasTarget && (
          <>
            <div className="absolute inset-y-0 left-0 bg-slate-300 dark:bg-slate-600" style={{ width: at(target * 0.9) }} />
            <div className="absolute inset-y-0 bg-slate-200 dark:bg-slate-700" style={{ left: at(target * 0.9), width: `calc(${at(target)} - ${at(target * 0.9)})` }} />
          </>
        )}
        <div className="absolute top-2 bottom-2 left-0 rounded-r bg-slate-800 dark:bg-slate-100" style={{ width: at(actual) }} />
        {projected != null && (
          <div className="absolute inset-y-0.5 w-1.5 -translate-x-1/2 rounded bg-amber-500" style={{ left: at(projected) }} title={t('Proyección al cierre: {{format}}', { format: format(projected) })} />
        )}
        {hasTarget && <div className="absolute inset-y-0 w-0.5 bg-black dark:bg-white" style={{ left: at(target) }} title={t('Meta: {{format}}', { format: format(target) })} />}
      </div>
    </div>
  )
}
