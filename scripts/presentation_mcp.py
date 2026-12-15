"""Serve the COD-Guard classroom tools on a loopback port for an HTTPS tunnel."""

import argparse
import hmac
import os
import re
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse
import uvicorn

from backend.app.presentation_card import render_card
from backend.app.presentation_link import META_CALLBACK_LIMIT, META_WEBHOOK, PAGE_HEADERS, TOKEN_PATTERN, presentation_origin
from scripts.presentation_agent import KEY_FILE
from scripts.presentation_phone_relay import forward_phone


MCP_KEY_FILE = KEY_FILE.with_name(".env.presentation-mcp")
KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}")
ShopifyOrderId = Annotated[str, Field(pattern=r"^[0-9]{1,20}$", description="Numeric Shopify Admin order ID")]


class NextAction(BaseModel):
    title: str
    reason: str


class OrderStatus(BaseModel):
    shopify_order_id: str
    decision: str
    queue_status: str
    verified: bool
    needs_review: bool
    intent: str | None
    verification_source: str | None
    next_action: NextAction | None = None


class DecisionReadback(OrderStatus):
    phone_reply_recorded: bool


class PhoneCard(BaseModel):
    shopify_order_id: str
    qr_card_url: str
    expires_in_seconds: int


class WhatsAppSubmission(BaseModel):
    shopify_order_id: str
    mode: str
    status: str


def mcp_origin(value):
    origin = presentation_origin(value)
    parts = urlsplit(origin)
    if parts.scheme == "https":
        if parts.port not in (None, 443) or parts.hostname.endswith(".trycloudflare.com"):
            raise ValueError("Use a stable HTTPS hostname on port 443 for Muse")
        return f"https://{parts.hostname}"
    return origin


def build_app(*, public_origin, api_port, port, mcp_key, api_key, api_transport=None):
    origin = mcp_origin(public_origin)
    if not all(KEY_PATTERN.fullmatch(key) for key in (mcp_key, api_key)) or hmac.compare_digest(mcp_key, api_key):
        raise ValueError("Set distinct random URL-safe MCP and local API keys of at least 43 characters")
    hosts = {urlsplit(origin).netloc, f"127.0.0.1:{port}", f"localhost:{port}"}
    if origin.startswith("https://"):
        hosts.add(f"{urlsplit(origin).hostname}:443")
    origins = {origin, f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    mcp = MCPServer("COD-Guard classroom", version="1.0.0", log_level="WARNING",
                    instructions="Use one Shopify test checkout. Open a QR only when the presenter requests it. "
                                 "The buyer chooses Confirm or Cancel on the phone. Read back the stored decision.")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    async def call_api(method, path):
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{api_port}", trust_env=False, timeout=10,
                                         transport=api_transport,
                                         headers={"Authorization": f"Bearer {api_key}"}) as client:
                response = await client.request(method, path)
        except httpx.HTTPError:
            raise ToolError("COD-Guard API is unavailable on the presentation laptop") from None
        if response.status_code == 404:
            raise ToolError("Shopify order not found in the configured presentation store")
        if response.status_code == 409:
            if path.endswith("/meta"):
                raise ToolError(response.json()["detail"])
            raise ToolError("Use an open and unreviewed COD checkout with the configured presentation phone")
        if not response.is_success:
            raise ToolError("Check the laptop's presentation API configuration")
        return response.json()

    @mcp.tool(annotations=read_only, structured_output=True)
    async def inspect_order(shopify_order_id: ShopifyOrderId) -> OrderStatus:
        """Look up the saved COD-Guard status of a test order before opening a QR."""
        return OrderStatus.model_validate(await call_api("GET", f"/presentation/orders/{shopify_order_id}"))

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, openWorldHint=False), structured_output=True)
    async def open_phone_verification(shopify_order_id: ShopifyOrderId) -> PhoneCard:
        """Create a five-minute QR card for the presenter to show to the buyer's phone."""
        issued = await call_api("POST", f"/presentation/orders/{shopify_order_id}/phone")
        token = issued["path"].removeprefix("/presentation/verify/")
        if not re.fullmatch(TOKEN_PATTERN, token):
            raise RuntimeError("COD-Guard returned an invalid phone link")
        return PhoneCard(shopify_order_id=shopify_order_id, qr_card_url=f"{origin}/presentation/card/{token}",
                         expires_in_seconds=issued["expires_in_seconds"])

    @mcp.tool(annotations=read_only, structured_output=True)
    async def read_decision(shopify_order_id: ShopifyOrderId) -> DecisionReadback:
        """Read the current order decision and check if it came from a classroom phone reply."""
        snapshot = await inspect_order(shopify_order_id)
        return DecisionReadback(**snapshot.model_dump(),
                                phone_reply_recorded=snapshot.verification_source in {
                                    "presentation_phone", "presentation_whatsapp",
                                })

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=False, openWorldHint=True), structured_output=True)
    async def send_whatsapp_verification(shopify_order_id: ShopifyOrderId) -> WhatsAppSubmission:
        """Send one Meta test-number message only after the presenter asks and messages START COD from the test phone."""
        return WhatsAppSubmission.model_validate(await call_api("POST", f"/presentation/orders/{shopify_order_id}/meta"))

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_request):
        return JSONResponse({"status": "ok"})

    @mcp.custom_route(META_WEBHOOK, methods=["GET", "POST"])
    async def meta_webhook(request):
        params, headers, body = None, {}, bytearray()
        if request.method == "GET":
            params = {key: request.query_params[key] for key in ("hub.mode", "hub.verify_token", "hub.challenge")
                      if key in request.query_params}
        else:
            async for chunk in request.stream():
                if len(body) + len(chunk) > META_CALLBACK_LIMIT:
                    return PlainTextResponse("Meta callback too large", 413)
                body.extend(chunk)
            headers["X-Hub-Signature-256"] = request.headers.get("X-Hub-Signature-256", "")
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=10, transport=api_transport) as client:
                upstream = await client.request(request.method, f"http://127.0.0.1:{api_port}{META_WEBHOOK}",
                                                params=params, content=bytes(body), headers=headers)
        except httpx.HTTPError:
            return PlainTextResponse("Meta callback upstream unavailable", 502)
        return PlainTextResponse(upstream.content, status_code=upstream.status_code,
                                 headers={"Content-Type": upstream.headers.get("content-type", "text/plain")})

    @mcp.custom_route("/presentation/verify/{token}", methods=["GET", "POST"])
    async def verify(request):
        token = request.path_params["token"]
        if not re.fullmatch(TOKEN_PATTERN, token):
            return PlainTextResponse("Phone link not found", 404, headers=PAGE_HEADERS)
        if request.method == "POST" and request.headers.get("origin") not in origins | {None}:
            return PlainTextResponse("Origin not allowed", 403, headers=PAGE_HEADERS)
        return await forward_phone(request, token, api_port, transport=api_transport)

    @mcp.custom_route("/presentation/card/{token}", methods=["GET"])
    async def card(request):
        token = request.path_params["token"]
        if not re.fullmatch(TOKEN_PATTERN, token):
            return PlainTextResponse("Phone link not found", 404, headers=PAGE_HEADERS)
        valid = await forward_phone(request, token, api_port, transport=api_transport)
        if valid.status_code != 200:
            return valid
        phone_url = f"{origin}/presentation/verify/{token}"
        csp = PAGE_HEADERS["Content-Security-Policy"] + "; img-src data:"
        return HTMLResponse(render_card(token.split(".", 1)[0], phone_url),
                            headers=PAGE_HEADERS | {"Content-Security-Policy": csp})

    app = mcp.streamable_http_app(
        json_response=True, stateless_http=True, max_request_body_size=8192,
        transport_security=TransportSecuritySettings(allowed_hosts=sorted(hosts), allowed_origins=sorted(origins)),
    )

    async def restrict_tunnel(request: Request, next_app):
        if request.headers.get("host") not in hosts:
            return PlainTextResponse("Host not allowed", 421)
        if request.url.path.rstrip("/") == "/mcp":
            if request.headers.get("origin") not in origins | {None}:
                return PlainTextResponse("Origin not allowed", 403)
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode("latin-1"), mcp_key.encode()):
                return PlainTextResponse("Presentation MCP key required", 401,
                                         headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
        response = await next_app(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(BaseHTTPMiddleware, dispatch=restrict_tunnel)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-origin", required=True)
    parser.add_argument("--port", type=int, default=8014)
    parser.add_argument("--api-port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.api_port <= 65535 or args.api_port == args.port:
        parser.error("Supply distinct valid gateway and API ports")
    try:
        mcp_key = os.environ.get("COD_GUARD_PRESENTATION_MCP_KEY") or MCP_KEY_FILE.read_text(encoding="utf-8-sig").strip()
        api_key = os.environ.get("COD_GUARD_PRESENTATION_KEY") or KEY_FILE.read_text(encoding="utf-8-sig").strip()
        app = build_app(public_origin=args.public_origin, port=args.port, api_port=args.api_port,
                        mcp_key=mcp_key, api_key=api_key)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Presentation MCP setup: {exc}\n")
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
