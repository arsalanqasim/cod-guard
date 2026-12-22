"""Scoped AI-agent API (Muse via MCP) with two-tier WhatsApp and money guardrails."""
from datetime import datetime, timedelta, timezone
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from address_quality import parse_pakistan_address
from courier_intelligence import summarize_couriers
from decision_intelligence import load_cost_profile, recommend_actions
import merchant_connectors as settings
from merchant_integration_routes import machine
import merchant_verification
from operators import Operator
from pakistan_phone import normalize_phone
from platform_data import decrypt, encrypt, tenant_connection
from records import audit, now, open_order, select_orders
import service
from storage import update_state
from verification import parse_reply
import whatsapp_cloud as cloud


def _no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/v1/agent", dependencies=[Depends(_no_store)])

INBOUND_SOURCES = ("whatsapp", "whatsapp_inbound", "whatsapp_button", "whatsapp_voice_review")
WINDOW_HOURS = 24

_COMMITMENT_PATTERNS = (
    ("discount_or_percent",
     r"(?:\b(?:discount|riayat|rebate|promo|coupon|voucher|markdown)\b|"
     r"\b\d+\s*%\s*(?:off|discount|kam)?\b|\b\d+\s*(?:rupee|rs|pkr)\s*off\b|"
     r"رعایت|ڈسکاؤنٹ|کم\s*کر|سستا)"),
    ("price_or_freebie",
     r"(?:\bfree\s+(?:delivery|shipping|item|gift|parcel)\b|\b(?:final\s+price|price\s+change|price\s+reduced|lower\s+price|muft)\b|"
     r"\bkam\s+(?:kar|ho)\b|مفت|قیمت\s*کم|فائنل\s*قیمت)"),
    ("refund_or_return",
     r"(?:\b(?:refund|paise\s+wapas|paisa\s+wapas|money\s+back|cash\s+back|reimburse|replace\s+for\s+free)\b|"
     r"\b(?:return|wapas)\s+(?:accept|approved|kar\s+d[ei]nge|kar\s+diya)\b|"
     r"ریفنڈ|پیسے\s*واپس|واپسی\s*منظور)"),
    ("payment_instruction",
     r"(?:\b(?:jazzcash|easypaisa|sadapay|nayapay|raast|iban|bank\s+account|account\s+number|send\s+advance|transfer\s+money|pay\s+now)\b|"
     r"ایزی\s*پیسہ|جاز\s*کیش|بینک\s*اکاؤنٹ|ایڈوانس\s*بھیج)"),
    ("cancellation_or_dispatch_promise",
     r"(?:\b(?:order\s+(?:is\s+)?cancelled|we\s+cancelled|cancel\s+kar\s+diya|order\s+(?:is\s+)?shipped|dispatched|bhej\s+diya)\b|"
     r"منسوخ\s*کر\s*دیا|بھیج\s*دیا|ڈسپیچ\s*کر\s*دیا)"),
)


def detect_commercial_commitment(text: str) -> list[str]:
    """Flag money, discount, refund, payment, cancel, or dispatch promises in EN/Roman Urdu/Urdu."""
    if not text:
        return []
    folded = " ".join(text.casefold().split())
    return [name for name, pattern in _COMMITMENT_PATTERNS if re.search(pattern, folded)]


def _mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    return f"•••• {digits[-4:]}" if len(digits) >= 4 else "••••"


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _whatsapp_window(messages: list[dict], *, reference: datetime | None = None) -> tuple[bool, str | None]:
    ref = reference or datetime.now(timezone.utc)
    latest: datetime | None = None
    for msg in messages:
        if msg.get("source") in INBOUND_SOURCES:
            parsed = _parse_iso(msg.get("at"))
            if parsed and (latest is None or parsed > latest):
                latest = parsed
    if latest is None:
        return False, None
    expires = latest + timedelta(hours=WINDOW_HOURS)
    return expires > ref, expires.isoformat()


def _opted_in_for_order(db, tenant: str, order: dict) -> bool:
    phone = normalize_phone(order.get("phone"))
    if not phone:
        return False
    recipient = merchant_verification._recipient(tenant, phone)
    return merchant_verification._permitted(db, tenant, merchant_verification.WA, recipient)


def _load_messages(db, tenant: str, order_id: str) -> list[dict]:
    rows = db.execute(
        """SELECT id, text, source, intent, decision, why, at, actor, decision_revision
           FROM messages WHERE tenant_id=? AND order_id=? ORDER BY id ASC""",
        (tenant, order_id),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["text"] = decrypt(item["text"], tenant, order_id, "message.text") if getattr(db, "encrypted", False) else item["text"]
        result.append(item)
    return result


class WhatsAppReplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    approved: bool = False


class AgentActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal[
        "record_reply",
        "queue_verification",
        "issue_buyer_link",
        "recovery_step",
        "handle_buyer_case",
        "record_outcome",
    ]
    text: str = Field(default="", max_length=2000)
    channel: Literal["whatsapp", "calls"] = "whatsapp"
    reason: Literal["unavailable", "address", "carrier", "damaged", "disputed", "other"] = "other"
    failure_category: str | None = Field(default=None, max_length=40)
    recovery_action: Literal["review", "approved", "relayed", "closed"] = "review"
    revision: int = Field(default=0, ge=0)
    case_id: str = Field(default="", max_length=64)
    case_status: Literal["handled", "declined"] = "handled"
    response: str = Field(default="", max_length=400)
    outcome: Literal["delivered", "returned", "refused"] | None = None


@router.get("/summary")
def summary(operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        orders = select_orders(db, tenant)
        counts = {"total": len(orders), "open": 0, "packing": 0, "needs_review": 0, "conflicts": 0, "closed": 0}
        for order in orders:
            _, assessment = service._assess_in_transaction(db, tenant, order["order_id"])
            if assessment.get("storefront_conflict"):
                counts["conflicts"] += 1
            if assessment.get("outcome") or assessment.get("queue_status") != "open":
                counts["closed"] += 1
            else:
                counts["open"] += 1
                if assessment.get("needs_review"):
                    counts["needs_review"] += 1
                if assessment.get("decision") == "SHIP" and assessment.get("verified") and not assessment.get("needs_review") and not assessment.get("storefront_conflict"):
                    counts["packing"] += 1
        pending_cases = db.execute(
            "SELECT COUNT(*) AS n FROM buyer_cases WHERE tenant_id=? AND status IN ('pending','reopened')",
            (tenant,),
        ).fetchone()["n"]
    return {
        "as_of_utc": now(),
        "tenant_id": tenant,
        "orders": counts,
        "pending_buyer_requests": int(pending_cases or 0),
        "live_contact_enabled": merchant_verification.enabled(),
    }


@router.get("/orders")
def list_orders(
    view: Literal["queue", "packing", "conflicts", "closed", "all"] = "queue",
    search: str = Query(default="", max_length=120),
    limit: int = Query(default=25, ge=1, le=50),
    operator: Operator = Depends(machine("agent:mcp")),
):
    tenant = operator.tenant_id
    needle = search.strip().casefold()
    rows = []
    with tenant_connection(tenant) as db:
        for order in select_orders(db, tenant):
            oid = order["order_id"]
            _, assessment = service._assess_in_transaction(db, tenant, oid)
            if view == "conflicts" and not assessment.get("storefront_conflict"):
                continue
            elif view == "closed" and not (assessment.get("outcome") or assessment.get("queue_status") != "open"):
                continue
            elif view == "packing" and not (
                assessment.get("decision") == "SHIP"
                and assessment.get("verified")
                and not assessment.get("needs_review")
                and not assessment.get("outcome")
                and not assessment.get("storefront_conflict")
                and assessment.get("queue_status") == "open"
            ):
                continue
            elif view == "queue" and (assessment.get("outcome") or assessment.get("queue_status") != "open"):
                continue
            haystack = " ".join(str(order.get(k) or "") for k in ("order_id", "product", "city", "customer_name")).casefold()
            if needle and needle not in haystack:
                continue
            rows.append({
                "order_id": oid,
                "product": order.get("product"),
                "city": order.get("city"),
                "amount_pkr": order.get("amount_pkr"),
                "data_source": order.get("data_source"),
                "phone": _mask_phone(order.get("phone")),
                "decision": assessment.get("decision"),
                "zone": assessment.get("zone"),
                "rule_score": assessment.get("rule_score"),
                "needs_review": bool(assessment.get("needs_review")),
                "storefront_conflict": bool(assessment.get("storefront_conflict")),
                "verified": bool(assessment.get("verified")),
                "outcome": assessment.get("outcome"),
                "queue_status": assessment.get("queue_status"),
            })
            if len(rows) >= limit:
                break
    return {"view": view, "orders": rows}


@router.get("/orders/{order_id}")
def inspect_order(order_id: str, operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        found = select_orders(db, tenant, order_id=order_id)
        if not found:
            raise HTTPException(404, "Order not found")
        order = found[0]
        _, assessment = service._assess_in_transaction(db, tenant, order_id)
        profile = load_cost_profile(db, tenant)
        address_detail = parse_pakistan_address(order.get("address"), order.get("city") or "") if order.get("address") else None
        advice = recommend_actions(order, assessment, profile, address_detail=address_detail)
        messages = _load_messages(db, tenant, order_id)
        window_open, window_expires = _whatsapp_window(messages)
        shipment = db.execute(
            "SELECT courier, tracking, terminal, evidence_reference FROM merchant_shipments WHERE tenant_id=? AND order_id=?",
            (tenant, order_id),
        ).fetchone()
        recovery = db.execute(
            """SELECT revision, reason, failure_category, action, created_at
               FROM merchant_recovery WHERE tenant_id=? AND order_id=? ORDER BY revision DESC LIMIT 1""",
            (tenant, order_id),
        ).fetchone()
        opted_in = _opted_in_for_order(db, tenant, order)
    return {
        "order_id": order_id,
        "product": order.get("product"),
        "city": order.get("city"),
        "items_count": order.get("items_count"),
        "amount_pkr": order.get("amount_pkr"),
        "data_source": order.get("data_source"),
        "phone": _mask_phone(order.get("phone")),
        "decision": assessment.get("decision"),
        "decision_why": assessment.get("decision_why"),
        "decision_revision": assessment.get("decision_revision"),
        "zone": assessment.get("zone"),
        "rule_score": assessment.get("rule_score"),
        "ml_probability": assessment.get("ml_probability"),
        "coverage": assessment.get("coverage"),
        "needs_review": bool(assessment.get("needs_review")),
        "verified": bool(assessment.get("verified")),
        "queue_status": assessment.get("queue_status"),
        "outcome": assessment.get("outcome"),
        "reasons": assessment.get("reasons", []),
        "profit_advice": advice,
        "whatsapp": {"opted_in": opted_in, "window_open": window_open, "window_expires_at": window_expires},
        "messages": messages,
        "shipment": dict(shipment) if shipment else None,
        "recovery": dict(recovery) if recovery else None,
    }


@router.get("/couriers")
def courier_benchmarks(city: str | None = None, operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        rows = db.execute(
            """SELECT o.tenant_id, o.order_id, o.city, o.amount_pkr, e.courier,
                      COALESCE((SELECT terminal.outcome FROM outcomes AS terminal
                        WHERE terminal.tenant_id=e.tenant_id AND terminal.order_id=e.order_id
                        ORDER BY terminal.revision DESC LIMIT 1), e.outcome) AS outcome,
                      e.billed_fee_paisa
               FROM courier_outcome_evidence AS e
               JOIN orders AS o USING (tenant_id, order_id)
               WHERE e.tenant_id=?""",
            (tenant,),
        ).fetchall()
        decrypted = [open_order(db, row) for row in rows]
        profile = load_cost_profile(db, tenant)
    return {"city": city, "couriers": summarize_couriers(decrypted, profile, city_filter=city)}


@router.get("/buyer-requests")
def buyer_requests(operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        rows = db.execute(
            """SELECT id, order_id, kind, category, note, status, created_at
               FROM buyer_cases WHERE tenant_id=? AND status IN ('pending','reopened')
               ORDER BY updated_at, id LIMIT 50""",
            (tenant,),
        ).fetchall()
        return {"requests": [{**dict(r), "note": decrypt(r["note"], tenant, r["id"], "buyer.note")} for r in rows]}


@router.get("/whatsapp/conversations")
def list_conversations(limit: int = Query(default=25, ge=1, le=50), operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    conversations = []
    with tenant_connection(tenant) as db:
        for order in select_orders(db, tenant):
            oid = order["order_id"]
            messages = _load_messages(db, tenant, oid)
            if not messages:
                continue
            window_open, expires = _whatsapp_window(messages)
            latest = messages[-1]
            conversations.append({
                "order_id": oid,
                "product": order.get("product"),
                "city": order.get("city"),
                "phone": _mask_phone(order.get("phone")),
                "opted_in": _opted_in_for_order(db, tenant, order),
                "window_open": window_open,
                "window_expires_at": expires,
                "last_message": latest.get("text"),
                "last_source": latest.get("source"),
                "last_at": latest.get("at"),
                "message_count": len(messages),
            })
            if len(conversations) >= limit:
                break
    return {"conversations": conversations}


@router.get("/whatsapp/conversations/{order_id}")
def get_conversation(order_id: str, operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        found = select_orders(db, tenant, order_id=order_id)
        if not found:
            raise HTTPException(404, "Order not found")
        order = found[0]
        messages = _load_messages(db, tenant, order_id)
        window_open, expires = _whatsapp_window(messages)
        opted_in = _opted_in_for_order(db, tenant, order)
    return {
        "order_id": order_id,
        "product": order.get("product"),
        "city": order.get("city"),
        "amount_pkr": order.get("amount_pkr"),
        "phone": _mask_phone(order.get("phone")),
        "opted_in": opted_in,
        "window_open": window_open,
        "window_expires_at": expires,
        "messages": messages,
    }


def _send_meta_text(db, tenant: str, phone: str, text: str) -> tuple[str, str]:
    if not merchant_verification.enabled():
        return "simulated", f"sim-{uuid4().hex[:12]}"
    try:
        cfg = settings.read(db, tenant, merchant_verification.WA, "whatsapp")["credentials"]
    except KeyError:
        return "simulated", f"sim-{uuid4().hex[:12]}"
    account = cloud.Account(
        tenant_id=tenant,
        waba_id=cfg["waba_id"],
        phone_number_id=cfg["phone_number_id"],
        template_id=cfg["template_id"],
        token=cfg["token"],
        app_secret=cfg["app_secret"],
        verify_token=cfg["verify_token"],
        signing_key=cfg["signing_key"],
        business_verified=bool(cfg.get("business_verified")),
    )
    payload = {"messaging_product": "whatsapp", "to": phone.lstrip("+"), "type": "text", "text": {"body": text}}
    data = cloud.CloudTransport(account).request("POST", f"{account.phone_number_id}/messages", payload)
    provider_id = ((data.get("messages") or [{}])[0]).get("id") or f"wa-{uuid4().hex[:12]}"
    return "sent", provider_id


@router.post("/whatsapp/conversations/{order_id}/reply")
def reply_whatsapp(order_id: str, body: WhatsAppReplyBody, operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    triggers = detect_commercial_commitment(body.text)
    if triggers and not body.approved:
        raise HTTPException(
            409,
            {
                "detail": "This reply mentions money, discounts, refunds, payment, cancellation, or shipping commitments and requires explicit merchant approval.",
                "requires_approval": True,
                "triggers": triggers,
            },
        )
    with tenant_connection(tenant, writable=True) as db:
        found = select_orders(db, tenant, order_id=order_id)
        if not found:
            raise HTTPException(404, "Order not found")
        order = found[0]
        if not _opted_in_for_order(db, tenant, order):
            raise HTTPException(409, "Buyer has not opted in or has opted out of WhatsApp messages.")
        messages = _load_messages(db, tenant, order_id)
        window_open, expires = _whatsapp_window(messages)
        if not window_open:
            raise HTTPException(409, "Meta 24-hour customer service window is closed. No recent inbound buyer message.")
        mode, provider_id = _send_meta_text(db, tenant, order["phone"], body.text)
        stored = encrypt(body.text, tenant, order_id, "message.text") if getattr(db, "encrypted", False) else body.text
        _, assessment = service._assess_in_transaction(db, tenant, order_id)
        db.execute(
            """INSERT INTO messages
               (tenant_id, order_id, text, source, intent, decision, why, at, actor, decision_revision)
               VALUES (?, ?, ?, 'muse_whatsapp_reply', NULL, NULL, ?, ?, ?, ?)""",
            (
                tenant,
                order_id,
                stored,
                "Approved Muse WhatsApp reply" if body.approved else "Guarded Muse WhatsApp reply",
                now(),
                operator.actor,
                assessment.get("decision_revision"),
            ),
        )
        action = "muse_whatsapp_reply_approved" if body.approved else "muse_whatsapp_reply_direct"
        audit(db, tenant, operator.actor, action, order_id=order_id, reference=provider_id)
    return {
        "order_id": order_id,
        "mode": mode,
        "provider_id": provider_id,
        "approved": body.approved,
        "triggers": triggers,
        "window_expires_at": expires,
    }


@router.post("/orders/{order_id}/action")
def run_action(order_id: str, body: AgentActionBody, operator: Operator = Depends(machine("agent:mcp"))):
    tenant = operator.tenant_id
    if body.action == "record_reply":
        if not body.text:
            raise HTTPException(422, "Include reply text.")
        with tenant_connection(tenant, writable=True) as db:
            found = select_orders(db, tenant, order_id=order_id)
            if not found:
                raise HTTPException(404, "Order not found")
            order = found[0]
            intent = parse_reply(body.text)
            with update_state(db, tenant, (order_id,)) as state:
                decision = service.apply_verification(state, order, body.text, intent, "muse_approved", operator.actor)
            audit(db, tenant, operator.actor, "muse_record_reply", order_id=order_id, reference=intent)
        return {"action": body.action, "order_id": order_id, "intent": intent, "decision": decision}

    if body.action == "queue_verification":
        return {"action": body.action, **merchant_verification.dispatch(order_id, body.channel, operator)}

    if body.action == "issue_buyer_link":
        import buyer_routes
        result = buyer_routes.issue_link(order_id, operator)
        return {"action": body.action, "order_id": order_id, "expires": result["expires"]}

    if body.action == "recovery_step":
        import merchant_couriers
        step = merchant_couriers.RecoveryStep(
            revision=body.revision,
            action=body.recovery_action,
            reason=body.reason,
            failure_category=body.failure_category,
        )
        return {"action": body.action, **merchant_couriers.recovery(order_id, step, operator)}

    if body.action == "handle_buyer_case":
        import buyer_routes
        if not re.fullmatch(r"[a-f0-9]{32}", body.case_id):
            raise HTTPException(422, "Invalid buyer case ID.")
        resolution = buyer_routes.Resolution(status=body.case_status, response=body.response)
        return {"action": body.action, **buyer_routes.handle(body.case_id, resolution, operator)}

    if body.action == "record_outcome":
        if not body.outcome:
            raise HTTPException(422, "Specify delivered, returned, or refused.")
        result = service.mark_outcome(order_id, body.outcome, tenant_id=tenant, actor=operator.actor)
        return {"action": body.action, "order_id": order_id, "outcome": body.outcome, "result": result}

    raise HTTPException(422, "Unsupported action")
