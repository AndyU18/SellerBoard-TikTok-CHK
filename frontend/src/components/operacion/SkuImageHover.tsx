import { useState } from 'react'

import { t } from '@/i18n'

/** De dónde salió la imagen (campo `image_source` de /api/inventory). */
const SOURCE_LABEL: Record<string, string> = {
  tiktok: t('TikTok Shop'),
}

const PREVIEW_SIZE = 192
const GAP = 12

type Anchor = { left: number; top: number }

/**
 * Código de producto que, al pasar el mouse (o enfocarlo con el teclado), muestra su imagen de referencia.
 * La vista previa es `fixed` y se coloca con la posición del código: las tablas con desplazamiento horizontal
 * recortarían un popover absoluto. La imagen solo se pide al mostrarse, no al cargar la tabla.
 * Sin imagen conocida se dibuja el código tal cual.
 */
export function SkuImageHover({ sku, imageUrl, source, className = '' }: { sku: string; imageUrl: string | null | undefined; source?: string | null; className?: string }) {
  const [anchor, setAnchor] = useState<Anchor | null>(null)
  const [failed, setFailed] = useState(false)
  if (!imageUrl || failed) return <span className={className}>{sku}</span>

  const show = (el: HTMLElement) => {
    const box = el.getBoundingClientRect()
    // A la derecha del código; si no cabe, a la izquierda. Verticalmente se mantiene dentro de la ventana.
    const fitsRight = box.right + GAP + PREVIEW_SIZE < window.innerWidth
    const left = fitsRight ? box.right + GAP : Math.max(GAP, box.left - GAP - PREVIEW_SIZE)
    const top = Math.min(Math.max(GAP, box.top - PREVIEW_SIZE / 2), window.innerHeight - PREVIEW_SIZE - 40)
    setAnchor({ left, top })
  }
  const hide = () => setAnchor(null)
  const sourceLabel = source ? (SOURCE_LABEL[source] ?? source) : null

  return (
    <>
      <span
        tabIndex={0}
        className={`cursor-help underline decoration-dotted underline-offset-2 ${className}`}
        onMouseEnter={(e) => show(e.currentTarget)}
        onMouseLeave={hide}
        onFocus={(e) => show(e.currentTarget)}
        onBlur={hide}
      >
        {sku}
      </span>
      {anchor && (
        <span role="tooltip" className="pointer-events-none fixed z-50 rounded-lg border bg-white dark:bg-slate-900 p-2 shadow-lg" style={{ left: anchor.left, top: anchor.top }}>
          <img src={imageUrl} alt={t('Imagen de referencia de {{sku}}', { sku })} width={PREVIEW_SIZE} height={PREVIEW_SIZE} className="rounded object-contain" style={{ width: PREVIEW_SIZE, height: PREVIEW_SIZE }} onError={() => setFailed(true)} />
          {sourceLabel && <span className="text-muted-foreground mt-1 block text-center text-xs">{t('Imagen de {{source}}', { source: sourceLabel })}</span>}
        </span>
      )}
    </>
  )
}
