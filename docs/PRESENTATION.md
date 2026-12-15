# COD-Guard classroom run

Open with the 25+ Shopify stores Arsalan worked on for a Slovenian client.
Describe the COD refusals he saw. Then keep one test order on screen across
Shopify Admin, the COD-Guard portal, WhatsApp on the phone, and Muse. Label
the checkout as a demo and the WhatsApp sender as the Twilio Sandbox.

## At-home rehearsal

1. Connect a dedicated Shopify demo store to the merchant portal using the
   [merchant setup guide](MERCHANT_PLATFORM.md#shopify-and-woocommerce).
   Use one open, unpaid PKR order with the store's configured COD gateway.
   Use the presenter’s own phone at checkout. Verify that the order appears
   in COD-Guard and that the store app can access the shipping phone.
   The numeric ID comes from the end of the Shopify Admin order URL.
2. Activate the [Twilio WhatsApp Sandbox](https://www.twilio.com/docs/whatsapp/sandbox)
   in the demo account and join from that same phone. Joining opens a
   24-hour window for the free-form demo message. Refresh the window before
   class and rehearse with a fresh test checkout.
3. Set the `COD_GUARD_PRESENTATION_*` values from [.env.example](../.env.example)
   in the local API’s private environment. Use the dedicated tenant ID,
   permanent `*.myshopify.com` domain, joined Pakistan mobile number, and
   demo Twilio Account SID and Auth Token. Set `COD_GUARD_PRESENTATION_KEY`
   to a random URL-safe token of at least 43 characters. Put only that key
   in the ignored `.env.presentation-agent` file at the repo root for the
   CLI. Restart the local API. Keep `/presentation/*` off the public callback
   proxy and run Muse's terminal on the same machine as the API.
4. Inspect, submit, and check delivery against a test order. Verify delivery
   on the phone and keep the queued and delivered states distinct. COD-Guard
   submits at most once per checkout through these controls. Use
   another test checkout after checking any rejected or ambiguous send in
   the Twilio console. [Twilio Message resource](https://www.twilio.com/docs/messaging/api/message-resource)

## Open a fresh Muse thread

In a Muse session with local terminal access to the COD-Guard checkout, use
this prompt and supply the numeric ID from Shopify Admin when asked.

> Run `python -m scripts.presentation_agent inspect ORDER_ID` in the
> COD-Guard repo using its project Python. Tell me what COD-Guard shows.
> When I explicitly say “send the test WhatsApp,” run the same command
> with `send` in place of `inspect` for that order. Then run it with
> `delivery` when I ask whether it arrived. Report the actual returned
> status and stop if anything fails. Use the local configuration without
> opening or displaying credential files.

On Windows, the project Python command begins with
`.\.venv\Scripts\python.exe`. The default COD-Guard API port is 8000.
The key permits inspection of one configured store's order status and
submission of the fixed demo message to one allowlisted phone. Retain the
local send ledger with the demo API's data so a restart preserves the
one-submission limit. The live segment ends at delivery. Run the synthetic
rehearsal to show how a buyer reply changes the dispatch decision.

## Offline fallback

From the repo root, run `python -m scripts.rehearse_presentation` for
Confirm or add `--reply cancel` for Cancel. This uses the real pilot webhook
and order handlers with synthetic events and mocked WhatsApp transport.
Record the working Shopify, Muse, and phone sequence after the at-home run
so the class can see it if the network drops.

The published 16.47% FPR and 59.23% FNR are synthetic-holdout figures.
Keep the Upwork story distinct from COD-Guard adoption. If asked about the
market, acknowledge other Shopify COD tools and explain the order
verification and seller-agent workflow the demo actually shows.
[Releasit COD Form & Upsells](https://apps.shopify.com/releasit-cod-order-form) ·
[COD King](https://apps.shopify.com/cash-on-delivery-cod-order-confirmation)
