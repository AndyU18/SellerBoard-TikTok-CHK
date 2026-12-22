// Selector de tema Claro | Oscuro | Sistema, con la misma forma que LanguageToggle (cabe en el menú lateral y en el login).
// La lógica vive en lib/theme.ts. Importado por App.tsx y pages/Login.tsx.
import { Monitor, Moon, Sun } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { getThemePref, setThemePref, THEME_PREFS, type ThemePref } from '@/lib/theme'
import { t } from '@/i18n'

export function ThemeToggle({ className = '', variant = 'dark' }: { className?: string; variant?: 'dark' | 'light' }) {
  const [pref, setPref] = useState<ThemePref>(getThemePref)
  const palette =
    variant === 'dark'
      ? { box: 'border-slate-600', on: 'bg-white text-slate-900', off: 'text-slate-300 hover:bg-slate-700/60' }
      : { box: 'border-slate-300 bg-white dark:border-slate-600 dark:bg-slate-900', on: 'bg-slate-800 text-white dark:bg-slate-100 dark:text-slate-900', off: 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800' }

  const items: Record<ThemePref, { icon: ReactNode; label: string }> = {
    light: { icon: <Sun className="size-3.5" />, label: t('Claro') },
    dark: { icon: <Moon className="size-3.5" />, label: t('Oscuro') },
    system: { icon: <Monitor className="size-3.5" />, label: t('Según el sistema') },
  }

  return (
    <div role="group" aria-label={t('Tema')} className={`inline-flex overflow-hidden rounded-md border ${palette.box} text-xs ${className}`}>
      {THEME_PREFS.map((p) => (
        <button
          key={p}
          type="button"
          aria-pressed={pref === p}
          aria-label={items[p].label}
          title={items[p].label}
          onClick={() => {
            setThemePref(p)
            setPref(p)
          }}
          className={`px-2 py-1 ${pref === p ? palette.on : palette.off}`}
        >
          {items[p].icon}
        </button>
      ))}
    </div>
  )
}
