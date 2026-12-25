import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { json, request, type CourierStat } from './api'
import { Failure, money } from './shared'

type VerificationEvent = { action: string; reference: string | null; at: string; actor: string }
type Channel = {
  channel: 'whatsapp' | 'calls'; opted_in: boolean
  consent_source?: string | null; consent_at?: string | null
  attempt: {
    id: string; status: string
    delivery_status?: string | null; provider_id?: string | null
    provider_error?: string | null; created_at?: string | null
  } | null
  events?: VerificationEvent[]
}
type Verification = { channels: Channel[]; live_enabled: boolean; mode?: 'live' | 'simulated' }
const reasons = { unavailable: 'Buyer unavailable', address: 'Address incomplete', carrier: 'Courier issue',
  damaged: 'Damaged parcel', disputed: 'Disputed attempt', other: 'Other or unknown' }
const failureCategories = {
  buyer_refused: 'Buyer refused',
  incorrect_address: 'Incorrect address',
  customer_unavailable: 'Customer unavailable',
  courier_no_attempt: 'Courier no attempt',
  duplicate_order: 'Duplicate order',
  product_mismatch: 'Product mismatch',
  damaged_product: 'Damaged product',
  seller_cancelled: 'Seller cancelled',
  unknown_failure: 'Unknown failure',
}
const stages = { review: 'Review needed', approved: 'Approved by staff', relayed: 'Relayed to carrier', closed: 'Review closed' }
type Recovery = {
  revision: number
  action: keyof typeof stages
  reason: keyof typeof reasons
  failure_category?: keyof typeof failureCategories
}
type CourierBenchmarksResponse = CourierStat[] | { couriers?: CourierStat[]; stats?: CourierStat[]; items?: CourierStat[] }
type Shipment = { courier: string; tracking: string; order_day: string | null; terminal: string | null; evidence_reference: string | null }

const statusLabels: Record<string, string> = {
  queued: 'Queued', accepted: 'Sent to provider', submitting: 'Submitting', unconfirmed: 'Provider acceptance unconfirmed',
  waiting_review: 'Needs staff review', confirmed: 'Buyer confirmed', denied: 'Buyer declined', cancelled: 'Cancelled',
  expired: 'Reply window expired', sent: 'Sent', delivered: 'Delivered', read: 'Read', failed: 'Failed',
}
const eventLabels: Record<string, string> = {
  contact_queued: 'Queued', contact_accepted: 'Accepted by provider', contact_failed: 'Send failed',
  contact_resent: 'Resend requested', whatsapp_sent: 'WhatsApp sent', whatsapp_delivered: 'WhatsApp delivered',
  whatsapp_read: 'WhatsApp read', whatsapp_failed: 'WhatsApp delivery failed',
  whatsapp_inbound_received: 'Inbound WhatsApp message', auto_qa_replied: 'Auto Q&A reply sent',
  auto_qa_blocked: 'Auto Q&A held (approval required)', auto_qa_failed: 'Auto Q&A send failed',
  whatsapp_ack_sent: 'Decision ack sent', whatsapp_ack_delivered: 'Decision ack delivered',
  whatsapp_ack_read: 'Decision ack read', whatsapp_ack_failed: 'Decision ack failed',
  whatsapp_ack_blocked: 'Decision ack blocked',
  contact_opt_in: 'Buyer opted in', contact_opt_out: 'Buyer opted out',
}

export function BuyerContact({ path, tenant }: { path: string; tenant: string }) {
  const client = useQueryClient()
  const key = ['merchant-data', tenant, 'buyer-contact', path]
  const query = useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => (await request<Verification>(`/merchant${path}/verification`, { signal })).data,
    refetchInterval: 6_000,
  })
  const invalidate = () => client.invalidateQueries({ queryKey: key })
  if (query.error) return <div className="detail-section"><Failure error={query.error} retry={() => void query.refetch()} /></div>
  if (!query.data?.channels.length) return null
  const isLive = query.data.live_enabled
  return <section className="detail-section">
    <div className="connection-row">
      <h3>Contact buyer</h3>
      <span className={`decision ${isLive ? 'decision-ready' : 'decision-neutral'}`}>
        {isLive ? 'Live' : 'Simulated'}
      </span>
    </div>
    {!isLive && <p className="muted">Live buyer contact is disabled for this deployment.</p>}
    {query.data.channels.map((channel) =>
      <ContactChannel key={channel.channel} path={path} config={channel} live={isLive} onChange={invalidate} />)}
  </section>
}

function ContactChannel({ path, config, live, onChange }: {
  path: string; config: Channel; live: boolean; onChange: () => Promise<void>
}) {
  const [evidence, setEvidence] = useState('')
  const consent = useMutation({
    mutationFn: (opted_in: boolean) => request(`/merchant${path}/contact-consent/${config.channel}`,
      json('PUT', { opted_in, evidence_reference: evidence.trim() })),
    onSuccess: async () => { setEvidence(''); await onChange() },
  })
  const send = useMutation({
    mutationFn: (resend: boolean) => request(`/merchant${path}/verification/${config.channel}${resend ? '?resend=true' : ''}`, { method: 'POST' }),
    onSuccess: onChange,
  })
  const label = config.channel === 'whatsapp' ? 'WhatsApp' : 'Urdu confirmation call'
  const action = config.channel === 'whatsapp' ? 'Send WhatsApp confirmation' : 'Trigger confirmation call'
  const resendAction = config.channel === 'whatsapp' ? 'Resend WhatsApp confirmation' : 'Retry confirmation call'
  const attempt = config.attempt
  const busy = attempt && ['queued', 'submitting'].includes(attempt.status)
  const canResend = attempt && ['unconfirmed', 'failed', 'expired', 'cancelled', 'waiting_review', 'accepted'].includes(attempt.status)
  const badgeKey = attempt
    ? (['confirmed', 'denied'].includes(attempt.status) ? attempt.status : (attempt.delivery_status || attempt.status))
    : null
  const badgeTone = badgeKey === 'confirmed' || badgeKey === 'delivered' || badgeKey === 'read'
    ? 'decision-ready'
    : badgeKey === 'failed' || badgeKey === 'unconfirmed' || badgeKey === 'denied'
      ? 'decision-conflict'
      : 'decision-neutral'
  return <div className="contact-channel">
    <div className="connection-row">
      <span>
        <strong>{label}</strong>
        <small>{config.opted_in ? `Opted in${config.consent_source ? ` · ${config.consent_source}` : ''}` : 'Opt-in required'}</small>
      </span>
      {badgeKey && <span className={`decision ${badgeTone}`}>{statusLabels[badgeKey] ?? badgeKey}</span>}
    </div>
    {attempt?.provider_id && <p className="muted text-xs">Ref: {attempt.provider_id.slice(0, 32)}{attempt.provider_id.length > 32 ? '…' : ''}</p>}
    {attempt?.provider_error && <p className="notice notice-error text-sm" role="alert">{attempt.provider_error}</p>}
    <div className="desk-actions">
      {!attempt && <Button size="sm" variant="outline" disabled={!live || !config.opted_in || !!busy || send.isPending}
        onClick={() => send.mutate(false)}>{send.isPending ? 'Queuing…' : action}</Button>}
      {canResend && <Button size="sm" variant="outline" disabled={!live || !config.opted_in || send.isPending}
        onClick={() => send.mutate(true)}>{send.isPending ? 'Queuing…' : resendAction}</Button>}
    </div>
    {send.error && <Failure error={send.error} />}
    {!!config.events?.length && <details className="contact-consent">
      <summary>Delivery log ({config.events.length})</summary>
      <ul className="text-xs grid gap-1 mt-1">
        {config.events.map((ev, idx) => <li key={`${ev.action}-${ev.at}-${idx}`}>
          <strong>{eventLabels[ev.action] ?? ev.action}</strong>
          {ev.reference ? ` · ${ev.reference}` : ''}
          {' '}<span className="muted">{ev.at.slice(0, 19).replace('T', ' ')}</span>
        </li>)}
      </ul>
    </details>}
    <details className="contact-consent"><summary>{config.opted_in ? 'Record withdrawal' : 'Record buyer opt-in'}</summary>
      <form className="form-stack" onSubmit={(event) => { event.preventDefault(); consent.mutate(!config.opted_in) }}>
        <label htmlFor={`evidence-${config.channel}`}>Evidence reference</label>
        <Input id={`evidence-${config.channel}`} placeholder="Consent record ID" value={evidence}
          pattern="[A-Za-z0-9][A-Za-z0-9_.:\-]{2,95}" onChange={(event) => setEvidence(event.target.value)} required />
        {consent.error && <Failure error={consent.error} />}
        <Button variant="outline" size="sm" type="submit" disabled={!evidence.trim() || consent.isPending}>
          {config.opted_in ? 'Withdraw opt-in' : 'Save opt-in'}
        </Button>
      </form>
    </details>
  </div>
}

export function ShipmentTools({ path, tenant, outcome, city }: {
  path: string; tenant: string; outcome?: string | null; city?: string
}) {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const key = ['merchant-data', tenant, 'shipment', path]
  const query = useQuery({
    queryKey: key, enabled: open,
    queryFn: async ({ signal }) => (await request<{ shipment: Shipment | null; recovery?: Recovery }>(`/merchant${path}/shipment`, { signal })).data,
    refetchInterval: open ? 8_000 : false,
  })
  const shipment = query.data?.shipment
  const step = query.data?.recovery
  const record = useMutation({
    mutationFn: ({ action, reason = step?.reason, failureCategory }: {
      action: keyof typeof stages; reason?: string; failureCategory?: string
    }) => {
      const payload: { action: string; reason?: string; revision: number; failure_category?: string } = {
        action, reason, revision: step?.revision ?? 0,
      }
      if (failureCategory) payload.failure_category = failureCategory
      return request(`/merchant${path}/recovery`, json('POST', payload))
    },
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
  const save = useMutation({
    mutationFn: (data: FormData) => request(`/merchant${path}/shipment`, json('PUT', {
      courier: data.get('courier'), tracking: String(data.get('tracking')).trim(), order_day: data.get('order_day') || null,
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  })
  const confirm = useMutation({
    mutationFn: (data: FormData) => request(`/merchant${path}/refusal-evidence`, json('PUT', {
      confirmed: !shipment?.evidence_reference, reference: String(data.get('reference')).trim(),
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  })
  function submit(event: FormEvent<HTMLFormElement>, run: (data: FormData) => void) {
    event.preventDefault()
    run(new FormData(event.currentTarget))
  }
  return <details className="detail-section" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Courier tracking</summary>
    {query.error && <Failure error={query.error} retry={() => void query.refetch()} />}
    {open && query.isPending && <p className="muted">Loading shipment…</p>}
    {shipment && <dl className="conflict-status"><div><dt>Courier</dt><dd>{shipment.courier}</dd></div>
      <div><dt>Tracking number</dt><dd>{shipment.tracking}</dd></div>
      {shipment.terminal && <div><dt>Courier outcome</dt><dd>{shipment.terminal}</dd></div>}</dl>}
    {step && <p>Attempt · {reasons[step.reason]}
      {step.failure_category ? ` · ${failureCategories[step.failure_category] ?? step.failure_category}` : ''}
      {' '}· {stages[step.action]}</p>}
    {shipment && !shipment.terminal && !outcome && <details>
      <summary>Failed delivery review</summary>
      {(!step || step.action === 'closed' || step.action === 'relayed') &&
        <form className="desk-actions" onSubmit={e => submit(e, form => record.mutate({
          action: 'review',
          reason: String(form.get('reason')),
          failureCategory: String(form.get('failure_category') ?? '') || undefined,
        }))}>
          <select aria-label="Attempt reason" name="reason">{Object.entries(reasons).map(([reason, label]) =>
            <option key={reason} value={reason}>{label}</option>)}</select>
          <select aria-label="Failure category" name="failure_category" defaultValue="">
            <option value="">Category: auto from reason</option>
            {Object.entries(failureCategories).map(([category, label]) =>
              <option key={category} value={category}>{label}</option>)}
          </select>
          <Button size="sm" disabled={record.isPending}>Log failed attempt</Button>
        </form>}
      {step && step.action !== 'closed' && <>
        <p>Check the buyer’s instructions first. Contact the courier separately. These controls only update your records.</p>
        <div className="desk-actions">
          {step.action === 'review' && <Button size="sm" disabled={record.isPending} onClick={() => record.mutate({ action: 'approved' })}>Approve reattempt</Button>}
          {step.action === 'approved' && <Button size="sm" disabled={record.isPending} onClick={() => record.mutate({ action: 'relayed' })}>Mark relayed to courier</Button>}
          <Button variant="outline" size="sm" disabled={record.isPending} onClick={() => record.mutate({ action: 'closed' })}>Close review</Button>
        </div>
      </>}
      {record.error && <Failure error={record.error} />}
    </details>}
    {query.isSuccess && (!shipment || !shipment.order_day) &&
      <form className="form-stack order-tool-form" onSubmit={(event) => submit(event, save.mutate)}>
        <label htmlFor="courier">Courier</label>
        <select name="courier" id="courier" defaultValue={shipment?.courier ?? 'tcs'}>
          <option value="tcs">TCS</option><option value="postex">PostEx</option>
          <option value="leopards">Leopards</option><option value="trax">Trax</option><option value="other">Other</option>
        </select>
        <label htmlFor="tracking">Tracking number</label>
        <Input name="tracking" id="tracking" defaultValue={shipment?.tracking} minLength={3} maxLength={48} required />
        <label htmlFor="order-day">Order date <span className="muted">(for training data)</span></label>
        <Input name="order_day" id="order-day" type="date" />
        {save.error && <Failure error={save.error} />}
        <Button size="sm" variant="outline" type="submit" disabled={save.isPending}>{shipment ? 'Save order date' : 'Link shipment'}</Button>
      </form>}
    {shipment && (outcome === 'refused' || shipment.terminal === 'refused') &&
      <form className="form-stack order-tool-form" onSubmit={(event) => submit(event, confirm.mutate)}>
        <label htmlFor="refusal-proof">{shipment.evidence_reference ? 'Withdrawal reference' : 'Independent refusal evidence reference'}</label>
        <Input name="reference" id="refusal-proof" required minLength={3} maxLength={96} />
        {confirm.error && <Failure error={confirm.error} />}
        <Button size="sm" variant="outline" type="submit" disabled={confirm.isPending}>
          {shipment.evidence_reference ? 'Withdraw evidence' : 'Confirm refusal evidence'}
        </Button>
      </form>}
    <CourierBenchmarks tenant={tenant} city={city} />
  </details>
}

function CourierBenchmarks({ tenant, city }: { tenant: string; city?: string }) {
  const [open, setOpen] = useState(false)
  const trimmedCity = city?.trim() ?? ''
  const queryPath = trimmedCity
    ? `/merchant/intelligence/couriers?city=${encodeURIComponent(trimmedCity)}`
    : '/merchant/intelligence/couriers'
  const query = useQuery({
    queryKey: ['merchant-data', tenant, 'courier-benchmarks', trimmedCity],
    enabled: open,
    retry: false,
    queryFn: async ({ signal }) => {
      const payload = (await request<CourierBenchmarksResponse>(queryPath, { signal })).data
      return Array.isArray(payload) ? payload : (payload.couriers ?? payload.stats ?? payload.items ?? [])
    },
  })
  const rows = query.data ?? []

  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Courier benchmarks{trimmedCity ? ` (${trimmedCity})` : ''}</summary>
    {open && query.isPending && <p className="muted mt-2" role="status">Loading courier benchmarks…</p>}
    {open && query.error && <p className="muted mt-2" role="status">Courier benchmarks unavailable.</p>}
    {open && query.isSuccess && rows.length === 0 && (
      <p className="muted mt-2">No historical courier benchmarks recorded yet.</p>
    )}
    {rows.length > 0 && <div className="mt-2 overflow-x-auto">
      <table className="orders text-sm">
        <thead><tr>
          <th>Courier</th>
          <th className="amount">Delivery rate</th>
          <th className="amount">Wilson 95%</th>
          <th className="amount">Avg freight</th>
          <th className="amount">Samples</th>
        </tr></thead>
        <tbody>{rows.map((row) => {
          const lowSample = row.low_sample || row.shipments < 20
          return <tr key={`${row.city}-${row.courier}`}>
            <td>
              <strong>{row.courier.toUpperCase()}</strong>
              <span className="row-subtitle">{row.city}{lowSample ? ' · Low sample (<20)' : ''}</span>
            </td>
            <td className="amount">{(row.delivery_rate * 100).toFixed(1)}%</td>
            <td className="amount">{(row.wilson_low * 100).toFixed(0)}–{(row.wilson_high * 100).toFixed(0)}%</td>
            <td className="amount">{row.avg_billed_freight_paisa != null ? money(row.avg_billed_freight_paisa / 100) : '—'}</td>
            <td className="amount">{row.shipments}</td>
          </tr>
        })}</tbody>
      </table>
    </div>}
  </details>
}
