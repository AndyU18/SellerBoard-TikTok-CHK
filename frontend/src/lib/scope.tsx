import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

import { api, type AccountRow, type Channel, type Filters } from '@/lib/api'
import { presetRange, type Preset } from '@/lib/format'
import type { CompareMode, Family, GranularityChoice, Rolling, ScopeConfig } from '@/lib/insights'

/** Alcance de las pantallas: canal, tienda, período, familia/SKU y cómo comparar. Se comparte entre todas las pantallas. */
export type ChannelFilter = Channel | 'all'

/** Lo que se recuerda entre sesiones y lo que guarda una vista. */
export interface Stored {
  channel: ChannelFilter
  /** Nombre de la tienda ('' = todas). */
  account: string
  preset: Preset
  /** Fechas elegidas a mano (solo cuando preset = 'custom'). */
  start: string
  end: string
  family: Family | ''
  skus: string[]
  granularity: GranularityChoice
  compare: CompareMode
  cmpStart: string
  cmpEnd: string
  event: string
  rolling: Rolling
}

interface Scope extends Stored {
  accounts: AccountRow[]
  /** Valor listo para los filtros de la API ('' = sin filtro). */
  channelParam: Channel | ''
  /** Período global ya como fechas ISO (respeta las fechas elegidas a mano). */
  range: { start?: string; end?: string }
  /** Canal, tienda, período, familia y SKU en el formato de los filtros de la API. */
  filters: Filters
  setChannel: (c: ChannelFilter) => void
  setAccount: (a: string) => void
  setPreset: (p: Preset) => void
  /** Cambia cualquier parte del alcance de una vez. */
  update: (patch: Partial<Stored>) => void
  /** Quita familia, SKU, comparación y media móvil (el canal, la tienda y el período se conservan). */
  clearAdvanced: () => void
  /** Vuelve a todo por defecto menos el período. */
  clearAll: () => void
  toConfig: () => ScopeConfig
  applyConfig: (config: ScopeConfig) => void
}

// v3: agrega fechas libres, familia/SKU y comparación. Las claves v2 se migran al arrancar (canal, tienda y período).
const STORAGE_KEY = 'chk.scope.v3'
const LEGACY_KEY = 'chk.scope.v2'
const ScopeContext = createContext<Scope | null>(null)

const DEFAULTS: Stored = {
  channel: 'all',
  account: '',
  preset: 'all',
  start: '',
  end: '',
  family: '',
  skus: [],
  granularity: 'auto',
  compare: 'none',
  cmpStart: '',
  cmpEnd: '',
  event: '',
  rolling: 0,
}

const PRESET_VALUES: Preset[] = ['7d', '30d', '90d', 'mtd', 'last_month', 'qtd', 'ytd', 'all', 'custom']
const isPreset = (v: unknown): v is Preset => PRESET_VALUES.includes(v as Preset)

function read(key: string): Partial<Stored> | null {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as Partial<Stored>) : null
  } catch {
    return null // sin almacenamiento o JSON dañado: se usan los valores por defecto
  }
}

function load(): Stored {
  const v = read(STORAGE_KEY) ?? read(LEGACY_KEY) ?? {}
  const rolling = [7, 28, 90].includes(Number(v.rolling)) ? (Number(v.rolling) as Rolling) : 0
  return {
    ...DEFAULTS,
    channel: v.channel ?? DEFAULTS.channel,
    account: v.account ?? '',
    preset: isPreset(v.preset) ? v.preset : DEFAULTS.preset,
    start: v.start ?? '',
    end: v.end ?? '',
    family: v.family === 'victoria' || v.family === 'navidad' ? v.family : '',
    skus: Array.isArray(v.skus) ? v.skus.filter((s) => typeof s === 'string') : [],
    granularity: v.granularity ?? 'auto',
    compare: v.compare ?? 'none',
    cmpStart: v.cmpStart ?? '',
    cmpEnd: v.cmpEnd ?? '',
    event: v.event ?? '',
    rolling,
  }
}

/** Período efectivo: el preset, o las fechas elegidas a mano (solo si están completas y en orden). */
function resolveRange(s: Pick<Stored, 'preset' | 'start' | 'end'>): { start?: string; end?: string } {
  if (s.preset !== 'custom') return presetRange(s.preset)
  return s.start && s.end && s.start <= s.end ? { start: s.start, end: s.end } : {}
}

export function ScopeProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState(load)
  const [accounts, setAccounts] = useState<AccountRow[]>([])

  useEffect(() => {
    let alive = true
    api
      .accounts()
      .then((rows) => alive && setAccounts(rows))
      .catch(() => alive && setAccounts([]))
    return () => {
      alive = false
    }
  }, [])

  const save = useCallback((next: Stored) => {
    setState(next)
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    } catch {
      /* ignorado */
    }
  }, [])

  const value = useMemo<Scope>(() => {
    const range = resolveRange(state)
    const channelParam: Channel | '' = state.channel === 'all' ? '' : state.channel
    return {
      ...state,
      accounts,
      channelParam,
      range,
      filters: {
        ...range,
        channel: channelParam,
        account: state.account,
        skus: state.skus.join(',') || undefined,
        family: state.family,
      },
      // Al cambiar de canal, la tienda elegida deja de aplicar (era de otro canal).
      setChannel: (c) => save({ ...state, channel: c, account: '' }),
      setAccount: (a) => save({ ...state, account: a }),
      setPreset: (p) => save({ ...state, preset: p }),
      update: (patch) => save({ ...state, ...patch }),
      clearAdvanced: () =>
        save({ ...state, family: '', skus: [], compare: 'none', cmpStart: '', cmpEnd: '', event: '', rolling: 0, granularity: 'auto' }),
      clearAll: () => save({ ...DEFAULTS, preset: state.preset, start: state.start, end: state.end }),
      toConfig: () => ({
        preset: state.preset,
        start: state.start || null,
        end: state.end || null,
        channel: state.channel === 'all' ? null : state.channel,
        account: state.account || null,
        family: state.family || null,
        skus: state.skus,
        granularity: state.granularity,
        compare: state.compare,
        cmp_start: state.cmpStart || null,
        cmp_end: state.cmpEnd || null,
        event: state.event || null,
        rolling: state.rolling || null,
      }),
      applyConfig: (c) =>
        save({
          channel: (c.channel as ChannelFilter | null) ?? 'all',
          account: c.account ?? '',
          preset: isPreset(c.preset) ? c.preset : 'all',
          start: c.start ?? '',
          end: c.end ?? '',
          family: c.family ?? '',
          skus: c.skus,
          granularity: c.granularity,
          compare: c.compare,
          cmpStart: c.cmp_start ?? '',
          cmpEnd: c.cmp_end ?? '',
          event: c.event ?? '',
          rolling: (c.rolling ?? 0) as Rolling,
        }),
    }
  }, [state, accounts, save])
  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>
}

export function useScope(): Scope {
  const ctx = useContext(ScopeContext)
  if (!ctx) throw new Error('useScope debe usarse dentro de ScopeProvider')
  return ctx
}

/**
 * Fija el canal para todo lo que esté dentro (por ejemplo el espacio "Walmart"): cualquier pantalla que
 * llame a `useScope()` verá ese canal, sin importar lo elegido en la barra global. El período se hereda y la
 * tienda se elige aparte (estado propio) para no mezclarla con la de otros canales.
 */
export function ForcedChannel({ channel, children }: { channel: Channel; children: ReactNode }) {
  const parent = useScope()
  const [account, setAccount] = useState('')
  const accounts = useMemo(() => parent.accounts.filter((a) => a.channel === channel), [parent.accounts, channel])
  const value = useMemo<Scope>(
    () => ({
      ...parent,
      channel,
      channelParam: channel,
      accounts,
      account,
      filters: { ...parent.filters, channel, account },
      setChannel: () => undefined, // el canal está fijo aquí
      setAccount,
    }),
    [parent, channel, accounts, account],
  )
  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>
}
