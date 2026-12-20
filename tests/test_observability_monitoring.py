import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend/app"))

import main
import model_monitoring
import observability
import operators
import service


class ObservabilityAndMonitoringTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(service, "STATE_PATH", Path(temp.name) / "state.json"))
        key = "synthetic-test-operator-key"
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("COD_GUARD_")}
        clean_env["COD_GUARD_OPERATORS"] = json.dumps({"operator-a": {"tenant_id": "demo", "key": key}})
        self.enterContext(patch.dict(os.environ, clean_env, clear=True))
        self.enterContext(patch.object(operators, "_write_windows", {}))
        observability.reset_metrics()
        self.addCleanup(observability.reset_metrics)
        self.client = TestClient(main.app, headers={"Authorization": f"Bearer {key}"})
        self.anon_client = TestClient(main.app)
        self.order_id = service.load_orders().iloc[0]["order_id"]

    def test_normalize_path_bounds_cardinality(self):
        self.assertEqual(observability.normalize_path("/orders/CG-00123?reveal_phone=true"), "/orders/:id")
        self.assertEqual(observability.normalize_path("/orders/import"), "/orders/import")
        self.assertEqual(observability.normalize_path("/orders/CG-00123/voice/job-abc"), "/orders/:id/voice/:job")
        self.assertEqual(
            observability.normalize_path("/orders/CG-00123/replies/42/correction"),
            "/orders/:id/replies/:revision/correction",
        )
        self.assertEqual(
            observability.normalize_path("/integrations/shopify/webhooks/my-shop.myshopify.com"),
            "/integrations/shopify/webhooks/:shop",
        )
        self.assertEqual(
            observability.normalize_path("/integrations/whatsapp/tenant-xyz/webhook?hub.mode=subscribe"),
            "/integrations/whatsapp/:tenant/webhook",
        )
        self.assertEqual(observability.normalize_path("/model/retrain/job-999"), "/model/retrain/:job")

    def test_middleware_and_prometheus_endpoint_preserve_json_metrics(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get(f"/orders/{self.order_id}?foo=bar").status_code, 200)
        self.assertEqual(self.client.get("/orders/DOES-NOT-EXIST").status_code, 404)

        observability.record_webhook("shopify", "accepted")
        observability.record_webhook("whatsapp", "invalid_signature")
        observability.record_verification("sent")
        observability.record_verification("confirm")
        observability.record_risk_band("AMBER")
        observability.record_risk_band("GREEN")

        prom_resp = self.client.get("/metrics/prometheus")
        self.assertEqual(prom_resp.status_code, 200)
        self.assertTrue(prom_resp.headers["content-type"].startswith("text/plain; version=0.0.4"))
        body = prom_resp.text
        self.assertIn("# HELP cod_guard_http_requests_total", body)
        self.assertIn("# TYPE cod_guard_http_requests_total counter", body)
        self.assertIn("# HELP cod_guard_http_request_duration_ms", body)
        self.assertIn("# TYPE cod_guard_http_request_duration_ms histogram", body)
        self.assertIn('cod_guard_http_requests_total{method="GET",path="/orders/:id",status_class="2xx"} 1', body)
        self.assertIn('cod_guard_http_requests_total{method="GET",path="/orders/:id",status_class="4xx"} 1', body)
        self.assertIn('cod_guard_http_request_duration_ms_bucket{le="+Inf"}', body)
        self.assertIn("cod_guard_http_request_duration_ms_sum", body)
        self.assertIn("cod_guard_http_request_duration_ms_count", body)
        self.assertIn('cod_guard_webhook_events_total{provider="shopify",result="accepted"} 1', body)
        self.assertIn('cod_guard_webhook_events_total{provider="whatsapp",result="invalid_signature"} 1', body)
        self.assertIn('cod_guard_verification_events_total{event="sent"} 1', body)
        self.assertIn('cod_guard_verification_events_total{event="confirm"} 1', body)
        self.assertIn('cod_guard_risk_predictions_total{band="AMBER"} 1', body)
        self.assertIn('cod_guard_risk_predictions_total{band="GREEN"} 1', body)
        self.assertNotIn(self.order_id, body)
        self.assertNotIn("foo=bar", body)

        json_metrics = self.client.get("/metrics")
        self.assertEqual(json_metrics.status_code, 200)
        payload = json_metrics.json()
        self.assertEqual(
            set(payload.keys()),
            {"tp", "fp", "fn", "tn", "unscored", "marked", "fp_rate", "fn_rate", "source"},
        )

    def test_ops_alerts_auth_and_thresholds(self):
        self.assertEqual(self.anon_client.get("/ops/alerts").status_code, 401)

        with patch.object(service, "check_state", return_value=None), patch.object(
            service, "model_readiness_error", return_value=None
        ), patch.object(service, "order_page", return_value=([], [], 0)):
            healthy = self.client.get("/ops/alerts")
        self.assertEqual(healthy.status_code, 200)
        self.assertEqual(healthy.json()["status"], "ok")
        self.assertEqual(healthy.json()["alerts"], [])

        observability.reset_metrics()
        for _ in range(18):
            observability.record_request("GET", "/health", 200, 12.0)
        for _ in range(2):
            observability.record_request("GET", "/health", 500, 20.0)
        err_result = observability.evaluate_alerts(ready_ok=True, model_ok=True)
        self.assertEqual(err_result["status"], "critical")
        self.assertIn("high_5xx_error_rate", {a["name"] for a in err_result["alerts"]})

        observability.reset_metrics()
        for _ in range(20):
            observability.record_request("GET", "/orders", 200, 750.0)
        lat_result = observability.evaluate_alerts(ready_ok=True, model_ok=True)
        self.assertEqual(lat_result["status"], "warning")
        self.assertIn("high_http_p95_latency", {a["name"] for a in lat_result["alerts"]})

        observability.reset_metrics()
        for _ in range(10):
            observability.record_webhook("shopify", "invalid_signature")
        sig_result = observability.evaluate_alerts(ready_ok=True, model_ok=True)
        self.assertEqual(sig_result["status"], "warning")
        self.assertIn("invalid_signature_spike", {a["name"] for a in sig_result["alerts"]})

        observability.reset_metrics()
        for _ in range(3):
            observability.record_verification("sent")
        for _ in range(2):
            observability.record_verification("timeout")
        timeout_result = observability.evaluate_alerts(ready_ok=True, model_ok=True)
        self.assertEqual(timeout_result["status"], "critical")
        self.assertIn("provider_timeout_rate", {a["name"] for a in timeout_result["alerts"]})

        observability.reset_metrics()
        conflict_result = observability.evaluate_alerts(ready_ok=True, model_ok=True, queue_conflicts=12)
        self.assertEqual(conflict_result["status"], "warning")
        self.assertIn("queue_conflicts", {a["name"] for a in conflict_result["alerts"]})

        with patch.object(service, "check_state", side_effect=RuntimeError("db down")), patch.object(
            service, "model_readiness_error", return_value=None
        ), patch.object(service, "order_page", return_value=([], [], 0)):
            not_ready = self.client.get("/ops/alerts").json()
        self.assertEqual(not_ready["status"], "critical")
        self.assertIn("state_not_ready", {a["name"] for a in not_ready["alerts"]})

        with patch.object(service, "check_state", return_value=None), patch.object(
            service, "model_readiness_error", return_value="model_unavailable"
        ), patch.object(service, "order_page", return_value=([], [], 0)):
            bad_model = self.client.get("/ops/alerts").json()
        self.assertEqual(bad_model["status"], "critical")
        self.assertIn("model_not_ready", {a["name"] for a in bad_model["alerts"]})

    def test_model_monitoring_baseline_drift_and_outcomes(self):
        ref = model_monitoring.DEFAULT_REFERENCE
        edges = ref["amount_pkr_edges"]
        midpoints = [(edges[i] + edges[i + 1]) / 2.0 for i in range(10)]
        amounts = midpoints * 20  # 200 rows evenly spread across all 10 deciles

        city_pool = (
            ["Karachi"] * 19
            + ["Lahore"] * 22
            + ["Islamabad"] * 20
            + ["Rawalpindi"] * 20
            + ["Faisalabad"] * 21
            + ["Multan"] * 98
        )
        baseline_df = pd.DataFrame({
            "order_id": [f"ORD-{i}" for i in range(200)],
            "amount_pkr": amounts,
            "city": city_pool,
            "phone_valid": [1] * 200,
        })
        baseline_assessments = (
            [{"order_id": f"ORD-{i}", "zone": "GREEN"} for i in range(143)]
            + [{"order_id": f"ORD-{i}", "zone": "AMBER"} for i in range(143, 179)]
            + [{"order_id": f"ORD-{i}", "zone": "RED"} for i in range(179, 200)]
        )
        ok_report = model_monitoring.evaluate_model_health(baseline_df, baseline_assessments)
        self.assertEqual(ok_report["status"], "ok")
        self.assertEqual(ok_report["sample_size"], 200)
        self.assertEqual(ok_report["outcome_metrics"]["source"], "no_settled_outcomes")
        self.assertLess(ok_report["drift"]["amount_pkr_psi"], 0.10)
        self.assertLess(ok_report["drift"]["city_jsd"], 0.08)
        self.assertLess(ok_report["drift"]["risk_band_jsd"], 0.08)
        self.assertEqual(ok_report["drift"]["missing_feature_rate"], 0.0)
        self.assertEqual(ok_report["reference_benchmark"]["precision"], 0.7185)
        self.assertEqual(ok_report["reference_benchmark"]["recall"], 0.4077)
        self.assertEqual(ok_report["reference_benchmark"]["fpr"], 0.1647)

        drifted_df = pd.DataFrame({
            "order_id": [f"DRIFT-{i}" for i in range(100)],
            "amount_pkr": [45000.0 if i < 55 else np.nan for i in range(100)],
            "city": ["Karachi"] * 100,
            "phone_valid": [1] * 100,
        })
        drifted_assessments = [{"order_id": f"DRIFT-{i}", "zone": "RED"} for i in range(100)]
        outcomes_df = pd.DataFrame([
            {"order_id": "O1", "outcome": "refused", "zone": "RED"},       # TP
            {"order_id": "O2", "outcome": "returned", "zone": "AMBER"},    # TP
            {"order_id": "O3", "outcome": "delivered", "zone": "RED"},     # FP
            {"order_id": "O4", "outcome": "returned", "zone": "GREEN"},    # FN
            {"order_id": "O5", "outcome": "delivered", "zone": "GREEN"},   # TN
            {"order_id": "O6", "outcome": "delivered", "zone": "GREEN"},   # TN
        ])
        alert_report = model_monitoring.evaluate_model_health(drifted_df, drifted_assessments, outcomes_df=outcomes_df)
        self.assertEqual(alert_report["status"], "alert")
        self.assertGreaterEqual(alert_report["drift"]["amount_pkr_psi"], 0.25)
        self.assertGreaterEqual(alert_report["drift"]["city_jsd"], 0.15)
        self.assertLessEqual(alert_report["drift"]["city_jsd"], 1.0)
        self.assertGreaterEqual(alert_report["drift"]["risk_band_jsd"], 0.15)
        self.assertLessEqual(alert_report["drift"]["risk_band_jsd"], 1.0)
        self.assertAlmostEqual(alert_report["drift"]["missing_feature_rate"], 0.45, places=4)
        self.assertGreaterEqual(len(alert_report["alerts"]), 4)

        om = alert_report["outcome_metrics"]
        self.assertEqual(om["source"], "settled_outcomes")
        self.assertEqual(om["sample_size"], 6)
        self.assertEqual((om["tp"], om["fp"], om["fn"], om["tn"]), (2, 1, 1, 2))
        self.assertAlmostEqual(om["precision"], round(2 / 3, 4), places=4)
        self.assertAlmostEqual(om["recall"], round(2 / 3, 4), places=4)
        self.assertAlmostEqual(om["fpr"], round(1 / 3, 4), places=4)

    def test_monitoring_model_endpoint(self):
        self.assertEqual(self.anon_client.get("/monitoring/model").status_code, 401)
        resp_empty = self.client.get("/monitoring/model")
        self.assertEqual(resp_empty.status_code, 200)
        data = resp_empty.json()
        self.assertIn(data["status"], ("ok", "warn", "alert"))
        self.assertEqual(data["outcome_metrics"]["source"], "no_settled_outcomes")
        self.assertGreater(data["sample_size"], 0)

        self.assertEqual(
            self.client.post(f"/orders/{self.order_id}/outcome", json={"outcome": "returned"}).status_code,
            200,
        )
        resp_after = self.client.get("/monitoring/model")
        self.assertEqual(resp_after.status_code, 200)
        after_data = resp_after.json()
        self.assertEqual(after_data["outcome_metrics"]["source"], "settled_outcomes")
        self.assertEqual(after_data["outcome_metrics"]["sample_size"], 1)


if __name__ == "__main__":
    unittest.main()
