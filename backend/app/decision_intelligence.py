"""Profit-aware dispatch action comparison.

All monetary values are integer paisa (1 PKR = 100 paisa).
Action comparisons are advisory modeled estimates using tenant cost defaults and
explicitly labeled failure-rate evidence (`learned_model` vs `heuristic_prior`).
They never claim proven savings and never mutate an order or dispatch decision.
"""
import math

from fastapi import APIRouter, Depends, HTTPException, Response

import service
from merchant_integration_routes import require_platform
from operators import Operator, require_operator
from records import connect
from storefront_features import cohort_diagnostics

router = APIRouter()

_DEFAULT_COST_PROFILE = {
    "default_margin_pct": 35.0,
    "packaging_paisa": 5000,
    "outbound_freight_paisa": 25000,
    "return_freight_paisa": 10000,
    "cod_fee_bps": 200,
    "message_cost_paisa": 500,
    "call_cost_paisa": 1500,
    "staff_review_paisa": 2500,
    "monthly_subscription_paisa": 300000,
    "courier_rates_json": "{}",
}

# Conservative modeled action parameters: (label, good_order_keep_rate, failure_reduction_share, note)
_ACTION_SPECS = (
    ("ship_now", "Ship now", 1.00, 0.00,
     "Dispatches immediately with no verification cost or buyer friction."),
    ("whatsapp_verify", "WhatsApp confirmation", 0.97, 0.25,
     "Modeled estimate: low message cost; modest buyer drop-off and failure filtering."),
    ("address_clarify", "Address clarification", 0.96, 0.12,
     "Modeled estimate: requests missing street/house or city details before dispatch."),
    ("urdu_call", "Urdu confirmation call", 0.94, 0.42,
     "Modeled estimate: higher touch call cost; stronger filtering of unconfirmed orders."),
    ("request_advance", "Request partial advance", 0.78, 0.65,
     "Modeled estimate: higher buyer drop-off; materially reduces COD refusal exposure."),
    ("human_review", "Manual staff review", 0.92, 0.50,
     "Modeled estimate: staff review cost for conflicting, unclear, or unusual orders."),
)


def default_cost_profile():
    """Return a copy of the schema v5 merchant_cost_profiles default values."""
    return dict(_DEFAULT_COST_PROFILE)


def _safe_float(value, default=0.0):
    if value in (None, ""):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _merge_cost_profile(cost_profile):
    merged = default_cost_profile()
    if cost_profile:
        for key in merged:
            if key in cost_profile and cost_profile[key] is not None:
                merged[key] = cost_profile[key]
    return merged


def _cohort_sample_size(cohort):
    if not cohort:
        return 0
    return int(max(0, int(cohort.get("city_sample") or 0), int(cohort.get("product_sample") or 0)))


def recommend_actions(order, assessment, cost_profile=None, *, address_detail=None, cohort=None):
    """Compare candidate dispatch actions by expected net contribution in integer paisa."""
    profile = _merge_cost_profile(cost_profile)
    order = order or {}
    assessment = assessment or {}

    amount_pkr = max(0.0, _safe_float(order.get("amount_pkr"), 0.0))
    amount_paisa = int(round(amount_pkr * 100))

    margin_pct = max(0.0, min(100.0, _safe_float(profile["default_margin_pct"], 35.0)))
    gross_margin_paisa = int(round(amount_paisa * margin_pct / 100.0))
    packaging = int(profile["packaging_paisa"])
    outbound = int(profile["outbound_freight_paisa"])
    return_freight = int(profile["return_freight_paisa"])
    cod_fee = int(round(amount_paisa * _safe_float(profile["cod_fee_bps"], 200.0) / 10000.0))

    delivered_net = gross_margin_paisa - packaging - outbound - cod_fee
    failed_net = -packaging - outbound - return_freight

    ml_prob = assessment.get("ml_probability")
    if ml_prob is not None:
        evidence_basis = "learned_model"
        failure_probability = round(max(0.0, min(1.0, _safe_float(ml_prob, 0.0))), 4)
        basis_note = "Uses model probability."
    else:
        evidence_basis = "heuristic_prior"
        score = max(0.0, min(100.0, _safe_float(assessment.get("rule_score"), 0.0)))
        failure_probability = round(max(0.08, min(0.75, 0.08 + (score / 100.0) * 0.67)), 4)
        basis_note = "Heuristic prior from rule points (not a learned probability)."

    costs = {
        "ship_now": 0,
        "whatsapp_verify": int(profile["message_cost_paisa"]),
        "address_clarify": int(profile["message_cost_paisa"]),
        "urdu_call": int(profile["call_cost_paisa"]),
        "request_advance": int(profile["message_cost_paisa"]),
        "human_review": int(profile["staff_review_paisa"]),
    }

    issues = (address_detail or {}).get("issues") or []
    completeness = (address_detail or {}).get("completeness")
    needs_address_clarify = bool(address_detail) and (
        completeness == "incomplete" or "city_mismatch" in issues
    )
    address_penalty = 0.15 if needs_address_clarify else 0.0

    actions = []
    for action, label, good_keep, fail_reduction, base_note in _ACTION_SPECS:
        intervention_cost = costs[action]
        if action == "address_clarify":
            if needs_address_clarify:
                eff_fail = failure_probability * 0.65
                eff_good = 1.0 - failure_probability
                note = (
                    "Modeled estimate: incomplete address or city mismatch detected; "
                    f"clarification mitigates extra delivery failure risk. {basis_note}"
                )
            else:
                eff_fail = failure_probability * (1.0 - fail_reduction)
                eff_good = 1.0 - failure_probability
                note = f"{base_note} {basis_note}"
        else:
            p_eff = min(0.95, failure_probability + address_penalty)
            eff_good = 1.0 - p_eff
            eff_fail = p_eff * (1.0 - fail_reduction)
            note = f"{base_note} {basis_note}"

        expected = good_keep * eff_good * delivered_net + eff_fail * failed_net - intervention_cost
        actions.append({
            "action": action,
            "label": label,
            "expected_contribution_paisa": int(round(expected)),
            "intervention_cost_paisa": intervention_cost,
            "note": note,
        })

    actions.sort(key=lambda item: (-item["expected_contribution_paisa"], item["intervention_cost_paisa"], item["action"]))

    return {
        "order_id": str(order.get("order_id") or ""),
        "evidence_basis": evidence_basis,
        "failure_probability": failure_probability,
        "recommended_action": actions[0]["action"],
        "sample_size": _cohort_sample_size(cohort),
        "actions": actions,
        "address_detail": address_detail,
        "cohort": cohort,
    }


def load_cost_profile(db, tenant):
    """Load tenant merchant_cost_profiles row if present, else fall back to defaults."""
    if not getattr(db, "encrypted", False):
        return default_cost_profile()
    row = db.execute("""
        SELECT default_margin_pct, packaging_paisa, outbound_freight_paisa, return_freight_paisa,
               cod_fee_bps, message_cost_paisa, call_cost_paisa, staff_review_paisa,
               monthly_subscription_paisa, courier_rates_json
        FROM merchant_cost_profiles
        WHERE tenant_id = ?
    """, (tenant,)).fetchone()
    return _merge_cost_profile(dict(row) if row else None)


@router.get("/merchant/orders/{order_id}/profit-advice", dependencies=[Depends(require_platform)])
def profit_advice(order_id: str, response: Response, operator: Operator = Depends(require_operator)):
    tenant = operator.tenant_id
    with connect(service.STATE_PATH, tenant_id=tenant, snapshot=True) as db:
        try:
            order, assessment = service._assess_in_transaction(db, tenant, order_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Order not found") from None
        profile = load_cost_profile(db, tenant)
        cohort = cohort_diagnostics(db, tenant, order)
    response.headers["Cache-Control"] = "no-store"
    return recommend_actions(order, assessment, profile, address_detail=None, cohort=cohort)
