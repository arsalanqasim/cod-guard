export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export type Role = 'owner' | 'ops' | 'packer'
export type Membership = { tenant_id: string; name: string; role: Role }
export type Session = { merchant: Membership; memberships: Membership[] }

export type Order = {
  order_id: string
  source_order_id?: string | null
  customer_name?: string
  product: string
  city: string
  items_count?: number
  amount_pkr?: number | null
  data_source: string
  phone?: string
  decision: 'SHIP' | 'VERIFY_FIRST' | 'HOLD' | 'HOLD_CANCEL'
  decision_why?: string
  decision_revision?: number | null
  storefront_conflict?: boolean
  needs_review?: boolean
  verified?: boolean
  queue_status: 'open' | 'closed_cancelled' | 'out_of_cod_scope' | 'closed_at_source'
  outcome?: 'delivered' | 'returned' | 'refused' | null
  reasons?: string[]
  rule_score?: number
  ml_probability?: number | null
  coverage?: { available: number; total: number; missing: string[]; status: 'scored' | 'missing_inputs' | 'model_unavailable' }
  phone_velocity_24h?: number | null
  customer_past_delivered?: number | null
  customer_past_refusals?: number | null
  next_action?: { action: string; title: string; reason: string; next_step: string }
  messages?: { text: string | null; source: string; intent: string; at: string; decision_revision: number
    review_topics?: { kind: string; guidance: string }[] }[]
}

export type ImportReceipt = { imported: number; errors: { row: number; error: string }[] }
export type VoiceJob = {
  job_id: string
  status: 'queued' | 'running' | 'done' | 'failed'
  error?: string
  result?: { text: string; intent: string; warning?: string }
}

export type ProfitAction = {
  action: string
  label: string
  expected_contribution_paisa: number
  intervention_cost_paisa: number
  note: string
}

export type AddressDetail = {
  city?: string | null
  area?: string | null
  sector?: string | null
  phase?: string | null
  block?: string | null
  house?: string | null
  street?: string | null
  landmark?: string | null
  has_map_pin?: boolean
  completeness: string
  issues: string[]
  missing_fields: string[]
  recommended_action: string
}

export type ProfitAdvice = {
  order_id: string
  evidence_basis: 'learned_model' | 'heuristic_prior'
  failure_probability: number
  recommended_action: string
  sample_size: number
  actions: ProfitAction[]
  address_detail?: AddressDetail | null
  cohort?: Record<string, number | null> | null
}

export type CourierStat = {
  city: string
  courier: string
  shipments: number
  delivered: number
  returned: number
  refused: number
  delivery_rate: number
  wilson_low: number
  wilson_high: number
  avg_billed_freight_paisa: number | null
  expected_contribution_paisa: number | null
  low_sample: boolean
}

export async function request<T>(path: string, init?: RequestInit) {
  const response = await fetch(`/api${path}`, { ...init, credentials: 'same-origin', cache: 'no-store' })
  if (!response.ok) {
    const problem = await response.json().catch(() => null)
    const detail = typeof problem?.detail === 'string'
      ? problem.detail
      : response.status === 422 ? 'Check the values and try again.' : 'The service is temporarily unavailable.'
    throw new ApiError(response.status, detail)
  }
  const data = (response.status === 204 ? null : await response.json()) as T
  return { data, response }
}

export function json(method: string, body: object): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export function fileUpload(file: File): FormData {
  const data = new FormData()
  data.set('file', file)
  return data
}
