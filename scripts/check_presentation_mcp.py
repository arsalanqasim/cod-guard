"""Rehearse an operator summary or a test phone reply over the real MCP endpoint."""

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


OPERATOR_TOOLS = {"summarize_orders", "list_orders", "get_shopify_intake_status", "list_operator_activity"}
CLASSROOM_TOOLS = {"inspect_order", "open_phone_verification", "read_decision", "send_whatsapp_verification"}


async def call(session, name, order):
    return await call_tool(session, name, shopify_order_id=order)


async def call_tool(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    if result.is_error or result.structured_content is None:
        raise RuntimeError(f"Tool {name} failed: {result.content}")
    return result.structured_content


async def rehearse(origin, order, key, *, whatsapp=False, expect_confirmed=False):
    url = f"{origin}/mcp"
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=15, trust_env=False) as http:
        async with streamable_http_client(url, http_client=http) as (incoming, outgoing):
            async with ClientSession(incoming, outgoing) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                if tools != OPERATOR_TOOLS | CLASSROOM_TOOLS:
                    raise RuntimeError(f"Unexpected tool list: {sorted(tools)}")
                if order is None:
                    summary = await call_tool(session, "summarize_orders")
                    orders = await call_tool(session, "list_orders", view="buyer_cancelled", limit=5)
                    intake = await call_tool(session, "get_shopify_intake_status")
                    activity = await call_tool(session, "list_operator_activity", limit=10)
                    for tool in OPERATOR_TOOLS - {"list_operator_activity"}:
                        if not any(event["tool"] == tool and event["phase"] == "succeeded"
                                   for event in activity["events"]):
                            raise RuntimeError(f"Missing successful audit event for {tool}")
                    snapshot = {"summary": summary, "buyer_cancelled_orders": orders, "shopify_intake": intake}
                    if orders["orders"]:
                        snapshot["first_buyer_cancellation"] = await call(
                            session, "read_decision", orders["orders"][0]["shopify_order_id"])
                    print(json.dumps(snapshot, indent=2), flush=True)
                    return
                before = await call(session, "inspect_order", order)
                if expect_confirmed:
                    decision = await call(session, "read_decision", order)
                    summary = await call_tool(session, "summarize_orders")
                    if (not before["shopify_test_order"] or not decision["verified"]
                            or decision["intent"] != "CONFIRM" or decision["decision"] != "SHIP"
                            or decision["verification_source"] != "presentation_whatsapp"
                            or summary["buyer_confirmed"] < 1):
                        raise RuntimeError("The requested test order has no verified WhatsApp Confirm tap")
                    print(json.dumps({"order": decision, "summary": summary}, indent=2), flush=True)
                    return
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
    parser.add_argument("order", nargs="?", help="Omit for the read-only operator summary")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--whatsapp", action="store_true", help="Manually send one Meta test message after START COD")
    mode.add_argument("--expect-confirmed", action="store_true", help="Read back a WhatsApp Confirm tap and store summary")
    args = parser.parse_args()
    if args.order is None and (args.whatsapp or args.expect_confirmed):
        parser.error("This mode requires a numeric Shopify Admin order ID")
    if args.order is not None and not re.fullmatch(r"[0-9]{1,20}", args.order):
        parser.error("Supply the numeric Shopify Admin order ID")
    try:
        key = os.environ.get("COD_GUARD_PRESENTATION_MCP_KEY") or MCP_KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if not KEY_PATTERN.fullmatch(key):
            raise ValueError("Configure the dedicated presentation MCP key")
        asyncio.run(rehearse(args.origin, args.order, key, whatsapp=args.whatsapp,
                             expect_confirmed=args.expect_confirmed))
    except KeyboardInterrupt:
        return
    except Exception as exc:
        parser.exit(1, f"MCP rehearsal failed: {exc}\n")


if __name__ == "__main__":
    main()
