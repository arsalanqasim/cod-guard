"""Freeze merchant order history on intake. Never equate a return with fraud."""
from datetime import datetime, timedelta, timezone

from address_quality import LANDMARK, normalized
from pakistan_phone import normalize_phone
from risk_engine import DEFAULTS, OPTIONAL_MODEL_FEATURES

FEATURE_SCHEMA = (
    """CREATE TABLE merchant_feature_history (
        tenant_id TEXT NOT NULL, order_id TEXT NOT NULL, buyer_key BYTEA,
        placed_at TIMESTAMPTZ NOT NULL, captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(tenant_id,order_id),
        FOREIGN KEY(tenant_id,order_id) REFERENCES orders(tenant_id,order_id) ON DELETE CASCADE)""",
    """CREATE INDEX merchant_feature_phone ON merchant_feature_history(tenant_id,buyer_key,placed_at)""",
)
PAKISTAN = timezone(timedelta(hours=5))
HISTORY_FIELDS = ("phone_velocity_24h", "is_repeat_customer", "customer_past_delivered", "customer_past_refusals")


def checkout_features(phone, address, timestamp, *, gmt=False):
    fields = {}
    if phone:
        fields["phone_valid"] = int(normalize_phone(phone) is not None)
    if address.strip():
        fields["address_has_landmark"] = int(bool(LANDMARK.search(normalized(address))))
    if not isinstance(timestamp, str) or "T" not in timestamp:
        return fields
    try:
        created = datetime.fromisoformat(timestamp)
        if created.tzinfo is None:
            if not gmt:
                return fields
            created = created.replace(tzinfo=timezone.utc)
        placed = created.astimezone(timezone.utc)
        if placed > datetime.now(timezone.utc):
            return fields
        fields["order_hour"] = placed.astimezone(PAKISTAN).hour
        fields["_placed_at"] = placed
    except (ValueError, OverflowError):
        pass
    return fields


def history_for(db, tenant, order):
    """Return the private index entry and populate as-observed counts, for PostgreSQL only."""
    placed = order.pop("_placed_at", None)
    if not placed or not getattr(db, "encrypted", False):
        return None
    phone = normalize_phone(order.get("phone"))
    if not phone:
        return None
    from merchant_auth import _private_lookup
    buyer = _private_lookup("storefront-history-v1", f"{tenant}:{phone}")
    # Use the latest outcome and evidence as known at ingestion, excluding backfills whose
    # outcome or refusal review occurred after this purchase. Never fetch another shop's rows.
    row = db.execute("""
        SELECT COUNT(*) AS previous,
               COUNT(*) FILTER (WHERE h.placed_at >= ?) AS recent,
               COUNT(*) FILTER (WHERE r.outcome='delivered' AND e.order_id IS NOT NULL) AS delivered,
               COUNT(*) FILTER (WHERE r.outcome='refused' AND e.order_id IS NOT NULL
                   AND s.evidence_reference IS NOT NULL AND EXISTS (
                       SELECT 1 FROM audit_events a WHERE a.tenant_id=h.tenant_id AND a.order_id=h.order_id
                         AND a.action='refusal_corroborated' AND a.reference=s.evidence_reference
                         AND a.at::timestamptz < ?)) AS refused
        FROM merchant_feature_history h
        LEFT JOIN merchant_shipments s USING (tenant_id,order_id)
        LEFT JOIN LATERAL (SELECT outcome,at FROM outcomes
            WHERE tenant_id=h.tenant_id AND order_id=h.order_id ORDER BY revision DESC LIMIT 1) r
            ON r.at::timestamptz < ?
        LEFT JOIN courier_outcome_evidence e ON e.tenant_id=h.tenant_id AND e.order_id=h.order_id
            AND e.courier=s.courier AND e.tracking_number=s.tracking AND e.outcome=r.outcome
            AND e.recorded_at::timestamptz < ?
        WHERE h.tenant_id=? AND h.buyer_key=? AND h.placed_at < ?
    """, (placed - timedelta(days=1), placed, placed, placed, tenant, buyer, placed)).fetchone()
    order.update(phone_velocity_24h=row["recent"] + 1, is_repeat_customer=int(row["previous"] > 0),
                 customer_past_delivered=row["delivered"], customer_past_refusals=row["refused"])
    return tenant, order["order_id"], buyer, placed


def coverage(order, assessment):
    required = set(DEFAULTS) | OPTIONAL_MODEL_FEATURES | {"city"}
    missing = sorted(k for k in required if order.get(k) in (None, ""))
    return {"available": len(required) - len(missing), "total": len(required), "missing": missing,
            "status": "scored" if assessment["ml_probability"] is not None else
                      "missing_inputs" if missing else "model_unavailable"}
