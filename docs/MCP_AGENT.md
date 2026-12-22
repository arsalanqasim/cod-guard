# Muse AI Agent Integration (MCP)

COD-Guard exposes a dedicated **Model Context Protocol (MCP)** gateway ([`scripts/cod_guard_mcp.py`](../scripts/cod_guard_mcp.py)) so store owners can connect **Muse** over HTTPS and manage their queue from a phone — asking for store summaries, inspecting orders, reading buyer WhatsApp threads, answering routine Urdu/Roman Urdu/English questions directly, and approving money or dispatch actions with explicit permission.

## Two-tier guardrail model

| Tier | What Muse can do | Approval required? |
| --- | --- | --- |
| **Read-only** | `summarize_store`, `list_orders`, `inspect_order`, `get_profit_advice`, `get_courier_benchmarks`, `list_buyer_requests`, `list_whatsapp_conversations`, `get_whatsapp_conversation` | No (masked phones, tenant-scoped) |
| **Tier 1 — Safe WhatsApp Q&A** | `send_whatsapp_reply(order_id, message)` inside Meta's **24-hour inbound buyer window** when the buyer has not opted out | No — **blocked automatically** if the reply mentions discounts, prices, freebies, refunds, returns, JazzCash/Easypaisa/bank instructions, cancellations, or shipping promises |
| **Tier 2 — Money, dispatch & order state** | `prepare_action(...)` → merchant confirms on phone → `confirm_action(approval_token)` (`whatsapp_reply_approved`, `record_reply`, `queue_verification`, `issue_buyer_link`, `recovery_step`, `handle_buyer_case`, `record_outcome`) | **Yes** — single-use 5-minute `approval_token` bound to exact action and parameters |

Direct Tier 1 replies never modify an order's dispatch decision, COD amount, address, or outcome.

## Setup

1. In the **Merchant Portal**, open **Connections → ERP and webhooks** and create a scoped API key with scope **`agent:mcp`**. (Never share owner session cookies with the MCP gateway.)
2. Generate a random gateway secret (43–128 URL-safe characters) for `COD_GUARD_MCP_KEY`:
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(36))"
   ```
3. Set environment variables and start the gateway behind your HTTPS tunnel (for example, ngrok or Cloudflare Tunnel):
   ```powershell
   $env:COD_GUARD_AGENT_KEY = "cgk_<tenant>.<secret>"
   $env:COD_GUARD_MCP_KEY = "<generated-gateway-secret>"
   .\.venv\Scripts\python.exe scripts/cod_guard_mcp.py --public-origin https://your-tunnel.example.com --api-base http://127.0.0.1:8000 --port 8014
   ```
4. Connect Muse to `https://your-tunnel.example.com/mcp` using `Authorization: Bearer <COD_GUARD_MCP_KEY>`.

## Operating notes & limits

- When `COD_GUARD_LIVE_BUYER_CONTACT=0` (default local/demo mode), WhatsApp replies are recorded as `mode: "simulated"` in the order thread so you can rehearse the full Muse workflow safely with zero external charges.
- Live outbound sends require a verified Meta WhatsApp Business configuration and an open 24-hour customer service window triggered by an inbound buyer message.
- Pending `approval_token` previews live in gateway memory and expire after 5 minutes (or immediately on `confirm_action` / `cancel_action`). Restarting the gateway clears all unconfirmed approvals.
- Every action writes an audit event under the `agent:mcp` key actor (for example, `muse_whatsapp_reply_direct`, `muse_whatsapp_reply_approved`, `muse_record_reply`).
