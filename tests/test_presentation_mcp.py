"""Verify the SDK and signed phone form through the dedicated tunnel gateway."""

import base64
import hmac
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from scripts import presentation_mcp, rehearse_presentation as demo
from scripts.check_presentation_mcp import CLASSROOM_TOOLS, OPERATOR_TOOLS, call, call_tool
from connector_orders import StorefrontSnapshot, ingest, CLOSED, OPEN
import presentation_meta
from records import write


ORIGIN = "https://cod-review.example.test"
CORE_KEY = "a" * 43
MCP_KEY = "b" * 43


class PresentationMCPTests(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(demo.api.service, "STATE_PATH", Path(folder) / "state.json"))
        self.enterContext(patch.dict(os.environ, demo.settings() | {
            "COD_GUARD_PRESENTATION_KEY": CORE_KEY,
            "COD_GUARD_PRESENTATION_TENANT": demo.TENANT,
            "COD_GUARD_PRESENTATION_SHOP": demo.STORE,
            "COD_GUARD_PRESENTATION_PHONE": f"+{demo.PHONE}",
        }))
        with TestClient(demo.api.app, headers={"Authorization": f"Bearer {demo.OPERATOR_KEY}"}) as setup:
            self.order_id = demo.shopify_checkout(setup)
        self.gateway = presentation_mcp.build_app(
            public_origin=ORIGIN, api_port=8000, port=8014, mcp_key=MCP_KEY, api_key=CORE_KEY,
            api_transport=httpx.ASGITransport(app=demo.api.app),
        )

    async def test_sdk_inspect_card_phone_cancel_and_read_back(self):
        async with self.gateway.router.lifespan_context(self.gateway), httpx2.AsyncClient(
            base_url=ORIGIN, transport=httpx2.ASGITransport(app=self.gateway),
            headers={"Authorization": f"Bearer {MCP_KEY}"},
        ) as http:
            async with streamable_http_client(f"{ORIGIN}/mcp", http_client=http) as (incoming, outgoing):
                async with ClientSession(incoming, outgoing) as session:
                    await session.initialize()
                    tools = {tool.name for tool in (await session.list_tools()).tools}
                    self.assertEqual(tools, OPERATOR_TOOLS | CLASSROOM_TOOLS)
                    before = await call(session, "inspect_order", "1001")
                    self.assertFalse(before["verified"])
                    self.assertNotIn(demo.PHONE, json.dumps(before))
                    qr = await call(session, "open_phone_verification", "1001")
                    self.assertTrue(qr["qr_card_url"].startswith(ORIGIN + "/presentation/card/"))
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.gateway)) as browser:
                        card = await browser.get(qr["qr_card_url"])
                        self.assertEqual(card.status_code, 200)
                        self.assertIn("data:image/png;base64,", card.text)
                        self.assertNotIn(MCP_KEY, card.text)
                        phone_url = qr["qr_card_url"].replace("/card/", "/verify/")
                        form = await browser.get(phone_url)
                        self.assertIn("Cancel order", form.text)
                        self.assertEqual((await browser.post(phone_url, data={"choice": "cancel"},
                                                            headers={"Origin": "https://other.example.test"})).status_code, 403)
                        self.assertFalse((await call(session, "read_decision", "1001"))["phone_reply_recorded"])
                        reply = await browser.post(phone_url, data={"choice": "cancel"}, headers={"Origin": ORIGIN})
                        self.assertIn("Order cancelled", reply.text)
                        self.assertEqual((await browser.post(phone_url, data={"choice": "confirm"})).status_code, 409)
                    after = await call(session, "read_decision", "1001")
                    self.assertEqual((after["decision"], after["phone_reply_recorded"]), ("HOLD_CANCEL", True))
                    summary = await call_tool(session, "summarize_orders")
                    self.assertEqual((summary["total"], summary["open"], summary["closed"],
                                      summary["buyer_cancelled"], summary["hold_cancel"]), (1, 1, 0, 1, 1))
                    page = await call_tool(session, "list_orders", view="buyer_cancelled")
                    self.assertEqual(page["orders"][0]["recorded_decision"], "HOLD_CANCEL")

    async def test_operator_scope_pagination_redaction_and_activity(self):
        path = demo.api.service.STATE_PATH
        order = demo.api.service.get_order(self.order_id, demo.TENANT)
        order["customer_name"] = "Private customer"
        order["product"] = "Private order product"
        scoped = (demo.TENANT, "SHOPIFY", demo.STORE)
        ingest(path, scoped, [StorefrontSnapshot("99", OPEN, None, order),
                              StorefrontSnapshot("100", OPEN, None, order),
                              StorefrontSnapshot("100", CLOSED, "2026-12-15T00:00:00+00:00")], "test")
        ingest(path, (demo.TENANT, "SHOPIFY", "other.myshopify.com"),
               [StorefrontSnapshot("9999", OPEN, None, order)], "test")
        ingest(path, ("unrelated-tenant", "SHOPIFY", demo.STORE),
               [StorefrontSnapshot("8888", OPEN, None, order)], "test")
        with write(path, tenant_id=demo.TENANT) as db:
            db.execute("UPDATE connector_state SET last_error=? WHERE tenant_id=? AND account=?",
                       ("Private upstream payload", demo.TENANT, demo.STORE))

        async with self.gateway.router.lifespan_context(self.gateway), httpx2.AsyncClient(
            base_url=ORIGIN, transport=httpx2.ASGITransport(app=self.gateway),
            headers={"Authorization": f"Bearer {MCP_KEY}"},
        ) as http:
            async with streamable_http_client(f"{ORIGIN}/mcp", http_client=http) as (incoming, outgoing):
                async with ClientSession(incoming, outgoing) as session:
                    await session.initialize()
                    tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                    self.assertTrue(all(tools[name].annotations.read_only_hint for name in OPERATOR_TOOLS))
                    summary = await call_tool(session, "summarize_orders")
                    self.assertEqual((summary["total"], summary["open"], summary["closed"],
                                      summary["awaiting_verification"]), (3, 2, 1, 2))
                    first = await call_tool(session, "list_orders", limit=1)
                    second = await call_tool(session, "list_orders", limit=2, before=first["next_before"])
                    ordered = first["orders"] + second["orders"]
                    self.assertEqual([row["shopify_order_id"] for row in ordered], ["1001", "100", "99"])
                    self.assertIsNone(second["next_before"])
                    self.assertEqual((await call_tool(session, "list_orders", view="closed"))["orders"],
                                     [ordered[1]])
                    self.assertIsNone(ordered[0]["recorded_decision"])
                    result = await call_tool(session, "get_shopify_intake_status")
                    self.assertTrue(result["intake_error_recorded"])
                    self.assertTrue(result["last_webhook_utc"])
                    self.assertNotIn("Private", json.dumps([ordered, result]))
                    self.assertNotIn(demo.PHONE, json.dumps(ordered))
                    with self.assertRaisesRegex(RuntimeError, "not found"):
                        await call(session, "inspect_order", "9999")
                    page = await call_tool(session, "list_operator_activity", limit=3)
                    events = page["events"]
                    self.assertEqual([event["phase"] for event in events], ["started", "failed", "started"])
                    self.assertEqual(events[1]["call_id"], events[2]["call_id"])
                    self.assertIsNone(events[1]["shopify_order_id"])
                    earlier = await call_tool(session, "list_operator_activity", before=page["next_before"])
                    self.assertTrue(any(event["tool"] == "summarize_orders" and event["phase"] == "succeeded"
                                        for event in earlier["events"]))
                    self.assertTrue((await session.call_tool("list_orders", {"limit": 51})).is_error)

    async def test_gateway_checks_host_origin_bearer_and_does_not_publish_core(self):
        async with self.gateway.router.lifespan_context(self.gateway), httpx.AsyncClient(
            base_url=ORIGIN, transport=httpx.ASGITransport(app=self.gateway),
        ) as client:
            self.assertEqual((await client.post("/mcp", json={})).status_code, 401)
            wrong_key = {"Authorization": f"Bearer {CORE_KEY}"}
            self.assertEqual((await client.post("/mcp", json={}, headers=wrong_key)).status_code, 401)
            self.assertEqual((await client.post("/mcp", headers={"Origin": "https://elsewhere.example.test"})).status_code, 403)
            self.assertEqual((await client.get("/health", headers={"Host": "spoofed.example.test"})).status_code, 421)
            self.assertEqual((await client.get("/orders")).status_code, 404)
            self.assertEqual((await client.post("/presentation/orders/1001/send")).status_code, 404)
            self.assertEqual((await client.get("/presentation/card/1001.100." + "c" * 64)).status_code, 404)

    async def test_signed_shopify_test_order_reaches_portal_and_mcp(self):
        secret = "dedicated-shopify-test-fixture"
        payload = {
            "id": 1002, "test": True, "currency": "PKR", "financial_status": "paid",
            "payment_gateway_names": ["bogus"], "total_price": "999.00",
            "shipping_address": {"phone": f"+{demo.PHONE}", "name": "Demo Buyer"},
            "line_items": [{"title": "Demo Parcel", "quantity": 1}],
        }
        path = "/presentation/shopify/webhook"

        async def send(client, event, *, shop=demo.STORE, signing_secret=secret, topic="orders/create"):
            body = json.dumps(event).encode()
            signature = base64.b64encode(hmac.digest(signing_secret.encode(), body, "sha256")).decode()
            return await client.post(path, content=body, headers={
                "X-Shopify-Hmac-Sha256": signature, "X-Shopify-Shop-Domain": shop, "X-Shopify-Topic": topic,
            })

        meta = presentation_meta.Meta("11", "22", "fixture-secret", "fixture-verify", "fixture-token", "v27.0")
        with patch.dict(os.environ, COD_GUARD_PRESENTATION_SHOPIFY_SECRET=secret), patch.object(
                presentation_meta, "_meta", return_value=meta), patch.object(presentation_meta, "_graph", side_effect=[
                    httpx.Response(200, json={"messages": [{"id": "wamid.auto-confirm"}]}),
                    httpx.Response(200, json={"messages": [{"id": "wamid.auto-text"}]}),
                    httpx.Response(200, json={"messages": [{"id": "wamid.clarification"}]}),
                ]) as graph:
            config = presentation_meta.presentation_settings()
            scope = presentation_meta._scope(config, meta)
            presentation_meta._message(config, meta, scope, {"from": demo.PHONE, "type": "text",
                "timestamp": str(int(time())), "text": {"body": "START COD"}})
            async with self.gateway.router.lifespan_context(self.gateway), httpx.AsyncClient(
                base_url=ORIGIN, transport=httpx.ASGITransport(app=self.gateway),
            ) as client:
                self.assertEqual((await send(client, payload, signing_secret="wrong")).status_code, 401)
                self.assertEqual((await send(client, payload, shop="other.myshopify.com")).status_code, 401)
                wrong_phone = payload | {"shipping_address": {"phone": "+923111111111"}}
                self.assertEqual((await send(client, wrong_phone)).json()["queued"], 0)
                self.assertEqual((await send(client, payload | {"test": False})).json()["queued"], 0)
                self.assertEqual((await send(client, payload)).json()["queued"], 1)
                self.assertEqual((await send(client, payload)).json()["queued"], 0)
                graph.assert_called_once()
                button = graph.call_args.args[1]["interactive"]["action"]["buttons"][0]["reply"]["id"]
                risky = payload | {"id": 1003, "total_price": "22000.00", "created_at": "2026-12-16T02:00:00+05:00",
                                   "shipping_address": {"phone": f"+{demo.PHONE}", "name": "Fixture",
                                                        "address1": "Near school, Multan", "city": "Lahore"},
                                   "line_items": [{"title": "Demo Parcel", "quantity": 6}]}
                self.assertEqual((await send(client, risky)).json()["queued"], 1)
                self.assertEqual(graph.call_count, 2)
                with TestClient(demo.api.app, headers={"Authorization": f"Bearer {demo.OPERATOR_KEY}"}) as portal:
                    test_order, = [item for item in portal.get("/orders").json() if item["source_order_id"] == "1002"]
                    self.assertEqual(test_order["product"], "[Shopify test order] Demo Parcel")
                async with httpx2.AsyncClient(
                    base_url=ORIGIN, transport=httpx2.ASGITransport(app=self.gateway),
                    headers={"Authorization": f"Bearer {MCP_KEY}"},
                ) as mcp_client:
                    async with streamable_http_client(f"{ORIGIN}/mcp", http_client=mcp_client) as (incoming, outgoing):
                        async with ClientSession(incoming, outgoing) as session:
                            await session.initialize()
                            order = await call(session, "inspect_order", "1002")
                            self.assertTrue(order["shopify_test_order"])
                            self.assertEqual(order["queue_status"], "open")
                            self.assertEqual(order["whatsapp_status"], "accepted")
                            self.assertEqual(order["risk"]["implemented_checks"], 18)
                            self.assertEqual(order["implemented_action_count"], 26)
                            risky_order = await call(session, "inspect_order", "1003")
                            self.assertEqual(risky_order["risk"]["zone"], "RED")
                            self.assertEqual(risky_order["risk"]["triggered_adverse_groups"], 4)
                            self.assertEqual(risky_order["next_action"]["action"], "resolve_delivery_city")
                            self.assertFalse((await call(session, "inspect_order", "1001"))["shopify_test_order"])
                            presentation_meta._message(config, meta, scope, {"from": demo.PHONE,
                                "type": "interactive", "context": {"id": "wamid.auto-confirm"},
                                "interactive": {"type": "button_reply", "button_reply": {"id": button}}})
                            decision = await call(session, "read_decision", "1002")
                            self.assertTrue(decision["shopify_test_order"])
                            self.assertTrue(decision["phone_reply_recorded"])
                            self.assertEqual((decision["decision"], decision["verification_source"]),
                                             ("SHIP", "presentation_whatsapp"))
                            message = {"from": demo.PHONE, "type": "text", "id": "wamid.unclear",
                                       "timestamp": str(int(time())), "context": {"id": "wamid.auto-text"},
                                       "text": {"body": "Yes if you give me a discount"}}
                            for _ in range(2):
                                presentation_meta._message(config, meta, scope, message)
                            self.assertEqual(graph.call_count, 3)
                            pending = await call(session, "read_decision", "1003")
                            self.assertTrue(pending["needs_review"])
                            self.assertIsNone(pending["intent"])
                            self.assertFalse(pending["phone_reply_recorded"])
                            presentation_meta._message(config, meta, scope, message | {
                                "id": "wamid.roman-urdu", "text": {"body": "Ji mera order confirm kar dein"},
                                "context": {"id": "wamid.clarification"}})
                            resolved = await call(session, "read_decision", "1003")
                            self.assertEqual((resolved["decision"], resolved["verification_source"]),
                                             ("SHIP", "presentation_whatsapp_text"))
                            summary = await call_tool(session, "summarize_orders")
                            self.assertEqual(summary["buyer_confirmed"], 2)
                            self.assertEqual(summary["needs_review"], 0)

    def test_muse_accepts_registered_https_and_rejects_ephemeral_hosts(self):
        self.assertEqual(presentation_mcp.mcp_origin(f"{ORIGIN}:443"), ORIGIN)
        for origin in ("https://ephemeral.trycloudflare.com", ORIGIN + ":8443", ORIGIN + "/mcp"):
            with self.assertRaises(ValueError):
                presentation_mcp.mcp_origin(origin)

    async def test_meta_test_number_signed_round_trip_through_gateway(self):
        secret = "synthetic-meta-app-secret"
        verify = "synthetic-meta-verify-token"
        sid = "wamid.synthetic-outbound"
        env = {"COD_GUARD_PRESENTATION_META_WABA_ID": "11", "COD_GUARD_PRESENTATION_META_PHONE_NUMBER_ID": "22",
               "COD_GUARD_PRESENTATION_META_APP_SECRET": secret, "COD_GUARD_PRESENTATION_META_VERIFY_TOKEN": verify,
               "COD_GUARD_PRESENTATION_META_GRAPH_VERSION": "v27.0",
               "COD_GUARD_WHATSAPP_SYSTEM_USER_TOKEN": "synthetic-test-system-user-token"}
        callback_path = "/presentation/meta/webhook"

        async def post(browser, message, *, sender="22", signature=True):
            value = {"metadata": {"phone_number_id": sender}, "messages": [message]}
            body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "11",
                "changes": [{"field": "messages", "value": value}]}]}).encode()
            digest = "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex() if signature else "invalid"
            return await browser.post(callback_path, content=body, headers={"X-Hub-Signature-256": digest})

        with patch.dict(os.environ, env), patch.object(presentation_meta, "_graph", return_value=httpx.Response(
                200, json={"messages": [{"id": sid}]})) as graph:
            async with self.gateway.router.lifespan_context(self.gateway), httpx2.AsyncClient(
                base_url=ORIGIN, transport=httpx2.ASGITransport(app=self.gateway),
                headers={"Authorization": f"Bearer {MCP_KEY}"},
            ) as http, httpx.AsyncClient(base_url=ORIGIN, transport=httpx.ASGITransport(app=self.gateway)) as browser:
                async with streamable_http_client(f"{ORIGIN}/mcp", http_client=http) as (incoming, outgoing):
                    async with ClientSession(incoming, outgoing) as session:
                        await session.initialize()
                        hook = {"hub.mode": "subscribe", "hub.verify_token": verify, "hub.challenge": "123"}
                        self.assertEqual((await browser.get(callback_path, params=hook)).text, "123")
                        start = {"from": demo.PHONE, "type": "text", "timestamp": str(int(time())),
                                 "text": {"body": "START COD"}}
                        self.assertEqual((await post(browser, start, signature=False)).status_code, 401)
                        self.assertEqual((await post(browser, start, sender="33")).status_code, 200)
                        stale = start | {"timestamp": str(int(time()) - 86400)}
                        self.assertEqual((await post(browser, stale)).status_code, 200)
                        with self.assertRaisesRegex(RuntimeError, "START COD"):
                            await call(session, "send_whatsapp_verification", "1001")
                        graph.assert_not_called()
                        self.assertEqual((await post(browser, start)).status_code, 200)
                        sent = await call(session, "send_whatsapp_verification", "1001")
                        self.assertEqual(sent["status"], "accepted")
                        request = graph.call_args.args[1]
                        self.assertEqual((request["type"], request["to"]), ("interactive", demo.PHONE))
                        buttons = [button["reply"] for button in request["interactive"]["action"]["buttons"]]
                        self.assertEqual([item["title"] for item in buttons], ["Confirm", "Cancel"])
                        with self.assertRaisesRegex(RuntimeError, "already attempted"):
                            await call(session, "send_whatsapp_verification", "1001")
                        tap = {"from": demo.PHONE, "type": "interactive", "context": {"id": "wamid.wrong"},
                               "interactive": {"type": "button_reply", "button_reply": {"id": buttons[1]["id"]}}}
                        self.assertEqual((await post(browser, tap)).status_code, 200)
                        self.assertFalse((await call(session, "read_decision", "1001"))["phone_reply_recorded"])
                        self.assertEqual((await post(browser, tap | {"context": {"id": sid}})).status_code, 200)
                        self.assertEqual((await post(browser, tap | {"context": {"id": sid}})).status_code, 200)
                        result = await call(session, "read_decision", "1001")
                        self.assertEqual((result["decision"], result["verification_source"]),
                                         ("HOLD_CANCEL", "presentation_whatsapp"))
                        graph.assert_called_once()

    def test_meta_stop_invalidates_button_after_rejoining(self):
        config = presentation_meta.presentation_settings()
        meta = presentation_meta.Meta("11", "22", "synthetic-secret", "synthetic-verify", "synthetic-token", "v27.0")
        scope = presentation_meta._scope(config, meta)
        sid = "wamid.synthetic-outbound"
        with patch.object(presentation_meta, "_meta", return_value=meta), patch.object(
                presentation_meta, "time", return_value=1_900_000_000) as clock, patch.object(
                presentation_meta, "_graph", return_value=httpx.Response(200, json={"messages": [{"id": sid}]})) as graph:
            def text(body):
                presentation_meta._message(config, meta, scope, {"from": demo.PHONE, "type": "text",
                    "timestamp": str(clock.return_value), "text": {"body": body}})

            text("START COD")
            presentation_meta.send("1001", config)
            buttons = graph.call_args.args[1]["interactive"]["action"]["buttons"]
            clock.return_value += 1
            text("STOP")
            clock.return_value += 1
            text("START COD")
            presentation_meta._message(config, meta, scope, {"from": demo.PHONE, "type": "interactive", "context": {"id": sid},
                "interactive": {"type": "button_reply", "button_reply": {"id": buttons[0]["reply"]["id"]}}})
            self.assertFalse(presentation_meta._order(config, "1001")[1]["verified"])

    def test_address_change_keeps_a_later_confirm_in_review(self):
        config = presentation_meta.presentation_settings()
        meta = presentation_meta.Meta("11", "22", "fixture-secret", "fixture-verify", "fixture-token", "v27.0")
        scope = presentation_meta._scope(config, meta)
        sid = "wamid.address-review"
        with patch.object(presentation_meta, "_meta", return_value=meta), patch.object(
                presentation_meta, "_graph", side_effect=[
                    httpx.Response(200, json={"messages": [{"id": sid}]}),
                    httpx.Response(200, json={"messages": [{"id": "wamid.review-ack"}]}),
                ]):
            message = {"from": demo.PHONE, "type": "text", "timestamp": str(int(time()))}
            presentation_meta._message(config, meta, scope, message | {"text": {"body": "START COD"}})
            presentation_meta.send("1001", config)
            presentation_meta._message(config, meta, scope, message | {
                "id": "wamid.change-address", "context": {"id": sid}, "text": {"body": "Address change kar dein"}})
            presentation_meta._message(config, meta, scope, message | {
                "id": "wamid.confirm-after-change", "context": {"id": sid}, "text": {"body": "order confirm hai"}})
            _, assessment = presentation_meta._order(config, "1001")
            self.assertTrue(assessment["needs_review"])
            self.assertEqual(assessment["buyer_scenario"], "address_change")
            self.assertIsNone(assessment["decision_revision"])
