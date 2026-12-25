"""Unit tests for buyer_intent, risk/address hardening, Muse WhatsApp guardrails, and MCP approvals."""
import asyncio
import json
import sys
import unittest
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/app"), str(ROOT)]

from address_quality import classify_address
from buyer_intent import interpret
import merchant_agent
from merchant_agent import detect_commercial_commitment
import next_action
from risk_engine import rule_score, shopify_basket
from scripts import cod_guard_mcp


class BuyerIntentAndRiskTests(unittest.TestCase):
    def test_buyer_intent_english_and_roman_urdu(self):
        self.assertEqual(interpret("no cancel"), "UNCLEAR")
        self.assertEqual(interpret("ji mera order confirm kar dein"), "CONFIRM")
        self.assertEqual(interpret("mujhe yeh order nahi chahiye"), "DENY")
        self.assertEqual(interpret("address change karna hai"), "address_change")
        self.assertEqual(interpret("kab deliver hoga?"), "delivery_inquiry")
        self.assertEqual(interpret("kal bhejna delay"), "delay")
        self.assertEqual(interpret("discount mil sakta hai?"), "staff_request")

    def test_placeholder_and_blank_address_checks(self):
        self.assertIn("missing_city", classify_address("House 5, Street 2, Model Town", ""))
        self.assertIn("missing_address", classify_address("", "Lahore"))
        self.assertIn("placeholder_address", classify_address("test address", "Lahore"))
        self.assertIn("placeholder_address", classify_address("n/a", "Lahore"))
        self.assertIn("city_only", classify_address("Lahore", "Lahore"))

    def test_shopify_basket_rules_do_not_affect_synthetic(self):
        self.assertEqual(shopify_basket({"data_source": "SYNTHETIC", "items_count": 6, "amount_pkr": 6000}), (None, None))
        self.assertEqual(shopify_basket({"data_source": "SHOPIFY", "items_count": 2, "amount_pkr": 36000}), (2, 18000))
        high_qty, qty_reasons = rule_score({"data_source": "SHOPIFY", "items_count": 5, "amount_pkr": 5000})
        self.assertGreaterEqual(high_qty, 10)
        self.assertTrue(any("five or more units" in r for r in qty_reasons))
        zero_cod, zero_reasons = rule_score({"data_source": "SHOPIFY", "items_count": 2, "amount_pkr": 0})
        self.assertGreaterEqual(zero_cod, 15)
        self.assertTrue(any("zero order total" in r for r in zero_reasons))

    def test_next_action_new_scenarios(self):
        from datetime import datetime, timezone
        cfg = next_action.policy({})
        at = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        base = {"queue_status": "open", "decision": "VERIFY_FIRST", "zone": "AMBER", "outcome": None}
        self.assertEqual(next_action.recommend({"data_source": "SHOPIFY"}, {**base, "buyer_scenario": "delay"},
                                               [], {}, cfg, at=at)["action"], "reschedule_dispatch")
        self.assertEqual(next_action.recommend({"data_source": "SHOPIFY"}, {**base, "buyer_scenario": "staff_request"},
                                               [], {}, cfg, at=at)["action"], "review_commercial_request")
        self.assertEqual(next_action.recommend({"data_source": "SHOPIFY", "amount_pkr": 25000, "phone": "03001234567"},
                                               base, [], {}, cfg, at=at)["action"], "call_buyer")
        self.assertEqual(next_action.recommend({"data_source": "SHOPIFY", "items_count": 1, "amount_pkr": 18000},
                                               {"queue_status": "open", "decision": "SHIP", "intent": "CONFIRM", "outcome": None},
                                               [], {}, cfg, at=at)["action"], "check_high_unit_value")


class MuseGuardrailAndMcpTests(unittest.TestCase):
    def test_commercial_commitment_guardrail(self):
        # Safe Q&A passes Tier 1
        self.assertEqual(detect_commercial_commitment("Aapka order Lahore ke liye process ho raha hai."), [])
        self.assertEqual(detect_commercial_commitment("TCS tracking normally takes 2-3 working days."), [])
        # Money, discount, refund, payment, cancel, or dispatch promises trigger Tier 2
        self.assertIn("discount_or_percent", detect_commercial_commitment("We can give you 10% off"))
        self.assertIn("discount_or_percent", detect_commercial_commitment("ہم آپ کو رعایت دیں گے"))
        self.assertIn("refund_or_return", detect_commercial_commitment("Aapko full refund mil jayega"))
        self.assertIn("payment_instruction", detect_commercial_commitment("JazzCash par advance bhej dein"))
        self.assertIn("cancellation_or_dispatch_promise", detect_commercial_commitment("Order cancel kar diya hai"))
        self.assertIn("price_or_freebie", detect_commercial_commitment("Free delivery included"))

    def test_mcp_auth_tier1_escalation_and_tier2_approval_lifecycle(self):
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode()) if request.content else None
            calls.append((request.method, request.url.path, body))
            if request.url.path.endswith("/reply") and body and not body.get("approved") and "discount" in body["text"].lower():
                return httpx.Response(409, json={
                    "detail": {"detail": "Requires approval", "requires_approval": True, "triggers": ["discount_or_percent"]}
                })
            if request.url.path.endswith("/reply"):
                return httpx.Response(200, json={"order_id": "CG-1", "mode": "simulated", "approved": body["approved"]})
            return httpx.Response(200, json={"ok": True, "path": request.url.path})

        now_ts = [100.0]
        mcp_key = "m" * 48
        agent_key = "cgk_test." + ("a" * 43)
        app = cod_guard_mcp.build_app(
            public_origin="https://muse-demo.example.com",
            api_base="http://cod-guard.local",
            mcp_key=mcp_key,
            agent_key=agent_key,
            api_transport=httpx.MockTransport(handler),
            clock=lambda: now_ts[0],
        )

        async def run():
            mcp_tools = {t.name: t for t in await app.state.mcp.list_tools()}
            self.assertIn("send_whatsapp_reply", mcp_tools)
            self.assertIn("prepare_action", mcp_tools)
            self.assertIn("confirm_action", mcp_tools)

            def unwrap(result):
                if hasattr(result, "structured_content") and result.structured_content is not None:
                    return result.structured_content
                if hasattr(result, "content") and result.content:
                    return json.loads(result.content[0].text)
                return result

            # Tier 1 safe reply sends directly
            safe = unwrap(await app.state.mcp.call_tool("send_whatsapp_reply", {"order_id": "CG-1", "message": "Order jald niklega"}))
            self.assertTrue(safe.get("sent"), safe)

            # Tier 1 money reply is blocked and requests Tier 2 approval
            blocked = unwrap(await app.state.mcp.call_tool("send_whatsapp_reply", {"order_id": "CG-1", "message": "10% discount"}))
            self.assertTrue(blocked.get("requires_approval"), blocked)
            self.assertFalse(blocked.get("sent"), blocked)

            # Tier 2 preview -> confirm executes once, replay rejected
            payload = unwrap(await app.state.mcp.call_tool("prepare_action", {
                "action_type": "whatsapp_reply_approved",
                "order_id": "CG-1",
                "text": "10% discount approved by owner",
            }))
            token = payload["approval_token"]
            await app.state.mcp.call_tool("confirm_action", {"approval_token": token})
            with self.assertRaises(Exception):
                await app.state.mcp.call_tool("confirm_action", {"approval_token": token})

            # Cancel flow
            await app.state.mcp.call_tool("prepare_action", {"action_type": "record_outcome", "order_id": "CG-1", "outcome": "delivered"})
            tok2 = next(iter(app.state.pending_approvals))
            await app.state.mcp.call_tool("cancel_action", {"approval_token": tok2})
            self.assertNotIn(tok2, app.state.pending_approvals)

            # Expiry flow
            await app.state.mcp.call_tool("prepare_action", {"action_type": "record_outcome", "order_id": "CG-1", "outcome": "delivered"})
            tok3 = next(iter(app.state.pending_approvals))
            now_ts[0] += 301.0
            with self.assertRaises(Exception):
                await app.state.mcp.call_tool("confirm_action", {"approval_token": tok3})

            # Check bearer auth middleware on /mcp
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="https://muse-demo.example.com") as client:
                unauth = await client.post("/mcp", json={})
                self.assertEqual(unauth.status_code, 401)
                health = await client.get("/health")
                self.assertEqual(health.status_code, 200)

        asyncio.run(run())
        approved_calls = [c for c in calls if c[2] and c[2].get("approved") is True]
        self.assertEqual(len(approved_calls), 1)

    def test_auto_qa_guardrails_and_safe_reply_drafting(self):
        order = {
            "order_id": "shopify-abc123",
            "source_order_id": "19114584277357",
            "customer_name": "Shopify Order #1003",
            "product": "Leather Bifold Wallet",
            "items_count": 2,
            "amount_pkr": 53282.0,
            "city": "Islamabad",
        }
        assessment = {"verified": False, "decision": "VERIFY_FIRST"}
        self.assertEqual(merchant_agent.detect_inbound_approval_triggers("What is my order ID?", "UNCLEAR"), [])
        reply = merchant_agent.draft_safe_qa_reply(order, assessment, "Zariya Home & Apparel", "What is my order ID?")
        self.assertIn("#1003", reply)
        self.assertEqual(merchant_agent.detect_commercial_commitment(reply), [])

        city_reply = merchant_agent.draft_safe_qa_reply(order, assessment, "Zariya Home & Apparel", "What city is it going to?")
        self.assertIn("Islamabad", city_reply)
        self.assertEqual(merchant_agent.detect_commercial_commitment(city_reply), [])

        blocked_cases = [
            ("Can you give me 20% discount?", "UNCLEAR", "discount_or_percent"),
            ("Send JazzCash account number", "UNCLEAR", "payment_instruction"),
            ("I want a refund please", "UNCLEAR", "refund_or_return"),
            ("When will it be delivered tomorrow?", "delivery_inquiry", "cancellation_or_dispatch_promise"),
            ("Change my address to Gulberg Lahore", "address_change", "address_change"),
        ]
        for text, intent, expected_trigger in blocked_cases:
            triggers = merchant_agent.detect_inbound_approval_triggers(text, intent)
            self.assertIn(expected_trigger, triggers, f"Expected {expected_trigger} for {text!r}, got {triggers}")

    def test_clear_text_confirm_cancel_variants_and_ack_copy(self):
        self.assertEqual(interpret("Ok cancel by order"), "DENY")
        self.assertEqual(interpret("cancel by order"), "DENY")
        self.assertEqual(interpret("pls cancle this order"), "DENY")
        self.assertEqual(interpret("ok confirm my order"), "CONFIRM")
        self.assertEqual(interpret("ok confirm by order"), "CONFIRM")
        self.assertEqual(interpret("please don't send my order"), "DENY")
        for unclear in ("no cancel", "don't cancel my order", "did you cancel my order?", "cancel after 5pm", "cancel one item"):
            self.assertEqual(interpret(unclear), "UNCLEAR", f"Expected UNCLEAR for {unclear!r}")

        order = {"order_id": "shopify-abc", "source_order_id": "19114584277357", "customer_name": "Shopify Order #1003"}
        self.assertEqual(
            merchant_agent.decision_ack_text(order, "SHIP"),
            "Thank you, your order #1003 is confirmed. We will dispatch it soon.",
        )
        self.assertEqual(
            merchant_agent.decision_ack_text(order, "HOLD_CANCEL"),
            "Your order #1003 has been cancelled / held and will not be dispatched.",
        )


if __name__ == "__main__":
    unittest.main()
