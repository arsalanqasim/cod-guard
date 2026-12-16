"""One dispatch policy shared by serving and offline evaluation.

With complete inputs, the pre-reply policy requires two distinct adverse
signal groups to flag an order. The address measurements share one group.
Missing inputs follow the verification path.
"""
import math

DEFAULTS = {"phone_fraud_history": 0, "phone_velocity_24h": 0, "phone_valid": 1,
            "customer_past_refusals": 0, "address_words": 10,
            "address_has_landmark": 1, "amount_pkr": 0, "order_hour": 12,
            "customer_past_delivered": 0}
OPTIONAL_MODEL_FEATURES = {"items_count", "is_repeat_customer"}
ADDRESS_CHECKS = (
    ({"missing_identifier"}, 10, "Delivery address lacks a house or street identifier"),
    ({"city_mismatch", "city_misspelling"}, 15, "Delivery city conflicts with or may be misspelled in the address"),
    ({"missing_address"}, 20, "Street address is blank"),
    ({"missing_city"}, 10, "Shipping city is blank"),
    ({"placeholder_address"}, 20, "Street address uses placeholder text"),
    ({"city_only"}, 15, "Street address only repeats the delivery city"),
)
# The three Shopify basket checks cover quantity, average unit exposure and a zero COD total.
CHECK_COUNT = len(DEFAULTS) + len(ADDRESS_CHECKS) + 3
HIGH_UNIT_EXPOSURE_PKR = 15000


def shopify_basket(order):
    if order.get("data_source") != "SHOPIFY":
        return None, None
    quantity = order.get("items_count")
    total = order.get("amount_pkr")
    if total is None or not quantity:
        return quantity, None
    return quantity, total / quantity


def validate_features(order):
    values = {}
    for key in DEFAULTS.keys() | OPTIONAL_MODEL_FEATURES:
        if key not in order:
            continue
        try:
            value = float(order[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be a finite non-negative number") from exc
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{key} must be a finite non-negative number")
        if key != "amount_pkr" and not value.is_integer():
            raise ValueError(f"{key} must be an integer")
        if key in ("phone_valid", "address_has_landmark", "is_repeat_customer") and value not in (0, 1):
            raise ValueError(f"{key} must be 0 or 1")
        if key == "order_hour" and value > 23:
            raise ValueError("order_hour must be between 0 and 23")
        if key != "amount_pkr" and value >= 2**63:
            raise ValueError(f"{key} is outside the supported integer range")
        values[key] = value if key == "amount_pkr" else int(value)
    return values


def _signals(order):
    supplied = validate_features(order)
    o = {**DEFAULTS, **supplied}
    signals = []

    def add(group, points, reason):
        signals.append({"signal": group, "points": points, "reason": reason})

    if o["phone_fraud_history"] >= 1:
        add("fraud_history", 35, "Phone linked to a previous failed COD order")
    if o["phone_velocity_24h"] >= 3:
        add("velocity", 20, "Same phone placed 3+ orders in 24 hours")
    elif o["phone_velocity_24h"] == 2:
        add("velocity", 10, "Same phone placed 2 orders in 24 hours")
    if not o["phone_valid"]:
        add("phone_format", 25, "Phone number looks invalid")
    if o["customer_past_refusals"] >= 2:
        add("refusal_history", 25, "Customer refused 2+ deliveries before")
    elif o["customer_past_refusals"] == 1:
        add("refusal_history", 10, "Customer refused a delivery before")
    if o["address_words"] < 5:
        add("address", 15, "Address is very short / incomplete")
    if not o["address_has_landmark"]:
        add("address", 5, "Address has no landmark")
    issues = set(order.get("address_issues") or ())
    for codes, points, reason in ADDRESS_CHECKS:
        if issues & codes:
            add("address", points, reason)
    quantity, unit_exposure = shopify_basket(supplied | {"data_source": order.get("data_source")})
    if quantity and quantity >= 5:
        add("quantity", 10, "Shopify order contains five or more units")
    if unit_exposure is not None:
        if unit_exposure > HIGH_UNIT_EXPOSURE_PKR and o["amount_pkr"] <= 20000:
            add("amount", 10, "Average Shopify order value per unit exceeds PKR 15,000")
        elif unit_exposure == 0:
            add("amount", 15, "Shopify COD order has items and a zero order total")
    if o["amount_pkr"] > 20000:
        add("amount", 10, "COD value exceeds PKR 20,000")
    if o["order_hour"] <= 4:
        add("time", 5, "Order placed at 0–4 AM")
    if o["customer_past_delivered"] >= 3:
        add("good_history", -20, "3+ successful deliveries reduce risk by 20 points")
    elif o["customer_past_delivered"] >= 1:
        add("good_history", -10, "A successful delivery reduces risk by 10 points")
    return signals


def rule_score(order: dict) -> tuple[int, list[str]]:
    signals = _signals(order)
    return max(0, min(100, sum(s["points"] for s in signals))), [s["reason"] for s in signals]


def zone_for(score: int) -> str:
    return "RED" if score >= 55 else "AMBER" if score >= 25 else "GREEN"


def assess(order: dict, ml_probability=None, threshold=0.60) -> dict:
    signals = _signals(order)
    score = max(0, min(100, sum(s["points"] for s in signals)))
    count = len({s["signal"] for s in signals if s["points"] > 0})
    zone = zone_for(score)
    reasons = [s["reason"] for s in signals]
    if ml_probability is not None:
        if not math.isfinite(ml_probability) or not 0 <= ml_probability <= 1:
            raise ValueError("ML probability must be finite and between 0 and 1")
        if not 0 < threshold < 1:
            raise ValueError("ML threshold must be between 0 and 1")
        if ml_probability >= threshold:
            zone = "RED" if zone == "RED" or ml_probability >= max(0.80, threshold) else "AMBER"
            reasons.append(f"Model estimates {ml_probability:.0%} failure risk (threshold {threshold:.0%})")
    if count < 2:
        zone = "GREEN"
        if count:
            reasons.append("One adverse signal alone cannot stop dispatch; confirmation is still available")
    if missing := sorted(DEFAULTS.keys() - order.keys()):
        if zone == "GREEN":
            zone = "AMBER"
        reasons.append("Missing risk features: " + ", ".join(missing))
    return {"risk_score": score, "zone": zone, "reasons": reasons,
            "signal_count": count, "signals": signals}
