"""Unit tests for failure taxonomy in merchant_couriers."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import get_args
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import merchant_couriers  # noqa: E402
from merchant_couriers import (  # noqa: E402
    FailedAttempt,
    FailureCategory,
    Reason,
    RecoveryStep,
    _advance,
    _latest,
    default_failure_category,
)


class _FakeDB:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append((sql, params))
        if sql.lstrip().startswith("INSERT INTO merchant_recovery"):
            tenant, order_id, revision, event_id, reason, action, category = params
            self.rows.append({
                "tenant_id": tenant,
                "order_id": order_id,
                "revision": revision,
                "event_id": event_id,
                "reason": reason,
                "action": action,
                "failure_category": category,
                "created_at": "2026-01-01T00:00:00Z",
            })
            return SimpleNamespace(fetchone=lambda: None)
        if sql.lstrip().startswith("SELECT revision,reason,action,failure_category,created_at FROM merchant_recovery"):
            tenant, order_id = params
            matches = [r for r in self.rows if r["tenant_id"] == tenant and r["order_id"] == order_id]
            matches.sort(key=lambda r: r["revision"], reverse=True)
            row = matches[0] if matches else None
            return SimpleNamespace(fetchone=lambda: row)
        if sql.lstrip().startswith("SELECT order_id,terminal FROM merchant_shipments"):
            return SimpleNamespace(fetchone=lambda: {"order_id": "ord-1", "terminal": None})
        if sql.lstrip().startswith("SELECT revision,reason,failure_category FROM merchant_recovery"):
            tenant, order_id, event_id = params
            matches = [
                r for r in self.rows
                if r["tenant_id"] == tenant and r["order_id"] == order_id and r["event_id"] == event_id
            ]
            row = matches[0] if matches else None
            return SimpleNamespace(fetchone=lambda: row)
        raise AssertionError(f"Unexpected SQL: {sql}")


class _FakeCtx:
    def __init__(self, db):
        self._db = db

    def __enter__(self):
        return self._db

    def __exit__(self, *args):
        return False


class FailureTaxonomyTests(unittest.TestCase):
    def test_default_failure_category_mappings(self):
        self.assertEqual(default_failure_category("address"), "incorrect_address")
        self.assertEqual(default_failure_category("unavailable"), "customer_unavailable")
        self.assertEqual(default_failure_category("carrier"), "courier_no_attempt")
        self.assertEqual(default_failure_category("damaged"), "damaged_product")
        self.assertEqual(default_failure_category("disputed"), "unknown_failure")
        self.assertEqual(default_failure_category("other"), "unknown_failure")
        self.assertEqual(default_failure_category("something_else"), "unknown_failure")

    def test_legacy_reasons_never_map_to_buyer_refused(self):
        for reason in get_args(Reason):
            self.assertNotEqual(default_failure_category(reason), "buyer_refused")
        self.assertNotEqual(default_failure_category("carrier"), "buyer_refused")
        self.assertNotEqual(default_failure_category("seller_cancelled"), "buyer_refused")

    def test_failed_attempt_validation(self):
        base = {"courier": "tcs", "tracking": "CG12345", "event_id": "evt-1", "reason": "carrier"}
        parsed_default = FailedAttempt(**base)
        self.assertIsNone(parsed_default.failure_category)

        for category in get_args(FailureCategory):
            parsed = FailedAttempt(**(base | {"failure_category": category}))
            self.assertEqual(parsed.failure_category, category)

        with self.assertRaises(ValidationError):
            FailedAttempt(**(base | {"failure_category": "scammer"}))

    def test_recovery_step_validation(self):
        base = {"revision": 0, "action": "review", "reason": "address"}
        self.assertIsNone(RecoveryStep(**base).failure_category)

        for category in get_args(FailureCategory):
            step = RecoveryStep(**(base | {"failure_category": category}))
            self.assertEqual(step.failure_category, category)

        with self.assertRaises(ValidationError):
            RecoveryStep(**(base | {"failure_category": "invalid_category"}))

    def test_advance_persists_default_and_carries_forward_category(self):
        db = _FakeDB()
        operator = SimpleNamespace(tenant_id="tenant-a", actor="ops@example.test")
        assessment = {"outcome": None, "queue_status": "open", "storefront_conflict": False,
                      "decision": "SHIP", "needs_review": False}
        with (patch.object(merchant_couriers.service, "_assess_in_transaction", return_value=({}, assessment)),
              patch.object(merchant_couriers, "audit")):
            res1 = _advance(db, operator, "ord-1", RecoveryStep(
                revision=0, action="review", reason="carrier"), event_id="evt-carrier")
            self.assertEqual(res1, {"revision": 1, "action": "review"})
            latest1 = _latest(db, "tenant-a", "ord-1")
            self.assertEqual(latest1["failure_category"], "courier_no_attempt")
            self.assertNotEqual(latest1["failure_category"], "buyer_refused")

            res2 = _advance(db, operator, "ord-1", RecoveryStep(
                revision=1, action="approved", reason="carrier"))
            self.assertEqual(res2, {"revision": 2, "action": "approved"})
            self.assertEqual(_latest(db, "tenant-a", "ord-1")["failure_category"], "courier_no_attempt")

            res3 = _advance(db, operator, "ord-1", RecoveryStep(
                revision=2, action="closed", reason="carrier", failure_category="seller_cancelled"))
            self.assertEqual(res3, {"revision": 3, "action": "closed"})
            self.assertEqual(_latest(db, "tenant-a", "ord-1")["failure_category"], "seller_cancelled")

            res4 = _advance(db, operator, "ord-1", RecoveryStep(
                revision=3, action="review", reason="address"))
            self.assertEqual(res4, {"revision": 4, "action": "review"})
            self.assertEqual(_latest(db, "tenant-a", "ord-1")["failure_category"], "incorrect_address")

    def test_failed_attempt_idempotency_checks_category_conflict(self):
        db = _FakeDB(rows=[{
            "tenant_id": "tenant-a",
            "order_id": "ord-1",
            "revision": 1,
            "event_id": "evt-1",
            "reason": "carrier",
            "action": "review",
            "failure_category": "courier_no_attempt",
            "created_at": "2026-01-01T00:00:00Z",
        }])
        operator = SimpleNamespace(tenant_id="tenant-a", actor="machine")
        with patch.object(merchant_couriers, "write", return_value=_FakeCtx(db)):
            # Omitted failure_category remains idempotent
            same = merchant_couriers.failed_attempt(
                FailedAttempt(courier="tcs", tracking="CG12345", event_id="evt-1", reason="carrier"),
                operator=operator,
            )
            self.assertEqual(same, {"revision": 1, "action": "review"})

            # Matching explicit failure_category remains idempotent
            same_explicit = merchant_couriers.failed_attempt(
                FailedAttempt(courier="tcs", tracking="CG12345", event_id="evt-1",
                              reason="carrier", failure_category="courier_no_attempt"),
                operator=operator,
            )
            self.assertEqual(same_explicit, {"revision": 1, "action": "review"})

            # Conflicting explicit failure_category raises 409
            with self.assertRaises(HTTPException) as ctx:
                merchant_couriers.failed_attempt(
                    FailedAttempt(courier="tcs", tracking="CG12345", event_id="evt-1",
                                  reason="carrier", failure_category="buyer_refused"),
                    operator=operator,
                )
            self.assertEqual(ctx.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
