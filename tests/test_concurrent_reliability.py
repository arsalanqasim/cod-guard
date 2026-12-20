"""Deterministic concurrency stress tests for COD-Guard reliability invariants."""
import base64
import hmac
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend/app"))

TENANT_A = "tenant_a"
TENANT_B = "tenant_b"
STORE_A = "alpha-sandbox.myshopify.com"
STORE_B = "beta-sandbox.myshopify.com"
GATEWAY = "Cash on Delivery (COD)"
SECRET_A = "alpha-shopify-secret-local-only"
SECRET_B = "beta-shopify-secret-local-only"
KEY_A = "alpha-operator-key-local-only"
KEY_B = "beta-operator-key-local-only"
PREFIX = "/integrations/whatsapp"

ACCOUNT_A = {
    "waba_id": "1001",
    "phone_number_id": "2001",
    "template_id": "3001",
    "token": "local-only-alpha-token-0001",
    "app_secret": "alpha-cloud-secret-local-only",
    "verify_token": "alpha-only-verify-token-001",
    "signing_key": "alpha-only-local-signing-key-00000000",
    "business_verified": True,
}


def _shopify_payload(external_id, *, phone="03001234567", city="Lahore", name="Fixture Buyer"):
    order = {
        "id": external_id,
        "payment_gateway_names": [GATEWAY],
        "currency": "PKR",
        "total_price": "1200.25",
        "financial_status": "pending",
        "cancelled_at": None,
        "updated_at": "2026-11-20T04:00:00Z",
        "test": False,
        "shipping_address": {"name": name, "city": city, "phone": phone},
        "line_items": [{"title": "Pen", "quantity": 2}],
    }
    return json.dumps(order).encode("utf-8")


def _shopify_headers(store, secret, body, topic="orders/create"):
    signature = base64.b64encode(hmac.digest(secret.encode("utf-8"), body, "sha256")).decode("ascii")
    return {
        "X-Shopify-Hmac-Sha256": signature,
        "X-Shopify-Shop-Domain": store,
        "X-Shopify-Topic": topic,
    }


def _whatsapp_callback(account, *, statuses=None, messages=None):
    value = {
        "metadata": {"phone_number_id": account["phone_number_id"]},
        "statuses": statuses or [],
        "messages": messages or [],
    }
    change = {"field": "messages", "value": value}
    body = json.dumps({
        "object": "whatsapp_business_account",
        "entry": [{"id": account["waba_id"], "changes": [change]}],
    }).encode("utf-8")
    signature = "sha256=" + hmac.digest(account["app_secret"].encode("utf-8"), body, "sha256").hex()
    return body, {"X-Hub-Signature-256": signature}


def _approved_template(cloud_module):
    return {
        "name": "confirm_cod",
        "status": "APPROVED",
        "category": "UTILITY",
        "language": "en_US",
        "components": [
            {"type": "BODY", "text": cloud_module.TEMPLATE_BODY},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": text} for text in ("Confirm", "Cancel")]},
        ],
    }


class ConcurrentReliabilityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

        env = {k: v for k, v in os.environ.items() if not k.startswith("COD_GUARD_")}
        env.update(
            COD_GUARD_OPERATORS=json.dumps({
                "alpha_op": {"tenant_id": TENANT_A, "key": KEY_A},
                "beta_op": {"tenant_id": TENANT_B, "key": KEY_B},
            }),
            COD_GUARD_SHOPIFY=json.dumps({
                STORE_A: {
                    "tenant_id": TENANT_A,
                    "secret": SECRET_A,
                    "cod_gateway": GATEWAY,
                    "allow_protected_fields": True,
                },
                STORE_B: {
                    "tenant_id": TENANT_B,
                    "secret": SECRET_B,
                    "cod_gateway": GATEWAY,
                    "allow_protected_fields": True,
                },
            }),
            COD_GUARD_WHATSAPP=json.dumps({TENANT_A: ACCOUNT_A}),
        )
        self._env_patch = patch.dict(os.environ, env, clear=True)
        self._env_patch.start()

        import main
        import service
        import whatsapp_cloud as cloud

        self.main = main
        self.service = service
        self.cloud = cloud

        self._state_patch = patch.object(service, "STATE_PATH", self.tmp_path / "state.json")
        self._model_patch = patch.object(service, "MODEL_PATH", self.tmp_path / "model.pkl")
        self._state_patch.start()
        self._model_patch.start()

        self._thread_local = threading.local()
        self._clients = []
        self._clients_lock = threading.Lock()

    def tearDown(self):
        with self._clients_lock:
            for client in self._clients:
                client.close()
            self._clients.clear()
        self._model_patch.stop()
        self._state_patch.stop()
        self._env_patch.stop()
        self._tmp.cleanup()

    def _client(self):
        client = getattr(self._thread_local, "client", None)
        if client is None:
            client = TestClient(self.main.app)
            self._thread_local.client = client
            with self._clients_lock:
                self._clients.append(client)
        return client

    def test_concurrent_shopify_duplicate_webhook_storm(self):
        workers = 12
        body = _shopify_payload(1001)
        headers = _shopify_headers(STORE_A, SECRET_A, body)
        path = f"/integrations/shopify/webhooks/{STORE_A}"
        barrier = threading.Barrier(workers)

        def send_once(_):
            client = self._client()
            barrier.wait(timeout=10)
            resp = client.post(path, content=body, headers=headers)
            return resp.status_code, resp.json() if resp.headers.get("content-type", "").startswith("application/json") else None

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(send_once, range(workers)))

        statuses = [code for code, _ in results]
        errors_5xx = [code for code in statuses if code >= 500]
        self.assertEqual(errors_5xx, [], f"Unexpected 5xx responses: {results}")
        self.assertEqual(statuses, [200] * workers, f"Unexpected statuses: {results}")

        queued = [payload["queued"] for _, payload in results]
        self.assertEqual(sum(queued), 1, f"Expected exactly 1 queued webhook, got {queued}")
        self.assertEqual(queued.count(0), workers - 1)

        orders = self.service.load_orders(TENANT_A)
        self.assertEqual(len(orders), 1)

    def test_concurrent_whatsapp_send_race_and_timeout_recovery(self):
        workers = 8
        auth_a = {"Authorization": f"Bearer {KEY_A}"}
        body = _shopify_payload(2002)
        headers = _shopify_headers(STORE_A, SECRET_A, body)
        resp = self._client().post(f"/integrations/shopify/webhooks/{STORE_A}", content=body, headers=headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["queued"], 1)

        order_id = self.service.load_orders(TENANT_A).iloc[0]["order_id"]
        path = f"{PREFIX}/orders/{order_id}"
        consent = self._client().post(
            path + "/consent",
            headers=auth_a,
            json={"opted_in": True, "evidence_reference": "concurrent-send-test"},
        )
        self.assertEqual(consent.status_code, 200)

        template = _approved_template(self.cloud)
        call_lock = threading.Lock()
        post_attempts = []
        get_count = 0

        def fake_request(method, node, *, params=None, payload=None):
            nonlocal get_count
            if method == "GET":
                with call_lock:
                    get_count += 1
                time.sleep(0.05)
                return template
            if method == "POST":
                with call_lock:
                    post_attempts.append(payload["biz_opaque_callback_data"])
                time.sleep(0.08)
                raise self.cloud.CloudError("synthetic timeout")
            raise AssertionError(f"Unexpected method {method}")

        barrier = threading.Barrier(workers)

        def attempt_send(_):
            client = self._client()
            barrier.wait(timeout=10)
            r = client.post(path + "/send", headers=auth_a)
            return r.status_code, r.json()

        with patch.object(self.cloud.CloudTransport, "request", side_effect=fake_request):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(attempt_send, range(workers)))

            statuses = [code for code, _ in results]
            self.assertEqual([s for s in statuses if s >= 500 and s != 502], [], f"Unexpected 5xx: {results}")
            self.assertTrue(all(s in (200, 409, 502) for s in statuses), f"Unexpected statuses: {results}")
            self.assertLessEqual(len(post_attempts), 1, f"Duplicate outbound POSTs detected: {post_attempts}")
            self.assertEqual(len(post_attempts), 1, "Expected exactly 1 outbound POST attempt")
            self.assertEqual(statuses.count(502), 1, f"Expected exactly 1 timeout 502, got {results}")

            retry = self._client().post(path + "/send", headers=auth_a)
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(retry.json()["status"], "unconfirmed")
            self.assertTrue(retry.json().get("already_submitted"))
            self.assertEqual(len(post_attempts), 1, "Retry must not trigger a second outbound POST")

        delivery = {
            "id": "wamid.concurrent.timeout",
            "status": "delivered",
            "recipient_id": "923001234567",
            "biz_opaque_callback_data": post_attempts[0],
            "pricing": {"category": "utility", "billable": False},
        }
        cb_body, cb_headers = _whatsapp_callback(ACCOUNT_A, statuses=[delivery])
        cb_resp = self._client().post(f"{PREFIX}/{TENANT_A}/webhook", content=cb_body, headers=cb_headers)
        self.assertEqual(cb_resp.status_code, 200)

        ver = self._client().get(path, headers=auth_a)
        self.assertEqual(ver.status_code, 200)
        self.assertEqual(ver.json()["verification"]["status"], "delivered")

    def test_concurrent_buyer_reply_and_delivery_callback_storm(self):
        workers = 10
        auth_a = {"Authorization": f"Bearer {KEY_A}"}
        body = _shopify_payload(3003)
        headers = _shopify_headers(STORE_A, SECRET_A, body)
        resp = self._client().post(f"/integrations/shopify/webhooks/{STORE_A}", content=body, headers=headers)
        self.assertEqual(resp.status_code, 200)

        order_id = self.service.load_orders(TENANT_A).iloc[0]["order_id"]
        path = f"{PREFIX}/orders/{order_id}"
        self.assertEqual(
            self._client().post(
                path + "/consent",
                headers=auth_a,
                json={"opted_in": True, "evidence_reference": "concurrent-reply-test"},
            ).status_code,
            200,
        )

        template = _approved_template(self.cloud)
        wamid = "wamid.concurrent.reply"
        attempt_ids = []

        def fake_request(method, node, *, params=None, payload=None):
            if method == "GET":
                return template
            if method == "POST":
                attempt_ids.append(payload["biz_opaque_callback_data"])
                return {"messages": [{"id": wamid}]}
            raise AssertionError(f"Unexpected method {method}")

        with patch.object(self.cloud.CloudTransport, "request", side_effect=fake_request):
            send_resp = self._client().post(path + "/send", headers=auth_a)
            self.assertEqual(send_resp.status_code, 200)
            self.assertEqual(send_resp.json()["status"], "accepted")

        delivery = {
            "id": wamid,
            "status": "delivered",
            "recipient_id": "923001234567",
            "biz_opaque_callback_data": attempt_ids[0],
            "pricing": {"category": "utility", "billable": False},
        }
        reply = {
            "id": "wamid.reply.confirm.1",
            "from": "923001234567",
            "context": {"id": wamid},
            "type": "text",
            "text": {"body": "Yes"},
        }
        cb_body, cb_headers = _whatsapp_callback(ACCOUNT_A, statuses=[delivery], messages=[reply])
        barrier = threading.Barrier(workers)

        def post_callback(_):
            client = self._client()
            barrier.wait(timeout=10)
            r = client.post(f"{PREFIX}/{TENANT_A}/webhook", content=cb_body, headers=cb_headers)
            return r.status_code

        with ThreadPoolExecutor(max_workers=workers) as pool:
            statuses = list(pool.map(post_callback, range(workers)))

        self.assertEqual([s for s in statuses if s >= 500], [], f"5xx errors during callback storm: {statuses}")
        self.assertEqual(statuses, [200] * workers)

        ver = self._client().get(path, headers=auth_a)
        self.assertEqual(ver.status_code, 200)
        self.assertEqual(ver.json()["verification"]["status"], "delivered")

        intents = [msg["intent"] for msg in self.service.conversation(order_id, TENANT_A)]
        self.assertEqual(intents, ["CONFIRM"], f"Expected exactly 1 CONFIRM reply, got {intents}")

    def test_concurrent_multi_tenant_isolation(self):
        orders_per_tenant = 6
        ingest_barrier = threading.Barrier(orders_per_tenant * 2)

        def ingest_task(args):
            store, secret, ext_id, city = args
            body = _shopify_payload(ext_id, city=city)
            headers = _shopify_headers(store, secret, body)
            client = self._client()
            ingest_barrier.wait(timeout=10)
            resp = client.post(f"/integrations/shopify/webhooks/{store}", content=body, headers=headers)
            return resp.status_code, resp.json()["queued"]

        tasks = (
            [(STORE_A, SECRET_A, 4000 + i, "Lahore") for i in range(orders_per_tenant)]
            + [(STORE_B, SECRET_B, 5000 + i, "Karachi") for i in range(orders_per_tenant)]
        )
        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            ingest_results = list(pool.map(ingest_task, tasks))

        self.assertEqual(ingest_results, [(200, 1)] * len(tasks))

        ids_a = set(self.service.load_orders(TENANT_A)["order_id"])
        ids_b = set(self.service.load_orders(TENANT_B)["order_id"])
        self.assertEqual(len(ids_a), orders_per_tenant)
        self.assertEqual(len(ids_b), orders_per_tenant)
        self.assertTrue(ids_a.isdisjoint(ids_b))

        auth_a = {"Authorization": f"Bearer {KEY_A}"}
        auth_b = {"Authorization": f"Bearer {KEY_B}"}

        probe_jobs = []
        for oid in sorted(ids_a):
            probe_jobs.append(("list", auth_a, ids_a, ids_b, None))
            probe_jobs.append(("own", auth_a, ids_a, ids_b, oid))
            probe_jobs.append(("cross", auth_b, ids_b, ids_a, oid))
        for oid in sorted(ids_b):
            probe_jobs.append(("list", auth_b, ids_b, ids_a, None))
            probe_jobs.append(("own", auth_b, ids_b, ids_a, oid))
            probe_jobs.append(("cross", auth_a, ids_a, ids_b, oid))

        probe_barrier = threading.Barrier(min(8, len(probe_jobs)))
        counter = {"seen": 0}
        counter_lock = threading.Lock()

        def run_probe(job):
            kind, auth, own_ids, other_ids, target_id = job
            client = self._client()
            with counter_lock:
                first_wave = counter["seen"] < probe_barrier.parties
                if first_wave:
                    counter["seen"] += 1
            if first_wave:
                probe_barrier.wait(timeout=10)
            if kind == "list":
                r = client.get("/orders", headers=auth)
                if r.status_code != 200:
                    return kind, r.status_code, "bad_status"
                returned = {row["order_id"] for row in r.json()}
                leaked = returned & other_ids
                return kind, r.status_code, "leak" if leaked else ("ok" if returned == own_ids else "mismatch")
            r = client.get(f"/orders/{target_id}", headers=auth)
            if kind == "own":
                return kind, r.status_code, "ok" if r.status_code == 200 else "missing_own"
            return kind, r.status_code, "leak" if r.status_code != 404 else "ok"

        with ThreadPoolExecutor(max_workers=8) as pool:
            probe_results = list(pool.map(run_probe, probe_jobs))

        errors_5xx = [res for res in probe_results if res[1] >= 500]
        leaks = [res for res in probe_results if res[2] == "leak"]
        unexpected = [res for res in probe_results if res[2] != "ok"]
        self.assertEqual(errors_5xx, [], f"5xx errors during tenant isolation test: {errors_5xx}")
        self.assertEqual(leaks, [], f"Cross-tenant leaks detected: {leaks}")
        self.assertEqual(unexpected, [], f"Unexpected isolation outcomes: {unexpected}")


if __name__ == "__main__":
    unittest.main()
