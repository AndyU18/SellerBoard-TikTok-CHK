// Panel "Confiabilidad por producto": cuánto creerle al pronóstico de cada SKU y por qué, más el aviso del backtest semanal.
// Importado por pages/InventorySimulator.tsx (vista Confiabilidad). API: GET /api/inventory-simulator/reliability.
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { inventorySimulator, type ModelWarning, type ReliabilityLevel, type ReliabilityReason } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

const pct0 = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(0)} %`)
const signed = (v: number | null | undefined) => (v == null ? '—' : `${v >= 0 ? '+' : ''}${(v * 100).toFixed(0)} %`)

const LEVEL_STYLE: Record<ReliabilityLevel, string> = {
  high: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300',
  medium: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
  low: 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300',
}

function levelName(level: ReliabilityLevel): string {
  return level === 'high' ? t('Alta') : level === 'medium' ? t('Media') : t('Baja')
}

export function reasonText(r: ReliabilityReason): string {
  switch (r.code) {
    case 'partial_season':
      return t('La temporada en curso está incompleta: se completa con la forma de años anteriores.')
    case 'few_years':
      return t('Solo {{n}} temporadas de historial.', { n: r.years })
    case 'thin_history':
      return t('Pocas ventas en la última temporada ({{units}} u.).', { units: count(r.units) })
    case 'family_economics':
      return t('Precio, costo y comisiones se toman de la marca, no del producto.')
    case 'no_cost':
      return t('Sin costo unitario: la utilidad no es confiable.')
    case 'cost_partial':
      return t('El {{share}} de las ventas no tiene costo.', { share: pct0(r.share) })
    case 'no_ads_history':
      return t('Sin historial de anuncios.')
    case 'ads_prior':
      return t('El efecto de los anuncios es un valor típico, no medido.')
    case 'elasticity_prior':
      return t('La sensibilidad al precio es un valor típico, no medido.')
    case 'lost_demand':
      return t('Hubo {{days}} días de posible quiebre: se vendió menos de lo que se pudo vender ({{units}} u.).', { days: r.days, units: count(r.units) })
    case 'growth_high':
      return t('Crecimiento observado muy alto ({{pct}}): difícil de repetir.', { pct: signed(r.observed) })
    case 'missed_band':
      return r.ratio == null
        ? t('En el último backtest lo real quedó fuera del rango esperado.')
        : t('En el último backtest lo real quedó fuera del rango esperado (real {{ratio}}× lo esperado).', { ratio: r.ratio.toFixed(2) })
  }
}

function modelWarningText(w: ModelWarning): string {
  switch (w.code) {
    case 'overconfident':
      return t('El rango de 10 % a 90 % contuvo lo real solo en {{coverage}} de los productos (debería ser 80 %): el simulador está demasiado seguro de sí mismo.', { coverage: pct0(w.coverage) })
    case 'underconfident':
      return t('El rango de 10 % a 90 % contuvo lo real en {{coverage}} de los productos (debería ser 80 %): el rango sobra.', { coverage: pct0(w.coverage) })
    case 'biased':
      return t('El modelo tiene un sesgo de {{bias}} frente a lo vendido.', { bias: signed(w.bias) })
    case 'coverage_dropped':
      return t('La cobertura bajó de {{before}} a {{now}} desde la corrida anterior.', { before: pct0(w.before), now: pct0(w.now) })
    case 'error_rose':
      return t('El error subió de {{before}} a {{now}} desde la corrida anterior.', { before: pct0(w.before), now: pct0(w.now) })
  }
}

export function SimulatorReliability() {
  const rel = useAsync(() => inventorySimulator.reliability(), [])
  const data = rel.data

  if (rel.loading)
    return (
      <Card>
        <CardContent className="text-muted-foreground flex items-center justify-center gap-2 py-8 text-sm">
          <Loader2 className="size-4 animate-spin" />
          {t('Calculando la confiabilidad por producto…')}
        </CardContent>
      </Card>
    )
  if (rel.error) return <ErrorAlert message={rel.error} />
  if (!data) return null

  const bt = data.backtest
  return (
    <div className="space-y-4">
      <Hint>
        {t('Cada producto recibe un puntaje de 0 a 100 según cuánto historial tiene, si sus costos y anuncios están medidos y cómo le fue al pronóstico a ciegas del último año. Un puntaje bajo no quiere decir que el número esté mal: quiere decir que conviene revisarlo antes de comprar.')}
      </Hint>

      {data.warnings.length > 0 && (
        <Callout tone="warning">
          <ul className="list-disc space-y-1 pl-4">
            {data.warnings.map((w, i) => (
              <li key={i}>{modelWarningText(w)}</li>
            ))}
          </ul>
        </Callout>
      )}

      <div className="flex flex-wrap items-center gap-2 text-sm">
        {(['high', 'medium', 'low'] as const).map((lv) => (
          <Badge key={lv} className={LEVEL_STYLE[lv]} variant="secondary">
            {t('Confiabilidad {{level}}: {{n}}', { level: levelName(lv).toLowerCase(), n: data.levels[lv] })}
          </Badge>
        ))}
        <span className="text-muted-foreground text-xs">
          {bt
            ? t('Último backtest semanal: {{when}} ({{n}} productos, rango acertado {{coverage}}).', {
                when: new Date(bt.at).toLocaleDateString(dl('es-MX'), { month: 'short', day: 'numeric', year: 'numeric' }),
                n: bt.n,
                coverage: pct0(bt.coverage_80),
              })
            : t('Aún no hay un backtest semanal guardado: el puntaje usa solo la calibración.')}
        </span>
      </div>

      {data.skus.length === 0 ? (
        <div className="text-muted-foreground text-sm">{t('No hay productos con historial.')}</div>
      ) : (
        <Card>
          <CardContent className="overflow-x-auto p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('Producto')}</TableHead>
                  <TableHead className="text-right">{t('Unidades de la temporada')}</TableHead>
                  <TableHead className="text-right">{t('Puntaje')}</TableHead>
                  <TableHead>{t('Nivel')}</TableHead>
                  <TableHead>{t('Motivos')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.skus.map((s) => (
                  <TableRow key={s.sku}>
                    <TableCell className="font-medium">{s.sku}</TableCell>
                    <TableCell className="text-right tabular-nums">{count(s.season_units)}</TableCell>
                    <TableCell className="text-right tabular-nums">{s.score}</TableCell>
                    <TableCell>
                      <Badge className={LEVEL_STYLE[s.level]} variant="secondary">
                        {levelName(s.level)}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-muted-foreground max-w-xl text-xs">
                      {s.reasons.length === 0 ? (
                        t('Sin avisos.')
                      ) : (
                        <ul className="list-disc space-y-0.5 pl-4">
                          {s.reasons.map((r, i) => (
                            <li key={i}>{reasonText(r)}</li>
                          ))}
                        </ul>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
