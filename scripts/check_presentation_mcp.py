"""Rehearse a fresh test order over the real MCP endpoint and wait for a phone reply."""

import argparse
import asyncio
import json
import os
import re
from time import monotonic

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from scripts.presentation_mcp import KEY_PATTERN, MCP_KEY_FILE, mcp_origin


async def call(session, name, order):
    result = await session.call_tool(name, {"shopify_order_id": order})
    if result.is_error or result.structured_content is None:
        raise RuntimeError(f"Tool {name} failed: {result.content}")
    return result.structured_content


async def rehearse(origin, order, key, *, whatsapp=False):
    url = f"{origin}/mcp"
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=15, trust_env=False) as http:
        async with streamable_http_client(url, http_client=http) as (incoming, outgoing):
            async with ClientSession(incoming, outgoing) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                if tools != {"inspect_order", "open_phone_verification", "read_decision", "send_whatsapp_verification"}:
                    raise RuntimeError(f"Unexpected tool list: {sorted(tools)}")
                before = await call(session, "inspect_order", order)
                print(json.dumps(before, indent=2), flush=True)
                if whatsapp:
                    result = await call(session, "send_whatsapp_verification", order)
                    print(json.dumps(result, indent=2), flush=True)
                    if result["status"] == "rejected":
                        raise RuntimeError("Meta rejected the send. Check the test-account console.")
                    deadline = monotonic() + 300
                else:
                    qr = await call(session, "open_phone_verification", order)
                    print(f"Open the QR card and scan from the test phone. {qr['qr_card_url']}", flush=True)
                    deadline = monotonic() + qr["expires_in_seconds"]
                while monotonic() < deadline:
                    await asyncio.sleep(2)
                    decision = await call(session, "read_decision", order)
                    expected_source = "presentation_whatsapp" if whatsapp else "presentation_phone"
                    if decision["verification_source"] == expected_source:
                        print(json.dumps(decision, indent=2), flush=True)
                        return
                raise RuntimeError("The test phone did not submit a reply before the link expired")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", type=mcp_origin)
    parser.add_argument("order")
    parser.add_argument("--whatsapp", action="store_true", help="Send one Meta test message after START COD")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{1,20}", args.order):
        parser.error("Supply the numeric Shopify Admin order ID")
    try:
        key = os.environ.get("COD_GUARD_PRESENTATION_MCP_KEY") or MCP_KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError("Configure the dedicated presentation MCP key")
        asyncio.run(rehearse(args.origin, args.order, key, whatsapp=args.whatsapp))
    except KeyboardInterrupt:
        return
    except Exception as exc:
        parser.exit(1, f"MCP rehearsal failed: {exc}\n")


if __name__ == "__main__":
    main()
