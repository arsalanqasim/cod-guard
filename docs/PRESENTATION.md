# COD-Guard classroom run

Open with the 25+ Shopify stores Arsalan worked on for a Slovenian client.
Describe the COD refusals he saw. Follow one test checkout across Shopify
Admin, the COD-Guard portal, Muse, and the buyer's phone. Ask Muse to open a
verification link, scan it and tap **Cancel order**, then ask Muse why
COD-Guard is keeping the parcel out of dispatch. Refresh the portal to show
the recorded reply under **Buyer evidence**.

## At-home rehearsal with the demo store

1. Connect a dedicated Shopify demo store using the
   [merchant setup guide](MERCHANT_PLATFORM.md#shopify-and-woocommerce).
   Check out an unpaid PKR order with the configured COD gateway and the
   presenter's own number in its shipping details. Verify that the store app
   can access the shipping phone and that COD-Guard shows the order. Copy
   the numeric ID from the Shopify Admin order URL.
2. Configure `COD_GUARD_PRESENTATION_KEY`, `COD_GUARD_PRESENTATION_TENANT`,
   `COD_GUARD_PRESENTATION_SHOP`, and `COD_GUARD_PRESENTATION_PHONE` in the
   API's private environment. Use a random URL-safe key of at least 43
   characters and put only that key in the ignored `.env.presentation-agent`
   file for the local CLI. Restart the API on loopback. Keep
   `/presentation/*` off the Shopify callback proxy.
3. Connect the laptop and phone to the same trusted Wi-Fi or hotspot. Use
   the laptop's IPv4 address on that network. For example, if
   `ipconfig` reports `192.168.1.20`, start the buyer-only relay in a
   terminal on the laptop and keep it running.

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.presentation_phone_relay --bind 192.168.1.20
   ```

   On the phone, open `http://192.168.1.20:8011/health` to check reachability.
   Substitute the real laptop address in both places. If the classroom
   Wi-Fi isolates devices, use a private hotspot you tested at home.
4. Open a fresh Muse thread on the laptop. Give Muse the ID and relay URL,
   then use the prompt below. Scan the QR within five minutes. Show the
   phone's receipt and refresh the same order in the portal. A fresh
   checkout is needed to rehearse the other outcome.

### Prompt for a fresh Muse thread

> Use the COD-Guard repo and its project Python. Inspect Shopify order
> ORDER_ID with `python -m scripts.presentation_agent inspect ORDER_ID`.
> When I ask to open phone verification, run
> `python -m scripts.presentation_agent phone ORDER_ID --phone-origin PHONE_ORIGIN --open`.
> After I tap a choice on the phone, run inspect again and tell me the
> recorded decision, using the API result. Keep credential files closed.

The CLI defaults to the loopback API on port 8000. On Windows, replace
`python` with `.\.venv\Scripts\python.exe` if using the repo's virtual
environment. The signed link expires in five minutes. Opening it creates no
decision. The first valid reply records the decision and audit entry in
COD-Guard. This classroom reply leaves Shopify fulfillment and outbound
integration jobs alone.

### Optional manual WhatsApp handoff

The QR card can open WhatsApp with a prefilled message. Choose your own chat
and tap **Send** yourself, then open the same local link from the phone. This
uses your regular WhatsApp session. The browser page records the reply. In
class, call this a manual WhatsApp share or use the QR on its own.
[WhatsApp Click to Chat](https://faq.whatsapp.com/5913398998672934/)

## Offline fallback

If the Shopify callback or Muse is unavailable, run a temporary synthetic
checkout and use the phone on the same Wi-Fi or hotspot. Substitute the
laptop's IPv4 address. The command opens a QR card and reports the actual
phone decision in the terminal. Press Ctrl+C after showing the phone receipt
to stop both temporary services.

```powershell
.\.venv\Scripts\python.exe -m scripts.rehearse_phone --bind 192.168.1.20
```

If the phone cannot reach the laptop, run
`python -m scripts.rehearse_presentation --reply cancel`. This uses
synthetic events and mocked WhatsApp transport through the real pilot
webhook and order handlers. Keep a screen recording of the rehearsed flow
for a second fallback.

## Demo claims

The published 16.47% FPR and 59.23% FNR are synthetic-holdout figures.
The 25+ stores were Arsalan's work experience. Acknowledge other COD tools
if asked about the market. [Releasit COD Form & Upsells](https://apps.shopify.com/releasit-cod-order-form) ·
[COD King](https://apps.shopify.com/cash-on-delivery-cod-order-confirmation)

The paid or verified provider path is separate. The Twilio Sandbox send
and delivery commands remain available for an eligible, joined account.
[Twilio Sandbox documentation](https://www.twilio.com/docs/whatsapp/sandbox)
