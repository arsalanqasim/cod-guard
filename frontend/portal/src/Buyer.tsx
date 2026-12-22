import { useEffect, useState } from 'react'
import { PackageSearch, ShieldQuestion, Inbox } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogTrigger } from '@/components/ui/dialog'
import { json, request, type Order } from './api'
import './Buyer.css'

const choices = {
  confirm: 'Confirm order', cancel: 'Request cancellation', address: 'Correct address',
  reschedule: 'Change delivery date', modify: 'Change items', unauthorized: 'Report an order I did not place',
  complaint: 'Report a problem', review: 'Review this delivery',
}
type Kind = keyof typeof choices
type Case = { id: string; kind: Kind; status: string; created_at: string }
type Receipt = { store: string; product: string; amount: number | null; outcome: string | null; courier: string | null; cases: Case[]; expires: string }
type Profile = { shop: string; connected_at?: string; published_at?: string }
type Entry = Case & { order_id: string; note?: string }

const when = (date: string) => new Date(date).toLocaleString('en-PK', { dateStyle: 'medium', timeStyle: 'short' })
const post = async <T,>(path: string, data: object) => (await request<T>('/buyer/' + path, json('POST', data))).data

function useTask() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(task: () => Promise<void>) {
    setError('')
    setBusy(true)
    try { await task() }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not connect. Try again.') }
    finally { setBusy(false) }
  }
  return { busy, run, problem: error && <p role="alert" className="buyer-error">{error}</p> }
}

function Lookup() {
  const [profile, show] = useState<Profile | null>(null)
  const { run, busy, problem } = useTask()
  return <>
    <h1>Check a Shopify store</h1>
    <p>Look up the shop’s original Shopify domain before you place an order.</p>
    <form onSubmit={event => {
      event.preventDefault()
      const shop = String(new FormData(event.currentTarget).get('shop')).trim().toLowerCase()
      show(null)
      void run(async () => {
        if (!/^[a-z0-9][a-z0-9-]{0,61}\.myshopify\.com$/.test(shop)) throw new Error('Enter the full myshopify.com name without a path or https://.')
        show(await post<Profile>('store', { shop }))
      })
    }}>
      <label htmlFor="shop">Shopify domain</label>
      <Input id="shop" name="shop" required placeholder="store-name.myshopify.com" autoCapitalize="none" disabled={busy} onChange={() => show(null)} />
      <Button disabled={busy}>{busy ? 'Checking…' : 'Check store'}</Button>
    </form>
    {problem}
    {profile && <section role="status">
      <h2>{profile.connected_at ? 'Shopify connection on record' : 'No public record'}</h2>
      <b>{profile.shop}</b>
      <p>{profile.connected_at ? 'This store authorized a COD-Guard connection on ' + when(profile.connected_at) +
        '. This confirms access to the shop at that time. Business identity, delivery quality and refunds have not been verified.'
        : 'The shop may be new, unlisted or using a different name. There is too little evidence to assess it.'}</p>
    </section>}
    <aside><ShieldQuestion size={24} /><span>Compare the exact domain and return policy. A similar store name or a screenshot of this page proves nothing about a payment request.</span></aside>
  </>
}

function PrivateOrder({ token }: { token: string }) {
  const [receipt, show] = useState<Receipt>()
  const [kind, choose] = useState<Kind>('confirm')
  const [note, edit] = useState('')
  const { run, busy, problem } = useTask()
  async function refresh() {
    show(undefined)
    const r = await post<Receipt>('order', { token })
    show(r)
    choose(r.outcome === 'delivered' ? 'review' : r.outcome ? 'complaint' : 'confirm')
    edit('')
  }
  useEffect(() => {
    let stale = false
    void run(async () => {
      const r = await post<Receipt>('order', { token })
      if (!stale) {
        show(r)
        choose(r.outcome === 'delivered' ? 'review' : r.outcome ? 'complaint' : 'confirm')
      }
    })
    return () => { stale = true }
  }, [token])
  return <>
    <h1>Your order</h1>
    {problem}
    {!receipt && (busy ? <p role="status">Checking your link…</p> : <Button onClick={() => void run(refresh)}>Retry</Button>)}
    {receipt && <>
      <h2>{receipt.product}</h2>
      <p>Seller account · {receipt.store}</p>
      {receipt.amount != null && <b>PKR {receipt.amount.toLocaleString()}</b>}
      <p>{receipt.courier && receipt.courier + ' · '}{receipt.outcome ? 'Recorded outcome · ' + receipt.outcome : 'No final delivery recorded'}</p>
      <section>
        <h2>Ask the seller</h2>
        <p>Only store staff receive your message. They review requests before making changes. Keep this link private.</p>
        <form onSubmit={e => {
          e.preventDefault()
          void run(async () => { await post('request', { token, kind, note }); await refresh() })
        }}>
          <label htmlFor="kind">Request</label>
          <select id="kind" value={kind} onChange={e => { choose(e.target.value as Kind); edit('') }}>
            {(Object.keys(choices) as Kind[]).filter(k => ['unauthorized','complaint'].includes(k) ||
              (k === 'review' ? receipt.outcome === 'delivered' : !receipt.outcome)).map(k =>
              <option key={k} value={k}>{choices[k]}</option>)}
          </select>
          <label htmlFor="note">Message to staff</label>
          <textarea id="note" dir="auto" rows={3} maxLength={400} value={note} onChange={e => edit(e.target.value)}
            required={!['confirm','cancel','unauthorized'].includes(kind)} placeholder="Never include payment details or passwords." />
          <Button disabled={busy}>Send request</Button>
        </form>
      </section>
      <h2>Request history</h2>
      <div role="status">{!receipt.cases.length && 'No requests yet.'}
        {receipt.cases.map(item => <section key={item.id}>
          <b>{choices[item.kind]} · {item.status}</b><p>{when(item.created_at)}</p>
          {['unauthorized','complaint'].includes(item.kind) && ['declined','handled'].includes(item.status) &&
            <Button disabled={busy} onClick={() => void run(async () => { await post('reopen', { token, case_id: item.id }); await refresh() })}>Reopen with seller</Button>}
        </section>)}
      </div>
      <Button variant="outline" disabled={busy} onClick={() => void run(refresh)}>Refresh status</Button>
      <p>Link expires {when(receipt.expires)}.</p>
    </>}
    <a href="/buyer">Leave order and check a store</a>
  </>
}

export function BuyerPage() {
  const [token] = useState(() => location.hash.slice(1))
  useEffect(() => {
    document.title = 'COD-Guard · Buyer desk'
    if (token) history.replaceState(null, '', '/buyer')
  }, [token])
  return <main className="buyer-sheet">
    <header><PackageSearch size={30} />COD-Guard <span>Buyer desk</span></header>
    <div>{token ? <PrivateOrder token={token} /> : <Lookup />}</div>
  </main>
}

export function BuyerDesk({ order }: { order: Order }) {
  const [link, setLink] = useState('')
  const [status, say] = useState('')
  const { busy, problem, run } = useTask()
  const path = '/merchant/orders/' + encodeURIComponent(order.order_id) + '/buyer-link'
  return <details className="detail-section buyer-tools">
    <summary>Private buyer link</summary>
    <p>Share directly with the intended buyer only. Anyone with the link can view this product and price and send requests. A new link replaces the old one.</p>
    <Button disabled={busy} onClick={() => void run(async () => {
      setLink(''); say('')
      const { data } = await request<{ token: string; expires: string }>(path, { method: 'POST' })
      setLink(location.origin + '/buyer#' + data.token)
      say('Expires ' + when(data.expires))
    })}>Create 48-hour link</Button>
    <Button disabled={busy} variant="outline" onClick={() => void run(async () => {
      await request(path, { method: 'DELETE' }); setLink(''); say('Link revoked.')
    })}>Revoke</Button>
    {link && <Input readOnly aria-label="Buyer link" value={link} onFocus={e => e.target.select()} />}
    <p role="status">{status}</p>{problem}
  </details>
}

export function BuyerInbox({ owner }: { owner: boolean }) {
  const [cases, list] = useState<Entry[]>([])
  const [shops, publish] = useState<Profile[]>([])
  const { busy, problem, run } = useTask()
  async function reload() {
    list((await request<Entry[]>('/merchant/buyer-cases')).data)
    if (owner) publish((await request<Profile[]>('/merchant/buyer-profiles')).data)
  }
  function save(path: string, body: object) {
    void run(async () => { await request('/merchant/' + path, json('PUT', body)); await reload() })
  }
  return <Dialog onOpenChange={open => { if (open) void run(reload); else { list([]); publish([]) } }}>
    <DialogTrigger asChild><Button variant="outline"><Inbox />Buyer requests</Button></DialogTrigger>
    <DialogContent className="buyer-tools max-h-[85dvh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle>Buyer requests</DialogTitle>
        <DialogDescription>Check the sender and handle changes in the order first. Closing a request only updates its status. Never act on payment instructions sent here.</DialogDescription>
      </DialogHeader>
      {problem}
      <Button variant="outline" disabled={busy} onClick={() => void run(reload)}>{busy ? 'Checking…' : 'Refresh'}</Button>
      {!busy && !problem && !cases.length && <p>No pending requests.</p>}
      {cases.map(c => <section key={c.id}>
        <h3>{choices[c.kind]} · {c.status}</h3>
        <p>{c.order_id} · {when(c.created_at)}</p>
        <p dir="auto">{c.note}</p>
        {(['handled', 'declined'] as const).map(status =>
          <Button variant="outline" key={status} disabled={busy} onClick={() => save('buyer-cases/' + c.id, { status })}>Mark {status}</Button>)}
      </section>)}
      {owner && <section>
        <h3>Public store lookup</h3>
        <p>List the exact Shopify domain and connection date on the <a href="/buyer" target="_blank" rel="noreferrer">buyer page</a>. Feedback stays private.</p>
        {!shops.length && !busy && <p>Connect a Shopify store first.</p>}
        {shops.map(shop => <div key={shop.shop}><b>{shop.shop}</b><br/>
          <Button disabled={busy} variant="outline" onClick={() => save('buyer-profiles', { shop: shop.shop, publish: !shop.published_at })}>
            {shop.published_at ? 'Unlist store' : 'List store publicly'}
          </Button></div>)}
      </section>}
    </DialogContent>
  </Dialog>
}
