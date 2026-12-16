"""Store-scoped, allowlisted operator reads and MCP activity receipts."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, UUID4

import service
from presentation_link import SHOPIFY_TEST_ORDER_LABEL
from presentation_routes import Presentation, presentation
from records import audit, connect, now, write


router = APIRouter(prefix="/presentation/admin", include_in_schema=False)
View = Literal["all", "open", "closed", "needs_review", "buyer_cancelled", "awaiting_verification"]
Tool = Literal[
    "summarize_orders", "list_orders", "get_shopify_intake_status", "list_operator_activity",
    "inspect_order", "read_decision", "open_phone_verification", "send_whatsapp_verification",
]
_ORDERS = """
    SELECT e.external_id AS shopify_order_id, COALESCE(s.status, 'open') AS queue_status,
           d.decision AS recorded_decision, d.intent,
           CASE WHEN COALESCE(s.conflict, 0)<>0 OR COALESCE(d.needs_review, 0)<>0
                OR (d.intent IS NULL AND COALESCE(s.status, 'open')='open' AND EXISTS (
                    SELECT 1 FROM audit_events AS a WHERE a.tenant_id=e.tenant_id AND a.order_id=e.order_id
                    AND a.action='buyer_conversation_issue'))
                THEN 1 ELSE 0 END AS needs_review,
           CASE WHEN substr(o.product, 1, ?)=? THEN 1 ELSE 0 END AS shopify_test_order,
           CASE WHEN EXISTS (SELECT 1 FROM outcomes AS r
                             WHERE r.tenant_id=e.tenant_id AND r.order_id=e.order_id)
                THEN 1 ELSE 0 END AS has_outcome
    FROM external_orders AS e
    JOIN orders AS o ON o.tenant_id=e.tenant_id AND o.order_id=e.order_id
    LEFT JOIN storefront_order_status AS s ON s.tenant_id=e.tenant_id AND s.channel=e.channel
        AND s.account=e.account AND s.external_id=e.external_id
    LEFT JOIN decisions AS d ON d.tenant_id=e.tenant_id AND d.order_id=e.order_id AND d.revision=(
        SELECT MAX(latest.revision) FROM decisions AS latest
        WHERE latest.tenant_id=e.tenant_id AND latest.order_id=e.order_id AND latest.default_snapshot=0)
    WHERE e.tenant_id=? AND e.channel='SHOPIFY' AND e.account=?
"""
_ACTIVE = "queue_status='open' AND has_outcome=0"
_FILTERS = {
    "all": "1=1",
    "open": _ACTIVE,
    "closed": "queue_status<>'open' OR has_outcome=1",
    "needs_review": "needs_review=1",
    "buyer_cancelled": "recorded_decision='HOLD_CANCEL' AND intent='DENY'",
    "awaiting_verification": f"{_ACTIVE} AND needs_review=0 AND intent IS NULL AND recorded_decision IS NULL",
}
Limit = Annotated[int, Query(ge=1, le=50)]
OrderId = Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]


class Activity(BaseModel):
    call_id: UUID4
    tool: Tool
    phase: Literal["started", "succeeded", "failed"]
    shopify_order_id: OrderId | None = None


def _scope(config):
    return len(SHOPIFY_TEST_ORDER_LABEL), SHOPIFY_TEST_ORDER_LABEL, config.tenant, config.shop


@router.get("/summary")
def summary(config: Presentation = Depends(presentation)):
    counters = ", ".join(f"COUNT(CASE WHEN {condition} THEN 1 END) AS {label}"
                         for label, condition in _FILTERS.items() if label != "all")
    with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
        row = db.execute(f"""SELECT COUNT(*) AS total, {counters},
            COUNT(CASE WHEN shopify_test_order=1 THEN 1 END) AS shopify_test_orders,
            COUNT(CASE WHEN intent='CONFIRM' AND needs_review=0 THEN 1 END) AS buyer_confirmed,
            COUNT(CASE WHEN recorded_decision='HOLD_CANCEL' THEN 1 END) AS hold_cancel
            FROM ({_ORDERS}) AS scoped""", _scope(config)).fetchone()
    return {"as_of_utc": now(), **dict(row)}


@router.get("/orders")
def orders(view: View = "all", limit: Limit = 20, before: Annotated[str | None, Query(
        pattern=r"^[0-9]{1,20}$")] = None, config: Presentation = Depends(presentation)):
    cursor_condition, parameters = "", _scope(config)
    if before is not None:
        cursor_condition = """AND (length(shopify_order_id) < length(?)
            OR (length(shopify_order_id)=length(?) AND shopify_order_id < ?))"""
        parameters += (before, before, before)
    with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
        rows = db.execute(f"""SELECT * FROM ({_ORDERS}) AS scoped WHERE {_FILTERS[view]}
            {cursor_condition} ORDER BY length(shopify_order_id) DESC, shopify_order_id DESC LIMIT ?""",
                          (*parameters, limit + 1)).fetchall()
    return {"view": view, "orders": [dict(row) for row in rows[:limit]],
            "next_before": rows[limit - 1]["shopify_order_id"] if len(rows) > limit else None}


@router.get("/shopify-intake")
def shopify_intake(config: Presentation = Depends(presentation)):
    with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
        row = db.execute("""SELECT last_poll, last_webhook, last_error FROM connector_state
            WHERE tenant_id=? AND channel='SHOPIFY' AND account=?""", (config.tenant, config.shop)).fetchone()
    return {"as_of_utc": now(), "last_poll_utc": row["last_poll"] if row else None,
            "last_webhook_utc": row["last_webhook"] if row else None,
            "intake_error_recorded": bool(row and row["last_error"])}


@router.post("/activity", status_code=201)
def record_activity(event: Activity, config: Presentation = Depends(presentation)):
    with write(service.STATE_PATH, tenant_id=config.tenant) as db:
        order = None
        if event.shopify_order_id is not None:
            order = db.execute("""SELECT order_id FROM external_orders
                WHERE tenant_id=? AND channel='SHOPIFY' AND account=? AND external_id=?""",
                               (config.tenant, config.shop, event.shopify_order_id)).fetchone()
        audit(db, config.tenant, "presentation_mcp", f"mcp.{event.tool}.{event.phase}",
              order_id=order["order_id"] if order else None, reference=f"{config.shop}:{event.call_id}")
    return {"status": "recorded"}


@router.get("/activity")
def activity(limit: Limit = 20, before: Annotated[int | None, Query(gt=0)] = None,
             config: Presentation = Depends(presentation)):
    cursor_condition = "AND a.id < ?" if before is not None else ""
    parameters = (config.shop, config.tenant, f"{config.shop}:%")
    if before is not None:
        parameters += (before,)
    with connect(service.STATE_PATH, tenant_id=config.tenant) as db:
        rows = db.execute(f"""SELECT a.id, a.at, a.action, a.reference, e.external_id
            FROM audit_events AS a LEFT JOIN external_orders AS e
                ON e.tenant_id=a.tenant_id AND e.order_id=a.order_id AND e.channel='SHOPIFY' AND e.account=?
            WHERE a.tenant_id=? AND a.actor='presentation_mcp' AND a.reference LIKE ?
            {cursor_condition} ORDER BY a.id DESC LIMIT ?""", (*parameters, limit + 1)).fetchall()
    events = []
    for row in rows[:limit]:
        _, tool, phase = row["action"].split(".")
        events.append({"call_id": row["reference"].split(":", 1)[1], "at_utc": row["at"],
                       "tool": tool, "phase": phase, "shopify_order_id": row["external_id"]})
    return {"events": events, "next_before": rows[limit - 1]["id"] if len(rows) > limit else None}
