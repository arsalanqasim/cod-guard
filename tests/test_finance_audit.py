"""Unit tests for cost profiles, 90-day loss audit, and operational usage."""
import io
import json
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import finance_audit
from merchant_integration_routes import owner_read, owner_write, require_platform
from operators import Operator

HEADER = ",".join(finance_audit.LOSS_AUDIT_HEADER) + "\n"


class _FakeTenantDB:
    """Minimal SQLite adapter supporting the PostgreSQL UPSERT/RETURNING syntax used in tests."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, query: str, params=()):
        if "INSERT INTO merchant_cost_profiles" in query:
            (
                tenant_id,
                margin,
                pkg,
                out_f,
                ret_f,
                cod_bps,
                msg,
                call,
                staff,
                sub,
                rates_json,
            ) = params
            self.conn.execute(
                """INSERT INTO merchant_cost_profiles (
                    tenant_id, default_margin_pct, packaging_paisa, outbound_freight_paisa,
                    return_freight_paisa, cod_fee_bps, message_cost_paisa, call_cost_paisa,
                    staff_review_paisa, monthly_subscription_paisa, courier_rates_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-12-22T12:00:00+00:00')
                ON CONFLICT(tenant_id) DO UPDATE SET
                    default_margin_pct=excluded.default_margin_pct,
                    packaging_paisa=excluded.packaging_paisa,
                    outbound_freight_paisa=excluded.outbound_freight_paisa,
                    return_freight_paisa=excluded.return_freight_paisa,
                    cod_fee_bps=excluded.cod_fee_bps,
                    message_cost_paisa=excluded.message_cost_paisa,
                    call_cost_paisa=excluded.call_cost_paisa,
                    staff_review_paisa=excluded.staff_review_paisa,
                    monthly_subscription_paisa=excluded.monthly_subscription_paisa,
                    courier_rates_json=excluded.courier_rates_json,
                    updated_at='2026-12-22T12:00:00+00:00'""",
                (tenant_id, margin, pkg, out_f, ret_f, cod_bps, msg, call, staff, sub, rates_json),
            )
            return self.conn.execute(
                """SELECT default_margin_pct, packaging_paisa, outbound_freight_paisa, return_freight_paisa,
                    cod_fee_bps, message_cost_paisa, call_cost_paisa, staff_review_paisa,
                    monthly_subscription_paisa, courier_rates_json, updated_at
                FROM merchant_cost_profiles WHERE tenant_id = ?""",
                (tenant_id,),
            )
        return self.conn.execute(query, params)


class ParseAndComputeLossAuditTests(unittest.TestCase):
    def test_parses_flags_outcomes_and_bom(self):
        body = (
            "O1,2026-10-01,Lahore,Kurta,TCS,2500.50,delivered,250.00,no,yes\n"
            "O2,2026-10-02,Karachi,Shoes,Leopards,3000,returned,350.25,1,true\n"
            "O3,2026-10-03,Islamabad,Watch,tcs,1800,refused,300,FALSE,0\n"
            "O4,2026-10-04,Lahore,Kurta,TCS,1500,cancelled,0,,\n"
            "O5,2026-10-05,Multan,Bag,Trax,2200,pending,,,\n"
        )
        rows = finance_audit.parse_loss_audit((HEADER + body).encode("utf-8-sig"))
        self.assertEqual(len(rows), 5)
        self.assertIs(rows[0]["address_issue"], False)
        self.assertIs(rows[0]["confirmed_before_ship"], True)
        self.assertEqual(rows[0]["amount_paisa"], 250050)
        self.assertEqual(rows[1]["billed_freight_paisa"], 35025)
        self.assertIs(rows[3]["address_issue"], None)
        self.assertIs(rows[3]["confirmed_before_ship"], None)

        report = finance_audit.compute_loss_audit(rows)
        obs = report["observed"]
        self.assertEqual(obs["total_orders"], 5)
        self.assertEqual(obs["delivered"], 1)
        self.assertEqual(obs["returned"], 1)
        self.assertEqual(obs["refused"], 1)
        self.assertEqual(obs["cancelled"], 1)
        self.assertEqual(obs["pending"], 1)
        self.assertEqual(obs["settled_shipments"], 3)
        self.assertEqual(obs["return_rate_pct"], 66.67)
        self.assertEqual(obs["total_failed_freight_paisa"], 65025)
        self.assertEqual(obs["confirmed_but_returned"], 1)
        self.assertEqual(obs["address_related_failures"], 1)
        self.assertEqual(obs["exceptions"], [])

        opp = report["estimated_opportunity"]
        self.assertEqual(opp["prevention_10pct_paisa"], 6503)
        self.assertEqual(opp["prevention_15pct_paisa"], 9754)
        self.assertEqual(opp["prevention_20pct_paisa"], 13005)
        self.assertIn("gross freight opportunity", opp["note"])
        self.assertIsNone(report["measured_improvement"])

        couriers = {c["courier"]: c for c in obs["courier_breakdown"]}
        self.assertEqual(couriers["tcs"], {"courier": "tcs", "shipments": 2, "delivered": 1, "failed": 1, "failed_freight_paisa": 30000})
        self.assertEqual(couriers["leopards"], {"courier": "leopards", "shipments": 1, "delivered": 0, "failed": 1, "failed_freight_paisa": 35025})

    def test_duplicates_and_invalid_rows_land_in_exceptions(self):
        body = (
            "DUP,2026-10-01,Lahore,Item,tcs,1000,returned,300,0,0\n"
            "DUP,2026-10-02,Lahore,Item,tcs,1000,delivered,200,0,0\n"
            "BAD1,2026-10-03,Lahore,Item,tcs,1000,lost,200,0,0\n"
            "BAD2,2026-10-04,Lahore,Item,tcs,-5,delivered,200,0,0\n"
            "BAD3,2026-10-05,Lahore,Item,tcs,1000,delivered,200,maybe,0\n"
            ",2026-10-06,Lahore,Item,tcs,1000,delivered,200,0,0\n"
            "GOOD,2026-10-07,Lahore,Item,tcs,1000,delivered,200,0,0\n"
        )
        rows = finance_audit.parse_loss_audit((HEADER + body).encode("utf-8"))
        report = finance_audit.compute_loss_audit(rows)
        obs = report["observed"]
        self.assertEqual(obs["total_orders"], 1)
        self.assertEqual(obs["delivered"], 1)
        self.assertEqual(obs["total_failed_freight_paisa"], 0)
        self.assertEqual(len(obs["exceptions"]), 6)
        reasons = [e["reason"] for e in obs["exceptions"]]
        self.assertEqual(reasons.count("Duplicate order ID."), 2)
        self.assertIsNone(report["measured_improvement"])

    def test_top_10_city_and_product_limits_and_zero_settled_rate(self):
        lines = []
        for idx in range(12):
            lines.append(f"O{idx},2026-10-01,City{idx},Prod{idx},tcs,1000,returned,{100 + idx * 10},0,0\n")
        rows = finance_audit.parse_loss_audit((HEADER + "".join(lines)).encode("utf-8"))
        obs = finance_audit.compute_loss_audit(rows)["observed"]
        self.assertEqual(len(obs["top_loss_cities"]), 10)
        self.assertEqual(len(obs["top_loss_products"]), 10)
        self.assertEqual(obs["top_loss_cities"][0]["city"], "City11")
        self.assertEqual(obs["top_loss_cities"][0]["failed_freight_paisa"], 21000)
        self.assertEqual(obs["top_loss_cities"][9]["city"], "City2")

        only_cancelled = finance_audit.parse_loss_audit(
            (HEADER + "C1,2026-10-01,Lahore,Item,tcs,1000,cancelled,0,0,0\n").encode("utf-8")
        )
        cancelled_report = finance_audit.compute_loss_audit(only_cancelled)
        self.assertIsNone(cancelled_report["observed"]["return_rate_pct"])
        self.assertIsNone(cancelled_report["measured_improvement"])

    def test_file_level_limits_and_malformed_uploads(self):
        with self.assertRaises(HTTPException) as ctx:
            finance_audit.parse_loss_audit(b"a" * (finance_audit.LOSS_AUDIT_MAX_BYTES + 1))
        self.assertEqual(ctx.exception.status_code, 413)

        for bad in (
            b"wrong,header\n1,2\n",
            HEADER.encode("utf-8"),
            b"\xff\xfe",
        ):
            with self.assertRaises(HTTPException) as ctx:
                finance_audit.parse_loss_audit(bad)
            self.assertEqual(ctx.exception.status_code, 422)

        too_many = HEADER + "".join(
            f"O{i},2026-10-01,Lahore,Item,tcs,1000,delivered,200,0,0\n"
            for i in range(finance_audit.LOSS_AUDIT_MAX_ROWS + 1)
        )
        with self.assertRaises(HTTPException) as ctx:
            finance_audit.parse_loss_audit(too_many.encode("utf-8"))
        self.assertEqual(ctx.exception.status_code, 422)


class CostProfileAndUsageHelperTests(unittest.TestCase):
    def test_cost_profile_defaults_and_bounds(self):
        profile = finance_audit.CostProfile()
        self.assertEqual(profile.default_margin_pct, 35.0)
        self.assertEqual(profile.cod_fee_bps, 200)
        self.assertEqual(profile.monthly_subscription_paisa, 300000)

        custom = finance_audit.CostProfile(
            default_margin_pct=95.0,
            packaging_paisa=0,
            outbound_freight_paisa=50_000_000,
            cod_fee_bps=1500,
            courier_rates={"  TCS ": {"outbound_paisa": 24000, "return_paisa": 12000}},
        )
        self.assertIn("tcs", custom.courier_rates)
        self.assertEqual(custom.courier_rates["tcs"].outbound_paisa, 24000)

        for bad in (
            {"default_margin_pct": -0.1},
            {"default_margin_pct": 95.1},
            {"default_margin_pct": float("nan")},
            {"packaging_paisa": -1},
            {"outbound_freight_paisa": 50_000_001},
            {"cod_fee_bps": 1501},
            {"message_cost_paisa": True},
            {"unknown_field": 1},
            {"courier_rates": {"tcs": {"outbound_paisa": -1, "return_paisa": 100}}},
            {"courier_rates": {"bad/name!": {"outbound_paisa": 100, "return_paisa": 100}}},
        ):
            with self.assertRaises(ValidationError, msg=str(bad)):
                finance_audit.CostProfile(**bad)

    def test_usage_and_tier_helpers(self):
        usage = finance_audit.estimate_direct_usage(12, 3, 500, 1500)
        self.assertEqual(usage, {"messages_paisa": 6000, "voice_paisa": 4500, "total_paisa": 10500})

        tiers = finance_audit.build_tier_summary(300000)
        self.assertTrue(tiers["illustrative"])
        self.assertEqual(tiers["configured_monthly_subscription_paisa"], 300000)
        by_name = {p["name"]: p for p in tiers["plans"]}
        self.assertEqual(by_name["Starter"]["monthly_fee_paisa"], 150000)
        self.assertEqual(by_name["Growth"]["monthly_fee_paisa"], 300000)
        self.assertEqual(by_name["Professional"]["monthly_fee_paisa"], 800000)
        self.assertTrue(all(p["illustrative"] for p in tiers["plans"]))


class FinanceAuditRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE merchant_cost_profiles (
            tenant_id TEXT PRIMARY KEY,
            default_margin_pct REAL NOT NULL,
            packaging_paisa INTEGER NOT NULL,
            outbound_freight_paisa INTEGER NOT NULL,
            return_freight_paisa INTEGER NOT NULL,
            cod_fee_bps INTEGER NOT NULL,
            message_cost_paisa INTEGER NOT NULL,
            call_cost_paisa INTEGER NOT NULL,
            staff_review_paisa INTEGER NOT NULL,
            monthly_subscription_paisa INTEGER NOT NULL,
            courier_rates_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE audit_events (tenant_id, actor, action, order_id, at, reference);
        CREATE TABLE orders (tenant_id, order_id);
        CREATE TABLE merchant_verification_attempts (tenant_id, id);
        CREATE TABLE merchant_voice_jobs (tenant_id, id);
        CREATE TABLE buyer_links (tenant_id, order_id);
        CREATE TABLE buyer_cases (tenant_id, id);
        CREATE TABLE integration_jobs (tenant_id, id, status);
        INSERT INTO orders VALUES ('alpha','O1'),('alpha','O2'),('beta','O9');
        INSERT INTO merchant_verification_attempts VALUES ('alpha','V1'),('alpha','V2'),('alpha','V3');
        INSERT INTO merchant_voice_jobs VALUES ('alpha','J1');
        INSERT INTO buyer_links VALUES ('alpha','O1');
        INSERT INTO buyer_cases VALUES ('alpha','C1'),('alpha','C2');
        INSERT INTO integration_jobs VALUES ('alpha','I1','queued'),('alpha','I2','done'),('alpha','I3','done'),('alpha','I4','failed');
        """)

        @contextmanager
        def fake_conn(_tenant_id, *, writable=False):
            yield _FakeTenantDB(self.db)

        self.app = FastAPI()
        self.app.include_router(finance_audit.router)
        self.app.dependency_overrides[require_platform] = lambda: None
        self.app.dependency_overrides[owner_read] = lambda: Operator("admin", "alpha", "owner")
        self.app.dependency_overrides[owner_write] = lambda: Operator("admin", "alpha", "owner")
        self.patcher = patch.object(finance_audit, "tenant_connection", side_effect=fake_conn)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.client = TestClient(self.app)

    def test_cost_profile_get_put_and_audit(self):
        res = self.client.get("/merchant/finance/costs")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "no-store")
        self.assertFalse(res.json()["configured"])
        self.assertEqual(res.json()["packaging_paisa"], 5000)

        payload = {
            "default_margin_pct": 40.5,
            "packaging_paisa": 6000,
            "outbound_freight_paisa": 26000,
            "return_freight_paisa": 12000,
            "cod_fee_bps": 250,
            "message_cost_paisa": 700,
            "call_cost_paisa": 1800,
            "staff_review_paisa": 3000,
            "monthly_subscription_paisa": 300000,
            "courier_rates": {"TCS": {"outbound_paisa": 24000, "return_paisa": 11000}},
        }
        put = self.client.put("/merchant/finance/costs", json=payload)
        self.assertEqual(put.status_code, 200)
        self.assertEqual(put.headers.get("cache-control"), "no-store")
        data = put.json()
        self.assertTrue(data["configured"])
        self.assertEqual(data["courier_rates"], {"tcs": {"outbound_paisa": 24000, "return_paisa": 11000}})

        ev = self.db.execute("SELECT tenant_id, actor, action FROM audit_events").fetchone()
        self.assertEqual(tuple(ev), ("alpha", "admin", "cost_profile_updated"))

        raw = self.db.execute("SELECT courier_rates_json FROM merchant_cost_profiles WHERE tenant_id='alpha'").fetchone()[0]
        self.assertEqual(json.loads(raw), {"tcs": {"outbound_paisa": 24000, "return_paisa": 11000}})

    def test_loss_audit_and_ops_usage_routes(self):
        csv_bytes = (HEADER + "A1,2026-10-01,Lahore,Kurta,tcs,2000,returned,300,1,0\n").encode("utf-8")
        res = self.client.post("/merchant/finance/loss-audit", files={"file": ("audit.csv", io.BytesIO(csv_bytes))})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "no-store")
        body = res.json()
        self.assertEqual(body["observed"]["total_failed_freight_paisa"], 30000)
        self.assertIsNone(body["measured_improvement"])

        usage = self.client.get("/merchant/ops/usage")
        self.assertEqual(usage.status_code, 200)
        self.assertEqual(usage.headers.get("cache-control"), "no-store")
        u = usage.json()
        self.assertEqual(u["counts"], {
            "orders": 2,
            "verification_attempts": 3,
            "voice_jobs": 1,
            "buyer_links": 1,
            "buyer_cases": 2,
        })
        self.assertEqual(u["integration_jobs"], {"queued": 1, "running": 0, "done": 2, "failed": 1})
        self.assertEqual(u["estimated_direct_usage_paisa"], 3 * 500 + 1 * 1500)
        self.assertEqual(u["evidence_basis"], "heuristic_prior")
