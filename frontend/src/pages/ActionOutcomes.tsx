// Vista "Resultados de acciones": ¿lo marcado como hecho se resolvió?, ¿qué reincide?, ¿cuánto dinero se ignora?
// Importado por App.tsx. API: GET /api/actions/outcomes (ver lib/actionOutcomes.ts).
import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill, Segmented } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { actionOutcomes, type Outcome, type OutcomeFinding, type OutcomeItem } from '@/lib/actionOutcomes'
import { count, money } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'
import { tb } from '@/i18n/backendText'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const day = (iso: string) => new Date(iso).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' })

const OUTCOME: Record<Outcome, { label: () => string; pill: string; hint: () => string }> = {
  resolved: { label: () => t('Resuelta'), pill: PILL.green, hint: () => t('Ya no aparece: el problema desapareció.') },
  recurring: { label: () => t('Reincide'), pill: PILL.red, hint: () => t('La marcaste como hecha, pero el problema sigue.') },
  pending: { label: () => t('Por confirmar'), pill: PILL.blue, hint: () => t('Se marcó hace muy poco: los datos aún pueden no reflejarlo.') },
  ignored: { label: () => t('Dinero ignorado'), pill: PILL.orange, hint: () => t('La descartaste, pero sigue habiendo dinero en juego.') },
  gone: { label: () => t('Descartada, ya no aplica'), pill: PILL.slate, hint: () => t('La descartaste y el problema ya no existe.') },
  snoozed: { label: () => t('Pospuesta'), pill: PILL.slate, hint: () => t('Vuelve a aparecer al vencer el plazo.') },
  back: { label: () => t('Plazo vencido'), pill: PILL.amber, hint: () => t('La posposición terminó y la acción volvió a abrirse.') },
  unknown: { label: () => t('Sin verificar'), pill: PILL.slate, hint: () => t('El área de esta acción no respondió o ya no existe.') },
}

/** Texto de cada lectura clave; se arma aquí (no en el servidor) para seguir el idioma de la pantalla. */
function findingText(f: OutcomeFinding): string {
  switch (f.code) {
    case 'recurring':
      return t('{{count}} acciones marcadas como hechas siguen apareciendo, con {{usd}} en juego.', { count: f.count, usd: money(f.usd) })
    case 'ignored':
      return t('{{count}} acciones descartadas siguen teniendo dinero en juego: {{usd}}.', { count: f.count, usd: money(f.usd) })
    case 'low_resolution':
      return t('En «{{label}}» solo {{rate}} de lo marcado como hecho se resolvió de verdad.', { label: tb(f.label), rate: pct0(f.rate) })
    case 'healthy':
      return t('{{rate}} de lo marcado como hecho se resolvió ({{count}} acciones). Buen seguimiento.', { rate: pct0(f.rate), count: f.count })
    case 'unknown':
      return t('{{count}} acciones no se pudieron verificar porque su área no respondió.', { count: f.count })
  }
}

type Filter = 'all' | 'attention' | Outcome

export function ActionOutcomes({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const data = useAsync(() => actionOutcomes.report(), [])
  const report = data.data
  const loading = data.loading && !report
  const [filter, setFilter] = useState<Filter>('attention')
  const s = report?.summary
  const placeholder = loading ? t('Cargando…') : '—'

  const rows = useMemo(
    () =>
      (report?.items ?? []).filter((r) =>
        filter === 'all' ? true : filter === 'attention' ? r.outcome === 'recurring' || r.outcome === 'ignored' : r.outcome === filter,
      ),
    [report, filter],
  )

  const title = (r: OutcomeItem) => (r.title ? tb(r.title) : r.key)

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Resultados de acciones')}</h1>
        <Hint>
          {t('Cruza lo que marcaste como hecho, descartado o pospuesto en el Centro de acciones con lo que el sistema calcula hoy. Así ves si lo hecho de verdad resolvió el problema, qué reincide y cuánto dinero se está ignorando.')}
        </Hint>
      </header>

      <ErrorAlert message={data.error} />

      {(report?.errors.length ?? 0) > 0 && (
        <Callout tone="warning">
          {t('Algunas áreas no respondieron: {{areas}}. Sus acciones aparecen como «Sin verificar».', {
            areas: report?.errors.map((e) => tb(e.label)).join(', ') ?? '',
          })}
        </Callout>
      )}

      {report && report.findings.length > 0 && (
        <Callout tone={report.findings.some((f) => f.code === 'recurring' || f.code === 'ignored') ? 'warning' : 'info'}>
          <ul className="list-disc space-y-1 pl-5">
            {report.findings.map((f, i) => (
              <li key={`${f.code}-${i}`}>{findingText(f)}</li>
            ))}
          </ul>
        </Callout>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi title={t('Marcadas como hechas')} value={s ? count(s.done) : placeholder} hint={s ? t('{{n}} resueltas', { n: s.resolved }) : undefined} />
        <Kpi title={t('Tasa de resolución')} value={s ? pct0(s.resolution_rate) : placeholder} hint={t('De las hechas, cuántas ya no aparecen')} className={s?.resolution_rate != null && s.resolution_rate < 0.5 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Reinciden')} value={s ? count(s.recurring) : placeholder} hint={s ? t('{{usd}} en juego', { usd: money(s.recurring_usd) }) : undefined} className={s && s.recurring > 0 ? 'text-red-600 dark:text-red-400' : ''} />
        <Kpi title={t('Dinero ignorado')} value={s ? money(s.ignored_usd) : placeholder} hint={s ? t('{{n}} acciones descartadas con dinero en juego', { n: s.ignored }) : undefined} className={s && s.ignored_usd > 0 ? 'text-amber-600 dark:text-amber-400' : ''} />
      </div>

      {s && s.kinds.length > 0 && (
        <Card>
          <CardContent className="space-y-3 pt-6">
            <h2 className="text-lg font-medium">{t('Por área')}</h2>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Área')}</TableHead>
                  <TableHead className="text-right">{t('Hechas')}</TableHead>
                  <TableHead className="text-right">{t('Resueltas')}</TableHead>
                  <TableHead className="text-right">{t('Reinciden')}</TableHead>
                  <TableHead className="text-right">{t('Tasa de resolución')}</TableHead>
                  <TableHead className="text-right">{t('Dinero ignorado')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {s.kinds.map((k) => (
                  <TableRow key={k.kind}>
                    <TableCell className="font-medium">{tb(k.label)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(k.done)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(k.resolved)}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(k.recurring)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct0(k.resolution_rate)}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(k.ignored_usd)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="space-y-3 pt-6">
          <Segmented
            label={t('Mostrar')}
            value={filter}
            options={[
              { value: 'attention', label: t('Requieren atención'), count: (s?.recurring ?? 0) + (s?.ignored ?? 0) },
              { value: 'resolved', label: t('Resueltas'), count: s?.resolved },
              { value: 'snoozed', label: t('Pospuestas'), count: s?.snoozed },
              { value: 'all', label: t('Todas'), count: report?.items.length },
            ]}
            onChange={setFilter}
          />
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('Acción')}</TableHead>
                <TableHead>{t('Resultado')}</TableHead>
                <TableHead>{t('Marcada')}</TableHead>
                <TableHead className="text-right">{t('Dinero en juego')}</TableHead>
                <TableHead>{t('Nota')}</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-muted-foreground py-8 text-center">
                    {loading
                      ? t('Cargando…')
                      : (report?.items.length ?? 0) === 0
                        ? t('Aún no has marcado acciones como hechas, descartadas o pospuestas en el Centro de acciones.')
                        : t('No hay acciones en este filtro.')}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((r) => (
                <TableRow key={r.key}>
                  <TableCell>
                    <div className="font-medium">{title(r)}</div>
                    <div className="text-muted-foreground text-xs">{tb(r.kind_label)}</div>
                  </TableCell>
                  <TableCell>
                    <Pill label={OUTCOME[r.outcome].label()} className={OUTCOME[r.outcome].pill} />
                    <div className="text-muted-foreground mt-1 text-xs">{OUTCOME[r.outcome].hint()}</div>
                  </TableCell>
                  <TableCell className="whitespace-nowrap">
                    {day(r.updated_at)}
                    <div className="text-muted-foreground text-xs">{t('hace {{n}} d', { n: r.days_since })}</div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{r.impact_usd == null ? '—' : money(r.impact_usd)}</TableCell>
                  <TableCell className="max-w-xs text-sm">{r.note ?? '—'}</TableCell>
                  <TableCell>
                    {onNavigate && r.target && (
                      <Button size="sm" variant="outline" onClick={() => onNavigate(r.target as string)}>
                        {t('Abrir')}
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
