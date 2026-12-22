// Piezas compartidas del apartado TikTok Ads: estados, avisos y el cuadro de confirmación de escrituras.
import { useEffect, useRef, useState, type ReactNode } from 'react'

import { Callout, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import type { FatigueState } from '@/lib/tiktokAds'
import { t } from '@/i18n'

export function StatusPill({ status }: { status: string | null | undefined }) {
  if (status === 'ENABLE') return <Pill label={t('Activa')} className={PILL.green} />
  if (status === 'DISABLE') return <Pill label={t('Pausada')} className={PILL.slate} />
  return <Pill label={status ?? '—'} className={PILL.slate} />
}

const FATIGUE_PILL: Record<FatigueState, { label: string; className: string }> = {
  fatigado: { label: t('Fatigado'), className: PILL.red },
  en_riesgo: { label: t('En riesgo'), className: PILL.amber },
  estable: { label: t('Estable'), className: PILL.green },
  sin_datos: { label: t('Sin datos suficientes'), className: PILL.slate },
}

export function FatiguePill({ state }: { state: FatigueState }) {
  const p = FATIGUE_PILL[state]
  return <Pill label={p.label} className={p.className} />
}

/** Avisos de sub-consultas que TikTok rechazó (un módulo sin permiso no rompe la pantalla). */
export function Problems({ list }: { list: string[] | undefined }) {
  if (!list?.length) return null
  return (
    <Callout tone="warning">
      <div className="font-medium">{t('TikTok rechazó parte de la consulta:')}</div>
      <ul className="list-disc pl-5">
        {list.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
    </Callout>
  )
}

/** Aviso cuando no se puede escribir, con el motivo exacto. */
export function ReadOnlyNote({ canManage, readOnly }: { canManage: boolean; readOnly: boolean }) {
  if (readOnly) {
    return (
      <Callout tone="warning">
        {t('Las escrituras están congeladas en el servidor (TTADS_READ_ONLY): aquí solo se puede consultar.')}
      </Callout>
    )
  }
  if (!canManage) {
    return (
      <Callout tone="info">
        {t('Tu rol puede consultar, pero no modificar TikTok Ads. Pide el permiso ads.manage al Dueño si lo necesitas.')}
      </Callout>
    )
  }
  return null
}

export interface ConfirmLine {
  label: string
  value: ReactNode
}

/**
 * Cuadro de confirmación de toda escritura en TikTok Ads: muestra EXACTAMENTE qué va a cambiar antes de
 * enviarlo. `onConfirm` hace la llamada; si lanza, el error se muestra aquí y el cuadro sigue abierto.
 */
export function ConfirmDialog(props: ConfirmProps) {
  // El cuerpo solo existe mientras está abierto: al cerrarse se descarta su estado (error, "enviando...").
  return props.open ? <ConfirmBody {...props} /> : null
}

interface ConfirmProps {
  open: boolean
  title: string
  lines: ConfirmLine[]
  note?: ReactNode
  danger?: boolean
  confirmLabel?: string
  onConfirm: () => Promise<void>
  onClose: () => void
}

function ConfirmBody({
  title,
  lines,
  note,
  danger = false,
  confirmLabel = t('Confirmar y enviar a TikTok'),
  onConfirm,
  onClose,
}: ConfirmProps) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    cancelRef.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onClose])

  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}
    >
      <div role="dialog" aria-modal="true" aria-label={title} className="bg-background w-full max-w-lg space-y-4 rounded-lg border p-5 shadow-xl">
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="text-muted-foreground text-sm">{t('Esto modifica tu cuenta real de TikTok Ads y queda registrado en la bitácora.')}</p>
        <dl className="space-y-1 rounded-md border p-3 text-sm">
          {lines.map((l) => (
            <div key={l.label} className="flex justify-between gap-4">
              <dt className="text-muted-foreground">{t(l.label)}</dt>
              <dd className="text-right font-medium break-words">{l.value}</dd>
            </div>
          ))}
        </dl>
        {note && <div className="text-muted-foreground text-xs">{note}</div>}
        {error && (
          <div role="alert" className="rounded-md border border-red-300 dark:border-red-800 bg-red-50 dark:bg-red-950/60 p-2 text-sm text-red-800 dark:text-red-300">
            {error}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button ref={cancelRef} type="button" variant="outline" onClick={onClose} disabled={busy}>
            {t('Cancelar')}
          </Button>
          <Button type="button" variant={danger ? 'destructive' : 'default'} onClick={run} disabled={busy}>
            {busy ? t('Enviando…') : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  )
}

/** Tabla simple con encabezado fijo y desplazamiento. */
export function DataTable({
  head,
  children,
  maxHeight = 'max-h-[28rem]',
}: {
  head: ReactNode
  children: ReactNode
  maxHeight?: string
}) {
  return (
    <div className={`${maxHeight} overflow-auto rounded-md border`}>
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-slate-100 dark:bg-slate-800">
          <tr>{head}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
