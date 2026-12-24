// Barra lateral de navegación colapsable. Expandida (w-56): icono y nombre de cada sección, con sus grupos y el submenú de
// TikTok. Contraída (w-16): solo los iconos; al pasar el cursor o enfocar un icono sale una etiqueta flotante con el nombre. Un
// botón alterna entre los dos estados con un ensanche suave y la preferencia se recuerda (localStorage). Importado por App.tsx.
// El tour guiado (lib/tour/tour.ts) lee `data-tour`, `data-tour-group`, `data-nav-group` y el texto de cada botón: se
// conservan también contraída (el nombre queda como texto solo para lectores de pantalla).
import { ChevronDown, ChevronRight, Compass, LogOut, PanelLeftClose, PanelLeftOpen } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { LanguageToggle } from '@/components/LanguageToggle'
import { SyncMenu } from '@/components/sync/SyncMenu'
import { ThemeToggle } from '@/components/ThemeToggle'
import { TourButton } from '@/components/TourButton'
import { loadFlag, saveFlag } from '@/lib/persistedState'
import { startPageTour } from '@/lib/tour/tour'
import { t } from '@/i18n'

export type SidebarItem = { id: string; label: string; icon: ReactNode; group: string }
export type SidebarSubItem = { id: string; label: string; group: string }

type Props = {
  items: SidebarItem[]
  current: string
  /** `expand` es verdadero cuando el clic ocurrió con la barra contraída (que se abre): el padre no debe alternar submenús. */
  onSelect: (id: string, expand: boolean) => void
  /** Submenú que cuelga de una sección (TikTok): su id, sus opciones, cuál está activa y si está desplegado. */
  submenu: { parent: string; items: SidebarSubItem[]; active: string; open: boolean; onSelect: (id: string) => void }
  /** Insignia de una sección (p. ej. las alertas); `compact` en la barra contraída. */
  badge?: (id: string, compact: boolean) => ReactNode
  email: string
  roles: string
  onSignOut: () => void
}

const PREF_KEY = 'sidebar-collapsed'
const ICON_BUTTON = 'flex size-9 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-slate-700/60 hover:text-white'

export function AppSidebar({ items, current, onSelect, submenu, badge, email, roles, onSignOut }: Props) {
  const [collapsed, setCollapsedState] = useState(() => loadFlag(PREF_KEY, false))
  const [tip, setTip] = useState<{ label: string; top: number } | null>(null)
  const asideRef = useRef<HTMLElement>(null)
  const setCollapsed = (next: boolean) => {
    setCollapsedState(next)
    saveFlag(PREF_KEY, next)
    setTip(null)
  }

  // La etiqueta flotante vive fuera del menú (que recorta su contenido al desplazarse): se coloca con coordenadas de pantalla.
  const tipProps = (label: string) =>
    collapsed
      ? {
          onMouseEnter: (e: { currentTarget: HTMLElement }) => setTip({ label, top: e.currentTarget.getBoundingClientRect().top + e.currentTarget.offsetHeight / 2 }),
          onFocus: (e: { currentTarget: HTMLElement }) => setTip({ label, top: e.currentTarget.getBoundingClientRect().top + e.currentTarget.offsetHeight / 2 }),
          onMouseLeave: () => setTip(null),
          onBlur: () => setTip(null),
        }
      : {}

  // Esc cierra la etiqueta (accesibilidad: contenido que aparece al enfocar debe poder descartarse).
  useEffect(() => {
    if (!tip) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setTip(null)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [tip])

  const currentLabel = items.find((n) => n.id === current)?.label ?? ''
  const toggleLabel = collapsed ? t('Expandir el menú') : t('Contraer el menú')

  return (
    <aside
      ref={asideRef}
      data-collapsed={collapsed}
      className={`sticky top-0 hidden h-screen shrink-0 flex-col overflow-hidden bg-slate-800 py-4 text-slate-100 transition-[width,padding] duration-200 ease-in-out motion-reduce:transition-none md:flex ${
        collapsed ? 'w-16 px-2' : 'w-56 px-4'
      }`}
    >
      <div className={`mb-4 flex items-center ${collapsed ? 'flex-col gap-2' : 'justify-between'}`}>
        <div className="text-lg font-bold tracking-tight whitespace-nowrap">
          {collapsed ? (
            <span title="CHK Profit">
              C<span className="text-amber-400">P</span>
            </span>
          ) : (
            <>
              CHK <span className="text-amber-400">{t('Profit')}</span>
            </>
          )}
        </div>
        <button type="button" onClick={() => setCollapsed(!collapsed)} aria-expanded={!collapsed} aria-label={toggleLabel} className={ICON_BUTTON} {...tipProps(toggleLabel)}>
          {collapsed ? <PanelLeftOpen className="size-5" /> : <PanelLeftClose className="size-5" />}
        </button>
      </div>

      <nav data-tour="nav" onScroll={() => setTip(null)} className={`sidebar-scroll flex-1 space-y-0.5 overflow-x-hidden overflow-y-auto ${collapsed ? 'sidebar-scroll-hidden' : 'pr-1'}`} aria-label={t('Secciones')}>
        {items.map((n, i) => {
          const newGroup = i === 0 || items[i - 1].group !== n.group
          const hasSub = n.id === submenu.parent
          return (
            <div key={n.id}>
              {newGroup &&
                (collapsed ? (
                  <div data-tour-group={n.group} aria-hidden className="mx-2 my-2 border-t border-slate-700 first:mt-0" />
                ) : (
                  <div data-tour-group={n.group} className="mt-3 mb-1 px-3 text-[11px] font-semibold tracking-wider whitespace-nowrap text-slate-400 uppercase first:mt-0">
                    {t(n.group)}
                  </div>
                ))}
              <button
                data-nav-id={n.id}
                data-nav-group={n.group}
                onClick={() => onSelect(n.id, collapsed)}
                aria-current={current === n.id ? 'page' : undefined}
                aria-expanded={hasSub && !collapsed ? submenu.open : undefined}
                {...tipProps(t(n.label))}
                className={`relative flex w-full items-center rounded-md text-left text-sm whitespace-nowrap transition-colors ${
                  collapsed ? 'h-9 justify-center' : 'gap-2 px-3 py-1.5'
                } ${current === n.id ? 'bg-slate-700 text-white' : 'text-slate-300 hover:bg-slate-700/60'}`}
              >
                {n.icon}
                <span className={collapsed ? 'sr-only' : 'truncate'}>{t(n.label)}</span>
                {badge?.(n.id, collapsed)}
                {hasSub && !collapsed && (submenu.open ? <ChevronDown className="ml-auto size-4 shrink-0" /> : <ChevronRight className="ml-auto size-4 shrink-0" />)}
              </button>
              {hasSub && submenu.open && !collapsed && (
                <div className="mt-0.5 mb-1 ml-3 space-y-0.5 border-l border-slate-600 pl-2" role="group" aria-label={t('Secciones de TikTok')}>
                  {submenu.items.map((item, j) => (
                    <div key={item.id}>
                      {(j === 0 || submenu.items[j - 1].group !== item.group) && (
                        <div className="mt-2 mb-0.5 px-2 text-[10px] font-semibold tracking-wider text-slate-500 uppercase dark:text-slate-400">{t(item.group)}</div>
                      )}
                      <button
                        onClick={() => submenu.onSelect(item.id)}
                        aria-current={current === submenu.parent && submenu.active === item.id ? 'page' : undefined}
                        className={`block w-full rounded px-2 py-1 text-left text-[13px] transition-colors ${
                          current === submenu.parent && submenu.active === item.id ? 'bg-slate-600 text-white' : 'text-slate-300 hover:bg-slate-700/60'
                        }`}
                      >
                        {t(item.label)}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </nav>

      <div className={`border-t border-slate-700 pt-3 text-xs text-slate-300 ${collapsed ? 'flex flex-col items-center gap-2' : ''}`}>
        <div data-tour="account" className={collapsed ? 'flex flex-col items-center gap-1' : ''}>
          {collapsed ? (
            <>
              <div
                className="flex size-8 items-center justify-center rounded-full bg-slate-600 text-sm font-semibold text-white uppercase"
                title={`${email} · ${roles || t('sin rol')}`}
              >
                {email.slice(0, 1) || '?'}
              </div>
              <button type="button" onClick={onSignOut} aria-label={t('Salir')} className={ICON_BUTTON} {...tipProps(t('Salir'))}>
                <LogOut className="size-4" />
              </button>
            </>
          ) : (
            <>
              <div className="truncate" title={email}>
                {email}
              </div>
              <div className="text-slate-400">{roles || t('sin rol')}</div>
              <button onClick={onSignOut} className="mt-2 flex items-center gap-1 text-slate-300 hover:text-white">
                <LogOut className="size-3" /> {t('Salir')}
              </button>
            </>
          )}
        </div>
        {collapsed ? <SyncMenu compact tip={tipProps(t('Actualizar datos'))} /> : <SyncMenu />}
        {collapsed ? (
          <div data-tour="tour-button">
            <button
              type="button"
              aria-label={t('Tour de esta pantalla')}
              className={ICON_BUTTON}
              {...tipProps(t('Tour de esta pantalla'))}
              onClick={() => {
                // El tour apunta a elementos del menú: se abre primero y se espera a que termine el ensanche.
                setCollapsed(false)
                window.setTimeout(() => startPageTour(current, t(currentLabel)), 260)
              }}
            >
              <Compass className="size-4" />
            </button>
          </div>
        ) : (
          <TourButton pageId={current} pageTitle={t(currentLabel)} />
        )}
        <div data-tour="language" className={collapsed ? 'flex flex-col items-center gap-2' : 'mt-3 flex flex-wrap items-center gap-2'}>
          <LanguageToggle className={collapsed ? 'flex-col' : ''} />
          <ThemeToggle className={collapsed ? 'flex-col' : ''} />
        </div>
      </div>

      {tip && collapsed && (
        <div
          role="tooltip"
          style={{ top: tip.top, left: (asideRef.current?.getBoundingClientRect().right ?? 64) + 8 }}
          className="pointer-events-none fixed z-50 -translate-y-1/2 rounded-md bg-slate-900 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-white shadow-lg ring-1 ring-slate-600"
        >
          {tip.label}
        </div>
      )}
    </aside>
  )
}
