# Buyer desk

The merchant platform includes a buyer screen at **/buyer**. Buyers can check an opted-in store record or use a private order link to ask a seller for help. Both features use the same portal as staff. The buyer screen skips merchant sign-in and never uses a staff cookie to authorize a buyer action.

## Set up

Follow the [merchant setup](MERCHANT_PLATFORM.md), including the PostgreSQL schema **v5** migration. Serve the React application for direct visits to `/buyer`. Forward `/api/` to FastAPI and include the exact HTTPS portal origin in `COD_GUARD_PORTAL_ORIGINS`. Public POST operations use same-origin JSON requests, origin checks and rate limits. Apply ingress request limits and configure trusted proxy addresses correctly. Keep analytics, third-party scripts, request body logging and customer session recording off the buyer page.

## Check a store

1. An owner completes a Shopify connection. Under **Buyer requests → Public store lookup**, choose **List store publicly** for the original `myshopify.com` domain.
2. Once listed, the owner can expand **Edit public profile & trust badge** to configure optional metadata:
   - `display_name` (up to 80 characters)
   - `website_url` (normalized public domain, e.g. `https://example.pk`, stripping leading `www.`)
   - `return_policy_url` (`https://` only, up to 200 characters)
   - `support_contact` (up to 120 characters)
   - `badge_enabled` (opt-in embeddable SVG trust badge)
   Store owners cannot set `verification_level` themselves; the platform defaults connected Shopify stores to `store_verified` and rejects attempts to supply `verification_level` via the API.
3. Visit **/buyer** (or **/buyer?shop=store-name.myshopify.com**) and enter either a `myshopify.com` domain or a website URL/hostname such as `https://example.pk`. Phone numbers, IP addresses, `localhost`/`.local`/`.internal` hosts, embedded credentials, non-HTTP(S) schemes, and arbitrary ports are rejected.
4. For opted-in, active stores, `POST /api/buyer/store` returns an evidence-backed report computed inside the tenant's PostgreSQL RLS context:
   - `verification_level`: `unverified`, `store_verified`, or `business_reviewed`
   - `observation_days`: days since `published_at` (minimum `0`)
   - `verified_deliveries`: count of `merchant_shipments` joined with `courier_outcome_evidence` on matching tenant, order, courier, and tracking number where `outcome = 'delivered'`
   - `resolved_complaints` and `open_complaints`: counts from `buyer_cases` where `kind IN ('complaint', 'unauthorized')`
   - `connected_at`, `published_at`, `display_name`, `website_url`, `return_policy_url`, `support_contact`, `badge_enabled`
   - `graduated_notices`: neutral, factual notices derived strictly from verification level, verified delivery volume, and open complaint count
5. An unknown, inactive, or unlisted domain returns a neutral response (`verification_level: "unverified"`, `connected_at: null`) explaining that the store may be new, unlisted, or using a different domain, and advising COD or protected payment before sending an advance.
6. **Unlist store** removes the entry. Disconnecting the connector suppresses lookup and badge rendering, and deleting it removes the record.

### Embeddable trust badge

When a listed store enables **Enable embeddable trust badge**, its public SVG badge is served at:

`GET /api/buyer/badge/{shop}.svg`

- Returns `image/svg+xml` with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`, or `404` if the shop is invalid, unlisted, inactive, or has `badge_enabled = FALSE`.
- All dynamic values are XML-escaped (`xml.sax.saxutils.escape`) to prevent XSS.
- Intentionally skips the portal `Origin` check so storefront `<img>` embeds work across origins while still applying IP rate limits.
- The copyable HTML snippet wraps the badge image in a link to `/buyer?shop={shop}`, which auto-loads the store report on mount.

## Ask about an order

1. An owner or operations user opens an order with a phone number, expands **Private buyer link**, and selects **Create 48-hour link**. Synthetic exhibition records are ineligible. A replacement invalidates the previous link. **Revoke** immediately ends further access.
2. Check the recipient against the order and copy the link directly to that buyer through an approved private channel with appropriate contact permission. No automated message is sent. Treat the link as a password. Possession is enough to see the product, amount, seller account name, carrier, outcome, request types, categories, statuses, and seller responses. Neither phone, address, risk scores nor private buyer note bodies are returned on the buyer view. Anyone with the link can submit a request. This is not independent proof of buyer identity.
3. Open the link from the original message. The portal removes the token from the address bar after loading. Refreshing the browser loses access, so use **Refresh status** on the page. Keep the original message private. Expiration prevents new requests but cannot erase information already viewed.
4. Submit a confirmation, cancellation, address, date or item request. A complaint or unauthorized-order report is available even after settlement. When submitting a complaint (`kind = "complaint"`), buyers can select a structured category:
   - `incorrect_product`
   - `missing_items`
   - `suspected_counterfeit`
   - `advance_no_fulfillment`
   - `refund_delay`
   - `misleading_ad`
   - `delivery_dispute`
   - `unauthorized_order`
   - `other`
   One private delivery review is allowed following a recorded delivered outcome. Store staff receive feedback directly. A recorded outcome can originate from a merchant, so reviews are not published as independently verified purchases.
5. In **Buyer requests**, staff review up to 100 pending or reopened cases, oldest first. Check this inbox before packing. Verify the sender independently, reconcile conflicting requests with existing replies, carry out approved changes separately in the appropriate system and contact the buyer. Staff may enter an optional `response` (up to 400 characters) when marking a request `handled` or `declined`; non-empty responses are encrypted at rest and displayed to the buyer on the private order link with `responded_at`. Buyers can reopen a complaint or unauthorized-order report with the same seller.

A request never automatically changes dispatch, addresses, basket contents, payment, order confirmation or courier instructions. There is no automatic shipment hold or independent arbitration. Pending requests require staff attention. Private feedback does not enter risk scoring, the [experimental network](NETWORK.md) or training.

## Moderation and anti-abuse boundaries

- The buyer lookup never labels unverified or complained-about stores as "scammers", "fraudulent", or "fake", and never publishes an arbitrary `0–100` trust score.
- Store reports display only objective, verifiable platform counts and neutral graduated notices (for example, noting limited verified delivery history when fewer than 10 courier-backed deliveries are recorded, or noting that business documents have not been reviewed for `store_verified` stores).
- `verification_level` cannot be self-elevated by merchants.
- Public allegations, free-text accusation feeds, independent identity checks, and publication of buyer reviews remain out of scope until independent evidence verification, moderation, appeals, and local legal review are in place.
- Lookup does not contact Shopify live to revalidate connections; it reflects active local connector records.

## Data handling and checks

Buyer tables enforce PostgreSQL tenant row-level security policies. Order links use a random secret with a keyed digest stored in PostgreSQL. The current order phone is checked against a separate keyed reference. Both buyer notes (`buyer.note`) and seller responses (`buyer.response`) are encrypted with merchant data keys. A link permits at most 20 submitted cases across the order lifetime. Duplicate pending cases of a kind are rejected. Shopify privacy export includes requests and redaction removes associated links and cases.

Schedule `python backend/app/buyer_retention.py --tenant TENANT --days 30` for each participating tenant after choosing an appropriate retention period. This clears notes older than 30 days, including pending cases, and deletes expired links. Case metadata and audit records remain.

Verification suites:
- [tests/test_buyer_trust.py](../tests/test_buyer_trust.py) covers domain/URL normalization, HTTPS enforcement, neutral graduated notices, XSS-safe SVG badge rendering, and Pydantic validation rules for submissions, resolutions, publications, and lookups.
- [tests/test_merchant_platform.py](../tests/test_merchant_platform.py) covers cross-store isolation, link rotation, revocation, expiry, redaction, complaint reopening, and Shopify visibility against a disposable PostgreSQL server.
