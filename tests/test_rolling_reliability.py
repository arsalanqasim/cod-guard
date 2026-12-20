import unittest
from unittest.mock import patch

from backend.app import observability as obs
from scripts.benchmark_reliability import _passes


class RollingAlertsTests(unittest.TestCase):
    def test_rolling_alerts_expire_without_resetting_metrics(self):
        registry = obs._MetricsRegistry()
        with patch.object(obs, "_REGISTRY", registry), patch.object(obs.time, "monotonic", return_value=10) as clock:
            for _ in range(1000):
                obs.record_request("GET", "/ready", 200, 1)
            clock.return_value = 309
            for _ in range(20):
                obs.record_request("GET", "/ready", 503, 900)
                obs.record_webhook("shopify", "invalid_signature")
                obs.record_verification("timeout")
            self.assertEqual(obs.evaluate_alerts(True, True)["summary"]["total_requests"], 1020)
            clock.return_value = 310
            recent = obs.evaluate_alerts(True, True)
            self.assertEqual(recent["summary"]["total_requests"], 20)
            self.assertEqual({a["name"] for a in recent["alerts"]}, {
                "high_5xx_error_rate", "high_http_p95_latency", "invalid_signature_spike", "provider_timeout_rate"
            })
            clock.return_value = 609
            cleared = obs.evaluate_alerts(True, True)
            self.assertEqual(cleared["status"], "ok")
            self.assertEqual(cleared["summary"]["total_requests"], 0)
            self.assertEqual(registry.snapshot()["duration_count"], 1020)

    def test_benchmark_gate(self):
        row = dict(total_requests=104, expected_order_ids=["a", "b"], mock_sends_by_order={"a": 1, "b": 1},
                   unexpected_errors=0, errors_5xx=0, cross_tenant_leaks=0, duplicate_sends=0)
        self.assertTrue(_passes(row))
        for field in ("unexpected_errors", "errors_5xx", "cross_tenant_leaks", "duplicate_sends", "total_requests"):
            self.assertFalse(_passes({**row, field: 1}))
        for counts in ({}, {"a": 1}, {"a": 2, "b": 1}, {"a": 1, "c": 1}):
            self.assertFalse(_passes({**row, "mock_sends_by_order": counts}))
