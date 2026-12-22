import { useEffect, useState } from 'react'
import { PackageSearch, ShieldQuestion, Inbox, ShieldCheck, Info } from 'lucide-react'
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
const categories = {
  incorrect_product: 'Incorrect product',
  missing_items: 'Missing items',
  suspected_counterfeit: 'Suspected counterfeit',
  advance_no_fulfillment: 'Advance paid, no fulfillment',
  refund_delay: 'Refund delay',
  misleading_ad: 'Misleading ad or listing',
  delivery_dispute: 'Delivery dispute',
  unauthorized_order: 'Unauthorized order',
  other: 'Other',
}
const levelLabels: Record<VerificationLevel, string> = {
  unverified: 'Unverified',
  store_verified: 'Store verified (Shopify)',
  business_reviewed: 'Business reviewed',
}

type Kind = keyof typeof choices
type Category = keyof typeof categories
type VerificationLevel = 'unverified' | 'store_verified' | 'business_reviewed'
type Case = {
  id: string
  kind: Kind
  category?: Category
  status: string
  created_at: string
  responded_at?: string | null
  seller_response?: string | null
}
type Receipt = { store: string; product: string; amount: number | null; outcome: string | null; courier: string | null; cases: Case[]; expires: string }
type Profile = {
  shop: string
  connected_at?: string | null
  published_at?: string | null
  display_name?: string
  website_url?: string
  return_policy_url?: string
  support_contact?: string
  verification_level?: VerificationLevel
  badge_enabled?: boolean
  observation_days?: number
  verified_deliveries?: number
  resolved_complaints?: number
  open_complaints?: number
  graduated_notices?: string[]
}
type Entry = Case & { order_id: string; note?: string | null }
type DraftProfile = {
  display_name: string
  website_url: string
  return_policy_url: string
  support_contact: string
  badge_enabled: boolean
}

const when = (date: string) => new Date(date).toLocaleString('en-PK', { dateStyle: 'medium', timeStyle: 'short' })
const post = async <T,>(path: string, data: object) => (await request<T>('/buyer/' + path, json('POST', data))).data
const safeHttps = (url?: string) => (url && url.startsWith('https://') ? url : '')
const badgeSnippet = (shop: string, label?: string) => {
  const safeAlt = (label || shop).replace(/["<>]/g, '')
  const encoded = encodeURIComponent(shop)
  return `<a href="${location.origin}/buyer?shop=${encoded}" target="_blank" rel="noopener noreferrer"><img src="${location.origin}/api/buyer/badge/${encoded}.svg" alt="${safeAlt} — COD-Guard store record" width="320" height="64" /></a>`
}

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
  const [input, setInput] = useState(() => new URLSearchParams(location.search).get('shop') || '')
  const [profile, show] = useState<Profile | null>(null)
  const { run, busy, problem } = useTask()

  async function check(raw: string) {
    const query = raw.trim()
    if (!query) throw new Error('Enter a myshopify.com domain or website URL (for example https://example.pk).')
    show(null)
    show(await post<Profile>('store', { query }))
  }

  useEffect(() => {
    const initial = new URLSearchParams(location.search).get('shop')
    if (initial && initial.trim()) {
      void run(() => check(initial))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const level: VerificationLevel = profile?.verification_level || (profile?.connected_at ? 'store_verified' : 'unverified')
  const policyUrl = safeHttps(profile?.return_policy_url)

  return <>
    <h1>Check a store</h1>
    <p>Look up a store’s Shopify domain (<code>store.myshopify.com</code>) or website URL (<code>https://example.pk</code>) before you place an order or pay in advance.</p>
    <form onSubmit={event => {
      event.preventDefault()
      void run(() => check(input))
    }}>
      <label htmlFor="shop">Shopify domain or website URL</label>
      <Input
        id="shop"
        name="shop"
        required
        value={input}
        placeholder="store-name.myshopify.com or https://example.pk"
        autoCapitalize="none"
        disabled={busy}
        onChange={e => { setInput(e.target.value); show(null) }}
      />
      <Button disabled={busy}>{busy ? 'Checking…' : 'Check store'}</Button>
    </form>
    {problem}
    {profile && <section role="status" className="buyer-report">
      <div className="buyer-report-head">
        <div>
          <h2>{profile.display_name || (profile.connected_at ? 'Shopify store on record' : 'No public record')}</h2>
          <b className="buyer-domain">{profile.shop}</b>
          {profile.website_url && <p className="buyer-muted">Website: {profile.website_url}</p>}
        </div>
        <span className={`buyer-level buyer-level-${level}`}>
          {level === 'unverified' ? <Info size={14} /> : <ShieldCheck size={14} />}
          {levelLabels[level]}
        </span>
      </div>
      {profile.connected_at ? <>
        <dl className="buyer-metrics">
          <div>
            <dt>Observation window</dt>
            <dd>{profile.observation_days ?? 0} {(profile.observation_days ?? 0) === 1 ? 'day' : 'days'}</dd>
          </div>
          <div>
            <dt>Verified deliveries</dt>
            <dd>{profile.verified_deliveries ?? 0}</dd>
          </div>
          <div>
            <dt>Resolved complaints</dt>
            <dd>{profile.resolved_complaints ?? 0}</dd>
          </div>
          <div>
            <dt>Open complaints</dt>
            <dd>{profile.open_complaints ?? 0}</dd>
          </div>
        </dl>
        <p className="buyer-muted">Shopify connection authorized on {when(profile.connected_at)}
          {profile.published_at ? ` · Listed since ${when(profile.published_at)}` : ''}.</p>
        {(policyUrl || profile.support_contact) && <div className="buyer-links">
          {policyUrl && <p>Return policy: <a href={policyUrl} target="_blank" rel="noopener noreferrer">{policyUrl}</a></p>}
          {profile.support_contact && <p>Support contact: <span dir="auto">{profile.support_contact}</span></p>}
        </div>}
      </> : <p>The store may be new, unlisted, or using a different domain. There is too little public evidence to assess it.</p>}
      {!!profile.graduated_notices?.length && <ul className="buyer-notices">
        {profile.graduated_notices.map(notice => <li key={notice}>{notice}</li>)}
      </ul>}
    </section>}
    <aside><ShieldQuestion size={24} /><span>Compare the exact domain and return policy. A similar store name or a screenshot of this page proves nothing about a payment request.</span></aside>
  </>
}

function PrivateOrder({ token }: { token: string }) {
  const [receipt, show] = useState<Receipt>()
  const [kind, choose] = useState<Kind>('confirm')
  const [category, setCategory] = useState<Category>('other')
  const [note, edit] = useState('')
  const { run, busy, problem } = useTask()
  async function refresh() {
    show(undefined)
    const r = await post<Receipt>('order', { token })
    show(r)
    choose(r.outcome === 'delivered' ? 'review' : r.outcome ? 'complaint' : 'confirm')
    setCategory('other')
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
          const selectedCategory: Category = kind === 'complaint'
            ? category
            : kind === 'unauthorized' ? 'unauthorized_order' : 'other'
          void run(async () => {
            await post('request', { token, kind, category: selectedCategory, note })
            await refresh()
          })
        }}>
          <label htmlFor="kind">Request</label>
          <select id="kind" value={kind} onChange={e => {
            const next = e.target.value as Kind
            choose(next)
            setCategory(next === 'unauthorized' ? 'unauthorized_order' : 'other')
            edit('')
          }}>
            {(Object.keys(choices) as Kind[]).filter(k => ['unauthorized','complaint'].includes(k) ||
              (k === 'review' ? receipt.outcome === 'delivered' : !receipt.outcome)).map(k =>
              <option key={k} value={k}>{choices[k]}</option>)}
          </select>
          {kind === 'complaint' && <>
            <label htmlFor="category">Issue category</label>
            <select id="category" value={category} onChange={e => setCategory(e.target.value as Category)}>
              {(Object.keys(categories) as Category[]).map(cat =>
                <option key={cat} value={cat}>{categories[cat]}</option>)}
            </select>
          </>}
          <label htmlFor="note">Message to staff</label>
          <textarea id="note" dir="auto" rows={3} maxLength={400} value={note} onChange={e => edit(e.target.value)}
            required={!['confirm','cancel','unauthorized'].includes(kind)} placeholder="Never include payment details or passwords." />
          <Button disabled={busy}>Send request</Button>
        </form>
      </section>
      <h2>Request history</h2>
      <div role="status">{!receipt.cases.length && 'No requests yet.'}
        {receipt.cases.map(item => <section key={item.id}>
          <b>{choices[item.kind]} · {item.status}</b>
          {item.category && (item.kind === 'complaint' || item.category !== 'other') &&
            <p className="buyer-muted">Category: {categories[item.category] || item.category}</p>}
          <p>{when(item.created_at)}</p>
          {item.seller_response && <div className="buyer-response">
            <b>Seller response</b>{item.responded_at && <span> · {when(item.responded_at)}</span>}
            <p dir="auto">{item.seller_response}</p>
          </div>}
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
  const [shops, setShops] = useState<Profile[]>([])
  const [responses, setResponses] = useState<Record<string, string>>({})
  const [drafts, setDrafts] = useState<Record<string, DraftProfile>>({})
  const [copiedShop, setCopiedShop] = useState('')
  const { busy, problem, run } = useTask()

  async function reload() {
    list((await request<Entry[]>('/merchant/buyer-cases')).data)
    if (owner) {
      const loaded = (await request<Profile[]>('/merchant/buyer-profiles')).data
      setShops(loaded)
      const nextDrafts: Record<string, DraftProfile> = {}
      for (const s of loaded) {
        nextDrafts[s.shop] = {
          display_name: s.display_name || '',
          website_url: s.website_url ? (s.website_url.startsWith('http') ? s.website_url : `https://${s.website_url}`) : '',
          return_policy_url: s.return_policy_url || '',
          support_contact: s.support_contact || '',
          badge_enabled: Boolean(s.badge_enabled),
        }
      }
      setDrafts(nextDrafts)
    }
  }

  function save(path: string, body: object) {
    void run(async () => { await request('/merchant/' + path, json('PUT', body)); await reload() })
  }

  function updateDraft(shop: string, patch: Partial<DraftProfile>) {
    setDrafts(prev => ({
      ...prev,
      [shop]: { ...(prev[shop] || { display_name: '', website_url: '', return_policy_url: '', support_contact: '', badge_enabled: false }), ...patch },
    }))
  }

  return <Dialog onOpenChange={open => { if (open) void run(reload); else { list([]); setShops([]); setResponses({}); setDrafts({}); setCopiedShop('') } }}>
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
        <p>{c.order_id} · {when(c.created_at)}
          {c.category && (c.kind === 'complaint' || c.category !== 'other') ? ` · ${categories[c.category] || c.category}` : ''}</p>
        <p dir="auto">{c.note}</p>
        {c.seller_response && <div className="buyer-response">
          <b>Previous response</b>{c.responded_at && <span> · {when(c.responded_at)}</span>}
          <p dir="auto">{c.seller_response}</p>
        </div>}
        <label className="buyer-field-label" htmlFor={`resp-${c.id}`}>Response to buyer (optional)</label>
        <textarea
          id={`resp-${c.id}`}
          className="buyer-textarea"
          dir="auto"
          rows={2}
          maxLength={400}
          placeholder="Optional explanation visible on the buyer's private order link."
          value={responses[c.id] || ''}
          onChange={e => setResponses(prev => ({ ...prev, [c.id]: e.target.value }))}
          disabled={busy}
        />
        {(['handled', 'declined'] as const).map(status =>
          <Button
            variant="outline"
            key={status}
            disabled={busy}
            onClick={() => save('buyer-cases/' + c.id, { status, response: responses[c.id] || '' })}
          >Mark {status}</Button>)}
      </section>)}
      {owner && <section>
        <h3>Public store lookup</h3>
        <p>List the exact Shopify domain and evidence-backed counters on the <a href="/buyer" target="_blank" rel="noreferrer">buyer page</a>. Private messages stay private.</p>
        {!shops.length && !busy && <p>Connect a Shopify store first.</p>}
        {shops.map(shop => {
          const draft = drafts[shop.shop] || { display_name: '', website_url: '', return_policy_url: '', support_contact: '', badge_enabled: false }
          const snippet = badgeSnippet(shop.shop, draft.display_name || shop.display_name)
          return <div key={shop.shop} className="buyer-shop-card">
            <div className="buyer-shop-head">
              <b>{shop.shop}</b>
              <span className={`buyer-level buyer-level-${shop.verification_level || 'store_verified'}`}>
                {levelLabels[shop.verification_level || 'store_verified']}
              </span>
            </div>
            <Button disabled={busy} variant="outline" onClick={() => save('buyer-profiles', { shop: shop.shop, publish: !shop.published_at })}>
              {shop.published_at ? 'Unlist store' : 'List store publicly'}
            </Button>
            {shop.published_at && <details className="buyer-profile-editor">
              <summary>Edit public profile &amp; trust badge</summary>
              <div className="buyer-profile-form">
                <label htmlFor={`dn-${shop.shop}`}>Display name</label>
                <Input
                  id={`dn-${shop.shop}`}
                  maxLength={80}
                  value={draft.display_name}
                  placeholder="Your store name"
                  disabled={busy}
                  onChange={e => updateDraft(shop.shop, { display_name: e.target.value })}
                />
                <label htmlFor={`ws-${shop.shop}`}>Website URL (optional)</label>
                <Input
                  id={`ws-${shop.shop}`}
                  maxLength={200}
                  value={draft.website_url}
                  placeholder="https://example.pk"
                  disabled={busy}
                  onChange={e => updateDraft(shop.shop, { website_url: e.target.value })}
                />
                <label htmlFor={`rp-${shop.shop}`}>Return policy URL (https:// only)</label>
                <Input
                  id={`rp-${shop.shop}`}
                  maxLength={200}
                  value={draft.return_policy_url}
                  placeholder="https://example.pk/policies/refund-policy"
                  disabled={busy}
                  onChange={e => updateDraft(shop.shop, { return_policy_url: e.target.value })}
                />
                <label htmlFor={`sc-${shop.shop}`}>Support contact</label>
                <Input
                  id={`sc-${shop.shop}`}
                  maxLength={120}
                  value={draft.support_contact}
                  placeholder="support@example.pk"
                  disabled={busy}
                  onChange={e => updateDraft(shop.shop, { support_contact: e.target.value })}
                />
                <label className="buyer-checkbox">
                  <input
                    type="checkbox"
                    checked={draft.badge_enabled}
                    disabled={busy}
                    onChange={e => updateDraft(shop.shop, { badge_enabled: e.target.checked })}
                  />
                  <span>Enable embeddable trust badge</span>
                </label>
                <Button disabled={busy} onClick={() => save('buyer-profiles', {
                  shop: shop.shop,
                  publish: true,
                  display_name: draft.display_name,
                  website_url: draft.website_url,
                  return_policy_url: draft.return_policy_url,
                  support_contact: draft.support_contact,
                  badge_enabled: draft.badge_enabled,
                })}>Save profile</Button>
                {shop.badge_enabled && <div className="buyer-badge-snippet">
                  <label htmlFor={`sn-${shop.shop}`}>Embeddable badge HTML</label>
                  <textarea
                    id={`sn-${shop.shop}`}
                    className="buyer-textarea"
                    readOnly
                    rows={3}
                    value={snippet}
                    onFocus={e => e.target.select()}
                  />
                  <Button
                    variant="outline"
                    type="button"
                    onClick={() => {
                      void navigator.clipboard?.writeText(snippet)
                      setCopiedShop(shop.shop)
                    }}
                  >{copiedShop === shop.shop ? 'Copied' : 'Copy HTML snippet'}</Button>
                </div>}
              </div>
            </details>}
          </div>
        })}
      </section>}
    </DialogContent>
  </Dialog>
}
