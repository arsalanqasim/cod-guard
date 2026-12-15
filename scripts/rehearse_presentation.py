"""Run the synthetic Shopify-to-WhatsApp walkthrough without provider access."""

import argparse
import base64
import hmac
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main as api
import whatsapp_cloud as cloud


TENANT = "presentation-rehearsal"
STORE = "cod-guard-rehearsal.myshopify.com"
GATEWAY = "Cash on Delivery (COD)"
SHOP_SECRET = "synthetic-shopify-secret-for-rehearsal"
OPERATOR_KEY = "synthetic-operator-key-for-rehearsal"
PHONE = "923000000000"
MESSAGE_ID = "wamid.synthetic-rehearsal"
WHATSAPP = {
    "waba_id": "1", "phone_number_id": "2", "template_id": "3",
    "token": "synthetic-graph-access-token", "app_secret": "synthetic-meta-app-secret",
    "verify_token": "synthetic-verify-token",
    "signing_key": "synthetic-rehearsal-only-signing-key",
    "business_verified": True,
}


def expect(step, actual, expected):
    if actual != expected:
        raise RuntimeError(f"{step}: expected {expected!r}, got {actual!r}")


def shopify_checkout(client):
    body = json.dumps({
        "id": 1001, "payment_gateway_names": [GATEWAY], "currency": "PKR",
        "total_price": "3290.00", "financial_status": "pending", "test": False,
        "shipping_address": {
            "name": "Synthetic Buyer", "city": "Lahore", "phone": f"+{PHONE}",
            "address1": "House 48 Street 7 Block C Model Town",
        },
        "line_items": [{"title": "Canvas Weekender", "quantity": 1}],
    }).encode()
    signature = base64.b64encode(hmac.digest(SHOP_SECRET.encode(), body, "sha256")).decode()
    response = client.post(f"/integrations/shopify/webhooks/{STORE}", content=body, headers={
        "X-Shopify-Hmac-Sha256": signature, "X-Shopify-Shop-Domain": STORE,
        "X-Shopify-Topic": "orders/create",
    })
    expect("Shopify order queued", response.raise_for_status().json()["queued"], 1)
    order, = client.get("/orders").raise_for_status().json()
    return order["order_id"]


def verify_buyer(client, order_id, choice):
    path = f"/integrations/whatsapp/orders/{order_id}"
    client.post(f"{path}/consent", json={
        "opted_in": True, "evidence_reference": "synthetic-checkout-1001",
    }).raise_for_status()
    template = {"name": "confirm_cod", "status": "APPROVED", "category": "UTILITY", "language": "en_US",
                "components": [
                    {"type": "BODY", "text": cloud.TEMPLATE_BODY},
                    {"type": "BUTTONS", "buttons": [
                        {"type": "QUICK_REPLY", "text": "Confirm"},
                        {"type": "QUICK_REPLY", "text": "Cancel"},
                    ]},
                ]}
    # Stub the Graph request only. The app still checks consent and signs the real button payloads.
    with patch.object(cloud.CloudTransport, "request", side_effect=[
        template, {"messages": [{"id": MESSAGE_ID}]},
    ]) as graph:
        sent = client.post(f"{path}/send").raise_for_status().json()
        expect("Simulated Graph acceptance", sent["sent"], True)
        expect("Template lookup and send", graph.call_count, 2)
        packet = graph.call_args.kwargs["payload"]
    print("2. Buyer consent recorded. Simulated WhatsApp accepted the verification template.")

    index = "0" if choice == "confirm" else "1"
    button, = [component for component in packet["template"]["components"]
               if component["type"] == "button" and component["index"] == index]
    message = {"id": "wamid.synthetic-reply", "from": PHONE, "context": {"id": MESSAGE_ID},
               "type": "button", "button": {"payload": button["parameters"][0]["payload"],
                                            "text": choice.title()}}
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": WHATSAPP["waba_id"], "changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": WHATSAPP["phone_number_id"]}, "messages": [message],
        }}],
    }]}).encode()
    signature = hmac.digest(WHATSAPP["app_secret"].encode(), body, "sha256").hex()
    client.post(f"/integrations/whatsapp/{TENANT}/webhook", content=body,
                headers={"X-Hub-Signature-256": f"sha256={signature}"}).raise_for_status()


def settings():
    return {
        "COD_GUARD_DATABASE_URL": "",
        "COD_GUARD_DISPATCH_EXPERIMENTS": json.dumps({TENANT: {"next_action": {}}}),
        "COD_GUARD_OPERATORS": json.dumps({"rehearsal": {"tenant_id": TENANT, "key": OPERATOR_KEY}}),
        "COD_GUARD_SHOPIFY": json.dumps({STORE: {
            "tenant_id": TENANT, "secret": SHOP_SECRET, "cod_gateway": GATEWAY,
            "allow_protected_fields": True,
        }}),
        "COD_GUARD_WHATSAPP": json.dumps({TENANT: WHATSAPP}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reply", choices=("confirm", "cancel"), default="confirm")
    choice = parser.parse_args().reply
    headers = {"Authorization": f"Bearer {OPERATOR_KEY}"}
    print("SYNTHETIC OFFLINE REHEARSAL | Shopify and WhatsApp events are simulated")
    with TemporaryDirectory(prefix="cod-guard-rehearsal-") as folder, \
            patch.dict(os.environ, settings()), \
            patch.object(api.service, "STATE_PATH", Path(folder) / "state.json"), \
            TestClient(api.app, headers=headers) as client:
        order_id = shopify_checkout(client)
        print("1. Training order #1001 entered the queue through the signed Shopify webhook.")
        before = client.get(f"/orders/{order_id}").raise_for_status().json()["next_action"]
        verify_buyer(client, order_id, choice)
        detail = client.get(f"/orders/{order_id}").raise_for_status().json()
        action = detail["next_action"]
        expect("Stored buyer reply", detail["messages"][-1]["intent"], "CONFIRM" if choice == "confirm" else "DENY")
        expect("Stored decision", detail["decision"], "SHIP" if choice == "confirm" else "HOLD_CANCEL")
        expect("Next action before reply", before["action"], "confirm_whatsapp")
        expect("Next action after reply", action["action"], "dispatch" if choice == "confirm" else "stop")
        print(f"3. Signed {choice.title()} reply recorded. Order decision: {detail['decision']}.")
        print(f"4. Next action: {before['title']} -> {action['title']}. {action['reason']}")


if __name__ == "__main__":
    main()
