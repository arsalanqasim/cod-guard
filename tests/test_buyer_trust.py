"""Unit tests for buyer trust helpers, validation models, and XSS-safe badge rendering."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import buyer_routes


VALID_TOKEN = "demo." + ("a" * 43)


class NormalizeStoreQueryTests(unittest.TestCase):
    def test_shopify_domains(self):
        self.assertEqual(
            buyer_routes.normalize_store_query("My-Store.myshopify.com"),
            ("shop", "my-store.myshopify.com"),
        )
        self.assertEqual(
            buyer_routes.normalize_store_query("https://alpha-shop.myshopify.com/collections/all"),
            ("shop", "alpha-shop.myshopify.com"),
        )
        self.assertIsNone(buyer_routes.normalize_store_query("sub.alpha-shop.myshopify.com"))
        self.assertIsNone(buyer_routes.normalize_store_query("-bad.myshopify.com"))

    def test_website_domains_and_urls(self):
        self.assertEqual(
            buyer_routes.normalize_store_query("example.pk"),
            ("website", "example.pk"),
        )
        self.assertEqual(
            buyer_routes.normalize_store_query("https://www.example.pk/products/kurta"),
            ("website", "example.pk"),
        )
        self.assertEqual(
            buyer_routes.normalize_store_query("http://Brand.Com.PK/"),
            ("website", "brand.com.pk"),
        )
        self.assertEqual(
            buyer_routes.normalize_store_query("www.pk"),
            ("website", "www.pk"),
        )

    def test_rejects_phones_ips_localhost_credentials_and_bad_schemes(self):
        rejected = [
            "",
            "   ",
            "03001234567",
            "0300-1234567",
            "+923001234567",
            "+92 300 1234567",
            "(042) 35551234",
            "923001234567",
            "127.0.0.1",
            "192.168.1.1",
            "http://10.0.0.1/admin",
            "http://[::1]/",
            "localhost",
            "https://localhost/shop",
            "shop.local",
            "api.internal",
            "https://user:pass@example.pk",
            "user@example.pk",
            "https://example.pk:8443/shop",
            "example.pk:8080",
            "javascript:alert(1)",
            "ftp://example.pk",
            "https://example.pk\n/bad",
            "https://example.pk/bad path",
            "https://example..pk",
            "123.456.789",
            "notadomain",
            "https://bad\\path.pk",
        ]
        for raw in rejected:
            with self.subTest(raw=raw):
                self.assertIsNone(buyer_routes.normalize_store_query(raw))


class NormalizeHttpsUrlTests(unittest.TestCase):
    def test_accepts_empty_and_valid_https(self):
        self.assertEqual(buyer_routes.normalize_https_url(""), "")
        self.assertEqual(buyer_routes.normalize_https_url("   "), "")
        self.assertEqual(
            buyer_routes.normalize_https_url("HTTPS://Example.PK/policies/refund-policy"),
            "https://example.pk/policies/refund-policy",
        )
        self.assertEqual(
            buyer_routes.normalize_https_url("https://example.pk:443/returns?lang=en"),
            "https://example.pk/returns?lang=en",
        )

    def test_rejects_insecure_or_invalid_urls(self):
        rejected = [
            "http://example.pk/returns",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "https://user:pass@example.pk/returns",
            "https://example.pk:8443/returns",
            "https://localhost/returns",
            "https://127.0.0.1/returns",
            "https://example.pk/has space",
            "https://example.pk/has\x00nul",
            "https://example.pk/" + ("a" * 200),
        ]
        for raw in rejected:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    buyer_routes.normalize_https_url(raw)


class GraduatedNoticesTests(unittest.TestCase):
    def _assert_neutral(self, notices):
        joined = " ".join(notices).lower()
        for forbidden in ("scam", "scammer", "fraud", "fraudulent", "fake", "blacklist"):
            self.assertNotIn(forbidden, joined)

    def test_unverified_notice(self):
        notices = buyer_routes.graduated_notices(0, 0, "unverified")
        self.assertEqual(len(notices), 1)
        self.assertIn("No public record", notices[0])
        self._assert_neutral(notices)

    def test_store_verified_low_history_and_open_complaints(self):
        single = buyer_routes.graduated_notices(3, 1, "store_verified")
        self.assertIn("Store ownership verified via Shopify connection; business documents have not been reviewed.", single)
        self.assertIn("Limited verified delivery history on record.", single)
        self.assertIn("1 open complaint awaiting resolution.", single)
        self._assert_neutral(single)

        plural = buyer_routes.graduated_notices(10, 4, "store_verified")
        self.assertNotIn("Limited verified delivery history on record.", plural)
        self.assertIn("4 open complaints awaiting resolution.", plural)
        self._assert_neutral(plural)

    def test_business_reviewed_clean_record(self):
        notices = buyer_routes.graduated_notices(25, 0, "business_reviewed")
        self.assertEqual(len(notices), 1)
        self.assertIn("Business documentation has been reviewed", notices[0])
        self._assert_neutral(notices)


class TrustBadgeSvgTests(unittest.TestCase):
    def test_escapes_xss_payload_and_produces_valid_xml(self):
        payload = '<script>alert("xss")</script> & \'quote\''
        svg = buyer_routes.render_trust_badge_svg(payload, "store_verified", 1)
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("1 verified delivery", svg)
        root = ET.fromstring(svg)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

    def test_plural_deliveries_and_business_reviewed(self):
        svg = buyer_routes.render_trust_badge_svg("Khan Apparel", "business_reviewed", 42)
        self.assertIn("Business Reviewed", svg)
        self.assertIn("42 verified deliveries", svg)
        ET.fromstring(svg)


class ValidationModelTests(unittest.TestCase):
    def test_submission_categories_and_note_rules(self):
        confirm = buyer_routes.Submission(token=VALID_TOKEN, kind="confirm")
        self.assertEqual(confirm.category, "other")

        complaint = buyer_routes.Submission(
            token=VALID_TOKEN,
            kind="complaint",
            category="suspected_counterfeit",
            note="  Item does not match listing  ",
        )
        self.assertEqual(complaint.category, "suspected_counterfeit")
        self.assertEqual(complaint.note, "Item does not match listing")

        with self.assertRaises(ValidationError):
            buyer_routes.Submission(token=VALID_TOKEN, kind="complaint", category="bogus", note="Problem")
        with self.assertRaises(ValidationError):
            buyer_routes.Submission(token=VALID_TOKEN, kind="complaint", category="other", note="   ")
        with self.assertRaises(ValidationError):
            buyer_routes.Submission(token=VALID_TOKEN, kind="confirm", note="bad\x00note")

    def test_resolution_validation(self):
        basic = buyer_routes.Resolution(status="handled")
        self.assertEqual(basic.response, "")

        with_reply = buyer_routes.Resolution(status="declined", response="  Dispatched via TCS  ")
        self.assertEqual(with_reply.response, "Dispatched via TCS")

        with self.assertRaises(ValidationError):
            buyer_routes.Resolution(status="handled", response="bad\x00reply")
        with self.assertRaises(ValidationError):
            buyer_routes.Resolution(status="handled", response="a" * 401)
        with self.assertRaises(ValidationError):
            buyer_routes.Resolution(status="handled", extra_field="no")

    def test_publication_backwards_compat_and_guards(self):
        minimal = buyer_routes.Publication(shop="alpha.myshopify.com", publish=True)
        self.assertIsNone(minimal.display_name)
        self.assertIsNone(minimal.website_url)
        self.assertIsNone(minimal.return_policy_url)
        self.assertIsNone(minimal.badge_enabled)

        full = buyer_routes.Publication(
            shop="alpha.myshopify.com",
            publish=True,
            display_name="  Alpha Wear  ",
            website_url="https://www.alpha.pk/store",
            return_policy_url="https://alpha.pk/returns",
            support_contact="  support@alpha.pk  ",
            badge_enabled=True,
        )
        self.assertEqual(full.display_name, "Alpha Wear")
        self.assertEqual(full.website_url, "alpha.pk")
        self.assertEqual(full.return_policy_url, "https://alpha.pk/returns")
        self.assertEqual(full.support_contact, "support@alpha.pk")

        with self.assertRaises(ValidationError):
            buyer_routes.Publication(
                shop="alpha.myshopify.com",
                publish=True,
                verification_level="business_reviewed",
            )
        with self.assertRaises(ValidationError):
            buyer_routes.Publication(
                shop="alpha.myshopify.com",
                publish=True,
                return_policy_url="http://alpha.pk/returns",
            )
        with self.assertRaises(ValidationError):
            buyer_routes.Publication(
                shop="alpha.myshopify.com",
                publish=True,
                website_url="03001234567",
            )

    def test_store_query_accepts_shop_or_query(self):
        legacy = buyer_routes.StoreQuery(shop="alpha.myshopify.com")
        self.assertEqual(legacy._parsed, ("shop", "alpha.myshopify.com"))

        website = buyer_routes.StoreQuery(query="https://www.example.pk/items")
        self.assertEqual(website._parsed, ("website", "example.pk"))

        with self.assertRaises(ValidationError):
            buyer_routes.StoreQuery(query="+923001234567")
        with self.assertRaises(ValidationError):
            buyer_routes.StoreQuery()


if __name__ == "__main__":
    unittest.main()
