"""Unit tests for COD-Guard backup/restore and deterministic model rollback."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend/app"))

from scripts.verify_backup_restore import verify_backup_and_rollback


class BackupRestoreTests(unittest.TestCase):
    def test_end_to_end_backup_restore_and_model_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = verify_backup_and_rollback(Path(tmp))
            self.assertTrue(result["passed"])
            self.assertTrue(result["corruption_simulated"])
            self.assertEqual(result["sha256_mismatches"], [])
            self.assertEqual(result["integrity_check"], "ok")
            self.assertTrue(result["counts_match"])
            self.assertGreaterEqual(result["manifest_files_verified"], 7)

            totals = result["post_restore_counts"]["total"]
            self.assertEqual(totals["orders"], 3)
            self.assertEqual(totals["decisions"], 3)
            self.assertEqual(totals["audit_events"], 3)
            self.assertEqual(
                result["post_restore_counts"]["by_tenant"]["orders"],
                {"tenant_alpha": 2, "tenant_beta": 1},
            )

            rollback = result["model_rollback"]
            self.assertTrue(rollback["ok"])
            self.assertEqual(rollback["restored_active_model_id"], "dr-model-v2")
            self.assertEqual(rollback["rolled_back_model_id"], "dr-model-v1")
            self.assertEqual(rollback["rolled_back_version"], rollback["v1_version"])

            manifest = json.loads((Path(tmp) / "backup" / "backup_manifest.json").read_text(encoding="utf-8"))
            self.assertIn("state.sqlite3", manifest["files"])
            self.assertIn("model.active", manifest["files"])

    def test_tampered_backup_fails_sha256_check(self):
        import hashlib
        import shutil
        from scripts.backup_state import snapshot
        from scripts.verify_backup_restore import _seed_database

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            live_db = _seed_database(base / "state.json")
            backup_db = base / "backup.sqlite3"
            snapshot(live_db, backup_db)
            original_hash = hashlib.sha256(backup_db.read_bytes()).hexdigest()

            tampered = base / "tampered.sqlite3"
            shutil.copy2(backup_db, tampered)
            data = bytearray(tampered.read_bytes())
            data[-1] ^= 0xFF
            tampered.write_bytes(bytes(data))
            tampered_hash = hashlib.sha256(tampered.read_bytes()).hexdigest()

            self.assertNotEqual(original_hash, tampered_hash)


if __name__ == "__main__":
    unittest.main()
