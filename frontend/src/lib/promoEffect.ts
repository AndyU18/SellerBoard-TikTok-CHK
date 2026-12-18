// Tipos y llamada de "Efecto de promociones" (backend: app/promo_effect_api.py y app/promo_effect.py).
// Importado por pages/PromoEffect. Solo lectura. Comparación observacional antes/durante con control del resto del
// catálogo; `reliable` indica que no hay otras promos encimadas sobre los mismos productos.
import { authFetch, parse } from '@/lib/api'

export type PromoVerdict = 'paid_off' | 'gave_away' | 'neutral' | 'insufficient'
export type PromoReason = 'no_dates' | 'not_started' | 'too_short' | 'no_history' | 'low_volume'
export type CouponFlag = 'unused' | 'low_redeem'

export interface PromoRow {
  id: string
  title: string | null
  type: string | null
  status: string | null
  begin: string | null
  end: string | null
  scope: 'shop' | 'products'
  products: number
  verdict: PromoVerdict
  reason: PromoReason | null
  overlaps: number
  reliable: boolean
  days?: number
  units_before?: number
  units_during?: number
  lift?: number | null
  baseline_lift?: number | null
  net_lift?: number | null
  control_clipped?: boolean
  profit_before?: number
  profit_during?: number
  profit_expected?: number
  incremental_profit?: number
  discount_given?: number
  discount_rate?: number | null
  unit_profit_before?: number | null
  unit_profit_during?: number | null
}

export interface CouponRow {
  id: string
  title: string | null
  status: string | null
  discount_type: string | null
  percent: number | null
  amount: number | null
  min_spend: number | null
  scope: string | null
  segment: string | null
  claimed: number
  redeemed: number
  redemption_rate: number | null
  est_cost: number | null
  flag: CouponFlag | null
}

export interface PromoEffectResponse {
  summary: {
    promotions: number
    judged: number
    paid_off: number
    gave_away: number
    reliable: number
    incremental_profit: number
    given_away_total: number
    coupons: number
    coupon_flagged: number
    coupon_redeemed: number
    coupon_est_cost: number
    window_days: number
    min_units: number
  }
  by_type: {
    type: string
    promotions: number
    judged: number
    reliable: number
    incremental_profit: number
    paid_off: number
    gave_away: number
    neutral: number
    insufficient: number
  }[]
  promotions: PromoRow[]
  coupons: CouponRow[]
  by_month: { month: string; gross: number; discount: number; rate: number | null; units: number }[]
}

export const promoEffect = {
  report: () => authFetch('/api/promo-effect').then((r) => parse<PromoEffectResponse>(r)),
}
