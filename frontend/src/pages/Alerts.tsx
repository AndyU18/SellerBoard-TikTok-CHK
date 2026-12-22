import { useState } from 'react'

import { ChannelBadge } from '@/components/ChannelBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type AlertSeverity } from '@/lib/api'
import { loadAlerts } from '@/lib/alerts'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const SEVERITY: Record<AlertSeverity, { label: string; box: string; badge: string }> = {
  critical: { label: t('Crítica'), box: 'border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60', badge: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300' },
  warning: { label: t('Atención'), box: 'border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60', badge: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300' },
  info: { label: t('Aviso'), box: 'border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50', badge: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200' },
}

const CATEGORY: Record<string, string> = {
  sync: t('Sincronización'),
  profit: t('Utilidad'),
  costs: t('Costos'),
  inventory: t('Inventario'),
  performance: t('Desempeño del vendedor'),
  returns: t('Devoluciones'),
  logistics: t('Logística'),
  cashflow: t('Flujo de caja'),
  affiliate: t('Afiliados'),
}

const RUN_STATUS: Record<string, { label: string; badge: string }> = {
  success: { label: t('Correcta'), badge: 'bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-300' },
  partial: { label: t('Con avisos'), badge: 'bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300' },
  failed: { label: t('Falló'), badge: 'bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-300' },
  running: { label: t('En curso'), badge: 'bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-300' },
}

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(dl('es-MX'), { dateStyle: 'short', timeStyle: 'short' }) : '—'

function interval(minutes: number) {
  return minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`
}

export function Alerts() {
  const [version, setVersion] = useState(0)
  const [only, setOnly] = useState<AlertSeverity | 'all'>('all')
  const alerts = useAsync(() => loadAlerts(version > 0), [version])
  const sync = useAsync(() => api.syncStatus(), [version])

  const counts = alerts.data?.counts
  const rows = (alerts.data?.alerts ?? []).filter((a) => only === 'all' || a.severity === only)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t('Alertas')}</h1>
        <Button variant="outline" size="sm" onClick={() => setVersion((v) => v + 1)} disabled={alerts.loading}>
          {alerts.loading ? t('Actualizando…') : t('Actualizar')}
        </Button>
      </div>

      {alerts.error && (
        <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-3 text-sm text-red-800 dark:text-red-300">{t('No se pudo cargar: {{error}}', { error: alerts.error })}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {(['all', 'critical', 'warning'] as const).map((s) => {
          const n = s === 'all' ? (counts ? counts.critical + counts.warning + counts.info : 0) : (counts?.[s] ?? 0)
          return (
            <button
              key={s}
              onClick={() => setOnly(s)}
              className={`rounded-md border px-3 py-1.5 text-sm ${only === s ? 'bg-slate-800 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}
            >
              {s === 'all' ? t('Todas') : s === 'critical' ? t('Críticas') : t('Atenciones')} ({n})
            </button>
          )
        })}
      </div>

      <div className="space-y-2">
        {rows.length === 0 && (
          <p className="text-muted-foreground py-8 text-center text-sm">
            {alerts.loading ? t('Calculando…') : t('Todo en orden: no hay alertas con este filtro.')}
          </p>
        )}
        {rows.map((a) => (
          <div key={a.id} className={`rounded-md border p-3 text-sm ${SEVERITY[a.severity].box}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded px-2 py-0.5 text-xs ${SEVERITY[a.severity].badge}`}>{t(SEVERITY[a.severity].label)}</span>
              <span className="text-muted-foreground text-xs">{CATEGORY[a.category] ?? a.category}</span>
              {a.channel && <ChannelBadge channel={a.channel as never} />}
              <strong>{tb(a.title)}</strong>
            </div>
            <p className="text-muted-foreground mt-1">{tb(a.detail)}</p>
          </div>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t('Sincronización automática')}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 overflow-x-auto">
          {sync.data && (
            <p className="text-muted-foreground text-sm">
              {sync.data.auto_enabled
                ? t('Activa: cada {{interval}} se vuelven a leer los últimos {{days}} días de cada plataforma (solo lectura).', { interval: interval(sync.data.interval_minutes), days: sync.data.days })
                : t('Apagada. Actívala con CHK_AUTO_SYNC=true en el .env del backend y reinícialo.')}
            </p>
          )}
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Fuente')}</TableHead>
                <TableHead>{t('Última ejecución')}</TableHead>
                <TableHead>{t('Estado')}</TableHead>
                <TableHead>{t('Origen')}</TableHead>
                <TableHead>{t('Próxima')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(sync.data?.sources ?? []).map((s) => {
                const st = s.status ? RUN_STATUS[s.status] : null
                return (
                  <TableRow key={s.source}>
                    <TableCell className="font-medium">{t(s.label)}</TableCell>
                    <TableCell>{s.configured ? when(s.started_at) : t('Sin credenciales')}</TableCell>
                    <TableCell>
                      {st ? (
                        <span className={`rounded px-2 py-0.5 text-xs ${st.badge}`} title={s.error ?? undefined}>
                          {t(st.label)}
                        </span>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell>{s.triggered_by === 'schedule' ? t('Automática') : s.triggered_by ? t('Manual') : '—'}</TableCell>
                    <TableCell>{when(s.next_due_at)}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
          <p className="text-muted-foreground text-xs">
            {t('Las alertas se calculan en el momento con los datos sincronizados. Los umbrales (pérdida desde 3 unidades, devoluciones desde 20 %, menos de 14 días de inventario) y las metas de desempeño son de referencia.')}
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
