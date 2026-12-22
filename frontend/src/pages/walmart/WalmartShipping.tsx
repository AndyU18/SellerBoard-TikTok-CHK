import { Download } from 'lucide-react'
import { useMemo } from 'react'

import { Callout, ErrorAlert, Hint, Kpi, PILL, Pill } from '@/components/analytics/ui'
import { ComboChart, type ComboSeries } from '@/components/charts/ComboChart'
import { ChartCard, COLOR, EmptyChart, axisMoney } from '@/components/charts/kit'
import { useScopeDescription } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { count, money } from '@/lib/format'
import { daysFromPreset } from '@/lib/redo'
import { useScope } from '@/lib/scope'
import { useAsync } from '@/lib/useAsync'
import { downloadCsv, walmartCatalog, type CsvRecord, type ShippingMethod, type ShippingTemplate } from '@/lib/walmartCatalog'
import { t } from '@/i18n'

const ACTIVE_STATUS = 'ACTIVE'
const NO_VALUE = '—'

const SERIES: ComboSeries[] = [
  { key: 'charged', label: t('Lo que cobras al comprador'), type: 'bar', color: COLOR.blue },
  { key: 'label', label: t('Lo que cuesta la etiqueta (Redo)'), type: 'bar', color: COLOR.amber },
]

const methodName = (m: ShippingMethod) => m.ship_method ?? t('Sin nombre')
const templateName = (tt: ShippingTemplate) => tt.name ?? tt.id
const regionsText = (m: ShippingMethod) => m.regions.filter((r): r is string => !!r).join(', ') || NO_VALUE
const isActive = (tt: ShippingTemplate) => (tt.status ?? '').toUpperCase() === ACTIVE_STATUS

/** Frase corta de lo que se absorbe (o se gana) por pedido de 1 artículo. */
function absorbedText(v: number | null): string {
  if (v == null) return t('Sin etiquetas para comparar')
  if (v > 0) return t('Absorbes {{money}} por pedido', { money: money(v) })
  if (v < 0) return t('Cobras {{money}} más de lo que cuesta', { money: money(-v) })
  return t('Cubre justo el costo')
}

const absorbedClass = (v: number | null) => (v == null ? 'text-muted-foreground' : v > 0 ? 'font-medium text-red-700 dark:text-red-300' : 'text-green-700 dark:text-green-300')

function chargeBreakdown(m: ShippingMethod): string {
  const parts = [
    m.flat_charge != null && `fija ${money(m.flat_charge)}`,
    m.charge_per_item != null && t('por artículo {{money}}', { money: money(m.charge_per_item) }),
    m.charge_per_weight != null && t('por peso {{money}}{{v}}', { money: money(m.charge_per_weight), v: m.weight_unit ? ` / ${m.weight_unit}` : '' }),
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : t('Sin tarifa')
}

function csvRows(templates: ShippingTemplate[], avgLabel: number | null): CsvRecord[] {
  return templates.flatMap((tt) =>
    tt.methods.map((m) => ({
      plantilla: templateName(tt),
      estado_plantilla: tt.status,
      metodo: methodName(m),
      regiones: regionsText(m),
      dias_transito: m.transit_days,
      tarifa_fija: m.flat_charge?.toFixed(2),
      tarifa_por_articulo: m.charge_per_item?.toFixed(2),
      tarifa_por_peso: m.charge_per_weight?.toFixed(2),
      cobrado_pedido_1_articulo: m.charged_per_single_item_order.toFixed(2),
      costo_etiqueta_promedio: avgLabel?.toFixed(2),
      absorbido_por_pedido: m.absorbed_vs_label?.toFixed(2),
    })),
  )
}

function MethodsTable({ methods }: { methods: ShippingMethod[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t('Método')}</TableHead>
          <TableHead>{t('Región')}</TableHead>
          <TableHead className="text-right">{t('Tránsito')}</TableHead>
          <TableHead className="text-right">{t('Tarifa al comprador')}</TableHead>
          <TableHead>{t('Detalle de la tarifa')}</TableHead>
          <TableHead>{t('Contra la etiqueta')}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {methods.map((m, i) => (
          <TableRow key={`${methodName(m)}-${i}`}>
            <TableCell className="font-medium">{methodName(m)}</TableCell>
            <TableCell>{regionsText(m)}</TableCell>
            <TableCell className="text-right">{m.transit_days == null ? NO_VALUE : `${m.transit_days} d`}</TableCell>
            <TableCell className="text-right font-medium">
              {m.charged_per_single_item_order === 0 ? t('Gratis') : money(m.charged_per_single_item_order)}
            </TableCell>
            <TableCell className="text-muted-foreground text-xs">{chargeBreakdown(m)}</TableCell>
            <TableCell className={`text-xs ${absorbedClass(m.absorbed_vs_label)}`}>{absorbedText(m.absorbed_vs_label)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function TemplateCard({ template }: { template: ShippingTemplate }) {
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div>
          <CardTitle className="text-base">{templateName(template)}</CardTitle>
          <p className="text-muted-foreground mt-1 text-xs">{[template.type, template.rate_model_type].filter(Boolean).join(' · ') || t('Sin tipo')}</p>
        </div>
        <Pill label={template.status ?? t('Sin estado')} className={isActive(template) ? PILL.green : PILL.slate} />
      </CardHeader>
      <CardContent className="overflow-x-auto">
        {template.methods.length > 0 ? (
          <MethodsTable methods={template.methods} />
        ) : (
          <p className="text-muted-foreground text-sm">{template.has_detail ? t('La plantilla no tiene métodos de envío.') : t('Aún no se descargó el detalle de esta plantilla.')}</p>
        )}
      </CardContent>
    </Card>
  )
}

/** Plantillas de envío de Walmart y lo que cobran al comprador contra el costo real de la etiqueta en Redo. */
export function WalmartShipping() {
  const { preset } = useScope()
  const description = useScopeDescription()
  const days = daysFromPreset(preset)
  const data = useAsync(() => walmartCatalog.shippingTemplates(days), [days])
  const report = data.data

  const templates = useMemo(() => report?.templates ?? [], [report])
  const avgLabel = report?.redo_label.avg_label_cost ?? null
  const methods = useMemo(() => templates.flatMap((tt) => tt.methods.map((m) => ({ template: tt, method: m }))), [templates])
  const totalMethods = methods.length
  const freeMethods = report?.summary.free_shipping_methods ?? 0

  const chartRows = useMemo(
    () =>
      avgLabel == null
        ? []
        : methods.map(({ template, method }) => ({
            name: `${templateName(template)} · ${methodName(method)}`,
            charged: method.charged_per_single_item_order,
            label: avgLabel,
          })),
    [methods, avgLabel],
  )

  const absorbing = methods.filter(({ method }) => (method.absorbed_vs_label ?? 0) > 0)
  const worst = absorbing.reduce<number>((max, { method }) => Math.max(max, method.absorbed_vs_label ?? 0), 0)
  const loading = data.loading && !report
  const placeholder = loading ? t('Cargando…') : NO_VALUE

  return (
    <div className="space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('Plantillas de envío de Walmart')}</h1>
        <p className="text-muted-foreground text-sm">{description}</p>
        <Hint>{report?.comparison_note ?? t('Compara lo que cada plantilla cobra al comprador contra el costo real promedio de las etiquetas de Redo en pedidos de Walmart.')}</Hint>
      </header>

      <ErrorAlert message={data.error} />

      <section aria-label={t('Indicadores')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi title={t('Plantillas')} value={report ? count(report.summary.templates) : placeholder} hint={report ? `${count(report.summary.active)} activas` : undefined} />
        <Kpi title={t('Métodos de envío')} value={report ? count(totalMethods) : placeholder} />
        <Kpi
          title={t('Envío gratis al comprador')}
          value={report ? (freeMethods > 0 ? t('Sí') : 'No') : placeholder}
          hint={report ? (freeMethods > 0 ? t('{{count}} de {{count2}} métodos no cobran envío', { count: count(freeMethods), count2: count(totalMethods) }) : t('Todos los métodos cobran envío')) : undefined}
          className={freeMethods > 0 ? 'text-amber-600 dark:text-amber-400' : ''}
        />
        <Kpi
          title={t('Costo de etiqueta (Redo)')}
          value={report ? money(avgLabel) : placeholder}
          hint={report ? t('Promedio de {{count}} pedidos de Walmart en {{days}} días', { count: count(report.redo_label.orders), days }) : undefined}
        />
      </section>

      {report?.redo_label.note && <Callout tone="warning">{t(report.redo_label.note)}</Callout>}

      {avgLabel != null && totalMethods > 0 && (
        <Callout tone={absorbing.length > 0 ? 'danger' : 'info'}>
          {absorbing.length > 0
            ? t('{{count}} de {{count2}} métodos cobran menos de lo que cuesta la etiqueta ({{money}} en promedio): el vendedor absorbe hasta {{money2}} por pedido de 1 artículo.', { count: count(absorbing.length), count2: count(totalMethods), money: money(avgLabel), money2: money(worst) })
            : t('Todos los métodos cobran al menos lo que cuesta la etiqueta ({{money}} en promedio): no se absorbe envío en pedidos de 1 artículo.', { money: money(avgLabel) })}
        </Callout>
      )}

      {loading && <EmptyChart>{t('Cargando…')}</EmptyChart>}
      {report && templates.length === 0 && <EmptyChart>{t('No hay plantillas de envío sincronizadas.')}</EmptyChart>}

      {report && templates.length > 0 && (
        <>
          {chartRows.length > 0 && (
            <ChartCard
              title={t('Lo que cobras vs lo que cuesta')}
              subtitle={t('Por método, en un pedido de 1 artículo. Si la barra azul es menor que la ámbar, absorbes la diferencia.')}
              csv={chartRows.map((r) => ({ metodo: r.name, cobrado: r.charged.toFixed(2), costo_etiqueta: r.label.toFixed(2) }))}
              filename="walmart-envio-cobrado-vs-etiqueta"
            >
              <ComboChart data={chartRows} xKey="name" series={SERIES} leftFormat={axisMoney} />
            </ChartCard>
          )}

          <div className="flex justify-end">
            <Button type="button" variant="outline" size="sm" onClick={() => downloadCsv('walmart-plantillas-envio.csv', csvRows(templates, avgLabel))} disabled={totalMethods === 0}>
              <Download className="mr-1 size-4" /> CSV
            </Button>
          </div>

          <div className="space-y-4">
            {templates.map((tt) => (
              <TemplateCard key={tt.id} template={tt} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
