import { useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { authConfigured, supabase } from '@/lib/supabase'
import { t } from '@/i18n'
import { LanguageToggle } from '@/components/LanguageToggle'
import { ThemeToggle } from '@/components/ThemeToggle'

export function Login() {
  const [mode, setMode] = useState<'in' | 'up'>('in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      if (mode === 'in') {
        const { error } = await supabase.auth.signInWithPassword({ email, password })
        if (error) setError(error.message)
      } else {
        const { data, error } = await supabase.auth.signUp({ email, password })
        if (error) setError(error.message)
        else if (!data.session) setNotice(t('Cuenta creada. Revisa tu correo para confirmarla y luego inicia sesión.'))
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-slate-100 dark:bg-slate-800 p-6">
      <div className="absolute top-4 right-4 flex items-center gap-2">
        <ThemeToggle variant="light" />
        <LanguageToggle variant="light" />
      </div>
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-xl">
            CHK <span className="text-amber-500">{t('Profit')}</span>
          </CardTitle>
          <CardDescription>{mode === 'in' ? t('Inicia sesión para continuar') : t('Crea tu cuenta')}</CardDescription>
        </CardHeader>
        <CardContent>
          {!authConfigured && (
            <p role="alert" className="mb-3 text-sm text-red-700 dark:text-red-300">
              {t('Falta configurar VITE_SUPABASE_URL y VITE_SUPABASE_PUBLISHABLE_KEY en frontend/.env.local.')}
            </p>
          )}
          <form onSubmit={submit} className="space-y-3">
            <Input
              type="email"
              required
              autoComplete="email"
              placeholder={t('correo@empresa.com')}
              aria-label={t('Correo')}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Input
              type="password"
              required
              minLength={8}
              autoComplete={mode === 'in' ? 'current-password' : 'new-password'}
              placeholder={t('Contraseña (mínimo 8 caracteres)')}
              aria-label={t('Contraseña')}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <Button type="submit" className="w-full" disabled={busy || !authConfigured}>
              {busy ? t('Un momento…') : mode === 'in' ? t('Entrar') : t('Crear cuenta')}
            </Button>
          </form>
          {error && (
            <p role="alert" className="mt-3 text-sm text-red-700 dark:text-red-300">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="mt-3 text-sm text-green-700 dark:text-green-300">
              {notice}
            </p>
          )}
          <button
            type="button"
            className="text-muted-foreground mt-4 text-sm underline"
            onClick={() => {
              setMode(mode === 'in' ? 'up' : 'in')
              setError('')
              setNotice('')
            }}
          >
            {mode === 'in' ? t('¿Primera vez? Crear cuenta') : t('Ya tengo cuenta')}
          </button>
        </CardContent>
      </Card>
    </div>
  )
}
