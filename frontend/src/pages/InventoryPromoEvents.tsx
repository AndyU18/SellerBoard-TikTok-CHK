// Eventos desde promociones reales: mide el efecto de cada promoción de TikTok Shop (ajustado por temporada) y deja llevar al simulador
// solo los eventos con una medición creíble. Solo lectura: lo único que escribe es la espera de eventos en sessionStorage.
// Importado por App.tsx. API: GET /api/inventory-simulator/promo-events (backend: inventory_simulator_promo_events.py).
import { Loader2 } from 'lucide-react'
import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { PromoSuggestions } from '@/components/inventory/PromoSuggestions'
import { PromoVerdictTable } from '@/components/inventory/PromoVerdictTable'
import { Kpi } from '@/components/inventory/SimulatorPlan'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count } from '@/lib/format'
import { inventorySimulator, type PromoFinding } from '@/lib/inventorySimulator'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const pct = (v: number) => `${v >= 1 ? '+' : '−'}${Math.abs((v - 1) * 100).toFixed(0)} %`

/** Una lectura clave como texto en el idioma activo (el servidor manda códigos y cifras). */
function findingText(f: PromoFinding): { tone: 'info' | 'warning'; text: string } {
  switch (f.code) {
    case 'thin_history':
      return { tone: 'warning', text: t('TikTok tiene solo {{n}} días de ventas: la base de comparación es corta.', { n: f.days ?? 0 }) }
    case 'few_measured':
      return { tone: 'warning', text: t('Solo {{n}} de {{total}} promociones se pudieron medir con credibilidad, así que todavía no hay un efecto típico por tipo.', { n: f.n ?? 0, total: f.total ?? 0 }) }
    case 'season_unadjusted':
      return { tone: 'warning', text: t('{{n}} medición(es) cayeron fuera de la curva de temporada y no se pudieron ajustar: incluyen el efecto de la temporada.', { n: f.n ?? 0 }) }
    case 'overlap':
      return { tone: 'info', text: t('{{n}} promociones se cruzan con otras de los mismos productos y por eso no se midieron.', { n: f.n ?? 0 }) }
    case 'no_typical':
      return { tone: 'info', text: t('Ningún tipo de promoción tiene aún 3 mediciones creíbles para dar un valor típico.') }
  }
}

export function InventoryPromoEvents({ onNavigate }: { onNavigate?: (page: string) => void }) {
  const res = useAsync(() => inventorySimulator.promoEvents(), [])
  const d = res.data

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">{t('Eventos desde promociones reales')}</h1>
        <p className="text-muted-foreground text-sm">
          {t('Mide qué hizo cada promoción de TikTok Shop contra los 14 días previos, quita lo que la temporada habría subido sola y propone eventos para el simulador solo cuando la medición es creíble. No inventa un efecto: si no hay medición, no hay sugerencia.')}
        </p>
      </div>

      {res.error && <ErrorAlert message={res.error} />}
      {res.loading && !d && (
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin" /> {t('Calculando… puede tardar unos segundos.')}
        </p>
      )}

      {d && !d.available && <Callout tone="info">{t('No hay promociones de TikTok Shop sincronizadas.')}</Callout>}

      {d && d.available && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi title={t('Promociones')} value={count(d.summary.activities)} />
            <Kpi title={t('Medidas con credibilidad')} value={count(d.summary.measured)} />
            <Kpi title={t('Eventos propuestos')} value={count(d.suggestions.length)} />
            <Kpi title={t('Días de ventas de TikTok')} value={count(d.history.days)} />
          </div>

          {d.findings.map((f, i) => {
            const x = findingText(f)
            return (
              <Callout key={`${f.code}-${i}`} tone={x.tone}>
                {x.text}
              </Callout>
            )
          })}

          <PromoSuggestions suggestions={d.suggestions} today={d.today} onOpenSimulator={onNavigate ? () => onNavigate('inventorySim') : undefined} />

          {d.pools.length > 0 && (
            <Card>
              <CardContent className="space-y-3 pt-6">
                <div>
                  <h2 className="text-lg font-semibold">{t('Efecto por tipo de promoción')}</h2>
                  <p className="text-muted-foreground text-xs">{t('Mediana y rango central de las mediciones creíbles. Solo es un valor típico con al menos {{n}} mediciones.', { n: d.limits.min_pool })}</p>
                </div>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('Tipo')}</TableHead>
                      <TableHead className="text-right">{t('Mediciones')}</TableHead>
                      <TableHead className="text-right">{t('Mediana')}</TableHead>
                      <TableHead className="text-right">{t('Rango central')}</TableHead>
                      <TableHead>{t('Valor típico')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {d.pools.map((p) => (
                      <TableRow key={p.type}>
                        <TableCell className="font-medium">{p.type}</TableCell>
                        <TableCell className="text-right tabular-nums">{p.n}</TableCell>
                        <TableCell className="text-right tabular-nums">{pct(p.median)}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          {pct(p.p25)} {t('a')} {pct(p.p75)}
                        </TableCell>
                        <TableCell>{p.typical ? t('Sí') : t('Aún no')}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardContent className="space-y-3 pt-6">
              <div>
                <h2 className="text-lg font-semibold">{t('Por qué se mide o no cada promoción')}</h2>
                <p className="text-muted-foreground text-xs">
                  {t('Para medirla hacen falta al menos {{units}} unidades en {{days}} de los {{base}} días previos, una duración de {{min}} a {{max}} días con fin real, y que ninguna otra promoción de los mismos productos haya empezado o terminado en esa ventana.', {
                    units: d.limits.min_base_units,
                    days: d.limits.min_base_days,
                    base: d.limits.baseline_days,
                    min: d.limits.min_days,
                    max: d.limits.max_days,
                  })}
                </p>
              </div>
              <PromoVerdictTable activities={d.activities} byVerdict={d.summary.by_verdict} />
              <Hint>{t('Es una comparación observacional: no separa el efecto del descuento del de los anuncios o los creadores de esos días. Por eso se exige una base limpia y se muestra el efecto antes y después de quitar la temporada.')}</Hint>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
