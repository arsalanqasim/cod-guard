"""Freeze merchant order history on intake. Never equate a return with fraud."""
import math
import statistics
from datetime import datetime, timedelta, timezone

from address_quality import LANDMARK, city_key, normalized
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


def _empty_cohort():
    return {
        "city_sample": 0,
        "city_delivery_rate": None,
        "product_sample": 0,
        "product_return_rate": None,
        "order_value_sample": 0,
        "order_value_ratio": None,
    }


def _positive_amount(value):
    if value in (None, ""):
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    return amount if math.isfinite(amount) and amount > 0 else None


def cohort_diagnostics(db, tenant, order):
    """Compute strictly time-ordered, merchant-scoped cohort statistics for an order.

    Returns zero counts and None rates when not running on PostgreSQL, when the order
    has no recorded placement timestamp, or when fewer than 5 prior rows are available.
    """
    result = _empty_cohort()
    if not db or not tenant or not order or not getattr(db, "encrypted", False):
        return result
    order_id = order.get("order_id")
    if not order_id:
        return result

    placed = order.get("_placed_at")
    if not isinstance(placed, datetime):
        row = db.execute(
            "SELECT placed_at FROM merchant_feature_history WHERE tenant_id=? AND order_id=?",
            (tenant, order_id),
        ).fetchone()
        placed = row["placed_at"] if row else None
    if not isinstance(placed, datetime):
        return result

    from records import open_order

    rows = db.execute("""
        SELECT o.tenant_id, o.order_id, o.city, o.product, o.amount_pkr,
               r.outcome, e.order_id AS evidence_order_id
        FROM merchant_feature_history h
        JOIN orders o ON o.tenant_id = h.tenant_id AND o.order_id = h.order_id
        LEFT JOIN merchant_shipments s ON s.tenant_id = h.tenant_id AND s.order_id = h.order_id
        LEFT JOIN LATERAL (
            SELECT outcome, at FROM outcomes
            WHERE tenant_id = h.tenant_id AND order_id = h.order_id
            ORDER BY revision DESC LIMIT 1
        ) r ON r.at::timestamptz < ?
        LEFT JOIN courier_outcome_evidence e
            ON e.tenant_id = h.tenant_id AND e.order_id = h.order_id
           AND e.courier = s.courier AND e.tracking_number = s.tracking
           AND e.outcome = r.outcome AND e.recorded_at::timestamptz < ?
        WHERE h.tenant_id = ? AND h.placed_at < ?
    """, (placed, placed, tenant, placed)).fetchall()

    target_city = city_key(order.get("city") or "")
    target_product = normalized(order.get("product") or "")
    current_amount = _positive_amount(order.get("amount_pkr"))

    city_total = 0
    city_delivered = 0
    product_total = 0
    product_failed = 0
    prior_amounts = []

    for raw in rows:
        item = open_order(db, raw)
        amount = _positive_amount(item.get("amount_pkr"))
        if amount is not None:
            prior_amounts.append(amount)

        outcome = item.get("outcome")
        corroborated = outcome in ("delivered", "returned", "refused") and item.get("evidence_order_id") is not None
        if not corroborated:
            continue

        if target_city and city_key(item.get("city") or "") == target_city:
            city_total += 1
            if outcome == "delivered":
                city_delivered += 1

        if target_product and normalized(item.get("product") or "") == target_product:
            product_total += 1
            if outcome in ("returned", "refused"):
                product_failed += 1

    result["city_sample"] = city_total
    if city_total >= 5:
        result["city_delivery_rate"] = round(city_delivered / city_total, 4)

    result["product_sample"] = product_total
    if product_total >= 5:
        result["product_return_rate"] = round(product_failed / product_total, 4)

    result["order_value_sample"] = len(prior_amounts)
    if len(prior_amounts) >= 5 and current_amount is not None:
        median_amount = statistics.median(prior_amounts)
        if median_amount > 0:
            result["order_value_ratio"] = round(current_amount / median_amount, 4)

    return result
