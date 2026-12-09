// Administración de usuarios (backend: app/users_api.py y app/users_admin_api.py).
import { authFetch, parse } from '@/lib/api'

export type UserStatus = 'active' | 'pending' | 'disabled'

export interface UserRow {
  id: string
  email: string | null
  full_name: string | null
  is_active: boolean
  roles: string[]
  status: UserStatus
}

export interface RoleInfo {
  code: string
  name: string
  permissions: string[]
}

export interface UsersOverview {
  me: { id: string | null; can_manage: boolean; can_manage_owner: boolean }
  active_owners: number
  roles: RoleInfo[]
  users: UserRow[]
}

const json = (body: unknown): RequestInit => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** El backend responde 403 «No tienes permiso para esto (...)»; la pantalla lo distingue de otros errores. */
export const isForbidden = (message: string | null): boolean => message !== null && /No tienes permiso/i.test(message)

export interface MatrixRole {
  code: string
  name: string
  description: string | null
  is_system: boolean
  editable: boolean
  permissions: string[]
}
export interface ActionPermission {
  code: string
  category: string
  description: string
}
export interface RolesMatrix {
  roles: MatrixRole[]
  actions: ActionPermission[]
}
export interface Invite {
  id: number
  email: string
  role: string
  role_name: string
}

export const accessApi = {
  matrix: () => authFetch('/api/roles/matrix').then((r) => parse<RolesMatrix>(r)),
  createRole: (code: string, name: string, description: string) =>
    authFetch('/api/roles', { method: 'POST', ...json({ code, name, description: description || null }) }).then((r) =>
      parse<{ code: string; name: string }>(r),
    ),
  setPermissions: (role: string, permissions: string[]) =>
    authFetch(`/api/roles/${role}/permissions`, { method: 'PUT', ...json({ permissions }) }).then((r) =>
      parse<{ code: string; permissions: string[] }>(r),
    ),
  deleteRole: (role: string) => authFetch(`/api/roles/${role}`, { method: 'DELETE' }).then((r) => parse<{ code: string }>(r)),
  invites: () => authFetch('/api/users/invites').then((r) => parse<Invite[]>(r)),
  invite: (email: string, role: string) =>
    authFetch('/api/users/invites', { method: 'POST', ...json({ email, role }) }).then((r) =>
      parse<{ email: string; role: string; applied: boolean }>(r),
    ),
  deleteInvite: (id: number) => authFetch(`/api/users/invites/${id}`, { method: 'DELETE' }).then((r) => parse<{ id: number }>(r)),
}

export const usersApi = {
  overview: () => authFetch('/api/users/overview').then((r) => parse<UsersOverview>(r)),
  /** Un usuario con un solo rol (o ninguno: queda pendiente). */
  setRole: (userId: string, role: string | null) =>
    authFetch(`/api/users/${userId}/roles`, { method: 'PUT', ...json({ roles: role ? [role] : [] }) }).then((r) =>
      parse<{ id: string; roles: string[] }>(r),
    ),
  setActive: (userId: string, isActive: boolean) =>
    authFetch(`/api/users/${userId}`, { method: 'PATCH', ...json({ is_active: isActive }) }).then((r) =>
      parse<{ id: string; is_active: boolean }>(r),
    ),
}
