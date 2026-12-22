import { StrictMode, useEffect, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { getLang, subscribeLang } from './i18n'
import { finishLangTransition } from './i18n/langTransition'
import { AuthProvider } from './lib/auth.tsx'
import { applyTheme, watchSystemTheme } from './lib/theme'

applyTheme()
watchSystemTheme()

/** Al cambiar de idioma se vuelve a montar la aplicación (no la sesión), así todos los textos se dibujan de nuevo. */
function Root() {
  const lang = useSyncExternalStore(subscribeLang, getLang)
  // La aplicación ya pintó: se retira el velo del cambio de idioma (si lo hay) y vuelve el scroll.
  useEffect(() => finishLangTransition(), [])
  return (
    <AuthProvider>
      <App key={lang} />
    </AuthProvider>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
