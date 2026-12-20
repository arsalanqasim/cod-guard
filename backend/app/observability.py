"""Thread-safe in-memory telemetry registry, Prometheus exposition, and alert evaluation.

Never records query strings, request/response bodies, headers, PII, or secrets.
"""
from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

DURATION_BUCKETS: tuple[float, ...] = (
    5.0,
    10.0,
    25.0,
    50.0,
    100.0,
    250.0,
    500.0,
    1000.0,
    2500.0,
)

WEBHOOK_RESULTS = frozenset({"accepted", "duplicate", "invalid_signature", "error"})
VERIFICATION_EVENTS = frozenset({"sent", "timeout", "delivered", "confirm", "deny", "unclear"})
RISK_BANDS = frozenset({"GREEN", "AMBER", "RED"})

_STATIC_ORDER_SUBPATHS = frozenset({"import"})

_PATH_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^/orders/([^/]+)/replies/[^/]+/correction/?$"), "/orders/:id/replies/:revision/correction"),
    (re.compile(r"^/orders/([^/]+)/voice/[^/]+/?$"), "/orders/:id/voice/:job"),
    (re.compile(r"^/orders/([^/]+)/verification/preview/?$"), "/orders/:id/verification/preview"),
    (re.compile(r"^/orders/([^/]+)/prepaid/outcome/?$"), "/orders/:id/prepaid/outcome"),
    (re.compile(r"^/orders/([^/]+)/dispatch-address/?$"), "/orders/:id/dispatch-address"),
    (re.compile(r"^/orders/([^/]+)/risk-shadow/?$"), "/orders/:id/risk-shadow"),
    (re.compile(r"^/orders/([^/]+)/verify/?$"), "/orders/:id/verify"),
    (re.compile(r"^/orders/([^/]+)/outcome/?$"), "/orders/:id/outcome"),
    (re.compile(r"^/orders/([^/]+)/voice/?$"), "/orders/:id/voice"),
    (re.compile(r"^/orders/([^/]+)/consent/?$"), "/orders/:id/consent"),
    (re.compile(r"^/orders/([^/]+)/counts/?$"), "/orders/:id/counts"),
    (re.compile(r"^/orders/([^/]+)/send/?$"), "/orders/:id/send"),
    (re.compile(r"^/orders/([^/]+)/delivery/?$"), "/orders/:id/delivery"),
    (re.compile(r"^/orders/([^/]+)/meta/?$"), "/orders/:id/meta"),
    (re.compile(r"^/orders/([^/]+)/phone/?$"), "/orders/:id/phone"),
    (re.compile(r"^/portal/orders/[^/]+/phone/?$"), "/portal/orders/:id/phone"),
    (re.compile(r"^/model/retrain/[^/]+/?$"), "/model/retrain/:job"),
    (re.compile(r"^/integrations/shopify/webhooks/[^/]+/?$"), "/integrations/shopify/webhooks/:shop"),
    (re.compile(r"^/integrations/whatsapp/[^/]+/webhook/?$"), "/integrations/whatsapp/:tenant/webhook"),
    (re.compile(r"^/integrations/whatsapp/orders/[^/]+/consent/?$"), "/integrations/whatsapp/orders/:id/consent"),
    (re.compile(r"^/integrations/whatsapp/orders/[^/]+/send/?$"), "/integrations/whatsapp/orders/:id/send"),
    (re.compile(r"^/integrations/whatsapp/orders/[^/]+/?$"), "/integrations/whatsapp/orders/:id"),
    (re.compile(r"^/integrations/woo/[^/]+/orders/[^/]+/write-outcome/?$"), "/integrations/woo/:account/orders/:id/write-outcome"),
    (re.compile(r"^/integrations/woo/[^/]+/webhook/?$"), "/integrations/woo/:account/webhook"),
    (re.compile(r"^/integrations/woo/[^/]+/poll/?$"), "/integrations/woo/:account/poll"),
    (re.compile(r"^/integrations/[^/]+/tcs/orders/[^/]+/refresh/?$"), "/integrations/:provider/tcs/orders/:id/refresh"),
    (re.compile(r"^/integrations/[^/]+/orders/[^/]+/refresh/?$"), "/integrations/:provider/orders/:id/refresh"),
    (re.compile(r"^/providers/shopify/webhooks/[^/]+/[^/]+/?$"), "/providers/shopify/webhooks/:shop/:token"),
    (re.compile(r"^/providers/calls/[^/]+/[^/]+/[^/]+/?$"), "/providers/calls/:tenant/:attempt/:action"),
    (re.compile(r"^/providers/whatsapp/[^/]+/?$"), "/providers/whatsapp/:tenant"),
    (re.compile(r"^/providers/woocommerce/[^/]+/[^/]+/authorize/[^/]+/?$"), "/providers/woocommerce/:tenant/:connector/authorize/:proof"),
    (re.compile(r"^/providers/woocommerce/[^/]+/[^/]+/orders/?$"), "/providers/woocommerce/:tenant/:connector/orders"),
    (re.compile(r"^/merchant/api-keys/[^/]+/?$"), "/merchant/api-keys/:key_id"),
    (re.compile(r"^/merchant/webhooks/[^/]+/?$"), "/merchant/webhooks/:connector"),
    (re.compile(r"^/merchant/shopify/privacy/[^/]+/(export|complete)/?$"), "/merchant/shopify/privacy/:request_id/\\1"),
    (re.compile(r"^/merchant/shopify/[^/]+/holds/?$"), "/merchant/shopify/:shop/holds"),
    (re.compile(r"^/merchant/woocommerce/[^/]+/writeback/?$"), "/merchant/woocommerce/:connector/writeback"),
    (re.compile(r"^/merchant/orders/[^/]+/contact-consent/[^/]+/?$"), "/merchant/orders/:id/contact-consent/:channel"),
    (re.compile(r"^/merchant/orders/[^/]+/verification/[^/]+/?$"), "/merchant/orders/:id/verification/:channel"),
    (re.compile(r"^/merchant/orders/[^/]+/verification/?$"), "/merchant/orders/:id/verification"),
    (re.compile(r"^/merchant/orders/[^/]+/shipment/?$"), "/merchant/orders/:id/shipment"),
    (re.compile(r"^/merchant/orders/[^/]+/refusal-evidence/?$"), "/merchant/orders/:id/refusal-evidence"),
    (re.compile(r"^/verify/[^/]+/?$"), "/verify/:token"),
)

_ORDER_DETAIL_RE = re.compile(r"^/orders/([^/]+)/?$")
_UUID_OR_HEX_RE = re.compile(r"^[0-9a-fA-F]{16,}$|^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_NUMERIC_RE = re.compile(r"^[0-9]+$")


def normalize_path(path: str) -> str:
    """Collapse dynamic route parameters to bound Prometheus label cardinality."""
    cleaned = (path or "/").split("?", 1)[0].split("#", 1)[0]
    cleaned = re.sub(r"/+", "/", cleaned)
    if not cleaned.startswith("/"):
        cleaned = "/" + cleaned
    if len(cleaned) > 1 and cleaned.endswith("/"):
        cleaned = cleaned[:-1]

    order_match = _ORDER_DETAIL_RE.match(cleaned)
    if order_match:
        segment = order_match.group(1)
        if segment not in _STATIC_ORDER_SUBPATHS:
            return "/orders/:id"
        return f"/orders/{segment}"

    for pattern, template in _PATH_RULES:
        if pattern.match(cleaned):
            return pattern.sub(template, cleaned)

    parts = []
    for seg in cleaned.split("/"):
        if not seg:
            parts.append("")
        elif _NUMERIC_RE.match(seg) or _UUID_OR_HEX_RE.match(seg):
            parts.append(":id")
        else:
            parts.append(seg)
    normalized = "/".join(parts) or "/"
    return normalized[:120]


def _status_class(status_code: int) -> str:
    code = int(status_code)
    if 100 <= code < 600:
        return f"{code // 100}xx"
    return "other"


def _escape_label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{key}="{_escape_label(val)}"' for key, val in labels.items())
    return f"{{{body}}}"


ALERT_WINDOW_SECONDS = 300


@dataclass(slots=True)
class _AlertBucket:
    second: int
    requests: int = 0
    errors: int = 0
    durations: list[int] = field(default_factory=lambda: [0] * (len(DURATION_BUCKETS) + 1))
    maximum: float = 0.0
    invalid: int = 0
    sent: int = 0
    timeouts: int = 0


class _MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._window: deque[_AlertBucket] = deque()
            self._http_requests: dict[tuple[str, str, str], int] = defaultdict(int)
            self._duration_buckets: list[int] = [0] * len(DURATION_BUCKETS)
            self._duration_inf: int = 0
            self._duration_sum: float = 0.0
            self._duration_count: int = 0
            self._duration_max: float = 0.0
            self._webhooks: dict[tuple[str, str], int] = defaultdict(int)
            self._verifications: dict[str, int] = defaultdict(int)
            self._risk_bands: dict[str, int] = defaultdict(int)

    def _current(self) -> _AlertBucket:
        # Called under the registry lock. Memory is bounded regardless of traffic.
        now = int(time.monotonic())
        while self._window and self._window[0].second <= now - ALERT_WINDOW_SECONDS:
            self._window.popleft()
        if not self._window or self._window[-1].second != now:
            self._window.append(_AlertBucket(now))
        return self._window[-1]

    def recent(self) -> _AlertBucket:
        with self._lock:
            current = self._current()
            result = _AlertBucket(current.second)
            for sample in self._window:
                result.requests += sample.requests
                result.errors += sample.errors
                result.invalid += sample.invalid
                result.sent += sample.sent
                result.timeouts += sample.timeouts
                result.maximum = max(result.maximum, sample.maximum)
                for idx, count in enumerate(sample.durations):
                    result.durations[idx] += count
            return result

    def record_request(self, method: str, path: str, status_code: int, duration_ms: float) -> None:
        norm_method = (method or "UNKNOWN").upper()
        norm_path = normalize_path(path)
        s_class = _status_class(status_code)
        dur = max(0.0, float(duration_ms))

        with self._lock:
            self._http_requests[(norm_method, norm_path, s_class)] += 1
            self._duration_count += 1
            self._duration_sum += dur
            if dur > self._duration_max:
                self._duration_max = dur
            sample = self._current()
            sample.requests += 1
            sample.errors += int(s_class == "5xx")
            sample.maximum = max(sample.maximum, dur)
            placed = False
            for idx, upper in enumerate(DURATION_BUCKETS):
                if dur <= upper:
                    self._duration_buckets[idx] += 1
                    sample.durations[idx] += 1
                    placed = True
                    break
            if not placed:
                self._duration_inf += 1
                sample.durations[-1] += 1

    def record_webhook(self, provider: str, result: str) -> None:
        prov = (provider or "unknown").lower().strip()[:40]
        res = (result or "error").lower().strip()
        if res not in WEBHOOK_RESULTS:
            res = "error"
        with self._lock:
            self._webhooks[(prov, res)] += 1
            if res == "invalid_signature":
                self._current().invalid += 1

    def record_verification(self, event: str) -> None:
        ev = (event or "unclear").lower().strip()
        if ev not in VERIFICATION_EVENTS:
            ev = "unclear"
        with self._lock:
            self._verifications[ev] += 1
            if ev == "sent":
                self._current().sent += 1
            elif ev == "timeout":
                self._current().timeouts += 1

    def record_risk_band(self, band: str) -> None:
        norm = (band or "").upper().strip()
        if norm not in RISK_BANDS:
            return
        with self._lock:
            self._risk_bands[norm] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "http_requests": dict(self._http_requests),
                "duration_buckets": list(self._duration_buckets),
                "duration_inf": self._duration_inf,
                "duration_sum": self._duration_sum,
                "duration_count": self._duration_count,
                "duration_max": self._duration_max,
                "webhooks": dict(self._webhooks),
                "verifications": dict(self._verifications),
                "risk_bands": dict(self._risk_bands),
            }


_REGISTRY = _MetricsRegistry()


def record_request(method: str, path: str, status_code: int, duration_ms: float) -> None:
    _REGISTRY.record_request(method, path, status_code, duration_ms)


def record_webhook(provider: str, result: str) -> None:
    _REGISTRY.record_webhook(provider, result)


def record_verification(event: str) -> None:
    _REGISTRY.record_verification(event)


def record_risk_band(band: str) -> None:
    _REGISTRY.record_risk_band(band)


def reset_metrics() -> None:
    _REGISTRY.reset()


def _estimate_percentile_ms(
    bucket_counts: list[int],
    inf_count: int,
    total: int,
    observed_max: float,
    quantile: float = 0.95,
) -> float:
    """Linearly interpolate a quantile from fixed histogram buckets (JSON-safe float)."""
    if total <= 0:
        return 0.0
    target = quantile * total
    cumulative = 0
    lower = 0.0
    for upper, count in zip(DURATION_BUCKETS, bucket_counts):
        prev_cum = cumulative
        cumulative += count
        if cumulative >= target:
            if count <= 0:
                return round(upper, 2)
            fraction = (target - prev_cum) / count
            return round(lower + fraction * (upper - lower), 2)
        lower = upper
    _ = inf_count
    return round(max(observed_max, DURATION_BUCKETS[-1] + 1.0), 2)


def render_prometheus() -> str:
    snap = _REGISTRY.snapshot()
    lines: list[str] = [
        "# HELP cod_guard_http_requests_total Total HTTP requests handled by COD-Guard.",
        "# TYPE cod_guard_http_requests_total counter",
    ]
    for (method, path, status_class), value in sorted(snap["http_requests"].items()):
        labels = _format_labels({"method": method, "path": path, "status_class": status_class})
        lines.append(f"cod_guard_http_requests_total{labels} {value}")

    lines.extend([
        "# HELP cod_guard_http_request_duration_ms HTTP request duration in milliseconds.",
        "# TYPE cod_guard_http_request_duration_ms histogram",
    ])
    cumulative = 0
    for upper, count in zip(DURATION_BUCKETS, snap["duration_buckets"]):
        cumulative += count
        le_label = str(int(upper)) if upper.is_integer() else str(upper)
        lines.append(f'cod_guard_http_request_duration_ms_bucket{{le="{le_label}"}} {cumulative}')
    cumulative += snap["duration_inf"]
    lines.append(f'cod_guard_http_request_duration_ms_bucket{{le="+Inf"}} {cumulative}')
    lines.append(f"cod_guard_http_request_duration_ms_sum {snap['duration_sum']:.3f}")
    lines.append(f"cod_guard_http_request_duration_ms_count {snap['duration_count']}")

    lines.extend([
        "# HELP cod_guard_webhook_events_total Total inbound webhook events by provider and result.",
        "# TYPE cod_guard_webhook_events_total counter",
    ])
    for (provider, result), value in sorted(snap["webhooks"].items()):
        labels = _format_labels({"provider": provider, "result": result})
        lines.append(f"cod_guard_webhook_events_total{labels} {value}")

    lines.extend([
        "# HELP cod_guard_verification_events_total Total buyer verification events.",
        "# TYPE cod_guard_verification_events_total counter",
    ])
    for event, value in sorted(snap["verifications"].items()):
        labels = _format_labels({"event": event})
        lines.append(f"cod_guard_verification_events_total{labels} {value}")

    lines.extend([
        "# HELP cod_guard_risk_predictions_total Total COD risk predictions by risk band.",
        "# TYPE cod_guard_risk_predictions_total counter",
    ])
    for band, value in sorted(snap["risk_bands"].items()):
        labels = _format_labels({"band": band})
        lines.append(f"cod_guard_risk_predictions_total{labels} {value}")

    return "\n".join(lines) + "\n"


def evaluate_alerts(ready_ok: bool, model_ok: bool, queue_conflicts: int = 0) -> dict[str, Any]:
    sample = _REGISTRY.recent()
    total_requests = sample.requests
    server_errors = sample.errors
    error_rate_5xx = (server_errors / total_requests) if total_requests else 0.0
    p95_ms = _estimate_percentile_ms(
        sample.durations[:-1], sample.durations[-1], total_requests, sample.maximum
    )
    invalid_signatures = sample.invalid
    ver_sent = sample.sent
    ver_timeout = sample.timeouts
    ver_total = ver_sent + ver_timeout
    timeout_rate = (ver_timeout / ver_total) if ver_total > 0 else 0.0
    conflicts = max(0, int(queue_conflicts))

    alerts: list[dict[str, Any]] = []
    if not ready_ok:
        alerts.append({
            "name": "state_not_ready",
            "severity": "critical",
            "message": "State store readiness check failed.",
            "value": False,
        })
    if not model_ok:
        alerts.append({
            "name": "model_not_ready",
            "severity": "critical",
            "message": "Risk model or evaluation artifact readiness check failed.",
            "value": False,
        })
    if total_requests >= 20 and error_rate_5xx > 0.05:
        alerts.append({
            "name": "high_5xx_error_rate",
            "severity": "critical",
            "message": f"5xx error rate {error_rate_5xx:.2%} exceeds 5% threshold.",
            "value": round(error_rate_5xx, 4),
            "threshold": 0.05,
        })
    if total_requests >= 20 and p95_ms > 500.0:
        alerts.append({
            "name": "high_http_p95_latency",
            "severity": "warning",
            "message": f"Estimated HTTP p95 latency {p95_ms:.1f}ms exceeds 500ms threshold.",
            "value": p95_ms,
            "threshold": 500.0,
        })
    if invalid_signatures >= 10:
        alerts.append({
            "name": "invalid_signature_spike",
            "severity": "warning",
            "message": f"Webhook invalid signature count ({invalid_signatures}) reached threshold 10.",
            "value": invalid_signatures,
            "threshold": 10,
        })
    if ver_total >= 5 and timeout_rate > 0.20:
        alerts.append({
            "name": "provider_timeout_rate",
            "severity": "critical",
            "message": f"Verification provider timeout rate {timeout_rate:.2%} exceeds 20% threshold.",
            "value": round(timeout_rate, 4),
            "threshold": 0.20,
        })
    if conflicts >= 10:
        alerts.append({
            "name": "queue_conflicts",
            "severity": "warning",
            "message": f"Storefront queue conflicts ({conflicts}) reached threshold 10.",
            "value": conflicts,
            "threshold": 10,
        })

    severities = {a["severity"] for a in alerts}
    if "critical" in severities:
        status = "critical"
    elif "warning" in severities:
        status = "warning"
    else:
        status = "ok"

    return {
        "status": status,
        "alerts": alerts,
        "summary": {
            "window_seconds": ALERT_WINDOW_SECONDS,
            "ready_ok": bool(ready_ok),
            "model_ok": bool(model_ok),
            "total_requests": total_requests,
            "server_errors_5xx": server_errors,
            "error_rate_5xx": round(error_rate_5xx, 4),
            "http_p95_ms": p95_ms,
            "invalid_signatures": invalid_signatures,
            "verification_sent": ver_sent,
            "verification_timeout": ver_timeout,
            "provider_timeout_rate": round(timeout_rate, 4),
            "queue_conflicts": conflicts,
        },
    }


class ObservabilityMiddleware:
    """Pure ASGI middleware measuring HTTP request counts and durations without touching bodies."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "/")
        start = time.perf_counter()
        status_code = 500
        recorded = False

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code, recorded
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                if not recorded:
                    recorded = True
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    record_request(method, path, status_code, elapsed_ms)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException:
            if not recorded:
                recorded = True
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                record_request(method, path, 500, elapsed_ms)
            raise
        else:
            if not recorded:
                recorded = True
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                record_request(method, path, status_code, elapsed_ms)
