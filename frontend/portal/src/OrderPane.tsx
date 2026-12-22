import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, AudioLines, Box, Clock3 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { fileUpload, json, request, type Membership, type Order, type ProfitAdvice, type VoiceJob } from './api'
import { Decision, Failure, money, sourceName } from './shared'
import { BuyerContact, ShipmentTools } from './OrderTools'
import { BuyerDesk } from './Buyer'

const localTime = new Intl.DateTimeFormat('en-PK', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Karachi' })
const decisionLabels = { SHIP: 'Ship', VERIFY_FIRST: 'Verify first', HOLD: 'Hold', HOLD_CANCEL: 'Hold / cancel' }
const sourceStatuses = {
  open: 'Open at store',
  closed_cancelled: 'Cancelled at store',
  closed_at_source: 'Closed at store',
  out_of_cod_scope: 'No longer eligible for COD',
}

export function OrderPane({ summary, merchant }: { summary: Order; merchant: Membership }) {
  const path = `/orders/${encodeURIComponent(summary.order_id)}`
  const detailKey = ['merchant-data', merchant.tenant_id, 'detail', summary.order_id]
  const order = useQuery({
    queryKey: detailKey,
    queryFn: async ({ signal }) => (await request<Order>(path, { signal })).data,
    refetchInterval: 10_000,
  })
  const data = order.data ?? summary
  const packer = merchant.role === 'packer'
  const available = order.isSuccess && !order.isError && !packer && data.queue_status === 'open'
    && !data.storefront_conflict && !data.outcome
  const queryClient = useQueryClient()

  async function refresh() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: detailKey }),
      queryClient.invalidateQueries({ queryKey: ['merchant-data', merchant.tenant_id, 'orders'] }),
    ])
  }

  return <article className="order-sheet">
    <header className="order-header">
      <div><p className="order-id">{data.source_order_id ?? data.order_id}</p>
        <h2>{data.customer_name ?? data.product}</h2></div>
      <Decision order={data} />
    </header>
    <dl className="order-facts">
      <div><dt>Destination</dt><dd>{data.city || 'Unspecified'}</dd></div>
      {!packer && <div><dt>COD amount</dt><dd>{money(data.amount_pkr)}</dd></div>}
      <div><dt>Source</dt><dd>{sourceName(data.data_source)}</dd></div>
      {data.phone && <div><dt>Buyer phone</dt><dd>{data.phone}</dd></div>}
    </dl>
    <div className="parcel"><Box size={18} aria-hidden="true" /><span>{data.product}</span>
      {data.items_count != null && <span className="parcel-quantity">Qty {data.items_count}</span>}</div>
    {order.error && <Failure error={order.error} retry={() => void order.refetch()} />}
    {order.isPending && <p className="loading-detail" role="status">Loading order history…</p>}
    {order.isSuccess && !packer && <>
      {data.storefront_conflict && <section className="conflict-sheet" aria-label="Storefront conflict">
        <h3><AlertTriangle size={18} aria-hidden="true" /> Store and saved decision differ</h3>
        <dl className="conflict-status">
          <div><dt>Current source state</dt><dd>{sourceStatuses[data.queue_status]}</dd></div>
          <div><dt>Saved decision</dt><dd>{decisionLabels[data.decision]}</dd></div>
        </dl>
        <p>Check the order in its source store before sending it to packing.</p>
      </section>}
      {!data.storefront_conflict && <section className="detail-section action-section">
        <h3>{data.next_action?.title ?? 'Dispatch decision'}</h3>
        <p>{data.next_action?.next_step ?? data.decision_why}</p>
        {available && data.next_action?.action === 'fix_address' &&
          <AddressReview path={path} city={data.city} onChange={refresh} />}
        <RiskEvidence order={data} />
        <ProfitComparison orderId={data.order_id} tenant={merchant.tenant_id} />
      </section>}
      <section className="detail-section">
        <h3><Clock3 size={17} aria-hidden="true" /> Buyer evidence</h3>
        {data.messages?.length ? <ul className="messages">{data.messages.map((message, index) =>
          <li key={`${message.decision_revision}-${index}`}>
            <p dir="auto">{message.text ?? 'Reply expired'}</p>
            {message.review_topics?.map(topic =>
              <p key={topic.kind} className="text-sm text-[var(--review)]">{topic.guidance}</p>)}
            <span>{message.source} {message.at ? <time dateTime={message.at}>{localTime.format(new Date(message.at))}</time> : null}</span>
          </li>)}</ul> : <p className="muted">No buyer replies recorded.</p>}
      </section>
      {available && !data.verified && <BuyerContact path={path} tenant={merchant.tenant_id} />}
      {available && <ReviewActions path={path} order={data} tenant={merchant.tenant_id} onChange={refresh} />}
      <ShipmentTools path={path} tenant={merchant.tenant_id} outcome={data.outcome} city={data.city} />
      <BuyerDesk key={data.order_id} order={data} />
    </>}
  </article>
}

function AddressReview({ path, city, onChange }: { path: string; city: string; onChange: () => Promise<void> }) {
  const [address, setAddress] = useState('')
  const [saved, setSaved] = useState(false)
  const review = useMutation({
    mutationFn: () => request(`${path}/dispatch-address`, json('PUT', { address: address.trim(), saved_at_source: saved })),
    onSuccess: async () => { setAddress(''); setSaved(false); await onChange() },
  })
  return <details>
    <summary>Check a corrected address</summary>
    <form className="mt-2 grid gap-2" onSubmit={event => { event.preventDefault(); if (saved) review.mutate() }}>
      <label>Address in {city || 'the source store'}
        <Input value={address} dir="auto" autoComplete="off" maxLength={500} required
          onChange={event => { setAddress(event.target.value); setSaved(false) }} />
      </label>
      <label><input type="checkbox" checked={saved} required onChange={event => setSaved(event.target.checked)} />
        {' '}I saved this address in the source store.</label>
      <p className="text-sm text-muted-foreground">This checks the address only. The dispatch decision stays unchanged.</p>
      <Button variant="outline" size="sm" disabled={!saved || !address.trim() || review.isPending}>Check address</Button>
      {review.error && <Failure error={review.error} />}
    </form>
  </details>
}

function RiskEvidence({ order }: { order: Order }) {
  const { coverage, ml_probability: probability } = order
  if (!coverage && !order.reasons?.length) return null
  return <details><summary>Risk signals</summary>
    {coverage && <>
      <p className="mt-2 font-semibold">Rules {order.rule_score} / 100 points</p>
      <p>{probability != null
        ? `Model estimate ${(probability * 100).toFixed(1)}% risk of non-collection`
        : coverage.status === 'missing_inputs' ? 'Model skipped due to incomplete inputs.' : 'Model unavailable.'}</p>
      <p className="text-sm text-muted-foreground">{coverage.available} of {coverage.total} inputs available.
        {coverage.missing.length > 0 && ' Missing ' + coverage.missing.map(name =>
          name === 'phone_fraud_history' ? 'independent phone history' : name.replaceAll('_', ' ')).join(', ') + '.'}</p>
      {order.phone_velocity_24h != null && <p className="mt-2">Same phone in the last 24 hours, including this order
        <b> {order.phone_velocity_24h}</b></p>}
      {order.customer_past_delivered != null && <p className="text-sm text-muted-foreground">
        Earlier deliveries {order.customer_past_delivered} · Earlier refusals {order.customer_past_refusals ?? 'unknown'}
      </p>}
    </>}
    <ul>{order.reasons?.filter(reason => !coverage || !reason.startsWith('Missing risk features:'))
      .map(reason => <li key={reason}>{reason}</li>)}</ul>
  </details>
}

function ProfitComparison({ orderId, tenant }: { orderId: string; tenant: string }) {
  const [open, setOpen] = useState(false)
  const advice = useQuery({
    queryKey: ['merchant-data', tenant, 'profit-advice', orderId],
    enabled: open,
    retry: false,
    queryFn: async ({ signal }) => (await request<ProfitAdvice>(
      `/merchant/orders/${encodeURIComponent(orderId)}/profit-advice`, { signal },
    )).data,
  })
  const data = advice.data
  const detail = data?.address_detail
  const addressParts = detail ? [
    detail.house && `House ${detail.house}`,
    detail.street && `St ${detail.street}`,
    detail.block && `Block ${detail.block}`,
    detail.sector && `Sector ${detail.sector}`,
    detail.phase && `Phase ${detail.phase}`,
    detail.area,
    detail.city,
    detail.landmark && `Near ${detail.landmark}`,
  ].filter(Boolean) : []

  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Profit-aware action comparison</summary>
    {open && advice.isPending && <p className="muted mt-2" role="status">Loading action comparison…</p>}
    {open && advice.error && <p className="muted mt-2" role="status">
      Profit-aware advice is unavailable for this order (cost profile or endpoint data missing).
    </p>}
    {data && <div className="mt-2 grid gap-2">
      <div className="text-sm">
        <p><strong>Evidence basis:</strong>{' '}
          {data.evidence_basis === 'learned_model'
            ? 'Learned model'
            : 'Heuristic prior (no learned model active)'}</p>
        <p className="muted">Failure probability {(data.failure_probability * 100).toFixed(1)}% · Sample size {data.sample_size}</p>
      </div>
      {data.actions.length > 0 && <div className="overflow-x-auto">
        <table className="orders text-sm">
          <thead><tr><th>Action</th><th className="amount">Expected contribution</th><th className="amount">Cost</th></tr></thead>
          <tbody>{data.actions.map((item) => {
            const recommended = item.action === data.recommended_action
            return <tr key={item.action} className={recommended ? 'selected' : undefined}>
              <td>
                <strong>{item.label}</strong>
                {recommended && <> <span className="decision decision-ready">Recommended</span></>}
                {item.note && <span className="row-subtitle">{item.note}</span>}
              </td>
              <td className="amount">{money(item.expected_contribution_paisa / 100)}</td>
              <td className="amount">{money(item.intervention_cost_paisa / 100)}</td>
            </tr>
          })}</tbody>
        </table>
      </div>}
      {detail && <div className="text-sm">
        <p><strong>Address detail:</strong> {detail.completeness}
          {detail.has_map_pin != null && ` · ${detail.has_map_pin ? 'Map pin present' : 'No map pin'}`}</p>
        {addressParts.length > 0 && <p className="muted">{addressParts.join(', ')}</p>}
        {detail.missing_fields.length > 0 && <p className="muted">Missing: {detail.missing_fields.join(', ')}</p>}
        {detail.issues.length > 0 && <p className="muted">Issues: {detail.issues.join(', ')}</p>}
      </div>}
    </div>}
  </details>
}

function ReviewActions({ path, order, tenant, onChange }: {
  path: string; order: Order; tenant: string; onChange: () => Promise<void>
}) {
  const [reply, setReply] = useState('')
  const [audioFile, setAudioFile] = useState<File | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [outcome, setOutcome] = useState('')

  useEffect(() => {
    if (!audioFile) return
    const url = URL.createObjectURL(audioFile)
    setAudioUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [audioFile])

  const verify = useMutation({
    mutationFn: () => request(`${path}/verify`, json('POST', { text: reply.trim() })),
    onSuccess: async () => { setReply(''); await onChange() },
  })
  const upload = useMutation({
    mutationFn: async (file: File) => (await request<VoiceJob>(`${path}/voice`, { method: 'POST', body: fileUpload(file) })).data,
    onSuccess: (job) => setJobId(job.job_id),
  })
  const status = useQuery({
    queryKey: ['merchant-data', tenant, 'voice', jobId],
    queryFn: async ({ signal }) => (await request<VoiceJob>(`${path}/voice/${jobId}`, { signal })).data,
    enabled: !!jobId,
    refetchInterval: ({ state }) => state.data?.status === 'done' || state.data?.status === 'failed' ? false : 1500,
  })
  const saveOutcome = useMutation({
    mutationFn: () => request(`${path}/outcome`, json('POST', { outcome })),
    onSuccess: onChange,
  })
  const processing = jobId && (!status.data || status.data.status === 'queued' || status.data.status === 'running')

  function submitReply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    verify.mutate()
  }

  return <>
    <details className="detail-section voice-section">
      <summary><AudioLines size={18} aria-hidden="true" /> Review a voice note</summary>
      <div className="form-stack">
        <label htmlFor="audio-file">Audio file</label>
        <Input id="audio-file" type="file" accept=".ogg,.mp3,.wav,.m4a,.webm" disabled={!!processing || upload.isPending}
          onChange={(event) => {
            setAudioUrl(null); setAudioFile(event.target.files?.[0] ?? null); setJobId(null); upload.reset()
          }} />
        {audioUrl && <audio src={audioUrl} controls preload="metadata" />}
        <Button variant="outline" size="sm" disabled={!audioFile || !!processing || upload.isPending}
          onClick={() => { if (audioFile) upload.mutate(audioFile) }}>Transcribe voice note</Button>
        {upload.error && <Failure error={upload.error} />}
        {processing && !status.error && <span role="status" className="muted">Transcribing audio…</span>}
        {status.error && <Failure error={status.error} retry={() => void status.refetch()} />}
        {status.data?.error && <p className="notice notice-error" role="alert">{status.data.error}</p>}
        {status.data?.result && <div className="transcript">
          <strong>Draft transcript</strong>
          <p dir="auto">{status.data.result.text}</p>
          {status.data.result.warning && <p>{status.data.result.warning}</p>}
          <Button variant="outline" size="sm" onClick={() => setReply(status.data?.result?.text ?? '')}>Use in buyer reply</Button>
        </div>}
      </div>
    </details>
    <form className="detail-section form-stack" onSubmit={submitReply}>
      <label htmlFor="buyer-reply">Record buyer reply</label>
      <textarea id="buyer-reply" dir="auto" rows={2} maxLength={2000} value={reply}
        placeholder="Type the buyer’s reply" onChange={(event) => { setReply(event.target.value); verify.reset() }} />
      {verify.error && <Failure error={verify.error} />}
      {verify.isSuccess && <p className="notice" role="status">Buyer reply saved.</p>}
      <Button type="submit" disabled={!reply.trim() || verify.isPending}>{verify.isPending ? 'Saving…' : 'Save buyer reply'}</Button>
    </form>
    {order.decision === 'SHIP' && order.decision_revision != null && !order.needs_review && <form className="detail-section form-stack"
      onSubmit={(event) => { event.preventDefault(); saveOutcome.mutate() }}>
      <label htmlFor="shipment-outcome">Shipment outcome</label>
      <select id="shipment-outcome" value={outcome} onChange={(event) => setOutcome(event.target.value)}>
        <option value="">Select a final outcome</option><option value="delivered">Delivered</option>
        <option value="returned">Returned</option><option value="refused">Refused</option>
      </select>
      {saveOutcome.error && <Failure error={saveOutcome.error} />}
      <Button variant="outline" disabled={!outcome || saveOutcome.isPending}>Record outcome</Button>
    </form>}
  </>
}
