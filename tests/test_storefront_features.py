import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import service
from shopify_routes import Shop, parse_order
from storefront_features import checkout_features, coverage
from verification import parse_reply, review_topics
from woocommerce import parse_order as woo_order


class StorefrontFeaturesTests(unittest.TestCase):
    def test_checkout_fields_and_private_shopify(self):
        payload = {"id": 10, "payment_gateway_names": ["COD"], "currency": "PKR",
                   "financial_status": "pending", "test": False, "created_at": "2024-05-01T21:10:00Z",
                   "shipping_address": {"phone": "+923001234567", "address1": "گھر 5 مسجد کے پاس"}}
        def read(allowed):
            return parse_order(Shop("store.myshopify.com", "example", "test", "COD", allowed),
                               payload, "orders/create").details
        self.assertEqual(read(True)["order_hour"], 2)
        self.assertEqual(read(True)["address_has_landmark"], 1)
        self.assertEqual(read(True)["phone_valid"], 1)
        self.assertNotIn("address_has_landmark", read(False))
        self.assertNotIn("phone_valid", read(False))
        self.assertNotIn("مسجد", str(read(True)))

    def test_invalid_time_and_unrecognized_number(self):
        fields = checkout_features("bad", "House 9", "9999-12-31T23:59:00Z")
        self.assertEqual(fields, {"phone_valid": 0, "address_has_landmark": 0})
        for stamp in (None, "2020-01-01", "unknown", "2022-01-01T11:00:00"):
            self.assertEqual(checkout_features("", "", stamp), {})
        parsed = woo_order({"id": 3, "payment_method": "cod", "currency": "PKR", "status": "pending",
                            "date_created_gmt": "2024-01-02T07:15:00"}).details
        self.assertEqual(parsed["order_hour"], 12)

    def test_assessment_diagnostics(self):
        order = {"order_id": "sample", "phone_velocity_24h": 3, "address_has_landmark": 0,
                 "address_words": 2, "phone_valid": 1}
        result = service._assessment(order, {"outcomes": {}, "decisions": {}},
                                     {"threshold": .5, "reason": None}, None)
        self.assertEqual((result["rule_score"], result["decision"]), (40, "VERIFY_FIRST"))
        quality = coverage(order, result)
        self.assertEqual(quality["status"], "missing_inputs")
        self.assertEqual(quality["available"], 4)
        self.assertIn("phone_fraud_history", quality["missing"])
        self.assertEqual(coverage(order, {"ml_probability": 0})["status"], "scored")

    def test_review_guidance_is_advisory(self):
        for reply, expected in (
            ("Yes, but send tomorrow", "reschedule"), ("کل بھیجیں", "reschedule"),
            ("Address change karna hai", "address_change"), ("صرف بلیک", "basket_change"),
            ("Pehle parcel dikhao", "trust_question"), ("Maine order nahi kiya", "unauthorized"),
            ("Price final kya hai?", "price_question"), ("Send it without the cap.", "basket_change"),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(parse_reply(reply), "UNCLEAR")
                self.assertIn(expected, {task["kind"] for task in review_topics(reply)})
        self.assertEqual(review_topics(None), [])
        self.assertEqual(review_topics("please send it"), [])
        self.assertEqual(review_topics("please cancel my order"), [])
