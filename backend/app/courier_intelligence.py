"""Statistical courier performance benchmarks by city and carrier.

Uses Wilson score 95% confidence intervals and flags low-sample groups (< 20 shipments)
so merchants avoid over-reacting to small counts.
"""
import math
from collections import defaultdict

from fastapi import APIRouter, Depends, Response

import service
from address_quality import city_key
from decision_intelligence import _merge_cost_profile, _safe_float, load_cost_profile
from merchant_integration_routes import require_platform
from operators import Operator, require_operator
from records import connect, open_order

router = APIRouter()

LOW_SAMPLE_THRESHOLD = 20


def wilson_interval(successes, total, z=1.96):
    """Return the (low, high) Wilson score confidence interval rounded to 4 decimals."""
    if total <= 0:
        return (0.0, 0.0)
    count = max(0.0, min(float(total), float(successes)))
    n = float(total)
    z = float(z)
    p = count / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    spread = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - spread), 4), round(min(1.0, center + spread), 4))


def summarize_couriers(rows, cost_profile=None, *, city_filter=None):
    """Aggregate courier outcomes by (normalized city, courier)."""
    profile = _merge_cost_profile(cost_profile)
    margin_pct = max(0.0, min(100.0, _safe_float(profile["default_margin_pct"], 35.0)))
    packaging = int(profile["packaging_paisa"])
    return_freight = int(profile["return_freight_paisa"])
    cod_fee_bps = _safe_float(profile["cod_fee_bps"], 200.0)

    target_city = city_key(city_filter) if city_filter and str(city_filter).strip() else None

    groups = defaultdict(list)
    for row in rows or ():
        c_key = city_key(row.get("city") or "")
        if target_city and c_key != target_city:
            continue
        courier = str(row.get("courier") or "").strip().lower()
        groups[(c_key, courier)].append(row)

    results = []
    for (c_key, courier), items in groups.items():
        shipments = len(items)
        delivered = sum(1 for r in items if r.get("outcome") == "delivered")
        returned = sum(1 for r in items if r.get("outcome") == "returned")
        refused = sum(1 for r in items if r.get("outcome") == "refused")
        rate = round(delivered / shipments, 4) if shipments > 0 else 0.0
        w_low, w_high = wilson_interval(delivered, shipments)

        billed_fees = []
        amounts = []
        for r in items:
            fee = r.get("billed_fee_paisa")
            if fee is not None:
                try:
                    billed_fees.append(int(fee))
                except (TypeError, ValueError):
                    pass
            raw_amount = r.get("amount_pkr")
            if raw_amount not in (None, ""):
                val = _safe_float(raw_amount, -1.0)
                if val >= 0:
                    amounts.append(val)

        avg_freight = int(round(sum(billed_fees) / len(billed_fees))) if billed_fees else None
        expected_contribution = None
        if avg_freight is not None:
            avg_amount_paisa = int(round((sum(amounts) / len(amounts)) * 100)) if amounts else 0
            gross_margin = int(round(avg_amount_paisa * margin_pct / 100.0))
            cod_fee = int(round(avg_amount_paisa * cod_fee_bps / 10000.0))
            delivered_net = gross_margin - packaging - avg_freight - cod_fee
            failed_net = -packaging - avg_freight - return_freight
            exact_rate = delivered / shipments if shipments > 0 else 0.0
            expected_contribution = int(round(exact_rate * delivered_net + (1.0 - exact_rate) * failed_net))

        results.append({
            "city": c_key,
            "courier": courier,
            "shipments": shipments,
            "delivered": delivered,
            "returned": returned,
            "refused": refused,
            "delivery_rate": rate,
            "wilson_low": w_low,
            "wilson_high": w_high,
            "avg_billed_freight_paisa": avg_freight,
            "expected_contribution_paisa": expected_contribution,
            "low_sample": shipments < LOW_SAMPLE_THRESHOLD,
        })

    results.sort(key=lambda item: (
        item["city"],
        item["expected_contribution_paisa"] is None,
        -(item["expected_contribution_paisa"] or 0),
        -item["delivery_rate"],
        item["courier"],
    ))
    return results


@router.get("/merchant/intelligence/couriers", dependencies=[Depends(require_platform)])
def courier_benchmarks(response: Response, city: str | None = None,
                       operator: Operator = Depends(require_operator)):
    tenant = operator.tenant_id
    with connect(service.STATE_PATH, tenant_id=tenant, snapshot=True) as db:
        raw_rows = db.execute("""
            SELECT o.tenant_id, o.order_id, o.city, o.amount_pkr,
                   e.courier, e.billed_fee_paisa, r.outcome
            FROM courier_outcome_evidence e
            JOIN orders o ON o.tenant_id = e.tenant_id AND o.order_id = e.order_id
            JOIN outcomes r ON r.tenant_id = e.tenant_id AND r.order_id = e.order_id
             AND r.revision = (
                 SELECT MAX(r2.revision) FROM outcomes r2
                 WHERE r2.tenant_id = e.tenant_id AND r2.order_id = e.order_id
             )
            WHERE e.tenant_id = ?
              AND r.outcome = e.outcome
              AND r.outcome IN ('delivered', 'returned', 'refused')
        """, (tenant,)).fetchall()
        rows = [open_order(db, row) for row in raw_rows]
        profile = load_cost_profile(db, tenant)
    response.headers["Cache-Control"] = "no-store"
    return {"city": city, "couriers": summarize_couriers(rows, profile, city_filter=city)}
