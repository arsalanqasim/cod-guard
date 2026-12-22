import { useState, type FormEvent } from 'react'
import { Calculator, Download } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { fileUpload, request } from './api'
import './Finance.css'

const template = 'order_id,courier,tracking,outcome,gross_cod,freight,expected_freight,goods_cost,other_cost,arm\r\n'
const number = new Intl.NumberFormat('en-PK', { maximumFractionDigits: 2 })
const rupees = (paisa: number) => 'Rs ' + number.format(paisa / 100)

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

export function Finance() {
  const [tab, setTab] = useState('Statement')
  return <Dialog>
    <DialogTrigger asChild><Button variant="outline"><Calculator /> Finance</Button></DialogTrigger>
    <DialogContent className="finance sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle>Order economics</DialogTitle>
        <DialogDescription>Check billed costs or estimate a change before trying it.</DialogDescription>
      </DialogHeader>
      <div className="flex flex-wrap gap-2">
        {['Statement', 'What if?', 'Per order'].map(name => <Button key={name} aria-pressed={tab === name}
          variant={tab === name ? 'default' : 'outline'} onClick={() => setTab(name)}>{name}</Button>)}
      </div>
      <div hidden={tab !== 'Statement'}><Statement /></div>
      <div hidden={tab !== 'What if?'}><Forecast /></div>
      <div hidden={tab !== 'Per order'}><Intervention /></div>
    </DialogContent>
  </Dialog>
}
