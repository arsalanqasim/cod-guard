import json
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/app"))
import job_trace
from scripts.order_budget import per_order


class OperationalTests(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(per_order(100, Decimal("10"), 80, Decimal("0.05")), Decimal("0.14"))
        for orders, rate in [(0, "1"), (1, "-1"), (1, "NaN"), (1, "Infinity")]:
            with self.assertRaises(ValueError):
                per_order(orders, Decimal("0"), 0, Decimal(rate))

    def test_private_trace(self):
        async def handler(scope, receive, send):
            job_trace.event("voice.enqueued", job_trace.voice_trace("private-job"), parent=job_trace.current.get())
            await send({"type": "http.response.start", "status": 200})
            await send({"type": "http.response.body", "body": b""})

        client = TestClient(job_trace.TraceMiddleware(handler))
        with patch.dict(os.environ, COD_GUARD_TRACE="1"), self.assertLogs("cod_guard.trace") as logs:
            response = client.get("/private-url?token=private", headers={"X-Trace-Id": "private"})
        self.assertNotIn("private", str(logs.output))
        queued, http = [json.loads(record.getMessage()) for record in logs.records]
        self.assertEqual(queued["parent"], response.headers["x-trace-id"])
        self.assertEqual(http["trace_id"], queued["parent"])
        self.assertEqual(queued["trace_id"], job_trace.voice_trace("private-job"))
        with patch.dict(os.environ, COD_GUARD_TRACE="0"):
            self.assertNotIn("x-trace-id", client.get("/").headers)
