"""Consent-bound outbound WhatsApp and Urdu keypad verification."""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
from secrets import token_urlsafe
from uuid import uuid4
from xml.etree import ElementTree as ET

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field, SecretStr, StrictBool
from starlette.concurrency import run_in_threadpool

import merchant_connectors as settings
from buyer_intent import interpret
import public_https
import service
import whatsapp_cloud as cloud
from integration_jobs import PermanentFailure, enqueue
from merchant_auth import _private_lookup
from merchant_integration_routes import owner_write, require_platform
from operators import Operator, require_operator, write_operator
from pakistan_phone import normalize_phone
from platform_data import encrypt
from records import audit, connect, now, write
from storage import update_state
from verification import VOICE_LIMIT_BYTES, transcribe_voice_note


router = APIRouter()
log = logging.getLogger(__name__)
WA, CALLS = "whatsapp", "calls"
ACTIONABLE = ("submitting", "accepted", "unconfirmed", "waiting_review")
RETRYABLE = ("unconfirmed", "failed", "expired", "cancelled", "waiting_review", "accepted")
_KEEP = object()
_ACCOUNT_FIELDS = ("waba_id", "phone_number_id", "template_id", "token", "app_secret",
                   "verify_token", "signing_key", "api_version", "business_verified")
_VERIFICATION_EVENTS = (
    "contact_queued", "contact_accepted", "contact_failed", "contact_resent",
    "whatsapp_sent", "whatsapp_delivered", "whatsapp_read", "whatsapp_failed",
    "whatsapp_inbound_received", "auto_qa_replied", "auto_qa_blocked", "auto_qa_failed",
    "whatsapp_ack_sent", "whatsapp_ack_delivered", "whatsapp_ack_read", "whatsapp_ack_failed",
    "whatsapp_ack_blocked",
    "contact_opt_in", "contact_opt_out",
)


def _account(tenant, cfg):
    return cloud.Account(tenant_id=tenant, **{k: cfg[k] for k in _ACCOUNT_FIELDS if k in cfg})


def enabled():
    return os.environ.get("COD_GUARD_LIVE_BUYER_CONTACT") == "1"


class WhatsAppSetup(BaseModel):
    waba_id: str = Field(pattern=r"^[0-9]{1,32}$")
    phone_number_id: str = Field(pattern=r"^[0-9]{1,32}$")
    template_id: str = Field(pattern=r"^[0-9]{1,32}$")
    token: SecretStr = Field(min_length=24, max_length=8192)
    app_secret: SecretStr = Field(min_length=16, max_length=128)
    business_verified: StrictBool


class CallsSetup(BaseModel):
    account_sid: str = Field(pattern=r"^AC[0-9A-Fa-f]{32}$")
    auth_token: SecretStr = Field(min_length=16, max_length=128)
    from_number: str = Field(pattern=r"^\+[1-9][0-9]{7,14}$")
    prompt_url: str = Field(min_length=10, max_length=500)


class Consent(BaseModel):
    opted_in: StrictBool
    evidence_reference: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,95}$")


def _channel(value):
    if value not in (WA, CALLS):
        raise HTTPException(404, "Verification channel not found")
    return value


def _config(db, tenant, channel):
    return settings.read(db, tenant, channel, channel)["credentials"]


def _configure(tenant, actor, channel, fields):
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        try:
            previous = _config(db, tenant, channel)
        except KeyError:
            settings.create(db, tenant, channel, "WhatsApp" if channel == WA else "Urdu calls",
                            "", fields, connector_id=channel)
        else:
            if channel == WA and previous["phone_number_id"] != fields["phone_number_id"]:
                raise HTTPException(409, "Disconnect the existing WhatsApp sender before changing its phone number")
            fields.update({k: previous[k] for k in ("signing_key", "verify_token") if k in previous})
            settings.update_credentials(db, tenant, channel, fields)
        audit(db, tenant, actor, "verification_channel_configured", reference=channel)


@router.post("/merchant/channels/whatsapp")
def whatsapp_setup(body: WhatsAppSetup, response: Response, operator: Operator = Depends(owner_write)):
    if not body.business_verified:
        raise HTTPException(422, "Confirm the Meta business and utility template are approved")
    try:
        callback = f"{settings.public_base()}/providers/whatsapp/{operator.tenant_id}"
    except ValueError:
        raise HTTPException(503, "Configure a public API base URL first") from None
    fields = body.model_dump(exclude={"token", "app_secret"})
    fields.update(token=body.token.get_secret_value(), app_secret=body.app_secret.get_secret_value(),
                  signing_key=token_urlsafe(32), verify_token=token_urlsafe(32))
    _configure(operator.tenant_id, operator.actor, WA, fields)
    response.headers["Cache-Control"] = "no-store"
    return {"callback_url": callback, "verify_token": fields["verify_token"], "live_enabled": enabled()}


@router.post("/merchant/channels/calls")
def calls_setup(body: CallsSetup, operator: Operator = Depends(owner_write)):
    try:
        parts = public_https.endpoint(body.prompt_url)
        if parts.query:
            raise ValueError("Use a public HTTPS URL for the Urdu audio prompt")
        public_https.verify_url(body.prompt_url)
        settings.public_base()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    _configure(operator.tenant_id, operator.actor, CALLS,
               body.model_dump(exclude={"auth_token"}) | {"auth_token": body.auth_token.get_secret_value()})
    return {"status": "configured", "live_enabled": enabled()}


def _recipient(tenant, phone):
    return _private_lookup("buyer-verification", f"{tenant}:{phone}")


def _order(db, tenant, order_id):
    order, assessment = service._assess_in_transaction(db, tenant, order_id)
    if order["data_source"].casefold() in ("synthetic", "daraz"):
        raise ValueError("This order source does not support buyer contact")
    phone = normalize_phone(order["phone"])
    if not phone:
        raise ValueError("A valid Pakistan mobile number is required")
    return order, assessment, phone


def _is_open(order, assessment):
    return order["queue_status"] == "open" and not order["storefront_conflict"] and not assessment["outcome"]


def _consent(db, tenant, channel, recipient, opt_in, evidence, actor):
    db.execute("""INSERT INTO merchant_contact_consent (tenant_id,channel,recipient,opted_in,evidence)
        VALUES (?,?,?,?,?) ON CONFLICT(tenant_id,channel,recipient) DO UPDATE SET
        opted_in=excluded.opted_in,evidence=excluded.evidence,changed_at=now()""",
               (tenant, channel, recipient, opt_in, evidence))
    if not opt_in:
        db.execute("""UPDATE merchant_verification_attempts SET status='cancelled'
            WHERE tenant_id=? AND channel=? AND recipient=? AND status IN
            ('queued','submitting','accepted','unconfirmed','waiting_review')""", (tenant, channel, recipient))
    audit(db, tenant, actor, "contact_opt_in" if opt_in else "contact_opt_out", reference=channel)


def _permitted(db, tenant, channel, recipient):
    row = db.execute("""SELECT opted_in FROM merchant_contact_consent
        WHERE tenant_id=? AND channel=? AND recipient=?""", (tenant, channel, recipient)).fetchone()
    return bool(row and row["opted_in"])


@router.put("/merchant/orders/{order_id}/contact-consent/{channel}")
def record_consent(order_id: str, channel: str, body: Consent, operator: Operator = Depends(write_operator)):
    require_platform()
    channel = _channel(channel)
    tenant = operator.tenant_id
    try:
        with write(service.STATE_PATH, tenant_id=tenant) as db:
            _, _, phone = _order(db, tenant, order_id)
            _consent(db, tenant, channel, _recipient(tenant, phone), body.opted_in, body.evidence_reference, operator.actor)
    except KeyError:
        raise HTTPException(404, "Order not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return {"opted_in": body.opted_in}


@router.get("/merchant/orders/{order_id}/verification")
def status(order_id: str, operator: Operator = Depends(require_operator)):
    require_platform()
    tenant = operator.tenant_id
    mode = "live" if enabled() else "simulated"
    with connect(service.STATE_PATH, tenant_id=tenant) as db:
        try:
            _, _, phone = _order(db, tenant, order_id)
        except KeyError:
            raise HTTPException(404, "Order not found") from None
        except ValueError:
            return {"channels": [], "live_enabled": enabled(), "mode": mode}
        channels = {row["kind"] for row in db.execute("""SELECT kind FROM merchant_connectors
            WHERE tenant_id=? AND active AND kind IN ('whatsapp','calls')""", (tenant,))}
        event_slots = ",".join("?" for _ in _VERIFICATION_EVENTS)
        events = [dict(row) for row in db.execute(f"""SELECT action,reference,at,actor FROM audit_events
            WHERE tenant_id=? AND order_id=? AND action IN ({event_slots}) ORDER BY id DESC LIMIT 10""",
                                                  (tenant, order_id, *_VERIFICATION_EVENTS)).fetchall()]
        result = []
        for channel in sorted(channels):
            recipient = _recipient(tenant, phone)
            consent_row = db.execute("""SELECT opted_in,evidence,changed_at FROM merchant_contact_consent
                WHERE tenant_id=? AND channel=? AND recipient=?""", (tenant, channel, recipient)).fetchone()
            attempt = db.execute("""SELECT id,status,delivery_status,provider_id,provider_error,created_at
                FROM merchant_verification_attempts
                WHERE tenant_id=? AND order_id=? AND channel=? ORDER BY created_at DESC LIMIT 1""",
                                 (tenant, order_id, channel)).fetchone()
            result.append({
                "channel": channel,
                "opted_in": bool(consent_row and consent_row["opted_in"]),
                "consent_source": consent_row["evidence"] if consent_row else None,
                "consent_at": consent_row["changed_at"] if consent_row else None,
                "attempt": dict(attempt) if attempt else None,
                "events": events,
            })
    return {"channels": result, "live_enabled": enabled(), "mode": mode}


@router.post("/merchant/orders/{order_id}/verification/{channel}", status_code=202)
def dispatch(order_id: str, channel: str, resend: bool = False, operator: Operator = Depends(write_operator)):
    require_platform()
    channel = _channel(channel)
    if not enabled():
        raise HTTPException(409, "Live buyer contact is disabled for this deployment")
    tenant = operator.tenant_id
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        try:
            order, assessment, phone = _order(db, tenant, order_id)
        except KeyError:
            raise HTTPException(404, "Order not found") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        try:
            _config(db, tenant, channel)
        except KeyError:
            raise HTTPException(409, "Configure this verification channel first") from None
        recipient = _recipient(tenant, phone)
        if not _is_open(order, assessment) or assessment["verified"]:
            raise HTTPException(409, "This order does not need automated verification")
        if not _permitted(db, tenant, channel, recipient):
            raise HTTPException(409, "Record the buyer’s opt-in before contacting them")
        revision = assessment["decision_revision"] or 0
        if resend:
            existing = db.execute("""SELECT id,status FROM merchant_verification_attempts
                WHERE tenant_id=? AND order_id=? AND channel=? AND expected_revision=?""",
                                  (tenant, order_id, channel, revision)).fetchone()
            if existing and existing["status"] in RETRYABLE:
                db.execute("DELETE FROM merchant_verification_attempts WHERE tenant_id=? AND id=?",
                           (tenant, existing["id"]))
                audit(db, tenant, operator.actor, "contact_resent", order_id=order_id, reference=channel)
        return _queue_attempt(db, tenant, order_id, channel, recipient, revision, operator.actor)


def _queue_attempt(db, tenant, order_id, channel, recipient, revision, actor):
    attempt = uuid4().hex
    ttl = "24 hours" if channel == WA else "15 minutes"
    inserted = db.execute("""INSERT INTO merchant_verification_attempts
        (tenant_id,id,order_id,channel,connector_id,actor,recipient,expected_revision,status,delivery_status,expires_at)
        VALUES (?,?,?,?,?,?,?,?,'queued','queued',now()+CAST(? AS interval))
        ON CONFLICT (tenant_id,order_id,channel,expected_revision) DO NOTHING""",
                          (tenant, attempt, order_id, channel, channel, actor, recipient, revision, ttl)).rowcount
    if not inserted:
        return dict(db.execute("""SELECT id,status FROM merchant_verification_attempts
            WHERE tenant_id=? AND order_id=? AND channel=? AND expected_revision=?""",
                               (tenant, order_id, channel, revision)).fetchone())
    enqueue(db, tenant, "buyer_contact", attempt, {"attempt": attempt})
    audit(db, tenant, actor, "contact_queued", order_id=order_id, reference=channel)
    return {"id": attempt, "status": "queued"}


def auto_trigger_for_order(tenant, order_id, *, actor="shopify-webhook", sms_opted_in=False):
    if not enabled():
        return None
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        try:
            cfg = _config(db, tenant, WA)
        except KeyError:
            return None
        try:
            order, assessment, phone = _order(db, tenant, order_id)
        except (KeyError, ValueError):
            return None
        if (not _is_open(order, assessment) or assessment["verified"]
                or assessment["decision"] == "SHIP"):
            return None
        recipient = _recipient(tenant, phone)
        consent_row = db.execute("""SELECT opted_in FROM merchant_contact_consent
            WHERE tenant_id=? AND channel=? AND recipient=?""", (tenant, WA, recipient)).fetchone()
        if consent_row is None:
            if sms_opted_in:
                _consent(db, tenant, WA, recipient, True, "shopify_sms_marketing_consent", actor)
            elif cfg.get("auto_opt_in_cod_checkout"):
                _consent(db, tenant, WA, recipient, True, "shopify_checkout_cod_order", actor)
        if not _permitted(db, tenant, WA, recipient):
            return None
        return _queue_attempt(db, tenant, order_id, WA, recipient, assessment["decision_revision"] or 0, actor)


def _attempt(db, tenant, attempt):
    return db.execute("""SELECT *,expires_at>now() AS current FROM merchant_verification_attempts
        WHERE tenant_id=? AND id=?""", (tenant, attempt)).fetchone()


def _valid(db, tenant, attempt, phone=None):
    if not attempt["current"] or not _permitted(db, tenant, attempt["channel"], attempt["recipient"]):
        return None
    try:
        order, assessment, current_phone = _order(db, tenant, attempt["order_id"])
    except (ValueError, KeyError):
        return None
    if (not _is_open(order, assessment) or _recipient(tenant, current_phone) != attempt["recipient"]
            or (phone and current_phone != phone) or (assessment["decision_revision"] or 0) != attempt["expected_revision"]):
        return None
    return order, current_phone


def _change(db, tenant, attempt, status, provider=None, *, delivery_status=None, provider_error=_KEEP):
    if provider_error is _KEEP:
        db.execute("""UPDATE merchant_verification_attempts
            SET status=?,provider_id=COALESCE(provider_id,?),delivery_status=COALESCE(?,delivery_status)
            WHERE tenant_id=? AND id=?""", (status, provider, delivery_status, tenant, attempt))
    else:
        db.execute("""UPDATE merchant_verification_attempts
            SET status=?,provider_id=COALESCE(provider_id,?),delivery_status=COALESCE(?,delivery_status),provider_error=?
            WHERE tenant_id=? AND id=?""", (status, provider, delivery_status, provider_error, tenant, attempt))


def send(tenant, payload):
    attempt_id = payload["attempt"]
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        attempt = _attempt(db, tenant, attempt_id)
        if not attempt or attempt["status"] not in ("queued", "submitting"):
            return
        if attempt["status"] == "submitting":
            _change(db, tenant, attempt_id, "unconfirmed", delivery_status="failed",
                    provider_error="Worker restarted during submission; provider acceptance unconfirmed.")
            return
        if not enabled() or not _valid(db, tenant, attempt):
            _change(db, tenant, attempt_id, "cancelled", delivery_status="cancelled")
            return
        _change(db, tenant, attempt_id, "submitting", delivery_status="submitting", provider_error=None)
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        attempt = _attempt(db, tenant, attempt_id)
        if attempt["status"] != "submitting":
            return
        validated = _valid(db, tenant, attempt)
        if not enabled() or not validated:
            _change(db, tenant, attempt_id, "cancelled", delivery_status="cancelled")
            return
        order, phone = validated
        order_ref = order["source_order_id"] or order["order_id"]
        try:
            cfg = _config(db, tenant, attempt["channel"])
            if attempt["channel"] == WA:
                sender = cloud.CloudTransport(_account(tenant, cfg))
                try:
                    template = sender.verify_template()
                except cloud.CloudError as tpl_exc:
                    msg = str(tpl_exc).casefold()
                    if cfg.get("allow_interactive_fallback") and any(
                        kw in msg for kw in ("approved", "differs", "utility", "not exist", "error 100")
                    ):
                        log.warning("WhatsApp template unavailable for %s; trying interactive buttons (%s)",
                                    order["order_id"], str(tpl_exc)[:160])
                        provider_id = sender.send_interactive_buttons(order_ref, phone, attempt_id)
                    else:
                        raise
                else:
                    provider_id = sender.send(order_ref, phone, template, attempt_id)
            else:
                provider_id = _call(tenant, attempt_id, cfg, phone)
        except (cloud.CloudError, httpx.HTTPError, ValueError, KeyError, RuntimeError) as exc:
            err = str(exc).strip()[:240] or type(exc).__name__
            log.warning("Verification send failed for order=%s channel=%s: %s",
                        order["order_id"], attempt["channel"], err)
            # Provider acceptance is uncertain after a transport error. Never submit a second contact.
            _change(db, tenant, attempt_id, "unconfirmed", delivery_status="failed", provider_error=err)
            audit(db, tenant, "verification-worker", "contact_failed", order_id=order["order_id"], reference=err[:120])
            return
        _change(db, tenant, attempt_id, "accepted", provider_id, delivery_status="accepted", provider_error=None)
        audit(db, tenant, "verification-worker", "contact_accepted", order_id=order["order_id"],
              reference=provider_id[:64])


def _call_base(tenant, attempt):
    return f"{settings.public_base()}/providers/calls/{tenant}/{attempt}"


def _call(tenant, attempt, cfg, phone):
    callback = _call_base(tenant, attempt)
    twiml = ET.Element("Response")
    gather = ET.SubElement(twiml, "Gather", input="dtmf", numDigits="1", timeout="8",
                           action=f"{callback}/answer", method="POST", actionOnEmptyResult="true")
    ET.SubElement(gather, "Play").text = cfg["prompt_url"]
    ET.SubElement(twiml, "Hangup")
    result = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{cfg['account_sid']}/Calls.json",
                        auth=(cfg["account_sid"], cfg["auth_token"]), data={
                            "From": cfg["from_number"], "To": "+" + phone,
                            "Twiml": ET.tostring(twiml, encoding="unicode"),
                            "StatusCallback": f"{callback}/status", "StatusCallbackMethod": "POST",
                        }, timeout=10, follow_redirects=False)
    result.raise_for_status()
    sid = result.json()["sid"]
    if not re.fullmatch(r"CA[0-9A-Fa-f]{32}", sid):
        raise ValueError("Invalid call identifier")
    return sid


def _apply(db, tenant, attempt, text, intent, source, phone=None):
    if attempt["status"] not in ACTIONABLE:
        return
    validated = _valid(db, tenant, attempt, phone)
    if not validated:
        _change(db, tenant, attempt["id"], "waiting_review")
        return
    order, _ = validated
    if intent == "CONFIRM" and db.execute("""SELECT 1 FROM audit_events
        WHERE tenant_id=? AND order_id=? AND action='buyer_conversation_issue' AND
        (reference LIKE 'address_change:%' OR reference LIKE 'delay:%')""",
                                         (tenant, order["order_id"])).fetchone():
        return
    with update_state(db, tenant, (order["order_id"],)) as state:
        service.apply_verification(state, order, text, intent, source, "verification-worker")
    _change(db, tenant, attempt["id"], {"CONFIRM": "confirmed", "DENY": "denied"}.get(intent, "waiting_review"))
    if attempt["channel"] == WA and intent in ("CONFIRM", "DENY"):
        decision = "SHIP" if intent == "CONFIRM" else "HOLD_CANCEL"
        enqueue(db, tenant, "buyer_decision_ack", f"ack:{attempt['id']}:{intent}",
                {"order_id": order["order_id"], "decision": decision, "intent": intent, "attempt_id": attempt["id"]})


@router.post("/providers/calls/{tenant}/{attempt_id}/{action}")
async def call_callback(tenant: str, attempt_id: str, action: str, request: Request):
    require_platform()
    if action not in ("status", "answer"):
        raise HTTPException(404, "Unknown call callback")
    form = await request.form()
    if any(not isinstance(value, str) for _, value in form.multi_items()):
        raise HTTPException(400, "Invalid Twilio callback data")
    def process():
        with write(service.STATE_PATH, tenant_id=tenant) as db:
            try:
                cfg = _config(db, tenant, CALLS)
            except KeyError:
                raise HTTPException(404, "Call configuration not found") from None
            url = f"{_call_base(tenant, attempt_id)}/{action}"
            signed = url + "".join(key + value for key in sorted(form)
                                   for value in sorted(set(form.getlist(key))))
            expected = base64.b64encode(hmac.digest(cfg["auth_token"].encode(), signed.encode(), "sha1")).decode()
            signature = request.headers.get("X-Twilio-Signature", "")
            if (not signature.isascii() or not hmac.compare_digest(signature, expected)
                    or form.get("AccountSid") != cfg["account_sid"]):
                raise HTTPException(401, "Invalid Twilio callback")
            attempt = _attempt(db, tenant, attempt_id)
            provider = form.get("CallSid", "")
            contact = normalize_phone(form.get("To"))
            if (not attempt or attempt["channel"] != CALLS or not contact
                    or _recipient(tenant, contact) != attempt["recipient"]
                    or not re.fullmatch(r"CA[0-9A-Fa-f]{32}", provider)
                    or attempt["provider_id"] not in (None, provider) or attempt["status"] not in ACTIONABLE):
                return
            if action == "answer":
                digit = form.get("Digits", "")
                intent = {"1": "CONFIRM", "2": "DENY"}.get(digit, "UNCLEAR")
                _apply(db, tenant, attempt, {"1": "Buyer pressed 1 to confirm", "2": "Buyer pressed 2 to cancel"}
                       .get(digit, "No clear keypad response"), intent, "urdu_call", contact)
            elif form.get("CallStatus") in ("busy", "no-answer", "failed", "canceled", "completed"):
                _change(db, tenant, attempt_id, "waiting_review", provider)
    await run_in_threadpool(process)
    return Response("<Response><Hangup /></Response>", media_type="application/xml")


def _wa(tenant):
    try:
        with connect(service.STATE_PATH, tenant_id=tenant) as db:
            return _account(tenant, _config(db, tenant, WA))
    except KeyError:
        raise HTTPException(404, "WhatsApp sender not found") from None


@router.get("/providers/whatsapp/{tenant}")
def whatsapp_challenge(tenant: str, request: Request):
    require_platform()
    account = _wa(tenant)
    token = request.query_params.get("hub.verify_token", "")
    value = request.query_params.get("hub.challenge", "")
    if (request.query_params.get("hub.mode") != "subscribe" or not token.isascii()
            or not hmac.compare_digest(account.verify_token, token) or not re.fullmatch(r"[0-9]{1,128}", value)):
        raise HTTPException(401, "Invalid WhatsApp verification challenge")
    return PlainTextResponse(value)


def _wa_messages(tenant, account, payload):
    if payload.get("object") != "whatsapp_business_account":
        return
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        for entry in payload.get("entry", []):
            if entry.get("id") != account.waba_id:
                continue
            for change in entry.get("changes", []):
                value = change.get("value", {})
                if change.get("field") != "messages" or value.get("metadata", {}).get("phone_number_id") != account.phone_number_id:
                    continue
                for event in value.get("statuses", []):
                    _wa_status(db, tenant, event)
                for message in value.get("messages", []):
                    _wa_message(db, tenant, account, message)


def _wa_status(db, tenant, event):
    phone = normalize_phone(event.get("recipient_id"))
    provider = event.get("id")
    ev_status = event.get("status")
    if (not phone or not isinstance(provider, str) or not 1 <= len(provider) <= 256
            or ev_status not in ("sent", "delivered", "read", "failed")):
        return
    err_text = None
    if ev_status == "failed":
        errs = event.get("errors") or []
        if isinstance(errs, list) and errs and isinstance(errs[0], dict):
            code = errs[0].get("code")
            title = str(errs[0].get("title") or errs[0].get("message") or "Delivery failed").strip()
            err_text = f"{code}: {title}"[:240] if code is not None else title[:240]
        else:
            err_text = "WhatsApp delivery failed"
    row = db.execute("""UPDATE merchant_verification_attempts SET provider_id=COALESCE(provider_id,?),
        delivery_status=?,
        provider_error=CASE WHEN ?='failed' THEN ? ELSE provider_error END,
        status=CASE WHEN ?='failed' THEN 'waiting_review' WHEN status='unconfirmed' THEN 'accepted' ELSE status END
        WHERE tenant_id=? AND channel='whatsapp' AND recipient=? AND (provider_id=? OR
        (provider_id IS NULL AND id=?)) AND status IN ('submitting','accepted','unconfirmed','waiting_review','confirmed','denied')
        RETURNING order_id""",
                     (provider, ev_status, ev_status, err_text, ev_status, tenant,
                      _recipient(tenant, phone), provider, event.get("biz_opaque_callback_data", ""))).fetchone()
    if row:
        audit(db, tenant, "whatsapp", f"whatsapp_{ev_status}", order_id=row["order_id"],
              reference=(err_text or provider)[:120])
        return
    match = db.execute("""SELECT order_id, action FROM audit_events
        WHERE tenant_id=? AND action IN ('whatsapp_ack_sent', 'auto_qa_replied') AND reference=?
        ORDER BY id DESC LIMIT 1""", (tenant, f"sent:{provider}")).fetchone()
    if match:
        if ev_status == "sent" and match["action"] == "whatsapp_ack_sent":
            return
        prefix = "whatsapp_ack_" if match["action"] == "whatsapp_ack_sent" else "auto_qa_"
        ack_action = prefix + ev_status
        ack_ref = (f"{err_text} | {provider}" if err_text else provider)[:120]
        if not db.execute("""SELECT 1 FROM audit_events
            WHERE tenant_id=? AND order_id=? AND action=? AND reference=?""",
                          (tenant, match["order_id"], ack_action, ack_ref)).fetchone():
            audit(db, tenant, "whatsapp", ack_action, order_id=match["order_id"], reference=ack_ref)


def _wa_message(db, tenant, account, message):
    phone = normalize_phone(message.get("from"))
    if not phone:
        return
    recipient = _recipient(tenant, phone)
    kind = message.get("type")
    text = (message.get("text") or {}).get("body")
    if kind == "text" and isinstance(text, str) and text.strip().casefold().rstrip(".!؟") in cloud.STOP:
        _consent(db, tenant, WA, recipient, False, "buyer_stop", "whatsapp")
        return
    context = (message.get("context") or {}).get("id")
    button = None
    if kind == "button":
        button = (message.get("button") or {}).get("payload", "")
    elif kind == "interactive":
        interactive = message.get("interactive") or {}
        if interactive.get("type") == "button_reply":
            button = (interactive.get("button_reply") or {}).get("id", "")
    if button is not None:
        if not isinstance(button, str) or not button.isascii():
            return
        attempt_id = button.split(".", 1)[0]
        if not re.fullmatch(r"[a-f0-9]{32}", attempt_id):
            return
        attempt = _attempt(db, tenant, attempt_id)
        if (not attempt or attempt["channel"] != WA or attempt["recipient"] != recipient
                or (context and attempt["provider_id"] not in (None, context))):
            return
        for intent, label in cloud.BUTTONS.items():
            if hmac.compare_digest(button, cloud._button(account, attempt_id, intent)):
                _apply(db, tenant, attempt, label, intent, "whatsapp_button", phone)
                return
        return
    if isinstance(context, str) and context:
        attempt = db.execute("""SELECT *,expires_at>now() AS current FROM merchant_verification_attempts
            WHERE tenant_id=? AND channel='whatsapp' AND recipient=? AND provider_id=?""",
                             (tenant, recipient, context)).fetchone()
    elif kind == "text":
        active = db.execute("""SELECT *,expires_at>now() AS current FROM merchant_verification_attempts
            WHERE tenant_id=? AND channel='whatsapp' AND recipient=? AND expires_at>now()
            AND status IN ('submitting','accepted','unconfirmed','waiting_review')
            ORDER BY created_at DESC LIMIT 2""", (tenant, recipient)).fetchall()
        if len(active) == 1:
            attempt = active[0]
        elif len(active) == 0:
            recent = db.execute("""SELECT *,TRUE AS current FROM merchant_verification_attempts
                WHERE tenant_id=? AND channel='whatsapp' AND recipient=?
                AND created_at > now() - interval '24 hours' AND status='confirmed'
                ORDER BY created_at DESC LIMIT 2""", (tenant, recipient)).fetchall()
            attempt = recent[0] if len(recent) == 1 else None
        else:
            attempt = None
    else:
        return
    if not attempt or attempt["status"] not in (*ACTIONABLE, "confirmed"):
        return
    if kind == "text" and isinstance(text, str) and 0 < len(text.strip()) <= 2000:
        intent = interpret(text)
        if intent in ("CONFIRM", "DENY"):
            if attempt["status"] in ACTIONABLE:
                _apply(db, tenant, attempt, text, intent, "whatsapp", phone)
            return
        inbound_ref = message.get("id")
        if not isinstance(inbound_ref, str) or not inbound_ref.strip():
            inbound_ref = "inb-" + hashlib.sha256(f"{attempt['id']}:{text}".encode()).hexdigest()[:24]
        inbound_ref = inbound_ref.strip()[:120]
        if db.execute("""SELECT 1 FROM audit_events WHERE tenant_id=? AND order_id=?
            AND action='whatsapp_inbound_received' AND reference=?""",
                      (tenant, attempt["order_id"], inbound_ref)).fetchone():
            return
        is_actionable_valid = attempt["status"] in ACTIONABLE and _valid(db, tenant, attempt, phone)
        is_confirmed = attempt["status"] == "confirmed"
        if is_actionable_valid or is_confirmed:
            if is_actionable_valid:
                _change(db, tenant, attempt["id"], "waiting_review")
            stored_text = encrypt(text, tenant, attempt["order_id"], "message.text") if getattr(db, "encrypted", False) else text
            db.execute("""INSERT INTO messages
                (tenant_id, order_id, text, source, intent, decision, why, at, actor, decision_revision)
                VALUES (?, ?, ?, 'whatsapp_inbound', ?, NULL, 'Incoming buyer question', ?, 'whatsapp', ?)""",
                       (tenant, attempt["order_id"], stored_text, intent, now(), attempt["expected_revision"]))
            audit(db, tenant, "whatsapp", "whatsapp_inbound_received",
                  order_id=attempt["order_id"], reference=inbound_ref)
            if is_actionable_valid:
                reference = f"{intent}:{attempt['id']}"
                if not db.execute("""SELECT 1 FROM audit_events WHERE tenant_id=? AND order_id=?
                    AND action='buyer_conversation_issue' AND reference=?""",
                                  (tenant, attempt["order_id"], reference)).fetchone():
                    audit(db, tenant, "whatsapp", "buyer_conversation_issue",
                          order_id=attempt["order_id"], reference=reference)
            enqueue(db, tenant, "buyer_qa_auto_reply", f"qa:{inbound_ref}",
                    {"order_id": attempt["order_id"], "text": text, "intent": intent, "inbound_id": inbound_ref})
    elif kind == "audio" and attempt["status"] in ACTIONABLE:
        media_id = (message.get("audio") or {}).get("id")
        if isinstance(media_id, str) and re.fullmatch(r"[0-9]{1,32}", media_id) and _valid(db, tenant, attempt, phone):
            enqueue(db, tenant, "buyer_audio", f"{attempt['id']}:{media_id}",
                    {"attempt": attempt["id"], "media": media_id})


@router.post("/providers/whatsapp/{tenant}")
async def whatsapp_callback(tenant: str, request: Request):
    require_platform()
    account = await run_in_threadpool(_wa, tenant)
    body = await request.body()
    if len(body) > 1024 * 1024:
        raise HTTPException(413, "WhatsApp callback is too large")
    if not cloud.signed_callback(account, body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(401, "Invalid WhatsApp callback signature")
    try:
        await run_in_threadpool(_wa_messages, tenant, account, json.loads(body))
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise HTTPException(422, "Invalid WhatsApp callback") from None
    return {"ok": True}


def transcribe(tenant, payload):
    account = _wa(tenant)
    media = cloud.CloudTransport(account).request("GET", payload["media"])
    url = media.get("url", "")
    parsed = public_https.endpoint(url)
    if parsed.hostname != "lookaside.fbsbx.com":
        raise PermanentFailure("Meta audio URL was outside the media host")
    status, _, audio = public_https.request("GET", url, headers={"Authorization": f"Bearer {account.token}"},
                                            limit=VOICE_LIMIT_BYTES)
    if status != 200:
        raise RuntimeError("Meta audio download failed")
    result = transcribe_voice_note(audio, suffix=".ogg")
    text = result["text"][:2000] if result["ok"] else "Voice note could not be transcribed"
    with write(service.STATE_PATH, tenant_id=tenant) as db:
        attempt = _attempt(db, tenant, payload["attempt"])
        if attempt:
            _apply(db, tenant, attempt, text, "UNCLEAR", "whatsapp_voice_review")
