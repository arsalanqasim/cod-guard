"""Repeatable synthetic concurrency & latency benchmark for COD-Guard."""
import base64
import hmac
import json
import math
import os
import platform
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend/app"))

REPORT_PATH = ROOT / "reports/commercial-readiness/reliability_benchmark.json"

TENANT_A = "bench_alpha"
TENANT_B = "bench_beta"
STORE_A = "bench-alpha.myshopify.com"
STORE_B = "bench-beta.myshopify.com"
GATEWAY = "Cash on Delivery (COD)"
SECRET_A = "bench-alpha-shopify-secret-01"
SECRET_B = "bench-beta-shopify-secret-01"
KEY_A = "bench-alpha-operator-key-0001"
KEY_B = "bench-beta-operator-key-0001"
PREFIX = "/integrations/whatsapp"

ACCOUNT_A = {
    "waba_id": "2001",
    "phone_number_id": "3001",
    "template_id": "4001",
    "token": "bench-local-only-alpha-token",
    "app_secret": "bench-alpha-cloud-secret-001",
    "verify_token": "bench-alpha-verify-token-001",
    "signing_key": "bench-alpha-local-signing-key-00000000",
    "business_verified": True,
}

CONCURRENCY_LEVELS = (1, 4, 8)


def _shopify_payload(external_id, *, phone="03001234567", city="Lahore"):
    order = {
        "id": external_id,
        "payment_gateway_names": [GATEWAY],
        "currency": "PKR",
        "total_price": "1500.00",
        "financial_status": "pending",
        "cancelled_at": None,
        "updated_at": "2026-11-20T04:00:00Z",
        "test": False,
        "shipping_address": {"name": "Bench Buyer", "city": city, "phone": phone},
        "line_items": [{"title": "Notebook", "quantity": 1}],
    }
    return json.dumps(order).encode("utf-8")


def _shopify_headers(store, secret, body):
    sig = base64.b64encode(hmac.digest(secret.encode("utf-8"), body, "sha256")).decode("ascii")
    return {
        "X-Shopify-Hmac-Sha256": sig,
        "X-Shopify-Shop-Domain": store,
        "X-Shopify-Topic": "orders/create",
    }


def _percentile(sorted_values, pct):
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)
    rank = (len(sorted_values) - 1) * (pct / 100.0)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(sorted_values[lo], 3)
    frac = rank - lo
    return round(sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo]), 3)


def _run_level(main, service, cloud, workers):
    auth_a = {"Authorization": f"Bearer {KEY_A}"}
    auth_b = {"Authorization": f"Bearer {KEY_B}"}

    template = {
        "name": "confirm_cod",
        "status": "APPROVED",
        "category": "UTILITY",
        "language": "en_US",
        "components": [
            {"type": "BODY", "text": cloud.TEMPLATE_BODY},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": t} for t in ("Confirm", "Cancel")]},
        ],
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        thread_local = threading.local()
        clients = []
        clients_lock = threading.Lock()

        def get_client():
            c = getattr(thread_local, "client", None)
            if c is None:
                c = TestClient(main.app)
                thread_local.client = c
                with clients_lock:
                    clients.append(c)
            return c

        send_counts = {}
        send_lock = threading.Lock()

        def fake_request(method, node, *, params=None, payload=None):
            if method == "GET":
                return template
            if method == "POST":
                order_param = payload["template"]["components"][0]["parameters"][0]["text"]
                with send_lock:
                    send_counts[order_param] = send_counts.get(order_param, 0) + 1
                time.sleep(0.005)
                return {"messages": [{"id": f"wamid.bench.{order_param}"}]}
            raise AssertionError(f"Unexpected HTTP method: {method}")

        try:
            with (
                patch.object(service, "STATE_PATH", tmp_path / "state.json"),
                patch.object(service, "MODEL_PATH", tmp_path / "model.pkl"),
                patch.object(cloud.CloudTransport, "request", side_effect=fake_request),
            ):
                # Seed base orders for Tenant A and Tenant B
                seed_client = get_client()
                for i in range(6):
                    pa = _shopify_payload(100 + i, phone=f"0300123456{i}", city="Lahore")
                    assert seed_client.post(
                        f"/integrations/shopify/webhooks/{STORE_A}",
                        content=pa,
                        headers=_shopify_headers(STORE_A, SECRET_A, pa),
                    ).status_code == 200
                    pb = _shopify_payload(200 + i, phone=f"0300987654{i}", city="Karachi")
                    assert seed_client.post(
                        f"/integrations/shopify/webhooks/{STORE_B}",
                        content=pb,
                        headers=_shopify_headers(STORE_B, SECRET_B, pb),
                    ).status_code == 200

                ids_a = sorted(service.load_orders(TENANT_A)["order_id"].tolist())
                ids_b = sorted(service.load_orders(TENANT_B)["order_id"].tolist())
                assert len(ids_a) == 6 and len(ids_b) == 6

                # Record consent for the send-idempotency target orders
                send_targets = ids_a[:2]
                for oid in send_targets:
                    r = seed_client.post(
                        f"{PREFIX}/orders/{oid}/consent",
                        headers=auth_a,
                        json={"opted_in": True, "evidence_reference": f"bench-{oid}"},
                    )
                    assert r.status_code == 200

                # Build repeatable mixed workload
                burst_payloads = [_shopify_payload(900 + i) for i in range(4)]
                burst_headers = [_shopify_headers(STORE_A, SECRET_A, p) for p in burst_payloads]
                tasks = []

                # 1. Duplicate Shopify webhook bursts (4 unique orders x 6 replays = 24)
                for idx in range(4):
                    for _ in range(6):
                        tasks.append(("shopify_dup_webhook", idx))
                # 2. Order listings (20)
                for i in range(20):
                    tasks.append(("list_orders", i % 2))
                # 3. Detail reads (24)
                for i in range(24):
                    tasks.append(("detail_read", i))
                # 4. Consent/send idempotency checks (2 orders x 6 sends = 12 + 4 consent replays)
                for oid in send_targets:
                    for _ in range(2):
                        tasks.append(("consent_idempotency", oid))
                    for _ in range(5):
                        tasks.append(("send_idempotency", oid))
                # 5. Cross-tenant isolation probes (20)
                for i in range(20):
                    tasks.append(("cross_tenant_probe", i))

                def execute(task):
                    kind, arg = task
                    client = get_client()
                    start = time.perf_counter()
                    err_5xx = 0
                    unexpected = 0
                    leak = 0
                    if kind == "shopify_dup_webhook":
                        r = client.post(
                            f"/integrations/shopify/webhooks/{STORE_A}",
                            content=burst_payloads[arg],
                            headers=burst_headers[arg],
                        )
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code != 200:
                            unexpected = 1
                    elif kind == "list_orders":
                        is_a = arg == 0
                        r = client.get("/orders", headers=auth_a if is_a else auth_b)
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code != 200:
                            unexpected = 1
                        else:
                            returned = {row["order_id"] for row in r.json()}
                            other = set(ids_b if is_a else ids_a)
                            if returned & other:
                                leak = 1
                    elif kind == "detail_read":
                        is_a = arg % 2 == 0
                        oid = ids_a[arg % len(ids_a)] if is_a else ids_b[arg % len(ids_b)]
                        r = client.get(f"/orders/{oid}", headers=auth_a if is_a else auth_b)
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code != 200:
                            unexpected = 1
                    elif kind == "consent_idempotency":
                        r = client.post(
                            f"{PREFIX}/orders/{arg}/consent",
                            headers=auth_a,
                            json={"opted_in": True, "evidence_reference": f"bench-re-{arg}"},
                        )
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code != 200:
                            unexpected = 1
                    elif kind == "send_idempotency":
                        r = client.post(f"{PREFIX}/orders/{arg}/send", headers=auth_a)
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code == 409 and r.json().get("detail", "").startswith("WhatsApp is busy;"):
                            # The service explicitly requires the caller to retry after contention.
                            pass
                        elif r.status_code != 200:
                            unexpected = 1
                    elif kind == "cross_tenant_probe":
                        probe_a = arg % 2 == 0
                        target = ids_b[arg % len(ids_b)] if probe_a else ids_a[arg % len(ids_a)]
                        r = client.get(f"/orders/{target}", headers=auth_a if probe_a else auth_b)
                        if r.status_code >= 500:
                            err_5xx = 1
                        elif r.status_code != 404:
                            leak = 1
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    return kind, elapsed_ms, err_5xx, unexpected, leak

                t0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results = list(pool.map(execute, tasks))
                # A simultaneous burst can leave every request for one order busy.
                # Keep the sixth attempt per order for the post-burst client retry.
                burst_sends = dict(send_counts)
                for oid in send_targets:
                    results.append(execute(("send_idempotency", oid)))
                wall_s = time.perf_counter() - t0

                latencies = sorted(r[1] for r in results)
                errors_5xx = sum(r[2] for r in results)
                unexpected_errors = sum(r[3] for r in results)
                cross_tenant_leaks = sum(r[4] for r in results)
                duplicate_sends = sum(max(0, c - 1) for c in send_counts.values())

                # Verify duplicate webhook burst created exactly 4 new orders for Tenant A
                total_a = len(service.load_orders(TENANT_A))
                if total_a != 6 + 4:
                    unexpected_errors += abs(total_a - 10)

                by_profile = {}
                for kind, ms, e5, unexp, leak in results:
                    bucket = by_profile.setdefault(kind, {"lat": [], "errors_5xx": 0, "unexpected": 0, "leaks": 0})
                    bucket["lat"].append(ms)
                    bucket["errors_5xx"] += e5
                    bucket["unexpected"] += unexp
                    bucket["leaks"] += leak

                profiles_summary = {}
                for kind, bucket in sorted(by_profile.items()):
                    lats = sorted(bucket["lat"])
                    profiles_summary[kind] = {
                        "count": len(lats),
                        "p50_ms": _percentile(lats, 50),
                        "p95_ms": _percentile(lats, 95),
                        "p99_ms": _percentile(lats, 99),
                        "errors_5xx": bucket["errors_5xx"],
                        "unexpected_errors": bucket["unexpected"],
                        "cross_tenant_leaks": bucket["leaks"],
                    }

                return {
                    "concurrency": workers,
                    "total_requests": len(results),
                    "wall_time_s": round(wall_s, 4),
                    "errors_5xx": errors_5xx,
                    "unexpected_errors": unexpected_errors,
                    "duplicate_sends": duplicate_sends,
                    "burst_mock_sends_by_order": burst_sends,
                    "expected_order_ids": send_targets,
                    "mock_sends_by_order": dict(send_counts),
                    "cross_tenant_leaks": cross_tenant_leaks,
                    "p50_ms": _percentile(latencies, 50),
                    "p95_ms": _percentile(latencies, 95),
                    "p99_ms": _percentile(latencies, 99),
                    "mean_ms": round(sum(latencies) / len(latencies), 3),
                    "throughput_rps": round(len(results) / wall_s, 2) if wall_s > 0 else 0.0,
                    "profiles": profiles_summary,
                }
        finally:
            with clients_lock:
                for c in clients:
                    c.close()
                clients.clear()


def _passes(row):
    expected = row["expected_order_ids"]
    return (
        row["total_requests"] == 104
        and len(set(expected)) == 2
        and row["mock_sends_by_order"] == dict.fromkeys(expected, 1)
        and all(row[key] == 0 for key in (
            "duplicate_sends", "cross_tenant_leaks", "errors_5xx", "unexpected_errors",
        ))
    )


def run_benchmark():
    env = {k: v for k, v in os.environ.items() if not k.startswith("COD_GUARD_")}
    env.update(
        COD_GUARD_OPERATORS=json.dumps({
            "bench_alpha_op": {"tenant_id": TENANT_A, "key": KEY_A},
            "bench_beta_op": {"tenant_id": TENANT_B, "key": KEY_B},
        }),
        COD_GUARD_SHOPIFY=json.dumps({
            STORE_A: {
                "tenant_id": TENANT_A,
                "secret": SECRET_A,
                "cod_gateway": GATEWAY,
                "allow_protected_fields": True,
            },
            STORE_B: {
                "tenant_id": TENANT_B,
                "secret": SECRET_B,
                "cod_gateway": GATEWAY,
                "allow_protected_fields": True,
            },
        }),
        COD_GUARD_WHATSAPP=json.dumps({TENANT_A: ACCOUNT_A}),
    )

    with patch.dict(os.environ, env, clear=True):
        import main
        import service
        import whatsapp_cloud as cloud

        levels = {}
        for workers in CONCURRENCY_LEVELS:
            levels[str(workers)] = _run_level(main, service, cloud, workers)

    all_ok = all(_passes(row) for row in levels.values())

    report = {
        "mode": "synthetic / isolated SQLite / mocked WhatsApp transport (no live merchant traffic)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hardware": {
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "invariants_passed": all_ok,
        "results": levels,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = run_benchmark()
    print(json.dumps(summary, indent=2))
    if not summary["invariants_passed"]:
        raise SystemExit(1)
