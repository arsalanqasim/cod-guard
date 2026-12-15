"""Verify the SDK and signed phone form through the dedicated tunnel gateway."""

import json
import hmac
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
from scripts.check_presentation_mcp import call
import presentation_meta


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
            demo.shopify_checkout(setup)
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
                    self.assertEqual(tools, {"inspect_order", "open_phone_verification", "read_decision",
                                             "send_whatsapp_verification"})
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
                presentation_meta._message(config, scope, {"from": demo.PHONE, "type": "text",
                    "timestamp": str(clock.return_value), "text": {"body": body}})

            text("START COD")
            presentation_meta.send("1001", config)
            buttons = graph.call_args.args[1]["interactive"]["action"]["buttons"]
            clock.return_value += 1
            text("STOP")
            clock.return_value += 1
            text("START COD")
            presentation_meta._message(config, scope, {"from": demo.PHONE, "type": "interactive", "context": {"id": sid},
                "interactive": {"type": "button_reply", "button_reply": {"id": buttons[0]["reply"]["id"]}}})
            self.assertFalse(presentation_meta._order(config, "1001")[1]["verified"])
