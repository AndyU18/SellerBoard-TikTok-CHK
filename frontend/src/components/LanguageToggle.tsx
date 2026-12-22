import { LANGS, getLang, setLang, t, type Lang } from '@/i18n'

/**
 * Selector ES | EN. Cambia el idioma y avisa a la raíz (`onChange`) para que vuelva a montar la aplicación con los textos
 * nuevos. Lo que el usuario filtró (canal, período, producto) se conserva porque vive en `localStorage`.
 */
export function LanguageToggle({ onChange, className = '', variant = 'dark' }: { onChange?: (lang: Lang) => void; className?: string; variant?: 'dark' | 'light' }) {
  const palette =
    variant === 'dark'
      ? { box: 'border-slate-600', on: 'bg-white font-semibold text-slate-900', off: 'text-slate-300 hover:bg-slate-700/60' }
      : { box: 'border-slate-300 bg-white dark:border-slate-600 dark:bg-slate-900', on: 'bg-slate-800 font-semibold text-white dark:bg-slate-100 dark:text-slate-900', off: 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800' }
  const current = getLang()
  return (
    <div role="group" aria-label={t('Language / Idioma')} className={`inline-flex overflow-hidden rounded-md border ${palette.box} text-xs ${className}`}>
      {LANGS.map((l) => (
        <button
          key={l.code}
          type="button"
          lang={l.code}
          aria-pressed={current === l.code}
          title={l.name}
          onClick={() => {
            if (current === l.code) return
            const next = setLang(l.code)
            onChange?.(next)
          }}
          className={`px-2 py-1 ${current === l.code ? palette.on : palette.off}`}
        >
          {t(l.label)}
        </button>
      ))}
    </div>
  )
}
