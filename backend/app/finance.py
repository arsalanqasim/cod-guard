"""Owner-only statement matching. Prices in integer paisa. No files retained."""
import csv
import io
import re
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile

import service
from merchant_integration_routes import owner_write
from operators import Operator
from records import connect


router = APIRouter()
HEADER = ("order_id", "courier", "tracking", "outcome", "gross_cod", "freight",
          "expected_freight", "goods_cost", "other_cost", "arm")
MAX_ROWS = 5000


def _price(raw, line, name):
    if not raw:
        return None
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", raw):
        raise HTTPException(422, f"Row {line}: enter {name} in PKR with at most two decimals.")
    return int(Decimal(raw) * 100)


def parse_statement(data):
    if len(data) > 1024 * 1024:
        raise HTTPException(413, "Supply a statement up to 1 MiB.")
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != HEADER:
            raise HTTPException(422, "Use the column names and order in the statement template.")
        rows = []
        for line, values in enumerate(reader, start=2):
            if not values:
                continue
            if len(rows) >= MAX_ROWS:
                raise HTTPException(422, "Upload up to 5,000 orders per statement.")
            if len(values) != len(HEADER) or any(len(v) > 160 or not v.isprintable() for v in values):
                raise HTTPException(422, f"Row {line}: check column count, field lengths and control characters.")
            row = dict(zip(HEADER, (v.strip() for v in values)))
            if not row["order_id"]:
                raise HTTPException(422, f"Row {line}: add the COD-Guard order ID.")
            row["tracking"] = row["tracking"].upper()
            row["courier"] = row["courier"].lower()
            if row["outcome"] not in {"returned", "delivered", "refused", "cancelled", "pending"}:
                raise HTTPException(422, f"Row {line}: use delivered, returned, refused, cancelled or pending.")
            if row["arm"] not in {"", "control", "assisted"}:
                raise HTTPException(422, f"Row {line}: arm should be blank, control or assisted.")
            for name in HEADER[4:9]:
                row[name] = _price(row[name], line, name)
            rows.append({**row, "line": line})
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(422, "Use a UTF-8 CSV with valid quotation marks.") from None
    if not rows:
        raise HTTPException(422, "Add at least one order beneath the header.")
    return rows


def _orders(db, tenant, rows):
    # Use exactly one tenant-scoped snapshot. A later correction supersedes earlier labels.
    ids = sorted({row["order_id"] for row in rows})
    query = f"""SELECT o.order_id, o.amount_pkr, o.data_source, s.courier, s.tracking,
        e.billed_fee_paisa, e.courier AS evidence_courier, e.tracking_number, e.outcome AS evidence_outcome,
        (SELECT r.outcome FROM outcomes r WHERE r.tenant_id=o.tenant_id AND r.order_id=o.order_id
            ORDER BY r.revision DESC LIMIT 1) AS outcome,
        EXISTS (SELECT 1 FROM external_orders x JOIN storefront_order_status st
            USING(tenant_id, channel, account, external_id)
            WHERE x.tenant_id=o.tenant_id AND x.order_id=o.order_id AND st.status='closed_cancelled'
            AND st.conflict=0) AS cancelled
        FROM orders o LEFT JOIN merchant_shipments s USING(tenant_id,order_id)
        LEFT JOIN courier_outcome_evidence e USING(tenant_id,order_id)
        WHERE o.tenant_id=? AND o.order_id IN ({','.join('?' for _ in ids)})"""
    return {item["order_id"]: dict(item) for item in db.execute(query, (tenant, *ids))}


def _check(row, order):
    if not order or order["data_source"].casefold() == "synthetic":
        return "No eligible order"
    if row["outcome"] == "pending":
        return "Awaiting final outcome"
    if row["outcome"] == "cancelled":
        if (not order["cancelled"] or order["outcome"] or order["tracking"] or order["tracking_number"]
                or row["tracking"] or row["courier"] or row["freight"] != 0):
            return "Check pre-dispatch cancellation"
    else:
        if not row["tracking"] or (row["courier"], row["tracking"]) != (order["courier"], order["tracking"]):
            return "Check consignment link"
        if order["outcome"] != row["outcome"]:
            return "Check latest shipment outcome"
        if (order["evidence_courier"], order["tracking_number"], order["evidence_outcome"]) != (
                row["courier"], row["tracking"], row["outcome"]):
            return "Check courier evidence"
        if order["billed_fee_paisa"] is not None and order["billed_fee_paisa"] != row["freight"]:
            return "Freight conflicts with earlier bill"
    if row["gross_cod"] is None:
        return "Missing settlement"
    if row["outcome"] == "delivered":
        amount = order["amount_pkr"]
        if amount is None or not Decimal(str(amount)).is_finite():
            return "Missing order amount"
        expected = int((Decimal(str(amount)) * 100).to_integral_value(rounding=ROUND_HALF_UP))
    else:
        expected = 0
    if row["gross_cod"] != expected:
        return "Check gross COD amount"
    if any(row[key] is None for key in ("freight", "goods_cost", "other_cost")):
        return "Missing cost"


def reconcile(rows, orders, control=0, assisted=0):
    ids = Counter(r["order_id"] for r in rows)
    parcels = Counter((r["courier"], r["tracking"]) for r in rows if r["tracking"])
    carriers = defaultdict(lambda: {"shipments": 0, "delivered": 0, "freight": 0, "net": 0})
    arms = {"control": [], "assisted": []}
    exceptions, variances = [], []
    matched = failed_cost = net = 0
    for row in rows:
        ref = {"row": row["line"], "order_id": row["order_id"]}
        if ids[row["order_id"]] > 1 or parcels[row["courier"], row["tracking"]] > 1:
            problem = "Duplicate order or consignment"
        else:
            problem = _check(row, orders.get(row["order_id"]))
        if problem:
            exceptions.append({**ref, "reason": problem})
            continue
        if row["expected_freight"] is not None and row["freight"] != row["expected_freight"]:
            variances.append({**ref, "difference": row["freight"] - row["expected_freight"]})
        matched += 1
        contribution = row["gross_cod"] - row["freight"] - row["goods_cost"] - row["other_cost"]
        net += contribution
        if row["outcome"] in {"returned", "refused"}:
            failed_cost += row["freight"]
        if row["arm"]:
            arms[row["arm"]].append(contribution)
        if row["outcome"] != "cancelled":
            carrier = carriers[row["courier"]]
            carrier["shipments"] += 1
            carrier["delivered"] += int(row["outcome"] == "delivered")
            carrier["freight"] += row["freight"]
            carrier["net"] += contribution

    comparison = None
    if (not exceptions and control > 0 and assisted > 0 and len(rows) == control + assisted
            and len(arms["control"]) == control and len(arms["assisted"]) == assisted):
        per100 = {key: Decimal(sum(values) * 100) / len(values) for key, values in arms.items()}
        per100["difference"] = per100["assisted"] - per100["control"]
        comparison = {key: int(value.to_integral_value(rounding=ROUND_HALF_UP)) for key, value in per100.items()}
    return {"matched": matched, "submitted": len(rows), "failed_freight": failed_cost, "net": net,
            "carriers": carriers, "exceptions": exceptions, "variances": variances, "per100": comparison,
            "seller_savings_pkr": None}


@router.post("/merchant/finance/reconcile")
def statement(file: UploadFile, control: int = Form(0, ge=0, le=MAX_ROWS),
              assisted: int = Form(0, ge=0, le=MAX_ROWS), operator: Operator = Depends(owner_write)):
    rows = parse_statement(file.file.read(1024 * 1024 + 1))
    with connect(service.STATE_PATH, tenant_id=operator.tenant_id) as db:
        orders = _orders(db, operator.tenant_id, rows)
    return reconcile(rows, orders, control, assisted)
