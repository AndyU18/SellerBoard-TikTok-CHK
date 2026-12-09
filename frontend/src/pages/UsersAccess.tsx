import { useMemo, useState } from 'react'

import { Callout, ErrorAlert, Hint } from '@/components/analytics/ui'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { accessApi, type MatrixRole, type RoleInfo } from '@/lib/users'
import { catalogItems, NAV_PREFIX, requiredLegacy, type CatalogGroup } from '@/lib/navAccess'
import { useAsync } from '@/lib/useAsync'
import { t } from '@/i18n'

const SELECT = 'h-9 rounded-md border bg-white px-2 text-sm disabled:opacity-60 dark:bg-slate-900'
const OWNER = 'owner'
const slug = (s: string) =>
  s
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 30)

const message = (e: unknown) => (e instanceof Error ? e.message : t('No se pudo guardar el cambio'))

// --- correos pre-aprobados --------------------------------------------------------------------------------

export function InviteCard({
  roles,
  canManage,
  canManageOwner,
  onApplied,
}: {
  roles: RoleInfo[]
  canManage: boolean
  canManageOwner: boolean
  onApplied: () => void
}) {
  const [version, setVersion] = useState(0)
  const invites = useAsync(() => accessApi.invites(), [version])
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const r = await accessApi.invite(email, role)
      setNotice(
        r.applied
          ? t('{{email}} ya estaba registrado: el rol se aplicó de inmediato.', { email: r.email })
          : t('Listo: cuando {{email}} se registre entrará con ese rol, sin quedar pendiente.', { email: r.email }),
      )
      setEmail('')
      setVersion((v) => v + 1)
      if (r.applied) onApplied()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: number) {
    setError(null)
    try {
      await accessApi.deleteInvite(id)
      setVersion((v) => v + 1)
    } catch (err) {
      setError(message(err))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Pre-aprobar un correo')}</CardTitle>
        <CardDescription>
          {t('Quien se registre con ese correo entra directo con el rol elegido. Si ya estaba registrado, el rol se aplica ahora.')}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error && <Callout tone="danger">{error}</Callout>}
        {notice && <Callout tone="info">{notice}</Callout>}
        <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
          <Input
            type="email"
            required
            className="w-64"
            placeholder={t('correo@empresa.com')}
            aria-label={t('Correo')}
            value={email}
            disabled={!canManage || busy}
            onChange={(e) => setEmail(e.target.value)}
          />
          <select
            className={SELECT}
            required
            aria-label={t('Rol')}
            value={role}
            disabled={!canManage || busy}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="">{t('Elige un rol…')}</option>
            {roles.map((r) => (
              <option key={r.code} value={r.code} disabled={r.code === OWNER && !canManageOwner}>
                {r.name}
              </option>
            ))}
          </select>
          <Button type="submit" disabled={!canManage || busy || !role || !email}>
            {busy ? t('Guardando…') : t('Pre-aprobar')}
          </Button>
        </form>
        {(invites.data ?? []).length > 0 && (
          <ul className="divide-y rounded-md border text-sm">
            {(invites.data ?? []).map((i) => (
              <li key={i.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <span>
                  {i.email} <span className="text-muted-foreground">· {i.role_name}</span>
                </span>
                <Button type="button" variant="outline" size="sm" disabled={!canManage} onClick={() => remove(i.id)}>
                  {t('Quitar')}
                </Button>
              </li>
            ))}
          </ul>
        )}
        {invites.data?.length === 0 && <Hint>{t('No hay correos pre-aprobados pendientes.')}</Hint>}
      </CardContent>
    </Card>
  )
}

// --- matriz de permisos -----------------------------------------------------------------------------------

function Check({
  checked,
  indeterminate,
  disabled,
  title,
  label,
  onChange,
}: {
  checked: boolean
  indeterminate?: boolean
  disabled?: boolean
  title?: string
  label: string
  onChange: () => void
}) {
  return (
    <input
      type="checkbox"
      aria-label={label}
      title={title}
      checked={checked}
      disabled={disabled}
      ref={(el) => {
        if (el) el.indeterminate = Boolean(indeterminate) && !checked
      }}
      onChange={onChange}
      className="size-4 accent-teal-600"
    />
  )
}

type RowsCommon = {
  roles: MatrixRole[]
  current: (r: MatrixRole) => Set<string>
  canEdit: boolean
  toggleMany: (r: MatrixRole, codes: string[]) => void
  cell: string
}

export function PermissionMatrix({ catalog, canEdit }: { catalog: CatalogGroup[]; canEdit: boolean }) {
  const [version, setVersion] = useState(0)
  const data = useAsync(() => accessApi.matrix(), [version])
  const [drafts, setDrafts] = useState<Record<string, Set<string>>>({})
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [saving, setSaving] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')

  const items = useMemo(() => catalogItems(catalog), [catalog])
  const roles = data.data?.roles ?? []
  const actions = (data.data?.actions ?? []).filter((a) => a.code !== 'roles.manage')

  /** Permisos de un rol; si nunca se personalizó, se muestran las opciones que hoy ve por sus permisos clásicos. */
  const base = (r: MatrixRole): Set<string> => {
    const own = new Set(r.permissions)
    if (r.code === OWNER) return new Set([...items.map((i) => i.code), ...actions.map((a) => a.code)])
    if (r.permissions.some((p) => p.startsWith(NAV_PREFIX))) return own
    for (const i of items) if (own.has(i.legacy)) own.add(i.code)
    return own
  }
  const current = (r: MatrixRole): Set<string> => drafts[r.code] ?? base(r)
  const customized = (r: MatrixRole) => r.permissions.some((p) => p.startsWith(NAV_PREFIX))

  const edit = (r: MatrixRole, fn: (s: Set<string>) => void) => {
    const next = new Set(current(r))
    fn(next)
    setDrafts((d) => ({ ...d, [r.code]: next }))
    setNotice(null)
  }
  const toggleMany = (r: MatrixRole, codes: string[]) =>
    edit(r, (s) => {
      const all = codes.every((c) => s.has(c))
      for (const c of codes) {
        if (all) s.delete(c)
        else s.add(c)
      }
    })

  async function save(r: MatrixRole) {
    setSaving(r.code)
    setError(null)
    try {
      const set = current(r)
      const final = new Set([...set, ...requiredLegacy(catalog, set)])
      await accessApi.setPermissions(r.code, [...final])
      setDrafts((d) => {
        const rest = { ...d }
        delete rest[r.code]
        return rest
      })
      setNotice(t('Permisos de «{{name}}» guardados. Quien tenga ese rol los verá al recargar.', { name: r.name }))
      setVersion((v) => v + 1)
    } catch (e) {
      setError(message(e))
    } finally {
      setSaving(null)
    }
  }

  async function createRole() {
    setError(null)
    try {
      await accessApi.createRole(slug(newName), newName.trim(), newDesc)
      setNewName('')
      setNewDesc('')
      setNotice(t('Rol creado. Marca sus permisos en la matriz y guarda.'))
      setVersion((v) => v + 1)
    } catch (e) {
      setError(message(e))
    }
  }

  async function removeRole(r: MatrixRole) {
    if (!window.confirm(t('¿Borrar el rol «{{name}}»?', { name: r.name }))) return
    setError(null)
    try {
      await accessApi.deleteRole(r.code)
      setVersion((v) => v + 1)
    } catch (e) {
      setError(message(e))
    }
  }

  const toggleOpen = (label: string) =>
    setOpen((o) => {
      const n = new Set(o)
      if (n.has(label)) n.delete(label)
      else n.add(label)
      return n
    })

  const cell = 'px-2 py-1 text-center'
  const head = 'sticky top-0 z-10 bg-white px-2 py-2 text-center text-xs font-semibold dark:bg-slate-900'
  const common = { roles, current, canEdit, toggleMany, cell }
  const ACTIONS = '__actions'

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('Matriz de permisos por rol')}</CardTitle>
        <CardDescription>
          {t('Marca qué opciones del menú ve cada rol. El menú de cada usuario se arma con esto. Los permisos de acción necesarios se agregan solos.')}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <ErrorAlert message={data.error} />
        {error && <Callout tone="danger">{error}</Callout>}
        {notice && <Callout tone="info">{notice}</Callout>}
        {!canEdit && <Callout tone="info">{t('Solo el Dueño puede cambiar los permisos de los roles.')}</Callout>}

        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setOpen(new Set([...catalog.map((g) => g.label), ACTIONS]))}>
            {t('Expandir todo')}
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => setOpen(new Set())}>
            {t('Contraer todo')}
          </Button>
        </div>

        <div className="max-h-[70vh] overflow-auto rounded-md border">
          <table className="w-full min-w-[560px] border-collapse text-sm">
            <thead>
              <tr>
                <th className="sticky top-0 left-0 z-20 bg-white px-3 py-2 text-left text-xs font-semibold dark:bg-slate-900">{t('Opción del menú')}</th>
                {roles.map((r) => (
                  <th key={r.code} className={head}>
                    <div>{r.name}</div>
                    {!r.editable && <div className="text-muted-foreground font-normal">{t('siempre todo')}</div>}
                    {r.editable && !customized(r) && !drafts[r.code] && <div className="text-muted-foreground font-normal">{t('sin personalizar')}</div>}
                    {canEdit && r.editable && (
                      <div className="mt-1 flex justify-center gap-1">
                        <Button type="button" size="sm" disabled={!drafts[r.code] || saving !== null} onClick={() => save(r)}>
                          {saving === r.code ? t('Guardando…') : t('Guardar')}
                        </Button>
                        {!r.is_system && (
                          <Button type="button" size="sm" variant="outline" onClick={() => removeRole(r)} title={t('Borrar rol')}>
                            ×
                          </Button>
                        )}
                      </div>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {catalog.map((g) => (
                <GroupRows
                  key={g.label}
                  label={g.label}
                  open={open.has(g.label)}
                  onToggle={() => toggleOpen(g.label)}
                  codes={g.sections.flatMap((s) => s.items.map((i) => i.code))}
                  {...common}
                >
                  {g.sections.map((s) => (
                    <SectionRows key={s.label ?? '_'} section={s} edit={edit} {...common} />
                  ))}
                </GroupRows>
              ))}
              <GroupRows
                label={t('Permisos de acción (editar, importar, sincronizar…)')}
                open={open.has(ACTIONS)}
                onToggle={() => toggleOpen(ACTIONS)}
                codes={actions.map((a) => a.code)}
                {...common}
              >
                {actions.map((a) => (
                  <tr key={a.code} className="border-t">
                    <td className="sticky left-0 z-10 bg-white py-1 pr-2 pl-8 dark:bg-slate-900" title={a.description}>
                      {a.description || a.code} <span className="text-muted-foreground text-xs">({a.code})</span>
                    </td>
                    {roles.map((r) => {
                      const set = current(r)
                      const needed = r.code !== OWNER && requiredLegacy(catalog, set).has(a.code)
                      return (
                        <td key={r.code} className={cell}>
                          <Check
                            label={`${a.code} · ${r.name}`}
                            checked={set.has(a.code) || needed}
                            disabled={!canEdit || !r.editable || needed}
                            title={needed ? t('Lo necesita alguna opción marcada') : undefined}
                            onChange={() => edit(r, (s) => (s.has(a.code) ? s.delete(a.code) : s.add(a.code)))}
                          />
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </GroupRows>
            </tbody>
          </table>
        </div>

        {canEdit && (
          <div className="flex flex-wrap items-end gap-2 border-t pt-3">
            <Input className="w-56" placeholder={t('Nombre del rol nuevo')} aria-label={t('Nombre del rol nuevo')} value={newName} onChange={(e) => setNewName(e.target.value)} />
            <Input className="w-72" placeholder={t('Descripción (opcional)')} aria-label={t('Descripción')} value={newDesc} onChange={(e) => setNewDesc(e.target.value)} />
            <Button type="button" disabled={slug(newName).length < 2} onClick={createRole}>
              {t('Crear rol')}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function GroupRows({
  label,
  open,
  onToggle,
  codes,
  children,
  roles,
  current,
  canEdit,
  toggleMany,
  cell,
}: RowsCommon & { label: string; open: boolean; onToggle: () => void; codes: string[]; children: React.ReactNode }) {
  return (
    <>
      <tr className="border-t bg-slate-100 dark:bg-slate-800">
        <td className="sticky left-0 z-10 bg-slate-100 px-3 py-1.5 font-medium dark:bg-slate-800">
          <button type="button" className="flex items-center gap-1 text-left" aria-expanded={open} onClick={onToggle}>
            <span aria-hidden>{open ? '▾' : '▸'}</span> {label}
            <span className="text-muted-foreground text-xs font-normal">({codes.length})</span>
          </button>
        </td>
        {roles.map((r) => {
          const s = current(r)
          const n = codes.filter((c) => s.has(c)).length
          return (
            <td key={r.code} className={cell}>
              <Check
                label={`${label} · ${r.name}`}
                checked={n === codes.length && codes.length > 0}
                indeterminate={n > 0 && n < codes.length}
                disabled={!canEdit || !r.editable}
                onChange={() => toggleMany(r, codes)}
              />
            </td>
          )
        })}
      </tr>
      {open && children}
    </>
  )
}

function SectionRows({
  section,
  roles,
  current,
  canEdit,
  toggleMany,
  edit,
  cell,
}: RowsCommon & { section: CatalogGroup['sections'][number]; edit: (r: MatrixRole, fn: (s: Set<string>) => void) => void }) {
  const codes = section.items.map((i) => i.code)
  return (
    <>
      {section.label && (
        <tr className="border-t bg-slate-50 dark:bg-slate-900/60">
          <td className="sticky left-0 z-10 bg-slate-50 py-1 pr-2 pl-5 text-xs font-semibold tracking-wide uppercase dark:bg-slate-900">{section.label}</td>
          {roles.map((r) => {
            const s = current(r)
            const n = codes.filter((c) => s.has(c)).length
            return (
              <td key={r.code} className={cell}>
                <Check
                  label={`${section.label} · ${r.name}`}
                  checked={n === codes.length}
                  indeterminate={n > 0 && n < codes.length}
                  disabled={!canEdit || !r.editable}
                  onChange={() => toggleMany(r, codes)}
                />
              </td>
            )
          })}
        </tr>
      )}
      {section.items.map((i) => (
        <tr key={i.code} className="border-t">
          <td className={`sticky left-0 z-10 bg-white py-1 pr-2 dark:bg-slate-900 ${section.label ? 'pl-10' : 'pl-8'}`}>{i.label}</td>
          {roles.map((r) => (
            <td key={r.code} className={cell}>
              <Check
                label={`${i.label} · ${r.name}`}
                checked={current(r).has(i.code)}
                disabled={!canEdit || !r.editable}
                onChange={() => edit(r, (s) => (s.has(i.code) ? s.delete(i.code) : s.add(i.code)))}
              />
            </td>
          ))}
        </tr>
      ))}
    </>
  )
}
