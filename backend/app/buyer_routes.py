"""Order-bound capability links and opt-in Shopify connection evidence."""
import re
from secrets import token_urlsafe
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, model_validator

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
LINK = re.compile(r"([a-zA-Z0-9_-]{1,64})\.[a-zA-Z0-9_-]{43}")
Kind = Literal["confirm", "cancel", "address", "reschedule", "modify", "complaint", "review", "unauthorized"]
OPEN = ("pending", "reopened")


class Domain(BaseModel):
    shop: str = Field(pattern=SHOP)


class Publication(Domain):
    publish: StrictBool


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(max_length=108)


class Submission(Ticket):
    kind: Kind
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
    status: Literal["handled", "declined"]


def _public(request: Request):
    _platform_request(request)
    _limit("buyer-ip", request.client.host if request.client else "unknown", 180, 60)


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
        history = db.execute("""SELECT id,kind,status,created_at FROM buyer_cases
            WHERE tenant_id=? AND order_id=? ORDER BY created_at DESC""", (tenant, row["order_id"])).fetchall()
        return {"store": row["name"], "product": order["product"], "amount": order["amount_pkr"],
                "outcome": row["outcome"], "courier": row["courier"], "expires": row["expires"],
                "cases": history}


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
        db.execute("""INSERT INTO buyer_cases (tenant_id,order_id,id,kind,note) VALUES (?,?,?,?,?)""",
                   (tenant, order_id, case_id, body.kind, encrypt(body.note or None, tenant, case_id, "buyer.note")))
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
        rows = db.execute("""SELECT id,order_id,kind,note,status,created_at FROM buyer_cases
            WHERE tenant_id=? AND status IN ('pending','reopened') ORDER BY updated_at,id LIMIT 100""",
                          (tenant,)).fetchall()
        return [{**r, "note": decrypt(r["note"], tenant, r["id"], "buyer.note")} for r in rows]


@router.put("/merchant/buyer-cases/{case_id}")
def handle(case_id: str, body: Resolution, operator: Operator = Depends(write_operator)):
    tenant = operator.tenant_id
    with tenant_connection(tenant, writable=True) as db:
        row = db.execute("""UPDATE buyer_cases SET status=?,updated_at=now() WHERE tenant_id=? AND id=?
            AND status IN ('pending','reopened') RETURNING order_id""", (body.status, tenant, case_id)).fetchone()
        if not row:
            raise HTTPException(409, "Request already handled or unavailable")
        audit(db, tenant, operator.actor, "buyer_" + body.status, order_id=row["order_id"], reference=case_id)
    return {"status": body.status}


@router.get("/merchant/buyer-profiles")
def profiles(operator: Operator = Depends(owner_read)):
    with tenant_connection(operator.tenant_id) as db:
        return db.execute("""SELECT c.id AS shop,p.published_at FROM merchant_connectors c
            LEFT JOIN buyer_profiles p ON p.tenant_id=c.tenant_id AND p.shop=c.id
            WHERE c.tenant_id=? AND c.kind='shopify' AND c.active ORDER BY c.id""",
                          (operator.tenant_id,)).fetchall()


@router.put("/merchant/buyer-profiles")
def publish(body: Publication, operator: Operator = Depends(owner_write)):
    tenant = operator.tenant_id
    with tenant_connection(tenant, writable=True) as db:
        db.execute("DELETE FROM buyer_profiles WHERE tenant_id=? AND shop=?", (tenant, body.shop))
        if body.publish:
            if not db.execute("""INSERT INTO buyer_profiles (tenant_id,shop) SELECT tenant_id,id
                    FROM merchant_connectors WHERE tenant_id=? AND id=? AND kind='shopify' AND active""",
                              (tenant, body.shop)).rowcount:
                raise HTTPException(409, "Connect this Shopify store first")
        audit(db, tenant, operator.actor, "buyer_publish" if body.publish else "buyer_unpublish", reference=body.shop)
    return {"published": body.publish}


@router.post("/buyer/store", dependencies=[Depends(_public)])
def store(body: Domain):
    with connection() as db:
        route = db.execute("SELECT tenant_id FROM merchant_shopify_routes WHERE shop=%s", (body.shop,)).fetchone()
    if route:
        with tenant_connection(route["tenant_id"]) as db:
            proof = db.execute("""SELECT c.created_at AS connected_at,p.published_at FROM merchant_connectors c
                JOIN buyer_profiles p ON p.tenant_id=c.tenant_id AND p.shop=c.id
                WHERE c.tenant_id=? AND c.id=? AND c.kind='shopify' AND c.active""",
                               (route["tenant_id"], body.shop)).fetchone()
            if proof:
                return {"shop": body.shop, **proof}
    return {"shop": body.shop, "connected_at": None}
