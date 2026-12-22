// Botones del tour guiado en el menú lateral: el de la pantalla abierta y el de toda la aplicación.
// Un punto ámbar marca lo que aún no has recorrido. Importado por App.tsx. Motor: lib/tour/tour.ts.
import { Compass } from 'lucide-react'
import { useEffect, useState } from 'react'
import { startAppTour, startPageTour, tourSeen } from '@/lib/tour/tour'
import { t } from '@/i18n'

export function TourButton({ pageId, pageTitle }: { pageId: string; pageTitle: string }) {
  const [, refresh] = useState(0)
  useEffect(() => {
    const on = () => refresh((n) => n + 1)
    window.addEventListener('chk-tour-seen', on)
    return () => window.removeEventListener('chk-tour-seen', on)
  }, [])

  const dot = (seen: boolean) => (seen ? null : <span aria-hidden className="ml-1 inline-block size-1.5 rounded-full bg-amber-400" />)
  const cls = 'flex w-full items-center gap-1.5 rounded px-1 py-0.5 text-left text-slate-300 hover:text-white'
  return (
    <div data-tour="tour-button" className="mt-2 space-y-0.5">
      <button type="button" onClick={() => startPageTour(pageId, pageTitle)} className={cls}>
        <Compass className="size-3" />
        {t('Tour de esta pantalla')}
        {dot(tourSeen(pageId))}
      </button>
      <button type="button" onClick={startAppTour} className={cls}>
        <Compass className="size-3" />
        {t('Tour de la aplicación')}
        {dot(tourSeen('app'))}
      </button>
    </div>
  )
}
