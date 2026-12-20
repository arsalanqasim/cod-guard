"""Replay a synthetic order through local Shopify and WhatsApp endpoints."""
import base64
import hmac
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))

STORE = "sandbox.myshopify.com"
GATEWAY = "Cash on Delivery (COD)"
SECRET = "sandbox-shopify-secret-only"
KEY = "sandbox-operator-key-local-only"
ACCOUNT = {
    "waba_id": "1", "phone_number_id": "2", "template_id": "3",
    "token": "local-only-sandbox-token", "app_secret": "sandbox-cloud-secret-only",
    "verify_token": "sandbox-only-verify-token", "signing_key": "sandbox-only-local-signing-key-00000000",
    "business_verified": True,
}
PREFIX = "/integrations/whatsapp"


def _expect(label, actual, expected):
    if actual != expected:
        raise RuntimeError(f"{label}: expected {expected!r}, got {actual!r}")
    return actual


def _post(client, path, body, headers, expected=200):
    response = client.post(path, content=body, headers=headers)
    _expect(path, response.status_code, expected)
    return response.json()


def _create(client):
    order = {"id": 11, "payment_gateway_names": [GATEWAY], "currency": "PKR",
             "total_price": "1200.25", "financial_status": "pending", "cancelled_at": None,
             "updated_at": "2026-11-20T04:00:00Z", "test": False,
             "shipping_address": {"name": "Fixture", "city": "Lahore", "phone": "03001234567"},
             "line_items": [{"title": "Pen", "quantity": 2}]}
    body = json.dumps(order).encode()
    signature = base64.b64encode(hmac.digest(SECRET.encode(), body, "sha256")).decode()
    headers = {"X-Shopify-Hmac-Sha256": signature, "X-Shopify-Shop-Domain": STORE,
               "X-Shopify-Topic": "orders/create"}
    path = f"/integrations/shopify/webhooks/{STORE}"
    return [_post(client, path, body, headers)["queued"] for _ in range(2)]


def _callback(client, *, statuses=None, messages=None, valid=True):
    value = {"metadata": {"phone_number_id": "2"}, "statuses": statuses or [], "messages": messages or []}
    change = {"field": "messages", "value": value}
    body = json.dumps({"object": "whatsapp_business_account",
                       "entry": [{"id": "1", "changes": [change]}]}).encode()
    signature = "sha256=" + hmac.digest(ACCOUNT["app_secret"].encode(), body, "sha256").hex()
    _post(client, f"{PREFIX}/sandbox/webhook", body,
          {"X-Hub-Signature-256": signature if valid else "invalid"}, 200 if valid else 401)


def _scenario(client, request, service):
    auth = {"Authorization": f"Bearer {KEY}"}
    queued = _expect("queued per webhook", _create(client), [1, 0])
    orders = service.load_orders("sandbox")
    _expect("order count", len(orders), 1)
    order_id = orders.iloc[0]["order_id"]
    path = f"{PREFIX}/orders/{order_id}"
    consent = {"opted_in": True, "evidence_reference": "synthetic-checkout"}
    _expect("consent", client.post(path + "/consent", headers=auth, json=consent).status_code, 200)
    error = client.post(path + "/send", headers=auth)
    _expect("timeout", error.status_code, 502)
    attempt = request.call_args.kwargs["payload"]["biz_opaque_callback_data"]
    retry = client.post(path + "/send", headers=auth)
    _expect("retry", retry.status_code, 200)
    pending = _expect("unresolved send", retry.json()["status"], "unconfirmed")
    delivery = {"id": "wamid.sandbox", "status": "delivered", "recipient_id": "923001234567",
                "biz_opaque_callback_data": attempt, "pricing": {"category": "utility", "billable": False}}

    def status():
        return client.get(path, headers=auth).json()["verification"]["status"]

    _callback(client, statuses=[delivery], valid=False)
    _expect("invalid callback leaves state unchanged", status(), pending)
    for _ in range(2):
        _callback(client, statuses=[delivery])
    recovered = _expect("delivery reconciliation", status(), "delivered")
    reply = {"id": "wamid.reply", "from": "923001234567", "context": {"id": delivery["id"]},
             "type": "text", "text": {"body": "Yes"}}
    for _ in range(2):
        _callback(client, messages=[reply])
    intents = [m["intent"] for m in service.conversation(order_id, "sandbox")]
    _expect("recorded replies", intents, ["CONFIRM"])
    methods = [call.args[0] for call in request.call_args_list]
    _expect("mock provider requests", methods, ["GET", "POST"])
    return {"mode": "synthetic / temporary SQLite / mocked provider", "queued_per_create": queued,
            "timeout_http": error.status_code, "retry_status": pending, "mock_sends": methods.count("POST"),
            "reconciled_status": recovered, "recorded_intents": intents}


def replay():
    # The script runs in a dedicated process. Never inherit merchant or database settings.
    env = {k: v for k, v in os.environ.items() if not k.startswith("COD_GUARD_")}
    env.update(COD_GUARD_OPERATORS=json.dumps({"local": {"tenant_id": "sandbox", "key": KEY}}),
               COD_GUARD_SHOPIFY=json.dumps({STORE: {"tenant_id": "sandbox", "secret": SECRET,
                                                     "cod_gateway": GATEWAY, "allow_protected_fields": True}}),
               COD_GUARD_WHATSAPP=json.dumps({"sandbox": ACCOUNT}))
    with patch.dict(os.environ, env, clear=True), tempfile.TemporaryDirectory() as tmp:
        import main
        import service
        import whatsapp_cloud as cloud

        template = {"name": "confirm_cod", "status": "APPROVED", "category": "UTILITY", "language": "en_US",
                    "components": [{"type": "BODY", "text": cloud.TEMPLATE_BODY},
                                   {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": text}
                                                                  for text in ("Confirm", "Cancel")]}]}
        with (patch.object(service, "STATE_PATH", Path(tmp) / "state.json"),
              patch.object(service, "MODEL_PATH", Path(tmp) / "model.pkl"),
              patch.object(cloud.CloudTransport, "request",
                           side_effect=[template, cloud.CloudError("synthetic timeout")]) as request,
              TestClient(main.app) as client):
            return _scenario(client, request, service)


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True))
