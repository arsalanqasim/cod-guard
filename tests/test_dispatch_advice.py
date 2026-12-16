import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import dispatch_advice
import main
import operators
import service
import whatsapp_cloud
from buyer_intent import interpret
from next_action import Policy, recommend
from risk_engine import assess
from address_quality import classify_address
from records import connect, insert_order, now, write


class DispatchAdviceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "state.json"
        self.enterContext(patch.object(service, "STATE_PATH", self.path))
        self.enterContext(patch.object(operators, "_write_windows", {}))
        operators_config = {tenant: {"tenant_id": tenant, "key": f"dispatch-test-operator-{tenant}"}
                            for tenant in ("alpha", "beta")}
        dispatch_config = {"alpha": {"prepaid": {"discount_pct": 7, "payment_method": "Easypaisa"},
                                     "courier_choice": True, "address_quality": True}}
        self.enterContext(patch.dict(os.environ, {"COD_GUARD_OPERATORS": json.dumps(operators_config),
                                                 "COD_GUARD_DISPATCH_EXPERIMENTS": json.dumps(dispatch_config),
                                                 "COD_GUARD_WHATSAPP": "{}"}))
        self.clients = {tenant: self.enterContext(TestClient(main.app, headers={
            "Authorization": f"Bearer {operator['key']}"})) for tenant, operator in operators_config.items()}
        self.alpha, self.beta = self.clients["alpha"], self.clients["beta"]
        order_csv = ("order_id,customer_name,product,phone,city,address\n"
                     'ORD-1,Example,Scarf,03000000001,Lahore,"Near Sample Mosque, Lahore"\n')
        for client in self.clients.values():
            response = client.post("/orders/import", headers={"Idempotency-Key": "dispatch-fixture"},
                                   files={"file": ("orders.csv", order_csv, "text/csv")})
            self.assertEqual(response.json()["imported"], 1)

    def test_address_clarification_is_distinct_from_risk_and_drafted_once(self):
        path = "/orders/ORD-1"
        before = self.alpha.get(path).json()
        self.assertEqual(before["address_quality"]["status"], "flagged")
        self.assertEqual(before["decision"], "VERIFY_FIRST")
        first = self.alpha.post(path + "/verification/preview").json()
        second = self.alpha.post("/integrations/whatsapp" + path + "/send").json()
        self.assertFalse(first["sent"])
        self.assertFalse(second["sent"])
        self.assertTrue(first["address_clarification"]["created"])
        self.assertFalse(second["shadow"]["address_clarification"]["created"])
        self.assertEqual(second["preview"].count(first["address_clarification"]["text"]), 1)
        self.assertNotIn("Near Sample Mosque", json.dumps(before))
        after = self.alpha.get(path).json()
        for key in ("decision_revision", "decision", "zone", "rule_score", "needs_review"):
            self.assertEqual(after[key], before[key])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM address_clarifications").fetchone()[0], 1)

    def test_prepaid_offer_tracks_a_monotone_operator_reported_funnel(self):
        path = "/orders/ORD-1"
        listing = self.alpha.get("/orders").json()[0]
        self.assertIn("Easypaisa for 7% off", listing["prepaid_offer"]["text"])
        self.assertIsNone(listing["prepaid_outcome"])
        endpoint = path + "/prepaid/outcome"
        self.assertEqual(self.alpha.post(endpoint, json={"stage": "paid"}).status_code, 409)
        for stage in ("sent", "accepted", "paid"):
            saved = self.alpha.post(endpoint, json={"stage": stage})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertIsNotNone(saved.json()[f"{stage}_at"])
            self.assertEqual(self.alpha.post(endpoint, json={"stage": stage}).json(), saved.json())
        self.assertEqual(self.alpha.get(path).json()["decision"], "VERIFY_FIRST")
        self.assertEqual(self.beta.post(endpoint, json={"stage": "sent"}).status_code, 409)
        self.assertNotIn("prepaid_outcome", self.beta.get(path).json())

    def test_courier_uses_tenant_city_history_and_excludes_tiny_cohorts(self):
        history = (("leopards", "Lahore", 8, 1), ("tcs", "لاہور", 8, 4), ("postex", "Lahore", 1, 0))
        with write(self.path) as db:
            for courier, city, count, returned in history:
                for i in range(count):
                    order = {"order_id": f"{courier}-{i}", "city": city, "customer_name": "Example",
                             "product": "Scarf", "phone": "", "data_source": "SHADOW"}
                    insert_order(db, "alpha", order)
                    db.execute("INSERT INTO courier_outcome_evidence VALUES (?,?,?,?,?,?,?,?)",
                               ("alpha", order["order_id"], courier, f"TEST-{i}",
                                "returned" if i < returned else "delivered", "fixture", now(), None))
        self.alpha.post("/orders/ORD-1/verify", json={"text": "Yes"})
        detail = self.alpha.get("/orders/ORD-1").json()
        self.assertEqual(detail["decision"], "SHIP")
        recommendation = detail["courier_recommendation"]
        self.assertEqual(recommendation["courier"], "leopards")
        evidence = recommendation["evidence"]
        self.assertEqual([(row["courier"], row["n"], row["returned"]) for row in evidence],
                         [("leopards", 8, 1), ("tcs", 8, 4)])
        self.assertGreater(evidence[0]["return_rate"], evidence[0]["raw_return_rate"])
        self.assertNotIn("courier_recommendation", self.beta.get("/orders/ORD-1").json())
        with connect(self.path) as db:
            self.assertEqual(dispatch_advice.courier_history(db, "beta"), [])

    def test_address_rules_distinguish_missing_data_and_city_details(self):
        self.assertIsNone(classify_address(None, "Multan"))
        self.assertEqual(classify_address("House 30, Lahore Road, Cantt, Multan", "Multan"), [])
        self.assertEqual(classify_address("مکان ۱۲، گلی ۳، گلبرگ، لاہور", "Lahore"), [])
        self.assertEqual(classify_address("Street 22, Model Town, Lahroe", "Lahore"), ["city_misspelling"])
        self.assertEqual(classify_address("House 13, Street 2, Lahore", "Karachi"), ["city_mismatch"])

    def test_shopify_checks_and_actions_use_available_evidence(self):
        at = datetime.now(timezone.utc)
        base = {"data_source": "SHOPIFY", "phone": "03000000002", "items_count": 1, "amount_pkr": 999}
        state = {"queue_status": "open", "decision": "VERIFY_FIRST", "zone": "AMBER"}
        address_cases = [
            ("", "Lahore", "collect_street_address", 20),
            ("House 22, Model Town", "", "resolve_delivery_city", 10),
            ("test address", "Lahore", "replace_placeholder_address", 20),
            ("Lahore", "Lahore", "collect_street_address", 15),
        ]
        for address, city, expected, points in address_cases:
            with self.subTest(address=address):
                issues = classify_address(address, city)
                risk = assess(base | {"address_issues": issues})
                self.assertEqual((risk["risk_score"], risk["signal_count"]), (points, 1))
                self.assertEqual(recommend(base, state, issues, {}, Policy(), at=at)["action"], expected)
        for total, points in ((0, 15), (16000, 10), (22000, 10)):
            self.assertEqual(assess(base | {"amount_pkr": total})["risk_score"], points)
        self.assertEqual(assess({"data_source": "SHOPIFY", "items_count": 1})["risk_score"], 0)
        self.assertEqual(recommend(base | {"amount_pkr": 0}, state, [], {}, Policy(), at=at)["action"],
                         "verify_cod_total")
        confirmed = state | {"decision": "SHIP", "intent": "CONFIRM"}
        self.assertEqual(recommend(base | {"amount_pkr": 16000}, confirmed, [], {}, Policy(), at=at)["action"],
                         "check_high_unit_value")
        for reply, expected in (("When will it arrive tomorrow?", "check_delivery_window"),
                                ("Can you give me a discount?", "review_commercial_request")):
            scenario = state | {"buyer_scenario": interpret(reply), "needs_review": True}
            self.assertEqual(recommend(base, scenario, [], {}, Policy(), at=at)["action"], expected)
        for contact, expected in (({"opted_in": False}, "respect_whatsapp_opt_out"),
                                  ({"presentation": True, "status": "rejected"}, "investigate_send_failure")):
            self.assertEqual(recommend(base, state, [], contact, Policy(), at=at)["action"], expected)

    def test_reviewed_address_changes_the_advice_without_rewriting_the_reply(self):
        self.enterContext(patch.dict(os.environ, COD_GUARD_DISPATCH_EXPERIMENTS='{"alpha":{"next_action":{}}}'))
        path = "/orders/ORD-1"
        self.assertEqual(self.alpha.post(path + "/verify", json={"text": "Yes confirm"}).status_code, 200)
        before = self.alpha.get(path).json()
        self.assertEqual(before["next_action"]["action"], "fix_address")
        self.assertEqual(before["decision"], "SHIP")
        body = {"address": "House 12, Street 4, Sample Block, Lahore", "saved_at_source": True}
        endpoint = path + "/dispatch-address"
        self.assertEqual(self.beta.put(endpoint, json=body).status_code, 409)
        self.assertEqual(self.alpha.put(endpoint, json={**body, "saved_at_source": False}).status_code, 422)
        self.assertEqual(self.alpha.put(endpoint, json={**body, "address": "Near Sample Mosque"}).status_code, 409)
        first = self.alpha.put(endpoint, json=body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["next_action"]["action"], "dispatch")
        self.assertEqual(self.alpha.put(endpoint, json=body).json(), first.json())
        detail = self.alpha.get(path).json()
        self.assertEqual(detail["decision_revision"], before["decision_revision"])
        self.assertEqual(self.alpha.get("/orders").json()[0]["next_action"], detail["next_action"])
        self.assertNotIn("Sample Block", json.dumps(detail))
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM audit_events WHERE action='dispatch_address_reviewed'").fetchone()[0], 1)
        self.alpha.post(path + "/verify", json={"text": "No, cancel"})
        self.assertEqual(self.alpha.get(path).json()["next_action"]["action"], "stop")
        self.assertEqual(self.alpha.put(endpoint, json=body).status_code, 409)

    def test_cloud_contact_and_confirmed_custom_order_have_distinct_actions(self):
        config = {"alpha": {"next_action": {"advance": {"delivery_fee_pkr": 301, "percent": 50,
                                                        "made_to_order_products": ["Custom jacket"]}}}}
        account = {"waba_id": "1", "phone_number_id": "2", "template_id": "3", "token": "fixture-token-not-real",
                   "app_secret": "fixture-secret-not-real", "verify_token": "fixture-verify-not-real",
                   "signing_key": "fixture-signing-key-not-real-12345", "business_verified": True}
        self.enterContext(patch.dict(os.environ, COD_GUARD_DISPATCH_EXPERIMENTS=json.dumps(config),
                                     COD_GUARD_WHATSAPP=json.dumps({"alpha": account})))
        path = "/orders/ORD-2"
        address = "House 12, Street 4, Sample Block, Lahore"
        with write(self.path) as db:
            insert_order(db, "alpha", {"order_id": "ORD-2", "city": "Lahore", "customer_name": "Example",
                                       "product": "Custom jacket", "phone": "03000000002", "amount_pkr": 4500,
                                       "data_source": "SHADOW", "address_issues": classify_address(address, "Lahore")})
        self.assertEqual(self.alpha.get(path).json()["next_action"]["action"], "confirm_whatsapp")
        self.assertEqual(self.alpha.post("/integrations/whatsapp" + path + "/consent",
                                         json={"opted_in": True, "evidence_reference": "fixture-1"}).status_code, 200)
        recipient = whatsapp_cloud._recipient(whatsapp_cloud.accounts()["alpha"], "923000000002")
        at = datetime.now(timezone.utc)
        with write(self.path) as db:
            db.execute("""INSERT INTO whatsapp_verifications
                (tenant_id, order_id, attempt_id, recipient, started_at, expires, status)
                VALUES ('alpha', 'ORD-2', 'fixture-attempt', ?, ?, ?, 'accepted')""",
                       (recipient, (at - timedelta(minutes=90)).isoformat(), int(at.timestamp()) + 600))
        self.assertEqual(self.alpha.get(path).json()["next_action"]["action"], "wait_for_reply")
        with write(self.path) as db:
            db.execute("UPDATE whatsapp_verifications SET status='delivered' WHERE tenant_id='alpha'")
        self.assertEqual(self.alpha.get(path).json()["next_action"]["action"], "call_buyer")
        self.alpha.post(path + "/verify", json={"text": "Yes confirm"})
        advice = self.alpha.get(path).json()["next_action"]
        self.assertEqual(advice["action"], "offer_advance")
        self.assertEqual(advice["advance"], {"amount_pkr": "150.50", "remaining_cod_pkr": "4349.50",
                                             "order_total_pkr": "4500.00"})


if __name__ == "__main__":
    unittest.main()
