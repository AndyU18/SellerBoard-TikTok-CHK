import { useScope } from '@/lib/scope'
import { t } from '@/i18n'

/**
 * Aviso para pantallas que NO se pueden recortar por familia o producto (el estado de resultados y el flujo de caja
 * son contables: gastos, liquidaciones y saldos no se reparten por SKU). Solo aparece si hay un filtro de producto
 * activo, para que nadie lea esas cifras creyendo que están recortadas.
 */
export function ProductFilterNotice({ why }: { why: string }) {
  const scope = useScope()
  if (!scope.family && scope.skus.length === 0) return null
  return (
    <div role="status" className="rounded-md border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60 p-3 text-sm text-amber-900 dark:text-amber-300">
      <strong>{t('La familia y los productos elegidos no se aplican aquí.')}</strong> {why}
    </div>
  )
}
