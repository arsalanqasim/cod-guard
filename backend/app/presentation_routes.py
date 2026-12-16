"""Narrow agent controls for a single Shopify demo store and test recipient."""

import hmac
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import service
from pakistan_phone import normalize_phone
from presentation_link import SHOPIFY_TEST_ORDER_LABEL
from records import DEMO_TENANT, StateUnavailable, connect


router = APIRouter(prefix="/presentation", include_in_schema=False)
bearer = HTTPBearer(auto_error=False)
SANDBOX = "whatsapp:+14155238886"
MESSAGE_SID = re.compile(r"(SM|MM)[0-9a-fA-F]{32}")
OrderNumber = Annotated[str, Path(pattern=r"^[0-9]{1,20}$")]


@dataclass(frozen=True, repr=False)
class Presentation:
    tenant: str
    shop: str
    phone: str
    key: str


@dataclass(frozen=True, repr=False)
class Sandbox(Presentation):
    account: str
    token: str

    @property
    def messages(self):
        return f"https://api.twilio.com/2010-04-01/Accounts/{self.account}/Messages"


def presentation_settings():
    key = os.environ.get("COD_GUARD_PRESENTATION_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", key):
        raise HTTPException(404, "Presentation controls are disabled")
    tenant = os.environ.get("COD_GUARD_PRESENTATION_TENANT", "")
    shop = os.environ.get("COD_GUARD_PRESENTATION_SHOP", "")
    phone = normalize_phone(os.environ.get("COD_GUARD_PRESENTATION_PHONE"))
    if (tenant == DEMO_TENANT or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tenant)
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,61}\.myshopify\.com", shop) or not phone):
        raise HTTPException(503, "Presentation store and test phone configuration is incomplete")
    return Presentation(tenant, shop, phone, key)


def presentation(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    config = presentation_settings()
    if (not credentials or not credentials.credentials.isascii()
            or not hmac.compare_digest(credentials.credentials, config.key)):
        raise HTTPException(401, "Presentation key required", headers={"WWW-Authenticate": "Bearer"})
    return config


def sandbox(config: Presentation = Depends(presentation)):
    account = os.environ.get("COD_GUARD_PRESENTATION_TWILIO_SID", "")
    token = os.environ.get("COD_GUARD_PRESENTATION_TWILIO_TOKEN", "")
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", account) or not re.fullmatch(r"[A-Za-z0-9]{32,128}", token):
        raise HTTPException(503, "Presentation sandbox configuration is incomplete")
    return Sandbox(config.tenant, config.shop, config.phone, config.key, account, token)


def linked_order_id(db, config, external_id):
    row = db.execute("""SELECT order_id FROM external_orders
        WHERE tenant_id=? AND channel='SHOPIFY' AND account=? AND external_id=?""",
                     (config.tenant, config.shop, external_id)).fetchone()
    if row:
        return row["order_id"]
    raise HTTPException(404, "Shopify order not found in the presentation store")


def _order_snapshot(config, external_id):
    with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
        order_id = linked_order_id(db, config, external_id)
    try:
        return service.order_detail(order_id, config.tenant)
    except KeyError:
        raise HTTPException(404, "Shopify order not found in the presentation store") from None


def _order(config, external_id):
    return _order_snapshot(config, external_id)[:2]


def _can_send(config, order, assessment, *, existing_reply=False):
    return (normalize_phone(order["phone"]) == config.phone and assessment["queue_status"] == "open"
            and not assessment["storefront_conflict"] and not assessment["outcome"]
            and (not assessment["needs_review"] or existing_reply and assessment.get("buyer_scenario"))
            and assessment["decision_revision"] is None
            and assessment["intent"] is None)


@contextmanager
def _receipts():
    # Only opaque checkout identifiers, provider receipts and statuses enter this local file.
    path = service.STATE_PATH.with_name("presentation-sandbox.sqlite3")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS sends (
                tenant TEXT NOT NULL, shop TEXT NOT NULL, external_id TEXT NOT NULL,
                account TEXT NOT NULL, sid TEXT, status TEXT NOT NULL, error_code INTEGER,
                PRIMARY KEY (tenant, shop, external_id))""")
            yield db
    except (OSError, sqlite3.Error) as exc:
        raise StateUnavailable("Presentation send ledger is unavailable") from exc


def _key(config, external_id):
    return config.tenant, config.shop, external_id


def _provider(method, url, config, *, data=None):
    with httpx.Client(auth=(config.account, config.token), timeout=8, trust_env=False) as client:
        return client.request(method, url, data=data)


def _receipt_payload(external_id, status, error_code=None):
    return {"mode": "twilio_whatsapp_sandbox", "shopify_order_id": external_id, "status": status,
            "error_code": error_code}


def _provider_state(response):
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Unexpected Twilio response")
    code = payload.get("error_code", payload.get("code"))
    code = code if type(code) is int else None
    if 400 <= response.status_code < 500:
        return None, "rejected", code
    status, sid = payload.get("status"), payload.get("sid")
    if (not response.is_success or not isinstance(sid, str) or not MESSAGE_SID.fullmatch(sid)
            or status not in ("accepted", "queued", "sending", "sent", "delivered", "read",
                              "failed", "undelivered", "canceled")):
        raise ValueError("Unconfirmed Twilio response")
    return sid, status, code


@router.get("/orders/{external_id}")
def inspect(external_id: OrderNumber, config: Presentation = Depends(presentation)):
    from datetime import datetime, timezone

    from next_action import ACTION_CODES, Policy, recommend
    from presentation_meta import contact_state
    from risk_engine import CHECK_COUNT

    order, assessment, conversation = _order_snapshot(config, external_id)
    result = {field: assessment[field] for field in ("decision", "queue_status", "verified", "needs_review", "intent")}
    result["shopify_test_order"] = order["product"].startswith(SHOPIFY_TEST_ORDER_LABEL)
    revision = assessment["decision_revision"]
    result["verification_source"] = next((reply["source"] for reply in reversed(conversation)
                                          if reply["decision_revision"] == revision), None)
    if result["shopify_test_order"]:
        contact = contact_state(config, external_id)
        findings = order.get("risk_address_findings")
        policy = service.dispatch_advice.settings(config.tenant).next_action or Policy()
        action = recommend(order, assessment, json.loads(findings) if findings else None,
                           contact, policy, at=datetime.now(timezone.utc))
        result["whatsapp_status"] = contact.get("status") or (
            "not_submitted" if contact.get("window_open") else "window_unavailable")
    else:
        action = assessment.get("next_action")
    result["risk"] = {"score": assessment["rule_score"], "zone": assessment["zone"],
                      "triggered_adverse_groups": assessment["signal_count"], "implemented_checks": CHECK_COUNT}
    result["implemented_action_count"] = len(ACTION_CODES)
    if action:
        result["next_action"] = {field: action[field] for field in ("action", "title", "reason", "next_step", "fallback")}
    return {"shopify_order_id": external_id, **result}


@router.post("/orders/{external_id}/send")
def send(external_id: OrderNumber, config: Sandbox = Depends(sandbox)):
    if not _can_send(config, *_order(config, external_id)):
        raise HTTPException(409, "Use an open and unreviewed COD checkout with the joined presentation phone")
    key = _key(config, external_id)
    with _receipts() as db:
        claimed = db.execute("""INSERT INTO sends (tenant,shop,external_id,account,status) VALUES (?,?,?,?,'submitting')
            ON CONFLICT DO NOTHING""", (*key, config.account)).rowcount
    if not claimed:
        raise HTTPException(409, "A send was already attempted for this checkout. Check its status.")
    try:
        response = _provider("POST", f"{config.messages}.json", config, data={
            "From": SANDBOX, "To": f"whatsapp:+{config.phone}",
            "Body": f"COD-Guard classroom demo (Twilio Sandbox): please confirm or cancel test order {external_id}.",
        })
        sid, status, error_code = _provider_state(response)
    except (httpx.HTTPError, ValueError):
        sid, status, error_code = None, "unconfirmed", None
    with _receipts() as db:
        db.execute("""UPDATE sends SET sid=?,status=?,error_code=?
            WHERE tenant=? AND shop=? AND external_id=?""", (sid, status, error_code, *key))
    return _receipt_payload(external_id, status, error_code)


@router.get("/orders/{external_id}/delivery")
def delivery(external_id: OrderNumber, config: Sandbox = Depends(sandbox)):
    _order(config, external_id)
    path = service.STATE_PATH.with_name("presentation-sandbox.sqlite3")
    row = None
    if path.is_file():
        with _receipts() as db:
            row = db.execute("SELECT * FROM sends WHERE tenant=? AND shop=? AND external_id=?",
                             _key(config, external_id)).fetchone()
    if row is None:
        return _receipt_payload(external_id, "not_submitted")
    sid = row["sid"]
    if not sid or row["status"] in ("delivered", "read", "failed", "undelivered", "canceled"):
        return _receipt_payload(external_id, row["status"], row["error_code"])
    if row["account"] != config.account:
        raise HTTPException(409, "Restore the Twilio account used for this checkout to refresh delivery")
    try:
        response = _provider("GET", f"{config.messages}/{sid}.json", config)
        refreshed, status, code = _provider_state(response)
        if refreshed != sid:
            raise ValueError("Unexpected Twilio message")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Could not refresh Twilio delivery. Check again without resending.") from None
    with _receipts() as db:
        db.execute("""UPDATE sends SET status=?,error_code=? WHERE tenant=? AND shop=? AND external_id=?
            AND status=?""", (status, code, *_key(config, external_id), row["status"]))
        current = db.execute("SELECT status,error_code FROM sends WHERE tenant=? AND shop=? AND external_id=?",
                             _key(config, external_id)).fetchone()
    return _receipt_payload(external_id, current["status"], current["error_code"])
