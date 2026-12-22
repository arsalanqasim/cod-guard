"""Reconciliation uses synthetic, in-memory fixtures only."""
import io
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import finance
from operators import Operator, write_operator


HEADER = ",".join(finance.HEADER) + "\n"
SOLD = "A,tcs,track1,delivered,2000.25,250,200,1000,5,control\n"
RETURN = "B,tcs,track2,returned,0,350,,0,5,assisted\n"
CANCEL = "C,,,cancelled,0,0,,0,2,assisted\n"


class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE orders(tenant_id,order_id,amount_pkr,data_source);
        CREATE TABLE merchant_shipments(tenant_id,order_id,courier,tracking);
        CREATE TABLE courier_outcome_evidence(tenant_id,order_id,courier,tracking_number,outcome,billed_fee_paisa);
        CREATE TABLE outcomes(tenant_id,order_id,outcome,revision);
        CREATE TABLE external_orders(tenant_id,order_id,channel,account,external_id);
        CREATE TABLE storefront_order_status(tenant_id,channel,account,external_id,status,conflict);
        INSERT INTO orders VALUES ('alpha','A',2000.25,'shopify'),('alpha','B',700,'woo'),
            ('alpha','C',500,'shopify'),('other','A',9000,'shopify');
        INSERT INTO merchant_shipments VALUES ('alpha','A','tcs','TRACK1'),('alpha','B','tcs','TRACK2');
        INSERT INTO courier_outcome_evidence VALUES ('alpha','A','tcs','TRACK1','delivered',25000),
            ('alpha','B','tcs','TRACK2','returned',NULL);
        INSERT INTO outcomes VALUES ('alpha','A','delivered',1),('alpha','B','returned',1);
        INSERT INTO external_orders VALUES ('alpha','C','shopify','s','c');
        INSERT INTO storefront_order_status VALUES ('alpha','shopify','s','c','closed_cancelled',0);
        """)

    def report(self, body, tenant="alpha", control=1, assisted=2):
        data = (HEADER + body).encode("utf-8-sig")
        rows = finance.parse_statement(data)
        return finance.reconcile(rows, finance._orders(self.db, tenant, rows), control, assisted)

    def test_paisa_totals_and_trial_includes_unshipped(self):
        report = self.report(SOLD + RETURN + CANCEL)
        self.assertEqual(report["matched"], 3)
        self.assertEqual(report["net"], 38825)
        self.assertEqual(report["failed_freight"], 35000)
        self.assertEqual(report["variances"][0]["difference"], 5000)
        self.assertEqual(report["carriers"]["tcs"]["shipments"], 2)
        self.assertEqual(report["per100"], {"control": 7452500, "assisted": -1785000, "difference": -9237500})
        self.assertIsNone(report["seller_savings_pkr"])

    def test_mismatch_missing_duplicate_and_cross_store(self):
        for raw in (SOLD + SOLD, SOLD.replace("track1", "track2"), SOLD.replace("2000.25", ""),
                    SOLD.replace("2000.25", "2000"), SOLD.replace("250,", "0,"), RETURN.replace("350", ""),
                    SOLD.replace("delivered", "pending"), CANCEL.replace("C,", "A,")):
            self.assertEqual(self.report(raw)["matched"], 0, raw)
        self.assertEqual(self.report(SOLD + RETURN + CANCEL, tenant="other")["matched"], 0)
        self.db.execute("INSERT INTO outcomes VALUES ('alpha','B','refused',2)")
        self.assertEqual(self.report(RETURN)["matched"], 0)
        self.assertEqual(self.report(RETURN.replace("returned", "refused"))["matched"], 0)

    def test_trial_requires_complete_arms(self):
        self.assertIsNone(self.report(SOLD + RETURN)["per100"])
        self.assertIsNone(self.report(SOLD + RETURN + CANCEL.replace("assisted", ""))["per100"])
        self.assertIsNone(self.report(SOLD + RETURN + CANCEL, control=2, assisted=1)["per100"])

    def test_reject_bad_uploads(self):
        for raw in ("", SOLD.replace("250,", "-5,"), SOLD.replace("250,", "NaN,"),
                    SOLD.replace("250,", "0.001,"), SOLD.replace("control", "test"), SOLD + ","):
            with self.assertRaises(HTTPException):
                self.report(raw)
        for raw in (b"unexpected", b"\x00" * 1048577, b"\xff"):
            with self.assertRaises(HTTPException):
                finance.parse_statement(raw)

    def test_api_restricts_access_to_owner(self):
        app = FastAPI()
        app.include_router(finance.router)
        with patch("merchant_integration_routes.database_url", return_value="synthetic"), \
                patch.object(finance, "connect", return_value=self.db) as connect, TestClient(app) as client:
            def submit():
                return client.post("/merchant/finance/reconcile", files={"file": ("orders.csv", io.BytesIO(
                    (HEADER + SOLD).encode()))})
            app.dependency_overrides[write_operator] = lambda: Operator("staff", "alpha", "ops")
            self.assertEqual(submit().status_code, 403)
            connect.assert_not_called()
            app.dependency_overrides[write_operator] = lambda: Operator("admin", "alpha", "owner")
            self.assertEqual(submit().json()["matched"], 1)
            connect.assert_called_once_with(finance.service.STATE_PATH, tenant_id="alpha")
