"""Owner-only cost profiles, 90-day historical loss audit, and operational usage."""
import csv
import io
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator

from merchant_integration_routes import owner_read, owner_write, require_platform
from operators import Operator
from platform_data import tenant_connection
from records import audit


def _no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(dependencies=[Depends(require_platform), Depends(_no_store)])

DEFAULT_COST_PROFILE = {
    "default_margin_pct": 35.0,
    "packaging_paisa": 5000,
    "outbound_freight_paisa": 25000,
    "return_freight_paisa": 10000,
    "cod_fee_bps": 200,
    "message_cost_paisa": 500,
    "call_cost_paisa": 1500,
    "staff_review_paisa": 2500,
    "monthly_subscription_paisa": 300000,
    "courier_rates": {},
}

MAX_PAISA = 50_000_000
MAX_COURIER_RATES = 50

LOSS_AUDIT_HEADER = (
    "order_id",
    "order_date",
    "city",
    "product",
    "courier",
    "amount_pkr",
    "outcome",
    "billed_freight_pkr",
    "address_issue",
    "confirmed_before_ship",
)
LOSS_AUDIT_MAX_ROWS = 10_000
LOSS_AUDIT_MAX_BYTES = 2 * 1024 * 1024
VALID_OUTCOMES = frozenset({"delivered", "returned", "refused", "cancelled", "pending"})
FAILED_OUTCOMES = frozenset({"returned", "refused"})
BOOL_TRUE = frozenset({"1", "true", "yes"})
BOOL_FALSE = frozenset({"0", "false", "no"})
OPPORTUNITY_NOTE = (
    "Modeled gross freight opportunity only — does not deduct messaging, "
    "software fees, or lost genuine sales."
)

ILLUSTRATIVE_TIERS = (
    {"name": "Starter", "monthly_fee_paisa": 150000, "illustrative": True},
    {"name": "Growth", "monthly_fee_paisa": 300000, "illustrative": True},
    {"name": "Professional", "monthly_fee_paisa": 800000, "illustrative": True},
)

_AMOUNT_RE = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,2})?")
_COURIER_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9 _.-]{0,63}$")


def _reject_bool_int(value):
    if isinstance(value, bool):
        raise ValueError("Enter an integer amount in paisa, not a boolean.")
    return value


class CourierRate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    outbound_paisa: int = Field(ge=0, le=MAX_PAISA)
    return_paisa: int = Field(ge=0, le=MAX_PAISA)

    @field_validator("outbound_paisa", "return_paisa", mode="before")
    @classmethod
    def _not_bool(cls, value):
        return _reject_bool_int(value)


class CostProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    default_margin_pct: float = Field(default=35.0, ge=0.0, le=95.0)
    packaging_paisa: int = Field(default=5000, ge=0, le=MAX_PAISA)
    outbound_freight_paisa: int = Field(default=25000, ge=0, le=MAX_PAISA)
    return_freight_paisa: int = Field(default=10000, ge=0, le=MAX_PAISA)
    cod_fee_bps: int = Field(default=200, ge=0, le=1500)
    message_cost_paisa: int = Field(default=500, ge=0, le=MAX_PAISA)
    call_cost_paisa: int = Field(default=1500, ge=0, le=MAX_PAISA)
    staff_review_paisa: int = Field(default=2500, ge=0, le=MAX_PAISA)
    monthly_subscription_paisa: int = Field(default=300000, ge=0, le=MAX_PAISA)
    courier_rates: dict[str, CourierRate] = Field(default_factory=dict)

    @field_validator(
        "packaging_paisa",
        "outbound_freight_paisa",
        "return_freight_paisa",
        "cod_fee_bps",
        "message_cost_paisa",
        "call_cost_paisa",
        "staff_review_paisa",
        "monthly_subscription_paisa",
        mode="before",
    )
    @classmethod
    def _int_not_bool(cls, value):
        return _reject_bool_int(value)

    @field_validator("default_margin_pct", mode="before")
    @classmethod
    def _float_not_bool(cls, value):
        if isinstance(value, bool):
            raise ValueError("Enter a numeric percentage, not a boolean.")
        return value

    @field_validator("courier_rates")
    @classmethod
    def _normalize_couriers(cls, value: dict[str, CourierRate]):
        if len(value) > MAX_COURIER_RATES:
            raise ValueError(f"Configure at most {MAX_COURIER_RATES} courier rate overrides.")
        normalized: dict[str, CourierRate] = {}
        for raw_key, rate in value.items():
            key = raw_key.strip().casefold()
            if not _COURIER_KEY_RE.fullmatch(key):
                raise ValueError(f"Invalid courier name: {raw_key!r}")
            normalized[key] = rate
        return normalized


def _parse_courier_rates_json(raw: str | None) -> dict[str, dict[str, int]]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    cleaned: dict[str, dict[str, int]] = {}
    for key, val in parsed.items():
        if (
            isinstance(key, str)
            and isinstance(val, dict)
            and isinstance(val.get("outbound_paisa"), int)
            and not isinstance(val.get("outbound_paisa"), bool)
            and isinstance(val.get("return_paisa"), int)
            and not isinstance(val.get("return_paisa"), bool)
        ):
            cleaned[key] = {
                "outbound_paisa": val["outbound_paisa"],
                "return_paisa": val["return_paisa"],
            }
    return cleaned


def _serialize_cost_profile(row) -> dict:
    if not row:
        return {
            **DEFAULT_COST_PROFILE,
            "courier_rates": {},
            "configured": False,
            "updated_at": None,
        }
    updated = row["updated_at"]
    return {
        "default_margin_pct": float(row["default_margin_pct"]),
        "packaging_paisa": int(row["packaging_paisa"]),
        "outbound_freight_paisa": int(row["outbound_freight_paisa"]),
        "return_freight_paisa": int(row["return_freight_paisa"]),
        "cod_fee_bps": int(row["cod_fee_bps"]),
        "message_cost_paisa": int(row["message_cost_paisa"]),
        "call_cost_paisa": int(row["call_cost_paisa"]),
        "staff_review_paisa": int(row["staff_review_paisa"]),
        "monthly_subscription_paisa": int(row["monthly_subscription_paisa"]),
        "courier_rates": _parse_courier_rates_json(row["courier_rates_json"]),
        "configured": True,
        "updated_at": updated.isoformat() if hasattr(updated, "isoformat") else updated,
    }


def _parse_pkr_paisa(raw: str, field_name: str) -> tuple[int | None, str | None]:
    if raw == "":
        return None, None
    if not _AMOUNT_RE.fullmatch(raw):
        return None, f"{field_name} must be nonnegative PKR with at most two decimals."
    return int((Decimal(raw) * 100).to_integral_value(rounding=ROUND_HALF_UP)), None


def _parse_bool_flag(raw: str, field_name: str) -> tuple[bool | None, str | None]:
    if raw == "":
        return None, None
    lowered = raw.casefold()
    if lowered in BOOL_TRUE:
        return True, None
    if lowered in BOOL_FALSE:
        return False, None
    return None, f"{field_name} must be 0, 1, true, false, yes, no, or blank."


def _round_pct_paisa(total_paisa: int, pct: int) -> int:
    return int((Decimal(total_paisa) * Decimal(pct) / Decimal(100)).to_integral_value(rounding=ROUND_HALF_UP))


def parse_loss_audit(data: bytes) -> list[dict]:
    """Parse a standalone 90-day historical loss audit CSV without persisting it."""
    if len(data) > LOSS_AUDIT_MAX_BYTES:
        raise HTTPException(413, "Supply a loss audit CSV up to 2 MiB.")
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = tuple(col.strip() for col in next(reader, []))
        if header != LOSS_AUDIT_HEADER:
            raise HTTPException(422, "Use the column names and order in the loss audit template.")
        rows: list[dict] = []
        for line, values in enumerate(reader, start=2):
            if not values or all(not v.strip() for v in values):
                continue
            if len(rows) >= LOSS_AUDIT_MAX_ROWS:
                raise HTTPException(422, f"Upload up to {LOSS_AUDIT_MAX_ROWS:,} rows per loss audit.")
            if len(values) != len(LOSS_AUDIT_HEADER):
                rows.append({"line": line, "order_id": values[0].strip() if values else "",
                             "error": "Wrong column count."})
                continue
            if any(len(v) > 160 or not v.isprintable() for v in values):
                rows.append({"line": line, "order_id": values[0].strip()[:64],
                             "error": "Field exceeds 160 characters or contains control characters."})
                continue
            raw = dict(zip(LOSS_AUDIT_HEADER, (v.strip() for v in values)))
            order_id = raw["order_id"]
            if not order_id:
                rows.append({"line": line, "order_id": "", "error": "Missing order_id."})
                continue
            outcome = raw["outcome"].casefold()
            if outcome not in VALID_OUTCOMES:
                rows.append({"line": line, "order_id": order_id,
                             "error": "Invalid outcome; use delivered, returned, refused, cancelled, or pending."})
                continue
            amount_paisa, err = _parse_pkr_paisa(raw["amount_pkr"], "amount_pkr")
            if err:
                rows.append({"line": line, "order_id": order_id, "error": err})
                continue
            freight_paisa, err = _parse_pkr_paisa(raw["billed_freight_pkr"], "billed_freight_pkr")
            if err:
                rows.append({"line": line, "order_id": order_id, "error": err})
                continue
            address_issue, err = _parse_bool_flag(raw["address_issue"], "address_issue")
            if err:
                rows.append({"line": line, "order_id": order_id, "error": err})
                continue
            confirmed, err = _parse_bool_flag(raw["confirmed_before_ship"], "confirmed_before_ship")
            if err:
                rows.append({"line": line, "order_id": order_id, "error": err})
                continue
            rows.append({
                "line": line,
                "order_id": order_id,
                "order_date": raw["order_date"],
                "city": raw["city"],
                "product": raw["product"],
                "courier": raw["courier"].casefold(),
                "amount_paisa": amount_paisa,
                "outcome": outcome,
                "billed_freight_paisa": freight_paisa,
                "address_issue": address_issue,
                "confirmed_before_ship": confirmed,
            })
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(422, "Use a UTF-8 CSV with valid quotation marks.") from None
    if not rows:
        raise HTTPException(422, "Add at least one order beneath the header.")
    return rows


def compute_loss_audit(rows: list[dict]) -> dict:
    """Summarize observed losses and modeled gross freight opportunity. Never claims measured savings."""
    ids = Counter(r.get("order_id", "") for r in rows if r.get("order_id"))
    counts = Counter()
    total_failed_freight_paisa = 0
    confirmed_but_returned = 0
    address_related_failures = 0
    city_stats = defaultdict(lambda: {"shipments": 0, "failed": 0, "failed_freight_paisa": 0})
    product_stats = defaultdict(lambda: {"shipments": 0, "failed": 0, "failed_freight_paisa": 0})
    courier_stats = defaultdict(lambda: {"shipments": 0, "delivered": 0, "failed": 0, "failed_freight_paisa": 0})
    exceptions: list[dict] = []

    for index, row in enumerate(rows, start=2):
        line = row.get("line", index)
        order_id = str(row.get("order_id") or "")
        if row.get("error"):
            exceptions.append({"row": line, "order_id": order_id, "reason": str(row["error"])})
            continue
        if not order_id:
            exceptions.append({"row": line, "order_id": "", "reason": "Missing order_id."})
            continue
        outcome = str(row.get("outcome") or "").casefold()
        if outcome not in VALID_OUTCOMES:
            exceptions.append({"row": line, "order_id": order_id, "reason": "Invalid outcome."})
            continue
        freight = row.get("billed_freight_paisa")
        if freight is not None and (isinstance(freight, bool) or not isinstance(freight, int) or freight < 0):
            exceptions.append({"row": line, "order_id": order_id, "reason": "Invalid billed_freight_paisa."})
            continue
        if ids[order_id] > 1:
            exceptions.append({"row": line, "order_id": order_id, "reason": "Duplicate order ID."})
            continue

        counts[outcome] += 1
        if outcome in {"cancelled", "pending"}:
            continue

        city = (row.get("city") or "").strip() or "Unspecified"
        product = (row.get("product") or "").strip() or "Unspecified"
        courier = (row.get("courier") or "").strip().casefold() or "unspecified"
        freight_paisa = freight or 0
        is_failed = outcome in FAILED_OUTCOMES

        city_entry = city_stats[city]
        city_entry["shipments"] += 1
        product_entry = product_stats[product]
        product_entry["shipments"] += 1
        courier_entry = courier_stats[courier]
        courier_entry["shipments"] += 1

        if outcome == "delivered":
            courier_entry["delivered"] += 1
        if is_failed:
            total_failed_freight_paisa += freight_paisa
            city_entry["failed"] += 1
            city_entry["failed_freight_paisa"] += freight_paisa
            product_entry["failed"] += 1
            product_entry["failed_freight_paisa"] += freight_paisa
            courier_entry["failed"] += 1
            courier_entry["failed_freight_paisa"] += freight_paisa
            if row.get("confirmed_before_ship") is True:
                confirmed_but_returned += 1
            if row.get("address_issue") is True:
                address_related_failures += 1

    delivered = counts["delivered"]
    returned = counts["returned"]
    refused = counts["refused"]
    cancelled = counts["cancelled"]
    pending = counts["pending"]
    settled_shipments = delivered + returned + refused
    total_orders = settled_shipments + cancelled + pending
    return_rate_pct = (
        round((returned + refused) * 100.0 / settled_shipments, 2) if settled_shipments > 0 else None
    )

    top_loss_cities = [
        {"city": name, **stats}
        for name, stats in sorted(
            city_stats.items(),
            key=lambda item: (-item[1]["failed_freight_paisa"], -item[1]["failed"], item[0].casefold()),
        )[:10]
    ]
    top_loss_products = [
        {"product": name, **stats}
        for name, stats in sorted(
            product_stats.items(),
            key=lambda item: (-item[1]["failed_freight_paisa"], -item[1]["failed"], item[0].casefold()),
        )[:10]
    ]
    courier_breakdown = [
        {"courier": name, **stats}
        for name, stats in sorted(
            courier_stats.items(),
            key=lambda item: (-item[1]["failed_freight_paisa"], -item[1]["shipments"], item[0]),
        )
    ]

    return {
        "observed": {
            "total_orders": total_orders,
            "delivered": delivered,
            "returned": returned,
            "refused": refused,
            "cancelled": cancelled,
            "pending": pending,
            "settled_shipments": settled_shipments,
            "return_rate_pct": return_rate_pct,
            "total_failed_freight_paisa": total_failed_freight_paisa,
            "confirmed_but_returned": confirmed_but_returned,
            "address_related_failures": address_related_failures,
            "top_loss_cities": top_loss_cities,
            "top_loss_products": top_loss_products,
            "courier_breakdown": courier_breakdown,
            "exceptions": exceptions,
        },
        "estimated_opportunity": {
            "prevention_10pct_paisa": _round_pct_paisa(total_failed_freight_paisa, 10),
            "prevention_15pct_paisa": _round_pct_paisa(total_failed_freight_paisa, 15),
            "prevention_20pct_paisa": _round_pct_paisa(total_failed_freight_paisa, 20),
            "note": OPPORTUNITY_NOTE,
        },
        "measured_improvement": None,
    }


def estimate_direct_usage(
    verification_attempts: int,
    voice_jobs: int,
    message_cost_paisa: int,
    call_cost_paisa: int,
) -> dict:
    """Compute estimated direct messaging and voice usage in integer paisa."""
    messages_paisa = max(0, int(verification_attempts)) * max(0, int(message_cost_paisa))
    voice_paisa = max(0, int(voice_jobs)) * max(0, int(call_cost_paisa))
    return {
        "messages_paisa": messages_paisa,
        "voice_paisa": voice_paisa,
        "total_paisa": messages_paisa + voice_paisa,
    }


def build_tier_summary(monthly_subscription_paisa: int) -> dict:
    """Return illustrative pricing tiers alongside the configured subscription assumption."""
    return {
        "configured_monthly_subscription_paisa": int(monthly_subscription_paisa),
        "illustrative": True,
        "plans": [dict(plan) for plan in ILLUSTRATIVE_TIERS],
        "note": "Illustrative pricing hypotheses only. COD-Guard does not bill live subscriptions here.",
    }


@router.get("/merchant/finance/costs")
def get_cost_profile(operator: Operator = Depends(owner_read)):
    with tenant_connection(operator.tenant_id) as db:
        row = db.execute(
            """SELECT default_margin_pct, packaging_paisa, outbound_freight_paisa, return_freight_paisa,
                cod_fee_bps, message_cost_paisa, call_cost_paisa, staff_review_paisa,
                monthly_subscription_paisa, courier_rates_json, updated_at
            FROM merchant_cost_profiles WHERE tenant_id = ?""",
            (operator.tenant_id,),
        ).fetchone()
    return _serialize_cost_profile(row)


@router.put("/merchant/finance/costs")
def update_cost_profile(body: CostProfile, operator: Operator = Depends(owner_write)):
    rates_json = json.dumps(
        {key: rate.model_dump() for key, rate in sorted(body.courier_rates.items())},
        separators=(",", ":"),
    )
    with tenant_connection(operator.tenant_id, writable=True) as db:
        row = db.execute(
            """INSERT INTO merchant_cost_profiles (
                tenant_id, default_margin_pct, packaging_paisa, outbound_freight_paisa,
                return_freight_paisa, cod_fee_bps, message_cost_paisa, call_cost_paisa,
                staff_review_paisa, monthly_subscription_paisa, courier_rates_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, now())
            ON CONFLICT (tenant_id) DO UPDATE SET
                default_margin_pct = EXCLUDED.default_margin_pct,
                packaging_paisa = EXCLUDED.packaging_paisa,
                outbound_freight_paisa = EXCLUDED.outbound_freight_paisa,
                return_freight_paisa = EXCLUDED.return_freight_paisa,
                cod_fee_bps = EXCLUDED.cod_fee_bps,
                message_cost_paisa = EXCLUDED.message_cost_paisa,
                call_cost_paisa = EXCLUDED.call_cost_paisa,
                staff_review_paisa = EXCLUDED.staff_review_paisa,
                monthly_subscription_paisa = EXCLUDED.monthly_subscription_paisa,
                courier_rates_json = EXCLUDED.courier_rates_json,
                updated_at = now()
            RETURNING default_margin_pct, packaging_paisa, outbound_freight_paisa, return_freight_paisa,
                cod_fee_bps, message_cost_paisa, call_cost_paisa, staff_review_paisa,
                monthly_subscription_paisa, courier_rates_json, updated_at""",
            (
                operator.tenant_id,
                body.default_margin_pct,
                body.packaging_paisa,
                body.outbound_freight_paisa,
                body.return_freight_paisa,
                body.cod_fee_bps,
                body.message_cost_paisa,
                body.call_cost_paisa,
                body.staff_review_paisa,
                body.monthly_subscription_paisa,
                rates_json,
            ),
        ).fetchone()
        audit(db, operator.tenant_id, operator.actor, "cost_profile_updated", reference="merchant_cost_profiles")
    return _serialize_cost_profile(row)


@router.post("/merchant/finance/loss-audit")
def loss_audit(file: UploadFile, _operator: Operator = Depends(owner_write)):
    rows = parse_loss_audit(file.file.read(LOSS_AUDIT_MAX_BYTES + 1))
    return compute_loss_audit(rows)


def _count(db, table: str, tenant_id: str) -> int:
    row = db.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return int(row["n"]) if row else 0


@router.get("/merchant/ops/usage")
def operational_usage(operator: Operator = Depends(owner_read)):
    tenant = operator.tenant_id
    with tenant_connection(tenant) as db:
        orders = _count(db, "orders", tenant)
        verification_attempts = _count(db, "merchant_verification_attempts", tenant)
        voice_jobs = _count(db, "merchant_voice_jobs", tenant)
        buyer_links = _count(db, "buyer_links", tenant)
        buyer_cases = _count(db, "buyer_cases", tenant)
        job_rows = db.execute(
            "SELECT status, COUNT(*) AS n FROM integration_jobs WHERE tenant_id = ? GROUP BY status",
            (tenant,),
        ).fetchall()
        profile_row = db.execute(
            """SELECT message_cost_paisa, call_cost_paisa, monthly_subscription_paisa
            FROM merchant_cost_profiles WHERE tenant_id = ?""",
            (tenant,),
        ).fetchone()

    jobs = {"queued": 0, "running": 0, "done": 0, "failed": 0}
    for row in job_rows:
        status = row["status"]
        if status in jobs:
            jobs[status] = int(row["n"])

    configured = profile_row is not None
    message_cost_paisa = int(profile_row["message_cost_paisa"]) if configured else DEFAULT_COST_PROFILE["message_cost_paisa"]
    call_cost_paisa = int(profile_row["call_cost_paisa"]) if configured else DEFAULT_COST_PROFILE["call_cost_paisa"]
    monthly_subscription_paisa = (
        int(profile_row["monthly_subscription_paisa"])
        if configured
        else DEFAULT_COST_PROFILE["monthly_subscription_paisa"]
    )
    usage = estimate_direct_usage(verification_attempts, voice_jobs, message_cost_paisa, call_cost_paisa)

    return {
        "counts": {
            "orders": orders,
            "verification_attempts": verification_attempts,
            "voice_jobs": voice_jobs,
            "buyer_links": buyer_links,
            "buyer_cases": buyer_cases,
        },
        "integration_jobs": jobs,
        "estimated_direct_usage_paisa": usage["total_paisa"],
        "usage_breakdown": {
            "verification_messages_paisa": usage["messages_paisa"],
            "voice_jobs_paisa": usage["voice_paisa"],
            "unit_message_cost_paisa": message_cost_paisa,
            "unit_call_cost_paisa": call_cost_paisa,
            "configured_profile": configured,
        },
        "tiers": build_tier_summary(monthly_subscription_paisa),
        "evidence_basis": "heuristic_prior",
        "note": (
            "Direct usage is estimated from unit rates in your cost profile and recorded counts. "
            "Tier prices are illustrative hypotheses, not active billing."
        ),
    }
