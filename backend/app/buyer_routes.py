"""Order-bound capability links, opt-in storefront evidence, and buyer trust badges."""
import ipaddress
import re
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SecretStr, StrictBool, model_validator

from decision_events import append_event
from merchant_auth import _limit, _platform_request, _private_lookup
from merchant_integration_routes import owner_read, owner_write, require_platform
from operators import Operator, require_operator, write_operator
from platform_data import connection, decrypt, encrypt, tenant_connection
from records import audit, select_orders
from storage import update_state


def _private(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(dependencies=[Depends(require_platform), Depends(_private)])
SHOP = r"^[a-z0-9][a-z0-9-]{0,61}\.myshopify\.com$"
_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD = re.compile(r"^[a-z]{2,63}$")
_PHONE_LIKE = re.compile(r"^[+\d\s().-]+$")
LINK = re.compile(r"([a-zA-Z0-9_-]{1,64})\.[a-zA-Z0-9_-]{43}")
Kind = Literal["confirm", "cancel", "address", "reschedule", "modify", "complaint", "review", "unauthorized"]
Category = Literal[
    "incorrect_product",
    "missing_items",
    "suspected_counterfeit",
    "advance_no_fulfillment",
    "refund_delay",
    "misleading_ad",
    "delivery_dispute",
    "unauthorized_order",
    "other",
]
OPEN = ("pending", "reopened")
_UNVERIFIED_NOTICE = (
    "No public record. The store may be new, unlisted, or using a different domain. "
    "Consider COD or protected payment before sending an advance."
)
_BADGE_LABELS = {
    "business_reviewed": ("Business Reviewed", "#0f766e"),
    "store_verified": ("Store Verified", "#1746a2"),
    "unverified": ("Unverified", "#475569"),
}


def _is_valid_public_hostname(host: str) -> bool:
    if not host or len(host) > 253 or "." not in host:
        return False
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    labels = host.split(".")
    if not all(_LABEL.fullmatch(label) for label in labels):
        return False
    return bool(_TLD.fullmatch(labels[-1]))


def normalize_store_query(raw: str) -> tuple[str, str] | None:
    """Parse a Shopify domain or website URL/hostname; reject phones, IPs, localhost, and credentials."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > 512:
        return None
    if "\\" in text or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        return None
    if text.startswith("+") or _PHONE_LIKE.fullmatch(text):
        return None
    if "://" in text:
        parsed = urlsplit(text)
        if parsed.scheme.lower() not in ("http", "https"):
            return None
    else:
        if ":" in text or "@" in text:
            return None
        parsed = urlsplit("https://" + text)
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None
    try:
        if parsed.port is not None:
            return None
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if not _is_valid_public_hostname(host):
        return None
    if re.fullmatch(SHOP, host):
        return ("shop", host)
    if host.endswith(".myshopify.com"):
        return None
    if host.startswith("www.") and host.count(".") >= 2:
        host = host[4:]
    return ("website", host)


def normalize_https_url(raw: str) -> str:
    """Accept '' or a valid https:// URL without whitespace, control chars, credentials, or non-443 ports."""
    if not isinstance(raw, str):
        raise ValueError("Enter a valid https:// URL")
    text = raw.strip()
    if not text:
        return ""
    if len(text) > 200:
        raise ValueError("URL must be 200 characters or fewer")
    if "\\" in text or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("URL must not contain whitespace or control characters")
    parsed = urlsplit(text)
    if parsed.scheme.lower() != "https":
        raise ValueError("URL must start with https://")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("URL must not contain credentials")
    try:
        if parsed.port not in (None, 443):
            raise ValueError("URL must use the default HTTPS port")
    except ValueError as exc:
        raise ValueError("Enter a valid https:// URL") from exc
    host = (parsed.hostname or "").lower()
    if not _is_valid_public_hostname(host):
        raise ValueError("Enter a valid public domain in the URL")
    normalized = urlunsplit(("https", host, parsed.path, parsed.query, parsed.fragment))
    if len(normalized) > 200:
        raise ValueError("URL must be 200 characters or fewer")
    return normalized


def graduated_notices(verified_deliveries: int, open_complaints: int, verification_level: str) -> list[str]:
    """Return neutral, evidence-based notices without labels or arbitrary trust scores."""
    if verification_level == "unverified":
        return [_UNVERIFIED_NOTICE]
    notices: list[str] = []
    if verification_level == "store_verified":
        notices.append("Store ownership verified via Shopify connection; business documents have not been reviewed.")
    elif verification_level == "business_reviewed":
        notices.append(
            "Business documentation has been reviewed. Always verify exact domain and payment instructions before paying."
        )
    if verified_deliveries < 10:
        notices.append("Limited verified delivery history on record.")
    if open_complaints > 0:
        noun = "complaint" if open_complaints == 1 else "complaints"
        notices.append(f"{open_complaints} open {noun} awaiting resolution.")
    return notices


def render_trust_badge_svg(display_name: str, verification_level: str, verified_deliveries: int) -> str:
    """Render an XML-escaped, XSS-safe SVG trust badge."""
    entities = {'"': "&quot;", "'": "&apos;"}
    label, accent = _BADGE_LABELS.get(verification_level, _BADGE_LABELS["unverified"])
    clean_name = " ".join((display_name or "COD-Guard Store").split())[:42]
    safe_name = escape(clean_name, entities)
    safe_label = escape(label, entities)
    count = max(0, int(verified_deliveries))
    deliveries_text = f"{count} verified delivery" if count == 1 else f"{count} verified deliveries"
    safe_deliveries = escape(deliveries_text, entities)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="64" viewBox="0 0 320 64" role="img" '
        f'aria-label="{safe_name} - {safe_label}">'
        '<rect x="1" y="1" width="318" height="62" rx="10" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.5"/>'
        f'<rect x="1" y="1" width="8" height="62" rx="4" fill="{accent}"/>'
        f'<text x="20" y="25" font-family="system-ui,-apple-system,sans-serif" font-size="13" font-weight="700" '
        f'fill="#0f172a">{safe_name}</text>'
        f'<text x="20" y="42" font-family="system-ui,-apple-system,sans-serif" font-size="11" font-weight="600" '
        f'fill="{accent}">{safe_label}</text>'
        f'<text x="20" y="55" font-family="system-ui,-apple-system,sans-serif" font-size="10" '
        f'fill="#475569">{safe_deliveries} · COD-Guard</text>'
        '</svg>'
    )


class Domain(BaseModel):
    shop: str = Field(pattern=SHOP)


class StoreQuery(BaseModel):
    shop: str | None = Field(default=None, max_length=300)
    query: str | None = Field(default=None, max_length=300)
    _parsed: tuple[str, str] = PrivateAttr(default=("shop", ""))

    @model_validator(mode="after")
    def validate_query(self):
        raw = self.query if self.query is not None else self.shop
        if raw is None:
            raise ValueError("Enter a Shopify domain or website URL")
        parsed = normalize_store_query(raw)
        if parsed is None:
            raise ValueError("Enter a valid myshopify.com domain or website URL")
        self._parsed = parsed
        return self


class Publication(Domain):
    model_config = ConfigDict(extra="forbid")
    publish: StrictBool
    display_name: str | None = Field(default=None, max_length=80)
    website_url: str | None = Field(default=None, max_length=200)
    return_policy_url: str | None = Field(default=None, max_length=200)
    support_contact: str | None = Field(default=None, max_length=120)
    badge_enabled: StrictBool | None = None

    @model_validator(mode="after")
    def validate_profile(self):
        if self.display_name is not None:
            self.display_name = self.display_name.strip()
            if "\x00" in self.display_name:
                raise ValueError("Invalid display name")
        if self.support_contact is not None:
            self.support_contact = self.support_contact.strip()
            if "\x00" in self.support_contact:
                raise ValueError("Invalid support contact")
        if self.website_url is not None:
            raw_site = self.website_url.strip()
            if not raw_site:
                self.website_url = ""
            else:
                parsed = normalize_store_query(raw_site)
                if parsed is None or parsed[0] != "website":
                    raise ValueError("Enter a valid website domain (for example https://example.pk)")
                self.website_url = parsed[1]
        if self.return_policy_url is not None:
            self.return_policy_url = normalize_https_url(self.return_policy_url)
        return self


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(max_length=108)


class Submission(Ticket):
    kind: Kind
    category: Category = "other"
    note: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def validate_note(self):
        self.note = self.note.strip()
        if "\x00" in self.note or (self.kind in {"address", "reschedule", "modify", "review", "complaint"}
                                   and not self.note):
            raise ValueError("Include a short message")
        return self


class Appeal(Ticket):
    case_id: str = Field(pattern="^[a-f0-9]{32}$")


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["handled", "declined"]
    response: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def validate_response(self):
        self.response = self.response.strip()
        if "\x00" in self.response:
            raise ValueError("Invalid response message")
        return self


def _public(request: Request):
    _platform_request(request)
    _limit("buyer-ip", request.client.host if request.client else "unknown", 180, 60)


def _public_read(request: Request):
    _limit("buyer-badge-ip", request.client.host if request.client else "unknown", 180, 60)


def _access(ticket):
    token = ticket.token.get_secret_value()
    match = LINK.fullmatch(token)
    if not match:
        raise HTTPException(404, "Link unavailable. Ask the seller for a new one.")
    _limit("buyer-link", token, 30, 60)
    return match[1], _private_lookup("buyer-link", token)


def _order(db, tenant, order_id):
    orders = select_orders(db, tenant, order_id=order_id)
    if not orders or not orders[0].get("phone") or orders[0]["data_source"].lower() == "synthetic":
        raise HTTPException(404, "Order unavailable for buyer access")
    return orders[0]


def _recipient(tenant, order):
    return _private_lookup("buyer-link-recipient", f"{tenant}:{order['phone']}")


@router.post("/merchant/orders/{order_id}/buyer-link")
def issue_link(order_id: str, operator: Operator = Depends(write_operator)):
    tenant = operator.tenant_id
    token = f"{tenant}.{token_urlsafe(32)}"
    if not LINK.fullmatch(token):
        raise HTTPException(409, "Store identifier unsupported")
    with tenant_connection(tenant, writable=True) as db:
        order = _order(db, tenant, order_id)
        row = db.execute("""INSERT INTO buyer_links (tenant_id,order_id,digest,expires,recipient)
            VALUES (?,?,?,now()+interval '48 hours',?) ON CONFLICT (tenant_id,order_id)
            DO UPDATE SET digest=excluded.digest,expires=excluded.expires,recipient=excluded.recipient
            RETURNING expires""", (tenant, order_id, _private_lookup("buyer-link", token),
                                    _recipient(tenant, order))).fetchone()
        audit(db, tenant, operator.actor, "buyer_link_issued", order_id=order_id)
    return {"token": token, "expires": row["expires"]}


@router.delete("/merchant/orders/{order_id}/buyer-link")
def revoke(order_id: str, operator: Operator = Depends(write_operator)):
    with tenant_connection(operator.tenant_id, writable=True) as db:
        if db.execute("DELETE FROM buyer_links WHERE tenant_id=? AND order_id=?",
                      (operator.tenant_id, order_id)).rowcount:
            audit(db, operator.tenant_id, operator.actor, "buyer_link_revoked", order_id=order_id)
    return {"status": "revoked"}


def _lookup(db, tenant, digest):
    row = db.execute("""SELECT l.order_id, l.recipient, l.expires, a.name, o.outcome, s.courier
        FROM buyer_links l JOIN merchant_accounts a ON a.id=l.tenant_id
        LEFT JOIN LATERAL (SELECT outcome FROM outcomes WHERE tenant_id=l.tenant_id AND order_id=l.order_id
            ORDER BY revision DESC LIMIT 1) o ON true
        LEFT JOIN merchant_shipments s ON s.tenant_id=l.tenant_id AND s.order_id=l.order_id
        WHERE l.tenant_id=? AND l.digest=? AND l.expires>now()""", (tenant, digest)).fetchone()
    if not row:
        raise HTTPException(404, "Link unavailable. Ask the seller for a new one.")
    order = _order(db, tenant, row["order_id"])
    if _recipient(tenant, order) != row["recipient"]:
        raise HTTPException(404, "Link unavailable. Ask the seller for a new one.")
    return row, order


@router.post("/buyer/order", dependencies=[Depends(_public)])
def view(ticket: Ticket):
    tenant, digest = _access(ticket)
    with tenant_connection(tenant) as db:
        row, order = _lookup(db, tenant, digest)
        history = db.execute(
            """SELECT id,kind,category,status,created_at,responded_at,seller_response FROM buyer_cases
               WHERE tenant_id=? AND order_id=? ORDER BY created_at DESC""",
            (tenant, row["order_id"]),
        ).fetchall()
        cases = [
            {**item, "seller_response": decrypt(item["seller_response"], tenant, item["id"], "buyer.response")}
            for item in history
        ]
        return {"store": row["name"], "product": order["product"], "amount": order["amount_pkr"],
                "outcome": row["outcome"], "courier": row["courier"], "expires": row["expires"],
                "cases": cases}


@router.post("/buyer/request", dependencies=[Depends(_public)])
def submit(body: Submission):
    tenant, digest = _access(body)
    with tenant_connection(tenant, writable=True) as db:
        row, order = _lookup(db, tenant, digest)
        order_id = order["order_id"]
        if body.kind == "review" and row["outcome"] != "delivered":
            raise HTTPException(409, "Feedback becomes available after recorded delivery")
        if body.kind not in ("review", "complaint", "unauthorized"):
            if row["outcome"] or order["queue_status"] != "open" or order["storefront_conflict"]:
                raise HTTPException(409, "This order is no longer open for changes")
        existing = db.execute("SELECT kind,status FROM buyer_cases WHERE tenant_id=? AND order_id=?",
                              (tenant, order_id)).fetchall()
        if len(existing) >= 20 or any(c["kind"] == body.kind and (body.kind == "review" or c["status"] in OPEN)
                                      for c in existing):
            raise HTTPException(409, "Request already recorded or limit reached. Contact the store for help.")
        case_id = uuid4().hex
        db.execute(
            """INSERT INTO buyer_cases (tenant_id,order_id,id,kind,category,note) VALUES (?,?,?,?,?,?)""",
            (tenant, order_id, case_id, body.kind, body.category, encrypt(body.note or None, tenant, case_id, "buyer.note")),
        )
        if body.kind not in ("confirm", "review"):
            _flag_review(db, tenant, row)
        audit(db, tenant, "buyer-link", "buyer_request", order_id=order_id, reference=case_id)
    return {"id": case_id}


def _flag_review(db, tenant, row):
    if row["outcome"]:
        return
    order_id = row["order_id"]
    with update_state(db, tenant, (order_id,)) as state:
        previous = state["decisions"].get(order_id, {})
        append_event(state, order_id, "decision", "buyer-link", needs_review=True,
                     decision=previous.get("decision", "VERIFY_FIRST"), intent=previous.get("intent"),
                     why="Check buyer requests before dispatch. Verify directly after handling the request.",
                     zone=previous.get("zone"), model_id=previous.get("model_id"))


@router.post("/buyer/reopen", dependencies=[Depends(_public)])
def reopen(body: Appeal):
    tenant, digest = _access(body)
    with tenant_connection(tenant, writable=True) as db:
        row, _ = _lookup(db, tenant, digest)
        if not db.execute("""UPDATE buyer_cases SET status='reopened',updated_at=now()
                WHERE tenant_id=? AND order_id=? AND id=? AND status IN ('declined','handled')
                AND kind IN ('complaint','unauthorized')""", (tenant, row["order_id"], body.case_id)).rowcount:
            raise HTTPException(409, "This case cannot be reopened")
        _flag_review(db, tenant, row)
        audit(db, tenant, "buyer-link", "buyer_reopened", order_id=row["order_id"], reference=body.case_id)
    return {"status": "reopened"}


@router.get("/merchant/buyer-cases")
def inbox(operator: Operator = Depends(require_operator)):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        rows = db.execute(
            """SELECT id,order_id,kind,category,note,seller_response,status,created_at,responded_at
               FROM buyer_cases
               WHERE tenant_id=? AND status IN ('pending','reopened') ORDER BY updated_at,id LIMIT 100""",
            (tenant,),
        ).fetchall()
        return [
            {
                **r,
                "note": decrypt(r["note"], tenant, r["id"], "buyer.note"),
                "seller_response": decrypt(r["seller_response"], tenant, r["id"], "buyer.response"),
            }
            for r in rows
        ]


@router.put("/merchant/buyer-cases/{case_id}")
def handle(case_id: str, body: Resolution, operator: Operator = Depends(write_operator)):
    tenant = operator.tenant_id
    with tenant_connection(tenant, writable=True) as db:
        sealed = encrypt(body.response or None, tenant, case_id, "buyer.response")
        if body.response:
            row = db.execute(
                """UPDATE buyer_cases SET status=?,seller_response=?,responded_at=now(),updated_at=now()
                   WHERE tenant_id=? AND id=? AND status IN ('pending','reopened') RETURNING order_id""",
                (body.status, sealed, tenant, case_id),
            ).fetchone()
        else:
            row = db.execute(
                """UPDATE buyer_cases SET status=?,updated_at=now()
                   WHERE tenant_id=? AND id=? AND status IN ('pending','reopened') RETURNING order_id""",
                (body.status, tenant, case_id),
            ).fetchone()
        if not row:
            raise HTTPException(409, "Request already handled or unavailable")
        audit(db, tenant, operator.actor, "buyer_" + body.status, order_id=row["order_id"], reference=case_id)
    return {"status": body.status}


@router.get("/merchant/buyer-profiles")
def profiles(operator: Operator = Depends(owner_read)):
    with tenant_connection(operator.tenant_id) as db:
        return db.execute(
            """SELECT c.id AS shop, p.published_at,
                      COALESCE(p.display_name, '') AS display_name,
                      COALESCE(p.website_url, '') AS website_url,
                      COALESCE(p.return_policy_url, '') AS return_policy_url,
                      COALESCE(p.support_contact, '') AS support_contact,
                      COALESCE(p.verification_level, 'store_verified') AS verification_level,
                      COALESCE(p.badge_enabled, FALSE) AS badge_enabled
               FROM merchant_connectors c
               LEFT JOIN buyer_profiles p ON p.tenant_id=c.tenant_id AND p.shop=c.id
               WHERE c.tenant_id=? AND c.kind='shopify' AND c.active ORDER BY c.id""",
            (operator.tenant_id,),
        ).fetchall()


@router.put("/merchant/buyer-profiles")
def publish(body: Publication, operator: Operator = Depends(owner_write)):
    tenant = operator.tenant_id
    with tenant_connection(tenant, writable=True) as db:
        if not body.publish:
            db.execute("DELETE FROM buyer_profiles WHERE tenant_id=? AND shop=?", (tenant, body.shop))
            audit(db, tenant, operator.actor, "buyer_unpublish", reference=body.shop)
            return {"published": False}
        connector = db.execute(
            "SELECT 1 FROM merchant_connectors WHERE tenant_id=? AND id=? AND kind='shopify' AND active",
            (tenant, body.shop),
        ).fetchone()
        if not connector:
            raise HTTPException(409, "Connect this Shopify store first")
        existing = db.execute(
            """SELECT display_name, website_url, return_policy_url, support_contact, verification_level, badge_enabled
               FROM buyer_profiles WHERE tenant_id=? AND shop=?""",
            (tenant, body.shop),
        ).fetchone()
        display_name = body.display_name if body.display_name is not None else (existing["display_name"] if existing else "")
        website_url = body.website_url if body.website_url is not None else (existing["website_url"] if existing else "")
        return_policy_url = (
            body.return_policy_url if body.return_policy_url is not None
            else (existing["return_policy_url"] if existing else "")
        )
        support_contact = (
            body.support_contact if body.support_contact is not None
            else (existing["support_contact"] if existing else "")
        )
        badge_enabled = (
            body.badge_enabled if body.badge_enabled is not None
            else (bool(existing["badge_enabled"]) if existing else False)
        )
        verification_level = existing["verification_level"] if existing else "store_verified"
        db.execute(
            """INSERT INTO buyer_profiles
               (tenant_id, shop, display_name, website_url, return_policy_url, support_contact, verification_level, badge_enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (tenant_id, shop) DO UPDATE SET
                 display_name=excluded.display_name,
                 website_url=excluded.website_url,
                 return_policy_url=excluded.return_policy_url,
                 support_contact=excluded.support_contact,
                 badge_enabled=excluded.badge_enabled""",
            (tenant, body.shop, display_name, website_url, return_policy_url, support_contact, verification_level, badge_enabled),
        )
        audit(db, tenant, operator.actor, "buyer_publish", reference=body.shop)
    return {"published": True}


def _find_route_by_website(website: str) -> tuple[str, str] | None:
    with connection() as db:
        tenants = db.execute("SELECT DISTINCT tenant_id FROM merchant_shopify_routes ORDER BY tenant_id LIMIT 500").fetchall()
        for row in tenants:
            tenant_id = row["tenant_id"]
            db.execute("SELECT set_config('cod_guard.tenant_id', %s, true)", (tenant_id,))
            match = db.execute(
                """SELECT p.shop FROM buyer_profiles p
                   JOIN merchant_connectors c ON c.tenant_id=p.tenant_id AND c.id=p.shop
                   WHERE p.tenant_id=%s AND p.website_url=%s AND c.kind='shopify' AND c.active
                   ORDER BY p.published_at ASC LIMIT 1""",
                (tenant_id, website),
            ).fetchone()
            if match:
                return tenant_id, match["shop"]
    return None


def _load_store_report(tenant_id: str, shop: str) -> dict | None:
    with tenant_connection(tenant_id) as db:
        proof = db.execute(
            """SELECT c.created_at AS connected_at, p.published_at,
                      p.display_name, p.website_url, p.return_policy_url,
                      p.support_contact, p.verification_level, p.badge_enabled,
                      GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (now() - p.published_at)) / 86400))::int AS observation_days
               FROM merchant_connectors c
               JOIN buyer_profiles p ON p.tenant_id=c.tenant_id AND p.shop=c.id
               WHERE c.tenant_id=? AND c.id=? AND c.kind='shopify' AND c.active""",
            (tenant_id, shop),
        ).fetchone()
        if not proof:
            return None
        deliveries = db.execute(
            """SELECT COUNT(*) AS count
               FROM merchant_shipments s
               JOIN courier_outcome_evidence e
                 ON e.tenant_id=s.tenant_id AND e.order_id=s.order_id
                AND e.courier=s.courier AND e.tracking_number=s.tracking
               WHERE s.tenant_id=? AND e.outcome='delivered'""",
            (tenant_id,),
        ).fetchone()["count"]
        counts = db.execute(
            """SELECT COUNT(*) FILTER (WHERE kind IN ('complaint','unauthorized') AND status='handled') AS resolved,
                      COUNT(*) FILTER (WHERE kind IN ('complaint','unauthorized') AND status IN ('pending','reopened')) AS open
               FROM buyer_cases WHERE tenant_id=?""",
            (tenant_id,),
        ).fetchone()
    verified_deliveries = int(deliveries or 0)
    resolved_complaints = int(counts["resolved"] or 0)
    open_complaints = int(counts["open"] or 0)
    return {
        "shop": shop,
        "connected_at": proof["connected_at"],
        "published_at": proof["published_at"],
        "display_name": proof["display_name"],
        "website_url": proof["website_url"],
        "return_policy_url": proof["return_policy_url"],
        "support_contact": proof["support_contact"],
        "verification_level": proof["verification_level"],
        "badge_enabled": bool(proof["badge_enabled"]),
        "observation_days": int(proof["observation_days"] or 0),
        "verified_deliveries": verified_deliveries,
        "resolved_complaints": resolved_complaints,
        "open_complaints": open_complaints,
        "graduated_notices": graduated_notices(verified_deliveries, open_complaints, proof["verification_level"]),
    }


@router.post("/buyer/store", dependencies=[Depends(_public)])
def store(body: StoreQuery):
    kind, value = body._parsed
    resolved: tuple[str, str] | None = None
    if kind == "shop":
        with connection() as db:
            route = db.execute("SELECT tenant_id FROM merchant_shopify_routes WHERE shop=%s", (value,)).fetchone()
        if route:
            resolved = (route["tenant_id"], value)
    else:
        resolved = _find_route_by_website(value)
    if resolved:
        report = _load_store_report(resolved[0], resolved[1])
        if report:
            return report
    return {
        "shop": value,
        "connected_at": None,
        "verification_level": "unverified",
        "graduated_notices": [_UNVERIFIED_NOTICE],
    }


@router.get("/buyer/badge/{shop}.svg", dependencies=[Depends(_public_read)])
def badge(shop: str):
    if not re.fullmatch(SHOP, shop):
        raise HTTPException(404, "Badge unavailable")
    with connection() as db:
        route = db.execute("SELECT tenant_id FROM merchant_shopify_routes WHERE shop=%s", (shop,)).fetchone()
    if not route:
        raise HTTPException(404, "Badge unavailable")
    report = _load_store_report(route["tenant_id"], shop)
    if not report or not report["badge_enabled"]:
        raise HTTPException(404, "Badge unavailable")
    svg = render_trust_badge_svg(
        report["display_name"] or shop,
        report["verification_level"],
        report["verified_deliveries"],
    )
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
