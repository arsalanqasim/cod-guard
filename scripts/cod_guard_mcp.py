"""Product-grade MCP server connecting Muse to COD-Guard with two-tier approval guardrails."""
import argparse
import hmac
import os
import re
import secrets
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
import uvicorn


KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}")
APPROVAL_TTL_SECONDS = 300


def _origin(value: str) -> tuple[str, set[str], set[str]]:
    parsed = urlsplit(value.strip().rstrip("/"))
    if parsed.scheme not in ("https", "http") or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Use a bare origin such as https://your-tunnel.example.com")
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Non-loopback MCP origins must use HTTPS")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return origin, {parsed.netloc}, {origin}


def build_app(
    *,
    public_origin: str,
    api_base: str = "http://127.0.0.1:8000",
    port: int = 8014,
    mcp_key: str,
    agent_key: str,
    api_transport: httpx.AsyncBaseTransport | None = None,
    clock=time.monotonic,
):
    if not KEY_PATTERN.fullmatch(mcp_key):
        raise ValueError("COD_GUARD_MCP_KEY must be 43-128 URL-safe characters")
    if not agent_key.startswith("cgk_"):
        raise ValueError("COD_GUARD_AGENT_KEY must be a scoped agent:mcp key starting with cgk_")

    origin, hosts, origins = _origin(public_origin)
    hosts.update({f"127.0.0.1:{port}", f"localhost:{port}"})
    origins.update({f"http://127.0.0.1:{port}", f"http://localhost:{port}"})

    pending: dict[str, dict] = {}
    mcp = MCPServer("COD-Guard Muse Agent")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    def _prune():
        now_ts = clock()
        for tok in [k for k, v in pending.items() if v["expires_at"] <= now_ts]:
            pending.pop(tok, None)

    async def call_api(method: str, path: str, *, params: dict | None = None, body: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {agent_key}"}
        async with httpx.AsyncClient(base_url=api_base.rstrip("/"), trust_env=False, timeout=15,
                                     transport=api_transport) as client:
            resp = await client.request(method, path, params=params, json=body, headers=headers)
        if resp.status_code == 409:
            try:
                data = resp.json()
            except ValueError:
                data = {"detail": resp.text}
            detail = data.get("detail")
            if isinstance(detail, dict) and detail.get("requires_approval"):
                return {"status": "requires_approval", **detail}
            raise ToolError(str(detail or "Action blocked by COD-Guard policy"))
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            raise ToolError(f"COD-Guard API {resp.status_code}: {detail}")
        return resp.json()

    @mcp.tool(annotations=read_only)
    async def summarize_store() -> dict:
        """Return store queue counts, pending buyer requests, and contact mode."""
        return await call_api("GET", "/v1/agent/summary")

    @mcp.tool(annotations=read_only)
    async def list_orders(
        view: Literal["queue", "packing", "conflicts", "closed", "all"] = "queue",
        search: str = "",
        limit: int = 25,
    ) -> dict:
        """List merchant orders with masked phone numbers, risk zone, and decision status."""
        return await call_api("GET", "/v1/agent/orders", params={"view": view, "search": search, "limit": limit})

    @mcp.tool(annotations=read_only)
    async def inspect_order(order_id: str) -> dict:
        """Inspect one order including risk score, coverage, profit advice, messages, and WhatsApp window."""
        return await call_api("GET", f"/v1/agent/orders/{order_id}")

    @mcp.tool(annotations=read_only)
    async def get_profit_advice(order_id: str) -> dict:
        """Return profit-aware action comparison (tagged heuristic_prior vs learned_model) for an order."""
        order = await call_api("GET", f"/v1/agent/orders/{order_id}")
        return {"order_id": order_id, "profit_advice": order.get("profit_advice")}

    @mcp.tool(annotations=read_only)
    async def get_courier_benchmarks(city: str = "") -> dict:
        """Return historical courier delivery rates, Wilson 95% intervals, and low-sample warnings."""
        params = {"city": city} if city else None
        return await call_api("GET", "/v1/agent/couriers", params=params)

    @mcp.tool(annotations=read_only)
    async def list_buyer_requests() -> dict:
        """List pending or reopened private buyer requests and complaints."""
        return await call_api("GET", "/v1/agent/buyer-requests")

    @mcp.tool(annotations=read_only)
    async def list_whatsapp_conversations(limit: int = 25) -> dict:
        """List WhatsApp threads with opt-in and 24-hour customer-service window status."""
        return await call_api("GET", "/v1/agent/whatsapp/conversations", params={"limit": limit})

    @mcp.tool(annotations=read_only)
    async def get_whatsapp_conversation(order_id: str) -> dict:
        """Read the full WhatsApp message thread and 24-hour reply window for one order."""
        return await call_api("GET", f"/v1/agent/whatsapp/conversations/{order_id}")

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, openWorldHint=True))
    async def send_whatsapp_reply(order_id: str, message: str) -> dict:
        """Tier 1: Reply directly to safe buyer Q&A inside Meta's 24h window.

        COD-Guard blocks discounts, refunds, price changes, payment details, cancellations,
        or shipping promises. If blocked, use prepare_action(action_type='whatsapp_reply_approved')
        to request explicit merchant approval first.
        """
        result = await call_api("POST", f"/v1/agent/whatsapp/conversations/{order_id}/reply",
                                body={"text": message, "approved": False})
        if result.get("status") == "requires_approval":
            return {
                "sent": False,
                "requires_approval": True,
                "triggers": result.get("triggers", []),
                "message": "Blocked by money/commitment guardrail. Ask the merchant explicitly using prepare_action(action_type='whatsapp_reply_approved').",
            }
        return {"sent": True, **result}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, openWorldHint=False))
    async def prepare_action(
        action_type: Literal[
            "whatsapp_reply_approved",
            "record_reply",
            "queue_verification",
            "issue_buyer_link",
            "recovery_step",
            "handle_buyer_case",
            "record_outcome",
        ],
        order_id: str,
        text: str = "",
        channel: Literal["whatsapp", "calls"] = "whatsapp",
        reason: Literal["unavailable", "address", "carrier", "damaged", "disputed", "other"] = "other",
        failure_category: str = "",
        recovery_action: Literal["review", "approved", "relayed", "closed"] = "review",
        revision: int = 0,
        case_id: str = "",
        case_status: Literal["handled", "declined"] = "handled",
        response: str = "",
        outcome: Literal["", "delivered", "returned", "refused"] = "",
    ) -> dict:
        """Tier 2 step 1: Preview an action involving money, dispatch, or order state and issue a 5-min approval token."""
        _prune()
        payload = {
            "action_type": action_type,
            "order_id": order_id,
            "text": text,
            "channel": channel,
            "reason": reason,
            "failure_category": failure_category or None,
            "recovery_action": recovery_action,
            "revision": revision,
            "case_id": case_id,
            "case_status": case_status,
            "response": response,
            "outcome": outcome or None,
        }
        token = f"apr_{secrets.token_urlsafe(24)}"
        pending[token] = {"expires_at": clock() + APPROVAL_TTL_SECONDS, "payload": payload}
        return {
            "approval_token": token,
            "expires_in_seconds": APPROVAL_TTL_SECONDS,
            "preview": payload,
            "warning": "No change has been made yet. Show this preview to the merchant and only call confirm_action after they explicitly approve.",
        }

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True, openWorldHint=True))
    async def confirm_action(approval_token: str) -> dict:
        """Tier 2 step 2: Execute a previously prepared action once using its single-use approval token."""
        _prune()
        entry = pending.pop(approval_token, None)
        if not entry:
            raise ToolError("Approval token is unknown, expired, or already used. Prepare the action again.")
        p = entry["payload"]
        if p["action_type"] == "whatsapp_reply_approved":
            return await call_api(
                "POST",
                f"/v1/agent/whatsapp/conversations/{p['order_id']}/reply",
                body={"text": p["text"], "approved": True},
            )
        body = {
            "action": p["action_type"],
            "text": p["text"],
            "channel": p["channel"],
            "reason": p["reason"],
            "failure_category": p["failure_category"],
            "recovery_action": p["recovery_action"],
            "revision": p["revision"],
            "case_id": p["case_id"],
            "case_status": p["case_status"],
            "response": p["response"],
            "outcome": p["outcome"],
        }
        return await call_api("POST", f"/v1/agent/orders/{p['order_id']}/action", body=body)

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, openWorldHint=False))
    async def cancel_action(approval_token: str) -> dict:
        """Cancel a pending Tier 2 approval token without making any change."""
        removed = pending.pop(approval_token, None) is not None
        return {"cancelled": removed}

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request):
        return JSONResponse({"status": "ok", "service": "cod-guard-muse-mcp"})

    app = mcp.streamable_http_app(
        json_response=True,
        stateless_http=True,
        max_request_body_size=16384,
        transport_security=TransportSecuritySettings(allowed_hosts=sorted(hosts), allowed_origins=sorted(origins)),
    )

    async def auth_middleware(request: Request, next_app):
        if request.headers.get("host") not in hosts:
            return PlainTextResponse("Host not allowed", 421)
        if request.url.path.rstrip("/") == "/mcp":
            if request.headers.get("origin") not in origins | {None}:
                return PlainTextResponse("Origin not allowed", 403)
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode("latin-1"), mcp_key.encode()):
                return PlainTextResponse("COD-Guard MCP key required", 401,
                                         headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
        response = await next_app(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=auth_middleware)
    app.state.pending_approvals = pending
    app.state.mcp = mcp
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-origin", default="http://127.0.0.1:8014")
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    parser.add_argument("--port", type=int, default=8014)
    args = parser.parse_args()
    mcp_key = os.environ.get("COD_GUARD_MCP_KEY", "").strip()
    agent_key = os.environ.get("COD_GUARD_AGENT_KEY", "").strip()
    try:
        app = build_app(public_origin=args.public_origin, api_base=args.api_base,
                        port=args.port, mcp_key=mcp_key, agent_key=agent_key)
    except ValueError as exc:
        parser.exit(1, f"Muse MCP configuration error: {exc}\n")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
