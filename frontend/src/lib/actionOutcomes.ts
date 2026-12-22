// Tipos y llamada de "Resultados de acciones" (backend: app/action_api.py y app/action_outcomes.py). Solo lectura.
// Importado por pages/ActionOutcomes.tsx.
import { authFetch, parse } from '@/lib/api'

export type Outcome = 'resolved' | 'recurring' | 'pending' | 'ignored' | 'gone' | 'snoozed' | 'back' | 'unknown'

export interface OutcomeItem {
  key: string
  kind: string
  kind_label: string
  status: 'done' | 'dismissed' | 'snoozed' | 'open'
  outcome: Outcome
  /** Título y pantalla solo existen si la acción se sigue calculando hoy. */
  title: string | null
  target: string | null
  impact_usd: number | null
  note: string | null
  by: string | null
  updated_at: string
  days_since: number
  snoozed_until: string | null
}

export interface OutcomeKind {
  kind: string
  label: string
  done: number
  resolved: number
  recurring: number
  pending: number
  ignored: number
  ignored_usd: number
  resolution_rate: number | null
}

export interface OutcomeSummary {
  done: number
  resolved: number
  recurring: number
  pending: number
  ignored: number
  gone: number
  snoozed: number
  back: number
  unknown: number
  resolution_rate: number | null
  recurring_usd: number
  ignored_usd: number
  kinds: OutcomeKind[]
}

export type OutcomeFinding =
  | { code: 'recurring'; count: number; usd: number }
  | { code: 'ignored'; count: number; usd: number }
  | { code: 'low_resolution'; kind: string; label: string; rate: number }
  | { code: 'healthy'; rate: number; count: number }
  | { code: 'unknown'; count: number }

export interface ActionOutcomesResponse {
  today: string
  summary: OutcomeSummary
  findings: OutcomeFinding[]
  items: OutcomeItem[]
  errors: { kind: string; label: string; error: string }[]
}

export const actionOutcomes = {
  report: () => authFetch('/api/actions/outcomes').then((r) => parse<ActionOutcomesResponse>(r)),
}
