# Buyer desk

The merchant platform includes a buyer screen at **/buyer**. Buyers can check a Shopify connection or use a private order link to ask a seller for help. Both features use the same portal as staff. The buyer screen skips merchant sign-in and never uses a staff cookie to authorize a buyer action.

## Set up

Follow the [merchant setup](MERCHANT_PLATFORM.md), including the current PostgreSQL migration. Serve the React application for direct visits to /buyer. Forward /api/ to FastAPI and include the exact HTTPS portal origin in COD_GUARD_PORTAL_ORIGINS. Public operations use same-origin JSON POSTs, origin checks and rate limits. Apply ingress request limits and configure trusted proxy addresses correctly. Keep analytics, third-party scripts, request body logging and customer session recording off the buyer page.

## Check a store

1. An owner completes a Shopify connection. Under **Buyer requests → Public store lookup**, choose **List store publicly** for the original myshopify.com domain. This publishes the exact shop domain and connection and publication dates.
2. Visit **/buyer** and enter that full domain without a path. An eligible record shows the connection date. An unknown, inactive or unlisted domain returns the same neutral result. Custom domains, phone numbers and social profiles cannot be looked up.
3. **Unlist store** removes the entry. Disconnecting the connector suppresses lookup and deleting it removes the record.

The record means the Shopify authorization flow succeeded at that time and a connection is still marked active locally. Lookup does not contact Shopify to revalidate it. It provides no proof of business identity, successful delivery, authentic goods or payment protection. A store can choose to stay private. There is no paid trust score or public complaint feed.

## Ask about an order

1. An owner or operations user opens an order with a phone number, expands **Private buyer link**, and selects **Create 48-hour link**. Synthetic exhibition records are ineligible. A replacement invalidates the previous link. **Revoke** immediately ends further access.
2. Check the recipient against the order and copy the link directly to that buyer through an approved private channel with appropriate contact permission. No automated message is sent. Treat the link as a password. Possession is enough to see the product, amount, seller account name, carrier, outcome, request types and status. Neither phone, address, risk scores nor private message bodies are returned. Anyone with the link can submit a request. This is not independent proof of buyer identity.
3. Open the link from the original message. The portal removes the token from the address bar after loading. Refreshing the browser loses access, so use **Refresh status** on the page. Keep the original message private. Expiration prevents new requests but cannot erase information already viewed.
4. Submit a confirmation, cancellation, address, date or item request. A complaint or unauthorized-order report is available even after settlement. One private delivery review is allowed following a recorded delivered outcome. Store staff receive feedback directly. A recorded outcome can originate from a merchant, so reviews are not published as independently verified purchases.
5. In **Buyer requests**, staff review up to 100 pending or reopened cases, oldest first. Check this inbox before packing. Verify the sender independently, reconcile conflicting requests with existing replies, carry out approved changes separately in the appropriate system and contact the buyer. Mark the request handled or declined. Buyers can reopen a complaint or unauthorized-order report with the same seller.

A request never automatically changes dispatch, addresses, basket contents, payment, order confirmation or courier instructions. There is no automatic shipment hold or independent arbitration. Pending requests require staff attention. Private feedback does not enter risk scoring, the [experimental network](NETWORK.md) or training.

## Data handling and checks

Buyer tables enforce PostgreSQL tenant policies. Order links use a random secret with a keyed digest stored in PostgreSQL. The current order phone is checked against a separate keyed reference. Notes are encrypted with merchant data keys. A link permits at most 20 submitted cases across the order lifetime. Duplicate pending cases of a kind are rejected. Shopify privacy export includes requests and redaction removes associated links and cases.

Schedule `python backend/app/buyer_retention.py --tenant TENANT --days 30` for each participating tenant after choosing an appropriate retention period. This example clears notes older than 30 days, including pending cases, and deletes expired links. Case metadata and audit records remain. This is separate from the message purge job. Complete an operational review of retention, sender verification, escalation and buyer support before enabling real traffic. Keep public allegations, trust scoring, independent identity checks and publication of buyer reviews out of scope until independent evidence, moderation, appeals and local legal review are in place.

The [merchant PostgreSQL suite](../tests/test_merchant_platform.py) covers cross-store access, link rotation, revocation, expiry, redaction, complaint reopening and Shopify visibility. Use a disposable database as described in the merchant guide.
