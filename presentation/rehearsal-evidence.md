# COD-Guard classroom rehearsal evidence

## Round upgrade

The live MCP read-back exposed **18 implemented risk checks** and **26 distinct recommendation codes**. The earlier implementation exposed 12 and 17 respectively. A checkout only contributes checks for available inputs. The four history checks remain available for records with delivery or contact history.

| Added risk check | Checkout evidence |
| --- | --- |
| Blank street | Shipping fields are present, with no street lines |
| Blank city | Shipping fields are present, with no delivery city |
| Placeholder street | The street uses a recognized placeholder such as “test address” or “unknown” |
| City-only street | The street repeats the normalized delivery city |
| High value per unit | Total divided by unit count exceeds PKR 15,000 below the high-total scoring threshold |
| Zero COD total with items | Shopify reports a zero total and a positive unit count |

Street and city checks share one adverse group. The basket-value checks share the amount group.

The nine added recommendations collect a street address, resolve a delivery city, replace a placeholder, verify the COD total, check a high-value parcel, review a payment or price request, check the carrier’s delivery window, respect WhatsApp opt-out and investigate a failed or unconfirmed WhatsApp submission. Each recommendation gives staff a next step and a fallback.

## Saved captures

- [Shopify Dev storefront in Brave](rehearsal-brave-storefront.png) shows the storefront and demo parcel used in this rehearsal.
- [Shopify Admin order #1002 in Brave](rehearsal-shopify-order-1002.png) shows the test-mode banner and parcel. Shopify reports that no payment was processed.
- [Automatic WhatsApp message in Chrome](rehearsal-whatsapp-auto-send.png) shows the message for Shopify Admin order ID `19098716242285`, delivered at 11:15 AM PKT after `START COD`.
- [WhatsApp Confirm in Chrome](rehearsal-whatsapp-confirm.png) shows the reply for the same test order at 11:19 AM PKT.
- [Live MCP order #1002 receipt](rehearsal-mcp-order-1002.json) records the decision, risk, next action and updated store summary.
- [Muse SHIP read-back in Chrome](rehearsal-muse-ship.png) shows the fresh decision and summary from the [rehearsal thread](https://muse.ai/thread/b2450021-7a76-4bb6-9081-98688e111c7e).
- [Live MCP baseline receipt](rehearsal-mcp-baseline.json) records the deployed counts and the original order’s verified WhatsApp cancellation through the public tunnel.
- [Walkthrough](cod-guard-walkthrough.html) includes the earlier Shopify, WhatsApp and Muse evidence for the Cancel branch.

The baseline receipt shows one classroom order and one buyer cancellation.
Order #1002 brought the total to two. Its first read-back showed `VERIFY_FIRST`.
After the Confirm tap, the authenticated MCP receipt recorded a verified
`SHIP` decision from `presentation_whatsapp`. The summary shows two test
orders, one buyer confirmation and one buyer cancellation. The order’s
risk score remained 30 AMBER, and its next recommendation was to verify
the destination city before packing. Shopify still displayed the test order as unfulfilled.
