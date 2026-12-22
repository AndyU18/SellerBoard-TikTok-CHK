import { Upload } from 'lucide-react'
import { useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, ApiError, type ImportResult } from '@/lib/api'
import { t } from '@/i18n'

interface UploaderProps {
  kind: 'orders' | 'ad-spend' | 'cogs' | 'shipping-labels'
  title: string
  description: string
  columns: string
}

function Uploader({ kind, title, description, columns }: UploaderProps) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [problems, setProblems] = useState<string[]>([])

  async function submit() {
    const file = input.current?.files?.[0]
    if (!file) return
    setBusy(true)
    setResult(null)
    setProblems([])
    try {
      setResult(await api.upload(kind, file))
      if (input.current) input.current.value = ''
    } catch (e) {
      setProblems(e instanceof ApiError && e.problems.length ? e.problems : [String(e)])
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-muted-foreground text-xs">
          {t('Columnas:')} <code>{columns}</code>
        </p>
        <input
          ref={input}
          type="file"
          accept=".csv,.xlsx,.xls"
          aria-label={t('Archivo de {{title}}', { title })}
          className="block w-full text-sm file:mr-3 file:rounded-md file:border file:bg-transparent file:px-3 file:py-1.5"
        />
        <Button onClick={submit} disabled={busy}>
          <Upload className="size-4" />
          {busy ? t('Importando…') : t('Importar')}
        </Button>
        {result && (
          <p role="status" className="text-sm text-green-700 dark:text-green-300">
            {t('Listo: {{inserted}} nuevas, {{updated}} actualizadas', { inserted: result.inserted, updated: result.updated })}
            {result.accounts_created > 0 && t(', {{n}} cuentas creadas', { n: result.accounts_created })}
            {result.products_created > 0 && t(', {{n}} productos creados', { n: result.products_created })}.
            {result.matched_orders !== undefined && (
              <>
                {t(' {{matched_orders}} órdenes cruzadas con tus ventas; {{unmatched_orders}} aún sin orden en la base (no sincronizadas o de otro canal).{{v}}', { matched_orders: result.matched_orders, unmatched_orders: result.unmatched_orders, v: result.stats && result.stats.unassigned_charges > 0 ? t(' {{n}} cargos sin orden (${{total}}) no se atribuyen a un producto.', { n: result.stats.unassigned_charges, total: result.stats.unassigned_total }) : '' })}
              </>
            )}
          </p>
        )}
        {problems.length > 0 && (
          <ul role="alert" className="list-disc space-y-1 pl-5 text-sm text-red-700 dark:text-red-300">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function TikTokSync() {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function run() {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const r = await api.syncTikTok(30)
      setMessage(
        t('Listo: {{orders_settled}} órdenes liquidadas ({{inserted}} nuevas, ', { orders_settled: r.stats.orders_settled, inserted: r.imported.inserted }) +
          t('{{updated}} actualizadas); {{orders_pending_settlement}} pendientes de liquidar.', { updated: r.imported.updated, orders_pending_settlement: r.stats.orders_pending_settlement }),
      )
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('TikTok Shop')}</CardTitle>
        <CardDescription>{t('Trae directo de la API las órdenes liquidadas de los últimos 30 días.')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Button onClick={run} disabled={busy}>
          {busy ? t('Sincronizando…') : t('Sincronizar ahora')}
        </Button>
        {message && (
          <p role="status" className="text-sm text-green-700 dark:text-green-300">
            {message}
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-red-700 dark:text-red-300">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

function RedoSync() {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function run() {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const r = await api.syncRedo()
      setMessage(
        t('Listo: {{inserted}} órdenes nuevas, {{updated}} actualizadas. {{matched_orders}} cruzadas con tus ventas; ', { inserted: r.inserted, updated: r.updated, matched_orders: r.matched_orders }) +
          t('{{unmatched_orders}} aún sin orden en la base.', { unmatched_orders: r.unmatched_orders }) +
          (r.stats && r.stats.unassigned_charges > 0
            ? t(' {{unassigned_charges}} cargos sin orden (${{unassigned_total}}) no se atribuyen a un producto.', { unassigned_charges: r.stats.unassigned_charges, unassigned_total: r.stats.unassigned_total })
            : ''),
      )
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Redo (etiquetas)')}</CardTitle>
        <CardDescription>
          {t('Trae directo de Redo el costo real de cada etiqueta (solo lectura). Reemplaza subir el CSV.')}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Button onClick={run} disabled={busy}>
          {busy ? t('Sincronizando…') : t('Sincronizar ahora')}
        </Button>
        {message && (
          <p role="status" className="text-sm text-green-700 dark:text-green-300">
            {message}
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-red-700 dark:text-red-300">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

function WalmartSync() {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function run() {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const r = await api.syncWalmart(30)
      setMessage(
        t('Listo: {{orders_seen}} órdenes ({{inserted}} nuevas, {{updated}} actualizadas). ', { orders_seen: r.stats.orders_seen, inserted: r.imported.inserted, updated: r.imported.updated }) +
          t('Comisión real en {{fees_actual}} líneas; estimada al 15% en {{fees_estimated}} hasta que Walmart las liquide.', { fees_actual: r.stats.fees_actual, fees_estimated: r.stats.fees_estimated }),
      )
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Walmart')}</CardTitle>
        <CardDescription>
          {t('Trae de la API las órdenes de los últimos 30 días y las liquidaciones (comisión real y etiquetas).')}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Button onClick={run} disabled={busy}>
          {busy ? t('Sincronizando…') : t('Sincronizar ahora')}
        </Button>
        {message && (
          <p role="status" className="text-sm text-green-700 dark:text-green-300">
            {message}
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-red-700 dark:text-red-300">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  )
}

export function Import() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('Importar')}</h1>
      <p className="text-muted-foreground max-w-2xl text-sm">
        {t('Sube reportes en CSV o Excel. Volver a subir el mismo archivo actualiza los datos sin duplicarlos. Los canales válidos son amazon, tiktok_shop, walmart y shopify.')}
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Uploader
          kind="orders"
          title={t('Órdenes')}
          description={t('Ventas, comisiones, envío y reembolsos por orden y SKU.')}
          columns="date, channel, account, order_id, sku, units, sales, fees, shipping, refunds"
        />
        <Uploader
          kind="ad-spend"
          title={t('Publicidad')}
          description={t('Gasto diario de Amazon Ads, TikTok Ads o Walmart Connect.')}
          columns="date, channel, account, sku (opcional), spend"
        />
        <Uploader
          kind="cogs"
          title={t('Costos (COGS)')}
          description={t('Costo unitario por SKU. Actualiza los existentes y crea los que falten.')}
          columns="sku, cogs_unit (o cost), product_name (opcional)"
        />
        <Uploader
          kind="shipping-labels"
          title={t('Etiquetas de envío (Redo)')}
          description={t('Costo real de cada etiqueta, cruzado por número de orden y repartido entre los productos de la orden.')}
          columns={t('billing-transactions.csv de Redo: Created at, Type, Category, Order, Amount')}
        />
        <TikTokSync />
        <WalmartSync />
        <RedoSync />
      </div>
    </div>
  )
}
