# COD-Guard classroom run

Open with the 25+ Shopify stores Arsalan worked on for a Slovenian client.
Describe the COD refusals he saw. Follow one test checkout across Shopify
Admin, the COD-Guard portal, Muse, and the buyer's phone. Ask Muse to send
the test WhatsApp message, tap **Cancel**, then ask Muse why
COD-Guard is keeping the parcel out of dispatch. Refresh the portal to show
the recorded reply under **Buyer evidence**.

## Prepare the demo store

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
   file for the local tools. Restart the API on loopback. The Shopify
   callback and the presentation tunnel are separate routes.

## Connect Muse over the named tunnel

1. Choose one hostname you can reuse. Register it once in
   Muse as `https://<presentation-hostname>/mcp` using **Streamable HTTP**
   on HTTPS port 443. Add `Authorization: Bearer <presentation-MCP-key>`
   through Muse's secure header setup. Generate a separate random URL-safe
   MCP key of at least 43 characters and place only that key in the
   ignored `.env.presentation-mcp` file on the laptop. The gateway uses
   the local API key internally.
2. Point a stable HTTPS tunnel at `http://127.0.0.1:8014`. If you
   already have a Cloudflare-managed zone, use a named tunnel. If you
   need a free hostname without a domain, use the assigned ngrok
   domain below. Use only the gateway port for the presentation tunnel.

### Named Cloudflare tunnel

With a Cloudflare-managed zone, create a named tunnel and map the
permanent hostname with `cloudflared tunnel route dns <tunnel-name> <presentation-hostname>`.
Configure ingress for exactly that hostname, with `http_status:404`
as the last rule. Keep the merchant API port outside this tunnel.
[Named Cloudflare tunnel setup](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/)

```yaml
tunnel: YOUR_TUNNEL_UUID
credentials-file: C:/path/outside/the/repo/YOUR_TUNNEL_UUID.json
ingress:
  - hostname: cod-review.example.com
    service: http://127.0.0.1:8014
    originRequest:
      httpHostHeader: cod-review.example.com
  - service: http_status:404
```

Start it with `cloudflared tunnel --config <path-to-config.yml> run <tunnel-name>`.

### Assigned ngrok domain

1. Sign in to the [ngrok dashboard](https://dashboard.ngrok.com/), find
   the assigned hostname in [Domains](https://dashboard.ngrok.com/domains),
   and use that same hostname in Muse and Meta. Install the Windows agent
   from the [Microsoft Store](https://ngrok.com/download/windows).
2. Copy the [agent authtoken](https://dashboard.ngrok.com/get-started/your-authtoken)
   into local configuration. In PowerShell 7, this masked prompt avoids
   putting a token literal in shell history. The agent uses the token for
   this shell session. Start the loopback gateway with the assigned
   public origin before running the tunnel.

   ```powershell
   $env:NGROK_AUTHTOKEN = Read-Host -MaskInput 'ngrok authtoken'
   ngrok http http://127.0.0.1:8014 --url https://YOUR-ASSIGNED-HOSTNAME --inspect=false
   Remove-Item Env:NGROK_AUTHTOKEN
   ```

   Leave full traffic capture disabled in the ngrok dashboard. On the free
   plan, an initial browser visit to the QR or buyer page can show a **Visit
   Site** screen. Webhooks and other non-browser clients skip it. Rehearse
   the browser visit on the laptop and phone before class.
   [ngrok Free Plan Limits](https://ngrok.com/docs/pricing-limits/free-plan-limits) ·
   [ngrok traffic capture](https://ngrok.com/docs/gateway/security-dev-productivity/what-data-ngrok-can-see)

### Start the gateway and rehearse

1. Start the loopback gateway and keep it running during the rehearsal
   and class. Substitute the same hostname you registered in Muse.

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.presentation_mcp --public-origin https://cod-review.example.com
   ```

   Muse's connection supports the order, WhatsApp and QR tools over Streamable HTTP. The public
   QR card and buyer form require the five-minute signed link. The
   gateway checks the registered host, rejects unexpected browser origins
   on MCP requests, and requires the separate bearer key for the MCP
   endpoint. [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
2. Give a fresh Muse thread the numeric Shopify order ID. Open the
   returned QR card on the laptop and scan it with the buyer phone.
   Confirm that Muse reads back the new decision from the same order.
   Capture the working home run.

### Prompt for a fresh Muse thread

> Use the registered COD-Guard MCP server and inspect Shopify order
> ORDER_ID with `inspect_order`. When I ask for the test WhatsApp, call
> `send_whatsapp_verification` once for that ID. If we switch to QR,
> call `open_phone_verification` and open its card in Chrome. Wait for
> me to tap a choice on the phone. Then call
> `read_decision` for the same order and use the returned decision and
> source to explain what COD-Guard recorded.

### Independent tunnel check

Run the official-SDK client against the same stable HTTPS hostname with
a fresh checkout. It prints the card link, waits for the physical tap,
and prints the recorded phone decision. It reads the MCP key from the
private file or `COD_GUARD_PRESENTATION_MCP_KEY`.

```powershell
.\.venv\Scripts\python.exe -m scripts.check_presentation_mcp https://cod-review.example.com 4102
```

Check that Muse's fresh thread can discover the four presentation tools.
Use the registered hostname throughout. Changing the DNS tunnel target
can be done behind that hostname without changing Muse's server address.

## Live Meta WhatsApp test-number run

Use the test sender that already delivered to the presentation phone.
The live demonstration is a customer-initiated test conversation. Reply
buttons use Meta's interactive message format within the 24-hour window.
A cold-buyer demo would require an approved template on that WABA.
[Meta Cloud API reply-button request](https://www.postman.com/meta/whatsapp-business-platform/request/ne00kt6/send-reply-button)

1. In the laptop API's private environment, keep the existing
   `COD_GUARD_WHATSAPP_SYSTEM_USER_TOKEN` and fill the
   `COD_GUARD_PRESENTATION_META_*` entries from `.env.example`.
   Use the test WABA and test Phone Number ID, the app's signing secret,
   a separate random verify token, and the Graph API version displayed
   for the app. Match `COD_GUARD_PRESENTATION_PHONE` to the approved test
   recipient and the phone on the Shopify demo checkout. Restart the API.
2. For the authorized test WABA, subscribe to `messages` and verify
   `https://<presentation-hostname>/presentation/meta/webhook`. The
   named tunnel points to the same gateway as Muse. Coordinate with the
   app owner before changing an existing callback. If one already exists,
   get explicit approval before setting a temporary WABA-specific override.
   Agree on the test WABA, destination and restoration step. Leave the
   shared app-level callback and other WABAs untouched. Confirm that both the
   verification challenge and a real inbound message reach the new callback.
   [Meta WABA callback override](https://www.postman.com/meta/whatsapp-business-platform/request/l6a09ow/override-callback-url)
3. Send **START COD** from the approved phone to the test sender. COD-Guard
   opens the test window from the signed callback timestamp. Ask Muse to
   inspect the new Shopify order and call `send_whatsapp_verification`
   once. Show the real message with **Confirm** and **Cancel**. Meta's
   `accepted` response means it accepted submission. Use the phone to
   establish that it arrived.
4. Tap **Cancel** and ask Muse to call `read_decision`. Look for
   `HOLD_CANCEL` and source `presentation_whatsapp`. The portal shows
   **Classroom WhatsApp test number** under **Buyer evidence**. The
   signed callback is matched to the test sender, recipient, button and
   outbound message. Only the first eligible demo reply changes the
   decision, and it queues no Shopify fulfillment update.

The independent probe takes `--whatsapp` after the order ID. Use a fresh
checkout for each send. A timed-out or rejected submission remains a
single attempt, so check the Meta console and switch to QR or use a new
test checkout. **STOP** from the test phone closes the window and
invalidates outstanding buttons. The QR tool stays available to Muse.

## Chrome portal backup

Sign into the merchant portal as the configured demo store owner. Open
the same test checkout and choose **Open phone QR** under **Classroom
phone verification**. Scan and tap, then refresh **Buyer evidence**. This
route uses the portal login. It works even if Muse cannot connect.

To keep this backup independent of the public tunnel, connect both
devices to trusted Wi-Fi or a hotspot. Use the laptop's private IPv4
address in `COD_GUARD_PRESENTATION_PHONE_ORIGIN` on the merchant API
(for example, `http://192.168.1.20:8011`) and restart it. Start the
buyer-only relay on that interface.

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.presentation_phone_relay --bind 192.168.1.20
   ```

On the phone, open `http://192.168.1.20:8011/health` to check reachability.
Substitute the real laptop address in both places. If the classroom Wi-Fi
isolates devices, use the private hotspot you verified at home. The first
valid phone reply records a COD-Guard decision and audit entry. It leaves
Shopify fulfillment and outbound integration jobs alone.

### Optional manual WhatsApp handoff

The QR card can open WhatsApp with a prefilled message. Choose your own chat
and tap **Send** yourself, then open the same local link from the phone. This
uses your regular WhatsApp session. The browser page records the reply. In
class, call this a manual WhatsApp share or use the QR on its own.
[WhatsApp Click to Chat](https://faq.whatsapp.com/5913398998672934/)

## Recorded home run and offline check

Keep the recording of the verified home run locally on the presentation
laptop for the final classroom fallback.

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
