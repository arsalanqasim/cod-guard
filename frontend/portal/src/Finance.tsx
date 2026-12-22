import { useEffect, useState, type FormEvent } from 'react'
import { Calculator, Download, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { fileUpload, json, request } from './api'
import './Finance.css'

const template = 'order_id,courier,tracking,outcome,gross_cod,freight,expected_freight,goods_cost,other_cost,arm\r\n'
const lossAuditTemplate = 'order_id,order_date,city,product,courier,amount_pkr,outcome,billed_freight_pkr,address_issue,confirmed_before_ship\r\n'
const number = new Intl.NumberFormat('en-PK', { maximumFractionDigits: 2 })
const rupees = (paisa: number) => 'Rs ' + number.format(paisa / 100)
const paisaToPkrInput = (paisa: number) => (paisa / 100).toFixed(2).replace(/\.00$/, '')
const pkrInputToPaisa = (value: string) => {
  const trimmed = value.trim()
  if (!/^[0-9]+(?:\.[0-9]{1,2})?$/.test(trimmed)) return null
  const num = Number(trimmed)
  if (!Number.isFinite(num)) return null
  const paisa = Math.round(num * 100)
  return paisa >= 0 && paisa <= 50_000_000 ? paisa : null
}

type Row = { row: number; order_id: string }
type Report = {
  matched: number; submitted: number; failed_freight: number; net: number
  carriers: Record<string, { shipments: number; delivered: number; freight: number; net: number }>
  exceptions: (Row & { reason: string })[]
  variances: (Row & { difference: number })[]
  per100: null | { control: number; assisted: number; difference: number }
}

function Results({ report }: { report: Report }) {
  const { matched, submitted, failed_freight, net, carriers, exceptions, variances, per100 } = report
  return <section aria-label="Statement results">
    <div className="fin-receipt">
      <h3>{matched} of {submitted} rows reconciled</h3>
      {matched > 0 && <>
        <p>Freight on refusals and returns <b>{rupees(failed_freight)}</b></p>
        <p>Contribution on matched orders <b>{rupees(net)}</b></p>
      </>}
      <small>Contribution deducts billed freight, consumed goods and other costs from gross collections.</small>
    </div>
    {!!exceptions.length && <details open>
      <summary>{exceptions.length} excluded rows to resolve</summary>
      <ul>{exceptions.map(r => <li key={r.row}>Row {r.row} · {r.order_id} — {r.reason}</li>)}</ul>
    </details>}
    {!!variances.length && <details>
      <summary>{variances.length} freight differences included at billed cost</summary>
      <ul>{variances.map(r => <li key={r.row}>Row {r.row} · {r.order_id} — billed minus expected {rupees(r.difference)}</li>)}</ul>
    </details>}
    {!!Object.keys(carriers).length && <div className="fin-scroll">
      <table><caption>Matched consignments by courier</caption>
        <thead><tr><th>Courier</th><th>Delivered</th><th>Freight</th><th>Contribution</th></tr></thead>
        <tbody>{Object.entries(carriers).map(([name, c]) => <tr key={name}>
          <th>{name}</th><td>{c.delivered} / {c.shipments}</td>
          <td>{rupees(c.freight)}</td><td>{rupees(c.net)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {per100 ? <div className="fin-receipt">
      <h3>Contribution per 100 eligible orders</h3>
      <p>Current process <b>{rupees(per100.control)}</b></p>
      <p>Assisted process <b>{rupees(per100.assisted)}</b></p>
      <p>Observed difference <b>{rupees(per100.difference)}</b></p>
      <small>Selection, timing and product mix can affect this difference. Confirm assignment and costs independently before attributing a gain.</small>
    </div> : <p className="muted">To compare trial groups, enter both original group sizes, label every row and resolve all exclusions.</p>}
  </section>
}

function Statement() {
  const [report, setReport] = useState<Report>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const file = form.get('file')
    if (!(file instanceof File)) return
    const body = fileUpload(file)
    for (const field of ['control', 'assisted']) body.set(field, String(form.get(field) || '0'))
    setError('')
    setReport(undefined)
    setPending(true)
    try {
      const { data } = await request<Report>('/merchant/finance/reconcile', { method: 'POST', body })
      setReport(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reconcile the statement.')
    } finally { setPending(false) }
  }
  return <>
    <p>Match a courier statement to this store’s shipment links and final outcomes. Uploaded rows stay out of the ledger and never change orders.</p>
    <a className="fin-download" href={'data:text/csv;charset=utf-8,' + encodeURIComponent(template)} download="statement.csv">
      <Download size={16} /> Download CSV template
    </a>
    <details><summary>How to prepare your statement</summary>
      <p>Use the COD-Guard order ID and one row per order. Omit buyer names, addresses and phone numbers. Outcomes are delivered, refused, returned, pending or cancelled. For a confirmed pre-dispatch cancellation, leave courier and tracking blank and enter zero freight.</p>
      <p>Use PKR before freight deductions for gross COD. Enter zero explicitly for known zero costs. Include consumed goods, packaging, messages and allocated fees once. Expected freight is optional. Blank settlements and missing costs remain unresolved.</p>
      <p>For a trial, include every eligible order. Use control for the current process and assisted for the new process in the arm column. Otherwise leave arm blank.</p>
    </details>
    <form onSubmit={submit} onChange={() => { setReport(undefined); setError('') }}>
      <fieldset disabled={pending}>
        <label>UTF-8 CSV, up to 5,000 rows and 1 MiB<Input type="file" accept=".csv,text/csv" name="file" required /></label>
        <div className="fin-fields">
          <label>Original control count (optional)<Input type="number" min={0} max={5000} name="control" /></label>
          <label>Original assisted count (optional)<Input type="number" min={0} max={5000} name="assisted" /></label>
        </div>
        <Button type="submit">{pending ? 'Checking…' : 'Reconcile statement'}</Button>
      </fieldset>
    </form>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    <div aria-live="polite">{report && <Results report={report} />}</div>
  </>
}

const assumptions = [
  ['Normal shipments', 1000], ['Existing returns (%)', 20], ['Share of returns prevented (%)', 10],
  ['Avoidable cost per return', 350], ['Orders contacted (%)', 25], ['Cost per contact', 5],
  ['Monthly software fee', 3000], ['Additional expenses', 0], ['Genuine sales lost', 2], ['Margin per lost sale', 1000],
] as const

function Forecast() {
  const [values, setValues] = useState(assumptions.map(([, value]) => String(value)))
  const [count, rate, effect, fee, share, costs, software, extras, lost, margin] = values.map(Number)
  const returns = count * rate / 100
  const avoided = returns * effect / 100
  const contacts = count * share / 100 * costs
  const burden = contacts + software + extras + lost * margin
  const gain = avoided * fee - burden
  const threshold = burden === 0 ? 0 : fee > 0 ? Math.ceil(burden / fee) : Infinity
  const valid = values.every((v, i) => v !== '' && +v >= 0 && +v <= maximum(i) &&
    (![0, 8].includes(i) || Number.isInteger(+v))) && count > 0 && lost <= count - returns
  function maximum(i: number) { return [1, 2, 4].includes(i) ? 100 : 10000000 }
  return <>
    <p>Monthly scenario in PKR. Replace the example assumptions with the improvement over your current process. No observed savings are implied.</p>
    <div className="fin-fields">{assumptions.map(([name], i) => <label key={name}>
      {name}<Input type="number" min={i === 0 ? 1 : 0} max={maximum(i)} step={[0, 8].includes(i) ? 1 : 'any'}
        value={values[i]} onChange={e => setValues(values.map((v, j) => j === i ? e.target.value : v))} />
    </label>)}</div>
    <div className="fin-receipt" aria-live="polite">
      {valid ? <>
        <h3>Projected monthly {gain < 0 ? 'loss' : 'gain'} · {rupees(100 * Math.abs(gain))}</h3>
        <p>{number.format(avoided)} returns avoided <b>{rupees(100 * avoided * fee)}</b></p>
        <p>Buyer contact <b>{rupees(-100 * contacts)}</b></p>
        <p>Fees and extras <b>{rupees(-100 * (software + extras))}</b></p>
        <p>Lost margin <b>{rupees(-100 * lost * margin)}</b></p>
        <small>{threshold > returns ? 'Even avoiding all expected returns falls short.' :
          'Break-even requires ' + threshold + ' avoided returns per month.'}</small>
      </> : 'Check that all fields are filled, percentages are within 0–100 and lost sales do not exceed usual deliveries.'}
    </div>
  </>
}

const interventionInputs = [
  ['Delivered margin after freight', 1000], ['Failed dispatch expense', 350],
  ['Usual delivery chance (%)', 80], ['Delivery after intervention (%)', 81],
  ['Stop before shipping (%)', 5], ['Intervention cost per order', 5],
] as const

function Intervention() {
  const [values, setValues] = useState(interventionInputs.map(([, value]) => String(value)))
  const [profit, loss, usual, delivered, stopped, cost] = values.map(Number)
  const valid = values.every((v, i) => v !== '' && +v >= 0 && +v <= limit(i)) && delivered + stopped <= 100
  function limit(i: number) { return i >= 2 && i <= 4 ? 100 : 10000000 }
  // Probabilities refer to all eligible orders, including lost sales and cancellations.
  const before = usual * profit - (100 - usual) * loss
  const after = delivered * profit - (100 - delivered - stopped) * loss - 100 * cost
  return <>
    <p>Compare immediate dispatch with a call or address check. Use percentages of all eligible orders, including genuine sales lost. Stopped orders earn zero before intervention costs.</p>
    <div className="fin-fields">{interventionInputs.map(([name], i) => <label key={name}>
      {name}<Input type="number" min={0} max={limit(i)} step="any"
        value={values[i]} onChange={e => setValues(values.map((v, j) => j === i ? e.target.value : v))} />
    </label>)}</div>
    <div className="fin-receipt" aria-live="polite">
      {valid ? <>
        <h3>Expected contribution per order</h3>
        <p>Immediate dispatch <b>{rupees(before)}</b></p>
        <p>With intervention <b>{rupees(after)}</b></p>
        <p>Projected difference <b>{rupees(after - before)}</b></p>
        <small>Illustrative assumptions only. No orders or decisions change. Verify the effect in a controlled trial.</small>
      </> : 'Use nonnegative numbers and valid percentages. Deliveries and pre-shipment stops together cannot exceed 100%.'}
    </div>
  </>
}

type LossAuditReport = {
  observed: {
    total_orders: number
    delivered: number
    returned: number
    refused: number
    cancelled: number
    pending: number
    settled_shipments: number
    return_rate_pct: number | null
    total_failed_freight_paisa: number
    confirmed_but_returned: number
    address_related_failures: number
    top_loss_cities: { city: string; shipments: number; failed: number; failed_freight_paisa: number }[]
    top_loss_products: { product: string; shipments: number; failed: number; failed_freight_paisa: number }[]
    courier_breakdown: { courier: string; shipments: number; delivered: number; failed: number; failed_freight_paisa: number }[]
    exceptions: { row: number; order_id: string; reason: string }[]
  }
  estimated_opportunity: {
    prevention_10pct_paisa: number
    prevention_15pct_paisa: number
    prevention_20pct_paisa: number
    note: string
  }
  measured_improvement: null
}

type CostProfileResponse = {
  default_margin_pct: number
  packaging_paisa: number
  outbound_freight_paisa: number
  return_freight_paisa: number
  cod_fee_bps: number
  message_cost_paisa: number
  call_cost_paisa: number
  staff_review_paisa: number
  monthly_subscription_paisa: number
  courier_rates: Record<string, { outbound_paisa: number; return_paisa: number }>
  configured: boolean
  updated_at: string | null
}

type OpsUsageResponse = {
  counts: {
    orders: number
    verification_attempts: number
    voice_jobs: number
    buyer_links: number
    buyer_cases: number
  }
  integration_jobs: {
    queued: number
    running: number
    done: number
    failed: number
  }
  estimated_direct_usage_paisa: number
  usage_breakdown: {
    verification_messages_paisa: number
    voice_jobs_paisa: number
    unit_message_cost_paisa: number
    unit_call_cost_paisa: number
    configured_profile: boolean
  }
  tiers: {
    configured_monthly_subscription_paisa: number
    illustrative: boolean
    plans: { name: string; monthly_fee_paisa: number; illustrative: boolean }[]
    note: string
  }
  evidence_basis: string
  note: string
}

function LossAuditResults({ report }: { report: LossAuditReport }) {
  const { observed, estimated_opportunity } = report
  return <section aria-label="Loss audit results">
    <div className="fin-receipt">
      <div className="fin-badge">Observed loss</div>
      <h3>{observed.total_orders} orders analyzed ({observed.settled_shipments} settled shipments)</h3>
      <p>Delivered / Returned / Refused <b>{observed.delivered} / {observed.returned} / {observed.refused}</b></p>
      <p>Cancelled / Pending <b>{observed.cancelled} / {observed.pending}</b></p>
      <p>Return &amp; refusal rate <b>{observed.return_rate_pct === null ? 'No settled shipments' : `${number.format(observed.return_rate_pct)}%`}</b></p>
      <p>Failed freight billed <b>{rupees(observed.total_failed_freight_paisa)}</b></p>
      <p>Confirmed before ship, still returned/refused <b>{observed.confirmed_but_returned}</b></p>
      <p>Failures flagged with address issues <b>{observed.address_related_failures}</b></p>
      <small>Measured improvement: not measured (null). This standalone export does not prove savings or modify orders.</small>
    </div>

    <div className="fin-receipt fin-opportunity">
      <div className="fin-badge fin-badge-muted">Estimated opportunity</div>
      <h3>Modeled gross freight opportunity</h3>
      <p>If 10% of failed freight were prevented <b>{rupees(estimated_opportunity.prevention_10pct_paisa)}</b></p>
      <p>If 15% of failed freight were prevented <b>{rupees(estimated_opportunity.prevention_15pct_paisa)}</b></p>
      <p>If 20% of failed freight were prevented <b>{rupees(estimated_opportunity.prevention_20pct_paisa)}</b></p>
      <small>{estimated_opportunity.note}</small>
    </div>

    {!!observed.exceptions.length && <details open>
      <summary>{observed.exceptions.length} excluded rows (duplicates or invalid data)</summary>
      <ul>{observed.exceptions.map((r, idx) => <li key={`${r.row}-${idx}`}>Row {r.row} · {r.order_id || '(blank ID)'} — {r.reason}</li>)}</ul>
    </details>}

    {!!observed.top_loss_cities.length && <div className="fin-scroll">
      <table><caption>Top cities by failed freight</caption>
        <thead><tr><th>City</th><th>Shipments</th><th>Failed</th><th>Failed freight</th></tr></thead>
        <tbody>{observed.top_loss_cities.map(c => <tr key={c.city}>
          <th>{c.city}</th><td>{c.shipments}</td><td>{c.failed}</td><td>{rupees(c.failed_freight_paisa)}</td>
        </tr>)}</tbody>
      </table>
    </div>}

    {!!observed.top_loss_products.length && <div className="fin-scroll">
      <table><caption>Top products by failed freight</caption>
        <thead><tr><th>Product</th><th>Shipments</th><th>Failed</th><th>Failed freight</th></tr></thead>
        <tbody>{observed.top_loss_products.map(p => <tr key={p.product}>
          <th>{p.product}</th><td>{p.shipments}</td><td>{p.failed}</td><td>{rupees(p.failed_freight_paisa)}</td>
        </tr>)}</tbody>
      </table>
    </div>}

    {!!observed.courier_breakdown.length && <div className="fin-scroll">
      <table><caption>Courier breakdown</caption>
        <thead><tr><th>Courier</th><th>Delivered</th><th>Failed</th><th>Failed freight</th></tr></thead>
        <tbody>{observed.courier_breakdown.map(c => <tr key={c.courier}>
          <th>{c.courier}</th><td>{c.delivered} / {c.shipments}</td><td>{c.failed}</td><td>{rupees(c.failed_freight_paisa)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>
}

function LossAudit() {
  const [report, setReport] = useState<LossAuditReport>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const file = form.get('file')
    if (!(file instanceof File)) return
    setError('')
    setReport(undefined)
    setPending(true)
    try {
      const { data } = await request<LossAuditReport>('/merchant/finance/loss-audit', { method: 'POST', body: fileUpload(file) })
      setReport(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not analyze the loss audit CSV.')
    } finally { setPending(false) }
  }

  return <>
    <p>Upload up to 90 days of historical orders to inspect observed return freight before running a pilot. Uploaded files are never stored.</p>
    <a className="fin-download" href={'data:text/csv;charset=utf-8,' + encodeURIComponent(lossAuditTemplate)} download="loss-audit.csv">
      <Download size={16} /> Download CSV template
    </a>
    <details><summary>Loss audit columns</summary>
      <p>Include order_id, order_date, city, product, courier, amount_pkr, outcome, billed_freight_pkr, address_issue, and confirmed_before_ship. Omit buyer names, phone numbers, and street addresses.</p>
      <p>Outcomes are delivered, returned, refused, cancelled, or pending. Flags accept 0, 1, true, false, yes, no, or blank when unknown. Duplicate order IDs are excluded completely and listed in exceptions.</p>
    </details>
    <form onSubmit={submit} onChange={() => { setReport(undefined); setError('') }}>
      <fieldset disabled={pending}>
        <label>UTF-8 CSV, up to 10,000 rows and 2 MiB<Input type="file" accept=".csv,text/csv" name="file" required /></label>
        <Button type="submit">{pending ? 'Analyzing…' : 'Run loss audit'}</Button>
      </fieldset>
    </form>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    <div aria-live="polite">{report && <LossAuditResults report={report} />}</div>
  </>
}

type CourierRateRow = { courier: string; outbound: string; returned: string }

const costFields = [
  ['packaging', 'Packaging (PKR)', 'packaging_paisa'],
  ['outbound', 'Outbound freight (PKR)', 'outbound_freight_paisa'],
  ['returnFreight', 'Return freight (PKR)', 'return_freight_paisa'],
  ['message', 'Message cost (PKR)', 'message_cost_paisa'],
  ['call', 'Voice call cost (PKR)', 'call_cost_paisa'],
  ['staff', 'Staff review cost (PKR)', 'staff_review_paisa'],
  ['subscription', 'Monthly subscription (PKR)', 'monthly_subscription_paisa'],
] as const

function CostsAndUsage({ active }: { active: boolean }) {
  const [loaded, setLoaded] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [configured, setConfigured] = useState(false)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  const [costError, setCostError] = useState('')
  const [costNotice, setCostNotice] = useState('')
  const [usageError, setUsageError] = useState('')
  const [usage, setUsage] = useState<OpsUsageResponse | null>(null)

  const [marginPct, setMarginPct] = useState('35')
  const [codFeePct, setCodFeePct] = useState('2')
  const [pkrValues, setPkrValues] = useState<Record<string, string>>({
    packaging: '50',
    outbound: '250',
    returnFreight: '100',
    message: '5',
    call: '15',
    staff: '25',
    subscription: '3000',
  })
  const [courierRows, setCourierRows] = useState<CourierRateRow[]>([])

  function hydrateProfile(profile: CostProfileResponse) {
    setConfigured(profile.configured)
    setUpdatedAt(profile.updated_at)
    setMarginPct(String(profile.default_margin_pct))
    setCodFeePct((profile.cod_fee_bps / 100).toFixed(2).replace(/\.00$/, ''))
    setPkrValues({
      packaging: paisaToPkrInput(profile.packaging_paisa),
      outbound: paisaToPkrInput(profile.outbound_freight_paisa),
      returnFreight: paisaToPkrInput(profile.return_freight_paisa),
      message: paisaToPkrInput(profile.message_cost_paisa),
      call: paisaToPkrInput(profile.call_cost_paisa),
      staff: paisaToPkrInput(profile.staff_review_paisa),
      subscription: paisaToPkrInput(profile.monthly_subscription_paisa),
    })
    setCourierRows(
      Object.entries(profile.courier_rates || {}).map(([courier, rate]) => ({
        courier,
        outbound: paisaToPkrInput(rate.outbound_paisa),
        returned: paisaToPkrInput(rate.return_paisa),
      })),
    )
  }

  async function refresh() {
    setLoading(true)
    setCostError('')
    setUsageError('')
    const [costsRes, usageRes] = await Promise.allSettled([
      request<CostProfileResponse>('/merchant/finance/costs'),
      request<OpsUsageResponse>('/merchant/ops/usage'),
    ])
    if (costsRes.status === 'fulfilled') {
      hydrateProfile(costsRes.value.data)
    } else {
      setCostError(costsRes.reason instanceof Error ? costsRes.reason.message : 'Could not load cost profile.')
    }
    if (usageRes.status === 'fulfilled') {
      setUsage(usageRes.value.data)
    } else {
      setUsageError(usageRes.reason instanceof Error ? usageRes.reason.message : 'Could not load operational usage.')
    }
    setLoaded(true)
    setLoading(false)
  }

  useEffect(() => {
    if (active && !loaded && !loading) {
      void refresh()
    }
  }, [active, loaded, loading])

  async function saveCosts(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setCostError('')
    setCostNotice('')

    const margin = Number(marginPct)
    if (marginPct.trim() === '' || !Number.isFinite(margin) || margin < 0 || margin > 95) {
      setCostError('Enter a default margin percentage between 0 and 95.')
      return
    }
    const feePct = Number(codFeePct)
    if (codFeePct.trim() === '' || !Number.isFinite(feePct) || feePct < 0 || feePct > 15) {
      setCostError('Enter a COD fee percentage between 0 and 15 (0–1500 bps).')
      return
    }

    const payload: Record<string, unknown> = {
      default_margin_pct: margin,
      cod_fee_bps: Math.round(feePct * 100),
    }
    for (const [key, label, apiField] of costFields) {
      const paisa = pkrInputToPaisa(pkrValues[key] ?? '')
      if (paisa === null) {
        setCostError(`Check ${label}: enter nonnegative PKR with at most two decimals.`)
        return
      }
      payload[apiField] = paisa
    }

    const courierRates: Record<string, { outbound_paisa: number; return_paisa: number }> = {}
    for (const row of courierRows) {
      const name = row.courier.trim().toLowerCase()
      if (!name) continue
      const outbound_paisa = pkrInputToPaisa(row.outbound)
      const return_paisa = pkrInputToPaisa(row.returned)
      if (outbound_paisa === null || return_paisa === null) {
        setCostError(`Check courier rate overrides for "${row.courier}".`)
        return
      }
      courierRates[name] = { outbound_paisa, return_paisa }
    }
    payload.courier_rates = courierRates

    setSaving(true)
    try {
      const { data } = await request<CostProfileResponse>('/merchant/finance/costs', json('PUT', payload))
      hydrateProfile(data)
      setCostNotice('Cost profile saved.')
      const usageRes = await request<OpsUsageResponse>('/merchant/ops/usage').catch(() => null)
      if (usageRes) setUsage(usageRes.data)
    } catch (err) {
      setCostError(err instanceof Error ? err.message : 'Could not save cost profile.')
    } finally {
      setSaving(false)
    }
  }

  return <>
    <p>Configure unit costs in PKR (saved internally in integer paisa) and inspect tenant operational health.</p>
    {loading && <p className="muted">Loading costs and operational usage…</p>}

    <form onSubmit={saveCosts}>
      <fieldset disabled={saving || loading}>
        <div className="fin-fields">
          <label>Default margin (%)
            <Input type="number" min={0} max={95} step="any" value={marginPct}
              onChange={e => { setMarginPct(e.target.value); setCostNotice('') }} />
          </label>
          <label>COD fee (%) <span className="muted">({Number.isFinite(Number(codFeePct)) ? Math.round(Number(codFeePct) * 100) : 0} bps)</span>
            <Input type="number" min={0} max={15} step="0.01" value={codFeePct}
              onChange={e => { setCodFeePct(e.target.value); setCostNotice('') }} />
          </label>
          {costFields.map(([key, label]) => <label key={key}>
            {label}
            <Input type="number" min={0} max={500000} step="0.01" value={pkrValues[key] ?? ''}
              onChange={e => { setPkrValues(prev => ({ ...prev, [key]: e.target.value })); setCostNotice('') }} />
          </label>)}
        </div>

        <details open={courierRows.length > 0}>
          <summary>Courier rate overrides ({courierRows.length})</summary>
          {courierRows.map((row, idx) => <div key={idx} className="fin-courier-row">
            <Input placeholder="Courier (e.g. tcs)" value={row.courier}
              onChange={e => setCourierRows(rows => rows.map((r, i) => i === idx ? { ...r, courier: e.target.value } : r))} />
            <Input type="number" min={0} max={500000} step="0.01" placeholder="Outbound PKR" value={row.outbound}
              onChange={e => setCourierRows(rows => rows.map((r, i) => i === idx ? { ...r, outbound: e.target.value } : r))} />
            <Input type="number" min={0} max={500000} step="0.01" placeholder="Return PKR" value={row.returned}
              onChange={e => setCourierRows(rows => rows.map((r, i) => i === idx ? { ...r, returned: e.target.value } : r))} />
            <Button type="button" variant="outline" size="icon" aria-label="Remove courier override"
              onClick={() => setCourierRows(rows => rows.filter((_, i) => i !== idx))}>
              <Trash2 size={14} />
            </Button>
          </div>)}
          <Button type="button" variant="outline" size="sm"
            onClick={() => setCourierRows(rows => [...rows, { courier: '', outbound: '250', returned: '100' }])}>
            <Plus size={14} /> Add courier rate
          </Button>
        </details>

        <div className="fin-actions">
          <Button type="submit">{saving ? 'Saving…' : 'Save cost profile'}</Button>
          <Button type="button" variant="outline" disabled={loading || saving} onClick={() => void refresh()}>Refresh</Button>
          <small className="muted">
            {configured ? `Saved profile${updatedAt ? ` · updated ${updatedAt.slice(0, 19).replace('T', ' ')}` : ''}` : 'Using default assumptions until saved.'}
          </small>
        </div>
      </fieldset>
    </form>
    {costError && <p role="alert" className="text-destructive">{costError}</p>}
    {costNotice && <p className="fin-notice" aria-live="polite">{costNotice}</p>}

    <section className="fin-receipt" aria-label="Operational health and usage">
      <h3>Operational health &amp; usage</h3>
      {usageError && <p role="alert" className="text-destructive">{usageError}</p>}
      {usage ? <>
        <p>Orders recorded <b>{number.format(usage.counts.orders)}</b></p>
        <p>Verification attempts <b>{number.format(usage.counts.verification_attempts)}</b></p>
        <p>Voice jobs <b>{number.format(usage.counts.voice_jobs)}</b></p>
        <p>Buyer links / cases <b>{number.format(usage.counts.buyer_links)} / {number.format(usage.counts.buyer_cases)}</b></p>
        <p>Integration jobs (queued / running / done / failed)
          <b>{usage.integration_jobs.queued} / {usage.integration_jobs.running} / {usage.integration_jobs.done} / {usage.integration_jobs.failed}</b>
        </p>
        <p>Estimated direct usage (messages + voice) <b>{rupees(usage.estimated_direct_usage_paisa)}</b></p>
        <div className="fin-tier-list">
          {usage.tiers.plans.map(plan => <span key={plan.name} className="fin-tier-pill">
            {plan.name}: {rupees(plan.monthly_fee_paisa)}/mo (illustrative)
          </span>)}
        </div>
        <small>Evidence basis: {usage.evidence_basis}. {usage.note}</small>
      </> : !loading && !usageError && <p className="muted">Operational usage unavailable.</p>}
    </section>
  </>
}

export function Finance() {
  const [tab, setTab] = useState('Statement')
  return <Dialog>
    <DialogTrigger asChild><Button variant="outline"><Calculator /> Finance</Button></DialogTrigger>
    <DialogContent className="finance sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Order economics</DialogTitle>
        <DialogDescription>Check billed costs, audit historical returns, or configure unit costs.</DialogDescription>
      </DialogHeader>
      <div className="flex flex-wrap gap-2">
        {['Statement', 'What if?', 'Per order', 'Loss audit', 'Costs & usage'].map(name => <Button key={name} aria-pressed={tab === name}
          variant={tab === name ? 'default' : 'outline'} onClick={() => setTab(name)}>{name}</Button>)}
      </div>
      <div hidden={tab !== 'Statement'}><Statement /></div>
      <div hidden={tab !== 'What if?'}><Forecast /></div>
      <div hidden={tab !== 'Per order'}><Intervention /></div>
      <div hidden={tab !== 'Loss audit'}><LossAudit /></div>
      <div hidden={tab !== 'Costs & usage'}><CostsAndUsage active={tab === 'Costs & usage'} /></div>
    </DialogContent>
  </Dialog>
}
