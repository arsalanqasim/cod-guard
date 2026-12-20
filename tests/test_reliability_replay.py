"""Keep the public reliability replay isolated from host and CI settings."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ReplayTests(unittest.TestCase):
    def test_order_timeout_and_callback_replay(self):
        script = Path(__file__).resolve().parents[1] / "scripts/replay_reliability.py"
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, COD_GUARD_SHOPIFY="invalid", COD_GUARD_WHATSAPP="invalid",
                       COD_GUARD_DATABASE_URL="invalid", COD_GUARD_OPERATORS="invalid",
                       COD_GUARD_STATE_PATH=str(Path(folder) / "forbidden.json"))
            result = subprocess.run([sys.executable, str(script)], env=env, cwd=folder,
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertEqual(json.loads(result.stdout), {
                "mode": "synthetic / temporary SQLite / mocked provider",
                "queued_per_create": [1, 0], "mock_sends": 1, "timeout_http": 502,
                "retry_status": "unconfirmed", "reconciled_status": "delivered",
                "recorded_intents": ["CONFIRM"],
            })
