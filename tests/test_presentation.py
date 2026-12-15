import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from scripts import presentation_agent, rehearse_presentation as demo
import presentation_routes
import presentation_phone


class PresentationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(demo.api.service, "STATE_PATH", Path(folder) / "state.json"))
        self.enterContext(patch.dict(os.environ, {
            "COD_GUARD_DATABASE_URL": "",
            "COD_GUARD_SHOPIFY": json.dumps({demo.STORE: {
                "tenant_id": demo.TENANT, "secret": demo.SHOP_SECRET,
                "cod_gateway": demo.GATEWAY, "allow_protected_fields": True,
            }}),
            "COD_GUARD_OPERATORS": json.dumps({"setup": {"tenant_id": demo.TENANT, "key": demo.OPERATOR_KEY}}),
            "COD_GUARD_PRESENTATION_KEY": "a" * 43,
            "COD_GUARD_PRESENTATION_TENANT": demo.TENANT,
            "COD_GUARD_PRESENTATION_SHOP": demo.STORE,
            "COD_GUARD_PRESENTATION_PHONE": f"+{demo.PHONE}",
            "COD_GUARD_PRESENTATION_TWILIO_SID": "AC" + "b" * 32,
            "COD_GUARD_PRESENTATION_TWILIO_TOKEN": "c" * 32,
        }))
        with TestClient(demo.api.app, headers={"Authorization": f"Bearer {demo.OPERATOR_KEY}"}) as client:
            demo.shopify_checkout(client)
        self.client = self.enterContext(TestClient(demo.api.app, headers={"Authorization": "Bearer " + "a" * 43}))
        self.provider = self.enterContext(patch.object(presentation_routes, "_provider"))
        self.sid = "SM" + "d" * 32

    def test_muse_commands_send_once_and_report_actual_provider_status(self):
        inspect = presentation_agent.command(self.client, "inspect", "1001")
        self.assertEqual(inspect["queue_status"], "open")
        self.assertNotIn("phone", inspect)
        self.assertEqual(presentation_agent.command(self.client, "delivery", "1001")["status"], "not_submitted")
        self.provider.side_effect = [
            httpx.Response(201, json={"sid": self.sid, "status": "queued"}),
            httpx.Response(200, json={"sid": self.sid, "status": "delivered"}),
        ]
        self.assertEqual(presentation_agent.command(self.client, "send", "1001")["status"], "queued")
        self.assertEqual(self.provider.call_args.kwargs["data"], {
            "From": presentation_routes.SANDBOX, "To": f"whatsapp:+{demo.PHONE}",
            "Body": "COD-Guard classroom demo (Twilio Sandbox): please confirm or cancel test order 1001.",
        })
        self.assertEqual(self.client.post("/presentation/orders/1001/send").status_code, 409)
        for _ in range(2):
            self.assertEqual(presentation_agent.command(self.client, "delivery", "1001")["status"], "delivered")
        self.assertEqual([call.args[0] for call in self.provider.call_args_list], ["POST", "GET"])

    def test_key_store_and_recipient_boundaries_precede_provider_call(self):
        with TestClient(demo.api.app) as unauthenticated:
            self.assertEqual(unauthenticated.post("/presentation/orders/1001/send").status_code, 401)
        with patch.dict(os.environ, COD_GUARD_PRESENTATION_KEY=""):
            self.assertEqual(self.client.post("/presentation/orders/1001/send").status_code, 404)
        with patch.dict(os.environ, COD_GUARD_PRESENTATION_SHOP="other.myshopify.com"):
            self.assertEqual(self.client.post("/presentation/orders/1001/send").status_code, 404)
        with patch.dict(os.environ, COD_GUARD_PRESENTATION_PHONE="+923000000001"):
            self.assertEqual(self.client.post("/presentation/orders/1001/send").status_code, 409)
        self.provider.assert_not_called()

    def test_ambiguous_provider_timeout_blocks_repeat(self):
        self.provider.side_effect = httpx.ReadTimeout("simulated network interruption")
        self.assertEqual(presentation_agent.command(self.client, "send", "1001")["status"], "unconfirmed")
        self.assertEqual(self.client.post("/presentation/orders/1001/send").status_code, 409)
        self.assertEqual(presentation_agent.command(self.client, "delivery", "1001")["status"], "unconfirmed")
        self.provider.assert_called_once()

    def test_rejected_and_failed_delivery_remain_distinct(self):
        self.provider.side_effect = [
            httpx.Response(201, json={"sid": self.sid, "status": "queued"}),
            httpx.Response(200, json={"sid": self.sid, "status": "failed", "error_code": 63015}),
        ]
        self.assertEqual(presentation_agent.command(self.client, "send", "1001")["status"], "queued")
        delivery = presentation_agent.command(self.client, "delivery", "1001")
        self.assertEqual((delivery["status"], delivery["error_code"]), ("failed", 63015))
        self.assertEqual(presentation_routes._provider_state(httpx.Response(400, json={"code": 63015})),
                         (None, "rejected", 63015))

    def test_phone_link_without_twilio_writes_real_decision_once(self):
        with patch.dict(os.environ, COD_GUARD_PRESENTATION_TWILIO_SID="", COD_GUARD_PRESENTATION_TWILIO_TOKEN=""):
            issued = presentation_agent.command(self.client, "phone", "1001")
            with TestClient(demo.api.app) as buyer:
                url = issued["path"]
                opened = buyer.get(url)
                self.assertEqual(opened.status_code, 200)
                self.assertEqual(opened.headers["cache-control"], "no-store")
                self.assertIn("Cancel order", opened.text)
                self.assertNotIn(demo.PHONE, opened.text)
                self.assertFalse(presentation_agent.command(self.client, "inspect", "1001")["verified"])
                with ThreadPoolExecutor(max_workers=2) as threads:
                    attempts = list(threads.map(lambda _: buyer.post(url, data={"choice": "cancel"}), range(2)))
                self.assertEqual(sorted(reply.status_code for reply in attempts), [200, 409])
            order, assessment = presentation_routes._order(presentation_routes.presentation_settings(), "1001")
            self.assertEqual((assessment["intent"], assessment["decision"]), ("DENY", "HOLD_CANCEL"))
            reply, = demo.api.service.conversation(order["order_id"], demo.TENANT)
            self.assertEqual(reply["source"], "presentation_phone")
        self.provider.assert_not_called()

    def test_phone_token_expiry_tampering_and_changed_phone_are_enforced(self):
        with patch.object(presentation_phone, "time", return_value=1_900_000_000):
            issued = presentation_agent.command(self.client, "phone", "1001")
            url = issued["path"]
            self.assertEqual(self.client.get(url.replace("1001.", "1002.")).status_code, 404)
            with patch.dict(os.environ, COD_GUARD_PRESENTATION_PHONE="+923000000001"):
                self.assertEqual(self.client.post(url, data={"choice": "confirm"}).status_code, 404)
            self.assertEqual(self.client.post(url, data={"choice": "ship"}).status_code, 422)
        with patch.object(presentation_phone, "time", return_value=1_900_000_300):
            self.assertEqual(self.client.get(url).status_code, 410)
            self.assertEqual(self.client.post(url, data={"choice": "confirm"}).status_code, 410)
        self.assertFalse(presentation_agent.command(self.client, "inspect", "1001")["verified"])

    def test_existing_decision_cannot_be_overwritten_by_open_link(self):
        issued = presentation_agent.command(self.client, "phone", "1001")
        config = presentation_routes.presentation_settings()
        order, _ = presentation_routes._order(config, "1001")
        demo.api.service.verify_reply(order, "Yes", tenant_id=demo.TENANT)
        response = self.client.post(issued["path"], data={"choice": "cancel"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(presentation_agent.command(self.client, "inspect", "1001")["decision"], "SHIP")
