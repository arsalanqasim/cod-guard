# COD-Guard classroom run

Open with the 25+ Shopify stores Arsalan worked on for a Slovenian client.
Describe the COD refusals he saw. Follow one test checkout across Shopify
Admin, the COD-Guard portal, Muse, and the buyer's phone. Ask Muse to open a
verification link, scan it and tap **Cancel order**, then ask Muse why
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

1. Choose one hostname under a domain you control. Register it once in
   Muse as `https://<presentation-hostname>/mcp` using **Streamable HTTP**
   on HTTPS port 443. Add `Authorization: Bearer <presentation-MCP-key>`
   through Muse's secure header setup. Generate a separate random URL-safe
   MCP key of at least 43 characters and place only that key in the
   ignored `.env.presentation-mcp` file on the laptop. The gateway uses
   the local API key internally.
2. Point a named HTTPS tunnel at `http://127.0.0.1:8014`. With a
   Cloudflare-managed zone, create a named tunnel and map the permanent
   hostname to it with `cloudflared tunnel route dns <tunnel-name> <presentation-hostname>`.
   Configure ingress for exactly that hostname, with `http_status:404`
   as the last ingress rule. Run the named tunnel with its configuration.
   Keep the merchant API port outside this tunnel.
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
3. Start the loopback gateway and keep it running during the rehearsal
   and class. Substitute the same hostname you registered in Muse.

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.presentation_mcp --public-origin https://cod-review.example.com
   ```

   Muse's connection supports three tools over Streamable HTTP. The public
   QR card and buyer form require the five-minute signed link. The
   gateway checks the registered host, rejects unexpected browser origins
   on MCP requests, and requires the separate bearer key for the MCP
   endpoint. [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
4. Give a fresh Muse thread the numeric Shopify order ID. Open the
   returned QR card on the laptop and scan it with the buyer phone.
   Confirm that Muse reads back the new decision from the same order.
   Capture the working home run.

### Prompt for a fresh Muse thread

> Use the registered COD-Guard MCP server and inspect Shopify order
> ORDER_ID with `inspect_order`. When I ask for the phone QR, call
> `open_phone_verification` for that ID and open the returned QR card
> in Chrome. Wait for me to tap a choice on the phone. Then call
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

Check that Muse's fresh thread can discover the same three tools.
Use the registered hostname throughout. Changing the DNS tunnel target
can be done behind that hostname without changing Muse's server address.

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
