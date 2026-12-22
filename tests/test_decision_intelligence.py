import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import address_quality
from address_quality import parse_pakistan_address
from courier_intelligence import summarize_couriers, wilson_interval
from decision_intelligence import default_cost_profile, recommend_actions
from storefront_features import cohort_diagnostics


class _FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeDB:
    def __init__(self, encrypted, query_rows=None, placed_at=None):
        self.encrypted = encrypted
        self._query_rows = query_rows or []
        self._placed_at = placed_at
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append((sql, params))
        if "SELECT placed_at FROM merchant_feature_history" in sql:
            return _FakeResult([{"placed_at": self._placed_at}] if self._placed_at else [])
        return _FakeResult(self._query_rows)


class AddressParserTests(unittest.TestCase):
    def test_existing_exports_preserved(self):
        for name in ("CITIES", "CITY_BY_ALIAS", "ID_WORD", "NUMBER_AND_STREET",
                     "LANDMARK", "REASONS", "CLARIFICATION", "normalized",
                     "city_key", "classify_address"):
            self.assertTrue(hasattr(address_quality, name), f"Missing export {name}")
        self.assertEqual(address_quality.classify_address(None, "Lahore"), None)
        self.assertEqual(address_quality.city_key("لاہور"), "lahore")

    def test_complete_english_address(self):
        parsed = parse_pakistan_address("House 12, Street 4, Block B, DHA Phase 6, Lahore", "Lahore")
        self.assertEqual(parsed["city"], "lahore")
        self.assertEqual(parsed["area"], "DHA")
        self.assertEqual(parsed["phase"], "Phase 6")
        self.assertEqual(parsed["block"], "Block B")
        self.assertEqual(parsed["house"], "12")
        self.assertEqual(parsed["street"], "4")
        self.assertIsNone(parsed["flat"])
        self.assertFalse(parsed["has_map_pin"])
        self.assertEqual(parsed["completeness"], "complete")
        self.assertEqual(parsed["missing_fields"], [])
        self.assertEqual(parsed["recommended_action"], "none")

    def test_roman_urdu_and_urdu_script(self):
        roman = parse_pakistan_address(
            "Makan 12, gali 4, Gulshan-e-Iqbal block 13-D, qareeb al-noor masjid, Karachi"
        )
        self.assertEqual(roman["city"], "karachi")
        self.assertEqual(roman["area"], "Gulshan-e-Iqbal")
        self.assertEqual(roman["block"], "Block 13-D")
        self.assertEqual(roman["house"], "12")
        self.assertEqual(roman["street"], "4")
        self.assertIn("masjid", roman["landmark"])
        self.assertEqual(roman["completeness"], "complete")

        urdu = parse_pakistan_address("مکان نمبر 5، گلی 3، جوہر ٹاؤن، مسجد کے پاس، لاہور")
        self.assertEqual(urdu["city"], "lahore")
        self.assertEqual(urdu["area"], "Johar Town")
        self.assertEqual(urdu["house"], "5")
        self.assertEqual(urdu["street"], "3")
        self.assertIsNotNone(urdu["landmark"])
        self.assertEqual(urdu["completeness"], "complete")

    def test_islamabad_sectors_and_common_areas(self):
        isb = parse_pakistan_address("House 18, Street 22, G-11/3, Islamabad", "Islamabad")
        self.assertEqual(isb["city"], "islamabad")
        self.assertEqual(isb["sector"], "G-11/3")
        self.assertEqual(isb["area"], "G-11")
        self.assertEqual(isb["completeness"], "complete")

        for text, expected_area in (
            ("Flat 3, Bahria Town Phase 4, Rawalpindi", "Bahria Town"),
            ("House 7, Model Town, Lahore", "Model Town"),
            ("Flat 2B, Clifton Block 5, Karachi", "Clifton"),
            ("Shop 4, Saddar, Rawalpindi", "Saddar"),
            ("House 9, PECHS Block 2, Karachi", "PECHS"),
            ("House 1, North Nazimabad Block H, Karachi", "North Nazimabad"),
            ("House 10, Satellite Town, Rawalpindi", "Satellite Town"),
            ("House 4, PWD, Islamabad", "PWD"),
            ("House 6, Scheme 33, Karachi", "Scheme 33"),
            ("House 8, Gulberg III, Lahore", "Gulberg"),
            ("House 2, Garden Town, Lahore", "Garden Town"),
            ("House 5, Wapda Town, Lahore", "Wapda Town"),
            ("House 11, Cantt, Lahore", "Cantt"),
            ("House 14, Defence Phase 2, Karachi", "DHA"),
            ("House 3, F-6/2, Islamabad", "F-6"),
            ("House 3, I-10/4, Islamabad", "I-10"),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_pakistan_address(text)["area"], expected_area)

    def test_map_pin_detection(self):
        for url in (
            "https://maps.app.goo.gl/abc123",
            "https://goo.gl/maps/xyz789",
            "https://www.google.com/maps?q=24.8607,67.0011",
        ):
            with self.subTest(url=url):
                parsed = parse_pakistan_address(f"House 4, Block C, Gulberg, Lahore {url}", "Lahore")
                self.assertTrue(parsed["has_map_pin"])
                self.assertEqual(parsed["completeness"], "complete")

    def test_incomplete_and_city_mismatch(self):
        empty = parse_pakistan_address("", "")
        self.assertEqual(empty["completeness"], "incomplete")
        self.assertEqual(empty["recommended_action"], "request_city_and_address")

        missing = parse_pakistan_address(None, "Karachi")
        self.assertEqual(missing["completeness"], "incomplete")
        self.assertEqual(missing["city"], "karachi")

        landmark_only = parse_pakistan_address("Near Jamia Masjid", "Lahore")
        self.assertEqual(landmark_only["completeness"], "incomplete")
        self.assertIn("landmark_only", landmark_only["issues"])
        self.assertEqual(landmark_only["recommended_action"], "request_house_number")

        mismatch = parse_pakistan_address("House 12, Street 4, DHA Phase 5, Karachi", "Lahore")
        self.assertIn("city_mismatch", mismatch["issues"])
        self.assertEqual(mismatch["recommended_action"], "confirm_city")
        self.assertNotEqual(mismatch["completeness"], "complete")


class DecisionIntelligenceTests(unittest.TestCase):
    def test_default_cost_profile_matches_schema_v5(self):
        self.assertEqual(default_cost_profile(), {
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
        })

    def test_evidence_basis_and_heuristic_bounds(self):
        low = recommend_actions({"order_id": "O-1", "amount_pkr": 3000}, {"rule_score": 0, "ml_probability": None})
        self.assertEqual(low["evidence_basis"], "heuristic_prior")
        self.assertEqual(low["failure_probability"], 0.08)

        high = recommend_actions({"order_id": "O-2", "amount_pkr": 3000}, {"rule_score": 100, "ml_probability": None})
        self.assertEqual(high["evidence_basis"], "heuristic_prior")
        self.assertEqual(high["failure_probability"], 0.75)

        learned = recommend_actions({"order_id": "O-3", "amount_pkr": 3000}, {"rule_score": 0, "ml_probability": 0.42})
        self.assertEqual(learned["evidence_basis"], "learned_model")
        self.assertEqual(learned["failure_probability"], 0.42)

    def test_selective_routing_recommendations(self):
        complete_addr = parse_pakistan_address("House 12, Street 4, DHA Phase 6, Lahore", "Lahore")
        low = recommend_actions(
            {"order_id": "LOW", "amount_pkr": 3000},
            {"rule_score": 0, "ml_probability": None},
            address_detail=complete_addr,
        )
        self.assertEqual(low["recommended_action"], "ship_now")

        bad_addr = parse_pakistan_address("Near mosque", "Lahore")
        clarify = recommend_actions(
            {"order_id": "BAD", "amount_pkr": 3000},
            {"rule_score": 20, "ml_probability": None},
            address_detail=bad_addr,
        )
        self.assertEqual(clarify["recommended_action"], "address_clarify")

        medium = recommend_actions(
            {"order_id": "MED", "amount_pkr": 3000},
            {"rule_score": 0, "ml_probability": 0.30},
            address_detail=complete_addr,
        )
        self.assertEqual(medium["recommended_action"], "whatsapp_verify")

        high = recommend_actions(
            {"order_id": "HIGH", "amount_pkr": 3000},
            {"rule_score": 0, "ml_probability": 0.65},
            address_detail=complete_addr,
        )
        self.assertIn(high["recommended_action"], ("request_advance", "urdu_call"))

    def test_missing_amount_and_integer_paisa_schema(self):
        advice = recommend_actions(
            {"order_id": "NO-AMT"},
            {"rule_score": 15, "ml_probability": None},
            cohort={"city_sample": 12, "product_sample": 4, "order_value_sample": 20},
        )
        self.assertEqual(advice["order_id"], "NO-AMT")
        self.assertEqual(advice["sample_size"], 12)
        expected_actions = {"ship_now", "whatsapp_verify", "address_clarify",
                            "urdu_call", "request_advance", "human_review"}
        self.assertEqual({a["action"] for a in advice["actions"]}, expected_actions)
        for item in advice["actions"]:
            self.assertIsInstance(item["expected_contribution_paisa"], int)
            self.assertIsInstance(item["intervention_cost_paisa"], int)
            self.assertTrue(item["label"])
            self.assertTrue(item["note"])


class CourierIntelligenceTests(unittest.TestCase):
    def test_wilson_interval_bounds_and_width(self):
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))
        low0, high0 = wilson_interval(0, 10)
        self.assertEqual(low0, 0.0)
        self.assertGreater(high0, 0.2)

        low1, high1 = wilson_interval(10, 10)
        self.assertLess(low1, 0.8)
        self.assertEqual(high1, 1.0)

        small_low, small_high = wilson_interval(5, 10)
        large_low, large_high = wilson_interval(50, 100)
        self.assertLess(large_high - large_low, small_high - small_low)

    def test_summarize_couriers_grouping_sorting_and_filter(self):
        rows = []
        # 20 delivered for tcs in Lahore (with Urdu alias mixed in)
        for i in range(20):
            rows.append({
                "city": "لاہور" if i % 2 else "Lahore",
                "courier": "TCS",
                "outcome": "delivered" if i < 18 else "returned",
                "billed_fee_paisa": 22000,
                "amount_pkr": 3000,
            })
        # 5 shipments for leopards in Lahore (low sample, cheaper freight? no, worse rate)
        for i in range(5):
            rows.append({
                "city": "lahore",
                "courier": "leopards",
                "outcome": "delivered" if i < 2 else "refused",
                "billed_fee_paisa": 24000,
                "amount_pkr": 3000,
            })
        # 2 Karachi rows without freight to check delivery_rate fallback sorting
        rows.extend([
            {"city": "Karachi", "courier": "postex", "outcome": "delivered", "billed_fee_paisa": None, "amount_pkr": 2000},
            {"city": "Karachi", "courier": "trax", "outcome": "returned", "billed_fee_paisa": None, "amount_pkr": 2000},
        ])

        summary = summarize_couriers(rows)
        self.assertEqual(len(summary), 4)
        # Sorted by city: karachi then lahore
        self.assertEqual([r["city"] for r in summary], ["karachi", "karachi", "lahore", "lahore"])
        # Karachi has no freight -> sorted by delivery_rate desc
        self.assertEqual(summary[0]["courier"], "postex")
        self.assertIsNone(summary[0]["avg_billed_freight_paisa"])
        self.assertIsNone(summary[0]["expected_contribution_paisa"])
        self.assertTrue(summary[0]["low_sample"])
        # Lahore sorted by expected_contribution_paisa desc
        self.assertEqual(summary[2]["courier"], "tcs")
        self.assertEqual(summary[2]["shipments"], 20)
        self.assertFalse(summary[2]["low_sample"])
        self.assertEqual(summary[2]["delivered"], 18)
        self.assertEqual(summary[2]["returned"], 2)
        self.assertEqual(summary[2]["delivery_rate"], 0.9)
        self.assertEqual(summary[2]["avg_billed_freight_paisa"], 22000)
        self.assertIsInstance(summary[2]["expected_contribution_paisa"], int)
        self.assertTrue(summary[3]["low_sample"])

        filtered = summarize_couriers(rows, city_filter="لاہور")
        self.assertEqual(len(filtered), 2)
        self.assertTrue(all(r["city"] == "lahore" for r in filtered))


class CohortDiagnosticsTests(unittest.TestCase):
    def test_sqlite_and_missing_timestamp_fallback(self):
        expected = {
            "city_sample": 0,
            "city_delivery_rate": None,
            "product_sample": 0,
            "product_return_rate": None,
            "order_value_sample": 0,
            "order_value_ratio": None,
        }
        self.assertEqual(cohort_diagnostics(_FakeDB(encrypted=False), "t1", {"order_id": "O-1"}), expected)
        self.assertEqual(cohort_diagnostics(_FakeDB(encrypted=True), "t1", {"order_id": "O-1"}), expected)

    def test_encrypted_cohort_thresholds_and_calculations(self):
        placed = datetime(2026, 1, 10, tzinfo=timezone.utc)
        rows = [
            {"tenant_id": "t1", "order_id": f"P-{i}", "city": "Lahore", "product": "Shawl",
             "amount_pkr": 2000.0, "outcome": "delivered" if i < 4 else "returned",
             "evidence_order_id": f"P-{i}"}
            for i in range(5)
        ] + [
            {"tenant_id": "t1", "order_id": "P-UNCORR", "city": "Lahore", "product": "Shawl",
             "amount_pkr": 2000.0, "outcome": "refused", "evidence_order_id": None}
        ]
        db = _FakeDB(encrypted=True, query_rows=rows, placed_at=placed)
        with patch("records.open_order", side_effect=lambda _db, r: dict(r)):
            stats = cohort_diagnostics(db, "t1", {
                "order_id": "CUR", "city": "لاہور", "product": "shawl", "amount_pkr": 3000.0,
            })
        self.assertEqual(stats["city_sample"], 5)
        self.assertEqual(stats["city_delivery_rate"], 0.8)
        self.assertEqual(stats["product_sample"], 5)
        self.assertEqual(stats["product_return_rate"], 0.2)
        self.assertEqual(stats["order_value_sample"], 6)
        self.assertEqual(stats["order_value_ratio"], 1.5)
        # Ensure strict time-ordering predicate is used
        self.assertIn("h.placed_at < ?", db.queries[-1][0])

    def test_encrypted_cohort_below_five_returns_none_rates(self):
        placed = datetime(2026, 1, 10, tzinfo=timezone.utc)
        rows = [
            {"tenant_id": "t1", "order_id": f"P-{i}", "city": "Lahore", "product": "Shawl",
             "amount_pkr": 1000.0, "outcome": "delivered", "evidence_order_id": f"P-{i}"}
            for i in range(4)
        ]
        db = _FakeDB(encrypted=True, query_rows=rows, placed_at=placed)
        with patch("records.open_order", side_effect=lambda _db, r: dict(r)):
            stats = cohort_diagnostics(db, "t1", {
                "order_id": "CUR", "city": "Lahore", "product": "Shawl", "amount_pkr": 2000.0,
            })
        self.assertEqual(stats["city_sample"], 4)
        self.assertIsNone(stats["city_delivery_rate"])
        self.assertEqual(stats["product_sample"], 4)
        self.assertIsNone(stats["product_return_rate"])
        self.assertEqual(stats["order_value_sample"], 4)
        self.assertIsNone(stats["order_value_ratio"])


if __name__ == "__main__":
    unittest.main()
