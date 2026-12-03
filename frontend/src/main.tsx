import { StrictMode, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { getLang, subscribeLang } from './i18n'
import { AuthProvider } from './lib/auth.tsx'

/** Al cambiar de idioma se vuelve a montar la aplicación (no la sesión), así todos los textos se dibujan de nuevo. */
function Root() {
  const lang = useSyncExternalStore(subscribeLang, getLang)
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
