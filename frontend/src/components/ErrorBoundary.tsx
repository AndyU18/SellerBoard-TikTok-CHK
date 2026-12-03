import { Component, type ErrorInfo, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { t } from '@/i18n'

/**
 * Contiene un fallo de dibujo en una sola pantalla: en lugar de dejar toda la aplicación en blanco, muestra qué
 * falló y deja reintentar. Se usa con `key` (la pantalla actual) para que cambiar de sección la restablezca.
 */
interface Props {
  children: ReactNode
}
interface State {
  error: Error | null
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Queda en la consola para diagnosticar; la pantalla muestra un resumen.
    console.error('[ErrorBoundary]', error, info.componentStack)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div role="alert" className="mx-auto my-10 max-w-lg space-y-3 rounded-md border border-red-300 bg-red-50 p-5 text-sm text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-100">
        <p className="font-semibold">{t('Esta pantalla tuvo un problema y no pudo mostrarse.')}</p>
        <p className="text-xs break-words opacity-80">{error.message}</p>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => this.setState({ error: null })}>
            {t('Reintentar')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => window.location.reload()}>
            {t('Recargar la página')}
          </Button>
        </div>
      </div>
    )
  }
}
