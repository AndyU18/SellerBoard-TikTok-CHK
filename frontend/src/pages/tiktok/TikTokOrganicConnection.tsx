import { CheckCircle2, Circle, Copy, ExternalLink, Link2Off, RefreshCw } from 'lucide-react'
import { useState } from 'react'

import { Callout, ErrorAlert, Pill, PILL } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  parseCallback,
  tiktokOrganic,
  type OrganicAuthorizeUrl,
  type OrganicConnectedAccount,
  type OrganicStatus,
} from '@/lib/tiktokOrganic'
import { useAsync } from '@/lib/useAsync'
import { dl, t } from '@/i18n'

/** Cuenta de marca que el reporte mensual espera ver conectada (hoja S12). */
const BRAND_HANDLE = 'victoriacookwareus'

/** Permisos que debe tener activados la app en el portal de TikTok for Developers. */
const REQUIRED_SCOPES: { scope: string; why: string }[] = [
  { scope: 'user.info.basic', why: t('nombre y foto de la cuenta') },
  { scope: 'user.info.profile', why: t('usuario, biografía y enlace del perfil') },
  { scope: 'user.info.stats', why: t('seguidores, siguiendo, likes y número de videos') },
  { scope: 'video.list', why: t('lista de videos y sus vistas, likes, comentarios y compartidos') },
]

const ENV_LABEL = { production: t('Producción'), sandbox: 'Sandbox (pruebas)' } as const

const dateTime = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(dl('es-US'), { dateStyle: 'medium', timeStyle: 'short' }) : '—'
const integer = new Intl.NumberFormat('en-US')

function Step({ n, done, title, children }: { n: number; done?: boolean; title: string; children: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="mt-0.5 shrink-0">
        {done ? (
          <CheckCircle2 className="size-5 text-emerald-600 dark:text-emerald-400" aria-label={t('Hecho')} />
        ) : (
          <Circle className="text-muted-foreground size-5" aria-hidden="true" />
        )}
      </span>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="font-medium">
          {n}. {title}
        </div>
        <div className="text-muted-foreground space-y-2 text-sm">{children}</div>
      </div>
    </li>
  )
}

function CopyField({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* sin permiso de portapapeles: el texto queda visible para copiarlo a mano */
    }
  }
  return (
    <div className="flex items-center gap-2">
      <code aria-label={label} className="bg-muted min-w-0 flex-1 truncate rounded px-2 py-1.5 text-xs text-slate-900 dark:text-slate-100">
        {value}
      </code>
      <Button type="button" variant="outline" size="sm" onClick={copy}>
        <Copy className="size-3.5" /> {copied ? t('Copiado') : t('Copiar')}
      </Button>
    </div>
  )
}

function accountState(a: OrganicConnectedAccount): { label: string; className: string } {
  if (a.token_file_error) return { label: t('Autorización dañada'), className: PILL.red }
  if (a.needs_reauthorization) return { label: t('Hay que volver a autorizar'), className: PILL.amber }
  if (a.missing_scopes.length) return { label: t('Faltan permisos'), className: PILL.amber }
  return { label: t('Conectada'), className: PILL.green }
}

function StatusCard({ status }: { status: OrganicStatus }) {
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="text-base">{t('Estado de la conexión')}</CardTitle>
        <div className="flex flex-wrap gap-2">
          {status.env && (
            <Pill label={t('Entorno: {{v}}', { v: ENV_LABEL[status.env] })} className={status.env === 'production' ? PILL.green : PILL.amber} />
          )}
          <Pill label={status.configured ? t('Claves configuradas') : t('Faltan claves')} className={status.configured ? PILL.green : PILL.red} />
          <Pill
            label={status.connected ? `${status.accounts.length} cuenta(s) conectada(s)` : t('Sin cuentas conectadas')}
            className={status.connected ? PILL.green : PILL.slate}
          />
        </div>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {status.env === 'sandbox' && (
          <Callout tone="warning">
            {t('El servidor está en sandbox: solo ve las cuentas de prueba. Para datos reales pon TIKTOK_ORGANIC_ENV=production en backend/.env y reinicia el backend; las cuentas se autorizan de nuevo (los permisos del sandbox no pasan a producción).')}
          </Callout>
        )}
        {status.pending_steps.length > 0 && (
          <ul className="list-disc space-y-1 pl-5">
            {status.pending_steps.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
        {status.connected && !status.accounts.some((a) => a.account_key === BRAND_HANDLE) && (
          <Callout tone="info">
            {t('Falta conectar la cuenta de marca @{{handle}}: el reporte mensual (hoja S12) la espera. Usa “Conectar otra cuenta” más abajo.', { handle: BRAND_HANDLE })}
          </Callout>
        )}
      </CardContent>
    </Card>
  )
}

function AccountsCard({
  accounts,
  busy,
  onDisconnect,
}: {
  accounts: OrganicConnectedAccount[]
  busy: boolean
  onDisconnect: (a: OrganicConnectedAccount) => void
}) {
  if (accounts.length === 0) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t('Cuentas autorizadas')}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-muted-foreground text-left text-xs">
                <th scope="col" className="py-1 pr-3">{t('Cuenta')}</th>
                <th scope="col" className="py-1 pr-3">{t('Estado')}</th>
                <th scope="col" className="py-1 pr-3 text-right">{t('Seguidores')}</th>
                <th scope="col" className="py-1 pr-3">{t('Último dato')}</th>
                <th scope="col" className="py-1 pr-3">{t('La autorización vence')}</th>
                <th scope="col" className="py-1">
                  <span className="sr-only">{t('Acciones')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((a) => {
                const state = accountState(a)
                const name = a.username ? `@${a.username}` : t('Cuenta nueva')
                return (
                  <tr key={a.open_id ?? name} className="border-t align-top">
                    <td className="py-2 pr-3">
                      <div className="font-medium">{name}</div>
                      {!a.username && <div className="text-muted-foreground text-xs">{t('El nombre aparece tras la primera sincronización.')}</div>}
                      {a.missing_scopes.length > 0 && (
                        <div className="text-xs text-amber-700 dark:text-amber-300">{t('Faltan: {{join}}', { join: a.missing_scopes.join(', ') })}</div>
                      )}
                      {a.token_file_error && <div className="text-xs text-red-700 dark:text-red-300">{a.token_file_error}</div>}
                    </td>
                    <td className="py-2 pr-3">
                      <Pill label={state.label} className={state.className} />
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">{a.followers != null ? integer.format(a.followers) : '—'}</td>
                    <td className="py-2 pr-3">{a.last_snapshot_date ?? '—'}</td>
                    <td className="py-2 pr-3">
                      {dateTime(a.refresh_expires_at)}
                      {a.refresh_days_left != null && <span className="text-muted-foreground">{t(' ({{refresh_days_left}} días)', { refresh_days_left: a.refresh_days_left })}</span>}
                    </td>
                    <td className="py-2 text-right">
                      {a.open_id && (
                        <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => onDisconnect(a)}>
                          <Link2Off className="size-3.5" /> {t('Desconectar')}
                        </Button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * Conexión de las cuentas orgánicas de TikTok (varias: p. ej. @creativehomeandkitchen y @victoriacookwareus).
 * Cada cuenta se autoriza una vez: se abre TikTok, se inicia sesión con ESA cuenta, se autoriza y se pega aquí
 * la URL a la que TikTok redirige. Solo lectura: la app nunca publica ni edita contenido, y los tokens se quedan
 * en el servidor.
 */
export function TikTokOrganicConnection() {
  const [reload, setReload] = useState(0)
  const status = useAsync(() => tiktokOrganic.status(), [reload])
  const [auth, setAuth] = useState<OrganicAuthorizeUrl | null>(null)
  const [pasted, setPasted] = useState('')
  const [busy, setBusy] = useState<'auth' | 'connect' | 'disconnect' | 'sync' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const run = async (kind: 'auth' | 'connect' | 'disconnect' | 'sync', task: () => Promise<void>) => {
    setBusy(kind)
    setError(null)
    setNotice(null)
    try {
      await task()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const authorize = () =>
    run('auth', async () => {
      const next = await tiktokOrganic.authorizeUrl()
      setAuth(next)
      window.open(next.authorize_url, '_blank', 'noopener,noreferrer')
      setNotice(t('Se abrió TikTok en otra pestaña. Inicia sesión con la cuenta que quieres conectar, autoriza y vuelve aquí con la URL a la que te redirija.'))
    })

  const connect = () =>
    run('connect', async () => {
      const parsed = parseCallback(pasted)
      if (!parsed) throw new Error(t('No encontré el código en lo que pegaste. Pega la URL completa a la que TikTok te redirigió.'))
      if (parsed.error) throw new Error(t('TikTok no autorizó la cuenta: {{error}}', { error: parsed.error }))
      const state = parsed.state ?? auth?.state
      if (!parsed.code || !state) throw new Error(t('Falta el código o el estado. Genera la autorización de nuevo y pega la URL completa.'))
      await tiktokOrganic.connect(parsed.code, state)
      setPasted('')
      setAuth(null)
      setReload((n) => n + 1)
      setNotice(t('Cuenta conectada. Su perfil y videos se guardan en la próxima sincronización (cada pocas horas, o con “Sincronizar ahora”).'))
    })

  const disconnect = (a: OrganicConnectedAccount) => {
    const name = a.username ? `@${a.username}` : t('esta cuenta')
    const openId = a.open_id
    if (!openId || !window.confirm(t('¿Desconectar {{name}}? Se borra su autorización guardada en el servidor (no se pierde lo ya sincronizado).', { name }))) return
    void run('disconnect', async () => {
      await tiktokOrganic.disconnect(openId)
      setReload((n) => n + 1)
      setNotice(`${name} desconectada.`)
    })
  }

  const syncNow = () =>
    run('sync', async () => {
      const out = await tiktokOrganic.syncNow()
      setReload((n) => n + 1)
      const problems = out.problems.length ? ` Avisos: ${out.problems.join(' · ')}` : ''
      setNotice(`Sincronizado: ${out.stats.accounts} cuenta(s), ${out.stats.videos} video(s).${problems}`)
    })

  const s = status.data
  const hasAccounts = (s?.accounts.length ?? 0) > 0

  return (
    <div className="space-y-4">
      <ErrorAlert message={status.error} />
      {s && <StatusCard status={s} />}
      {s && <AccountsCard accounts={s.accounts} busy={busy !== null} onDisconnect={disconnect} />}
      {s && hasAccounts && (
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" onClick={syncNow} disabled={busy !== null}>
            <RefreshCw className="size-4" /> {busy === 'sync' ? t('Sincronizando…') : t('Sincronizar ahora')}
          </Button>
          <span className="text-muted-foreground text-xs">{t('Lee el perfil y los videos de cada cuenta conectada (solo lectura).')}</span>
        </div>
      )}

      {s && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {hasAccounts ? t('Conectar otra cuenta') : t('Cómo conectar tu cuenta (solo se hace una vez por cuenta)')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="space-y-5">
              <Step n={1} done={!!s.configured && !!s.redirect_uri} title={t('Claves y URL de retorno')}>
                {s.configured ? (
                  <p>
                    {t('Las claves del entorno {{env}} ya están en backend/.env.', { env: s.env ? ENV_LABEL[s.env] : '' })}
                  </p>
                ) : (
                  <Callout tone="warning">
                    {t('Faltan las claves de TikTok orgánico del entorno activo en backend/.env. Reinicia el backend después de cambiarlas.')}
                  </Callout>
                )}
                {s.redirect_uri ? (
                  <>
                    <p>{t('Esta misma URL debe estar registrada, exacta, en el portal de TikTok (Login Kit → Redirect URI):')}</p>
                    <CopyField value={s.redirect_uri} label={t('URL de retorno')} />
                  </>
                ) : (
                  <Callout tone="warning">
                    {t('Todavía no hay URL de retorno en el servidor (TIKTOK_ORGANIC_PROD_REDIRECT_URI en producción).')}
                  </Callout>
                )}
              </Step>

              <Step n={2} title={t('Permisos de la app en TikTok for Developers')}>
                <ul className="space-y-1">
                  {REQUIRED_SCOPES.map((r) => (
                    <li key={r.scope}>
                      <code>{r.scope}</code> — {r.why}
                    </li>
                  ))}
                </ul>
                <p>
                  {t('La app no usa video.manage (editar o borrar publicaciones): no hace falta pedirlo.')}
                  {s.env === 'sandbox' && t('En sandbox, agrega la cuenta como usuario de prueba.')}
                </p>
              </Step>

              <Step n={3} done={!!auth} title={t('Autoriza la cuenta en TikTok')}>
                <Callout tone="info">
                  {t('Antes de continuar, entra a TikTok con la cuenta que quieres conectar (p. ej. @{{handle}}). Si en el navegador ya tienes otra sesión, usa una ventana de incógnito o cierra esa sesión: TikTok autoriza la cuenta que tenga la sesión abierta.', { handle: BRAND_HANDLE })}
                </Callout>
                <Button type="button" onClick={authorize} disabled={busy !== null || !s.configured || !s.redirect_uri}>
                  <ExternalLink className="size-4" /> {busy === 'auth' ? t('Abriendo…') : t('Abrir autorización de TikTok')}
                </Button>
                {auth && <p>{t('El enlace es válido {{round}} minutos. Si caduca, genéralo de nuevo.', { round: Math.round(auth.expires_in_seconds / 60) })}</p>}
              </Step>

              <Step n={4} title={t('Pega aquí la URL a la que TikTok te redirigió')}>
                <p>
                  {t('Al terminar, la barra de direcciones tendrá algo como …?code=…&state=… (aunque la página que abra no muestre nada útil). Copia la URL completa y pégala.')}{' '}
                  <strong>{t('No compartas ese código con nadie, ni lo pegues en un chat:')}</strong> {t('da acceso a la cuenta.')}
                </p>
                <textarea
                  value={pasted}
                  onChange={(e) => setPasted(e.target.value)}
                  rows={3}
                  spellCheck={false}
                  autoComplete="off"
                  aria-label={t('URL de retorno de TikTok')}
                  placeholder={t('https://tu-url-de-retorno/?code=…&state=…')}
                  className="bg-background w-full rounded-md border p-2 font-mono text-xs text-slate-900 dark:text-slate-100"
                />
                <Button type="button" onClick={connect} disabled={busy !== null || !pasted.trim()}>
                  {busy === 'connect' ? t('Conectando…') : t('Conectar cuenta')}
                </Button>
              </Step>
            </ol>
          </CardContent>
        </Card>
      )}

      {notice && <Callout tone="info">{notice}</Callout>}
      {error && <Callout tone="danger">{error}</Callout>}

      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => setReload((n) => n + 1)} disabled={status.loading}>
          <RefreshCw className="size-3.5" /> {t('Actualizar estado')}
        </Button>
      </div>
    </div>
  )
}
