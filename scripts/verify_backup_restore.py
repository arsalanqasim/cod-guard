"""End-to-end disaster recovery (backup/restore) and model rollback verification."""
import argparse
import hashlib
import json
import pickle
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend/app"))

import artifacts
from records import add_decision, audit, insert_order, write
from scripts.backup_state import snapshot

TRACKED_TABLES = ("orders", "decisions", "audit_events")


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _seed_database(state_path):
    sample_orders = [
        ("tenant_alpha", "ALP-1001", "Ayesha Khan", "Cotton Kurta", "Lahore", "03001112233", 2500.0),
        ("tenant_alpha", "ALP-1002", "Bilal Ahmed", "Leather Wallet", "Islamabad", "03002223344", 1800.0),
        ("tenant_beta", "BET-2001", "Sana Tariq", "Running Shoes", "Karachi", "03213334455", 4900.0),
    ]
    with write(state_path) as conn:
        for tenant_id, order_id, name, product, city, phone, amount in sample_orders:
            insert_order(
                conn,
                tenant_id,
                {
                    "order_id": order_id,
                    "customer_name": name,
                    "product": product,
                    "city": city,
                    "phone": phone,
                    "amount_pkr": amount,
                    "phone_valid": 1,
                    "phone_fraud_history": 0,
                    "phone_velocity_24h": 1,
                    "address_words": 6,
                    "address_has_landmark": 1,
                    "items_count": 1,
                    "order_hour": 14,
                    "is_repeat_customer": 0,
                    "customer_past_delivered": 0,
                    "customer_past_refusals": 0,
                    "label_failed": None,
                    "data_source": "shopify-webhook",
                },
            )
            add_decision(
                conn,
                tenant_id,
                order_id,
                {
                    "revision": 1,
                    "at": "2026-11-20T05:00:00+00:00",
                    "actor": "dr-verify",
                    "decision": "VERIFY" if tenant_id == "tenant_alpha" else "SHIP",
                    "why": "Explicit DR seed decision",
                    "intent": None,
                    "zone": "yellow" if tenant_id == "tenant_alpha" else "green",
                    "model_id": "dr-model-v1",
                    "default_snapshot": False,
                    "needs_review": False,
                },
            )
            audit(conn, tenant_id, "dr-verify", "decision", order_id=order_id, reference="1")
    return state_path.with_suffix(".sqlite3")


def _row_counts(db_path):
    counts = {"total": {}, "by_tenant": {}}
    with closing(sqlite3.connect(db_path)) as conn:
        for table in TRACKED_TABLES:
            counts["total"][table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            rows = conn.execute(f"SELECT tenant_id, COUNT(*) FROM {table} GROUP BY tenant_id ORDER BY tenant_id").fetchall()
            counts["by_tenant"][table] = {tenant: count for tenant, count in rows}
    return counts


def _publish_model(model_path, model_id, version_num, expected):
    bundle = {
        "model_id": model_id,
        "model_name": "synthetic-dr-artifact",
        "version": version_num,
        "threshold": 0.6,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    evaluation = {"model_id": model_id, "version": version_num, "synthetic": True}
    report = f"# Synthetic DR model {model_id}\n"
    artifacts.publish(bundle, evaluation, report, model_path, expected=expected)
    return artifacts.active_version(model_path)


def _active_model_id(model_path):
    version_dir = artifacts.active_version(model_path)
    if version_dir is None:
        return None
    with (version_dir / "model.pkl").open("rb") as handle:
        return pickle.load(handle)["model_id"]


def verify_backup_and_rollback(work_dir=None):
    temp_ctx = None
    if work_dir is None:
        temp_ctx = tempfile.TemporaryDirectory()
        base = Path(temp_ctx.name)
    else:
        base = Path(work_dir)
        base.mkdir(parents=True, exist_ok=True)

    try:
        live_dir = base / "live"
        backup_dir = base / "backup"
        live_dir.mkdir(parents=True, exist_ok=True)
        backup_dir.mkdir(parents=True, exist_ok=True)

        # 1. Seed multi-tenant DB + two versioned model artifacts (v1, v2)
        state_path = live_dir / "state.json"
        live_db = _seed_database(state_path)
        pre_counts = _row_counts(live_db)

        model_path = live_dir / "model.pkl"
        v1_dir = _publish_model(model_path, "dr-model-v1", 1, expected=None)
        v2_dir = _publish_model(model_path, "dr-model-v2", 2, expected=v1_dir)
        assert artifacts.active_version(model_path) == v2_dir

        # 2. Backup DB via scripts/backup_state.py + model artifacts + SHA-256 manifest
        backup_db = backup_dir / "state.sqlite3"
        snapshot(live_db, backup_db)

        backup_models_dir = backup_dir / "model.versions"
        shutil.copytree(model_path.with_suffix(".versions"), backup_models_dir)
        backup_active = backup_dir / "model.active"
        shutil.copy2(model_path.with_suffix(".active"), backup_active)

        manifest_files = {}
        for item in sorted(backup_dir.rglob("*")):
            if item.is_file() and item.name != "backup_manifest.json":
                rel = item.relative_to(backup_dir).as_posix()
                manifest_files[rel] = _sha256(item)

        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_db": live_db.name,
            "pre_backup_counts": pre_counts,
            "active_version_at_backup": v2_dir.name,
            "files": manifest_files,
        }
        manifest_path = backup_dir / "backup_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        # 3. Simulate total corruption/loss of live DB and active model pointer
        for suffix in ("-wal", "-shm"):
            sidecar = live_db.with_name(live_db.name + suffix)
            sidecar.unlink(missing_ok=True)
        live_db.write_bytes(b"CORRUPTED-LIVE-DATABASE-BYTES" * 16)
        model_path.with_suffix(".active").unlink(missing_ok=True)
        shutil.rmtree(model_path.with_suffix(".versions"), ignore_errors=True)

        # Verify corruption is real before restoring
        corruption_detected = False
        try:
            with closing(sqlite3.connect(live_db)) as conn:
                check = conn.execute("PRAGMA integrity_check").fetchall()
                corruption_detected = check != [("ok",)]
        except sqlite3.DatabaseError:
            corruption_detected = True
        if not corruption_detected:
            raise RuntimeError("Failed to simulate live database corruption")

        # 4. Restore from backup & verify SHA-256 manifest, integrity_check, and row counts
        loaded_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        sha256_mismatches = []
        for rel, expected_hash in loaded_manifest["files"].items():
            actual_hash = _sha256(backup_dir / rel)
            if actual_hash != expected_hash:
                sha256_mismatches.append(rel)
        if sha256_mismatches:
            raise RuntimeError(f"Backup SHA-256 mismatch: {sha256_mismatches}")

        for suffix in ("-wal", "-shm"):
            live_db.with_name(live_db.name + suffix).unlink(missing_ok=True)
        shutil.copy2(backup_db, live_db)
        shutil.copytree(backup_models_dir, model_path.with_suffix(".versions"))
        shutil.copy2(backup_active, model_path.with_suffix(".active"))

        with closing(sqlite3.connect(live_db)) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
        integrity_ok = integrity == [("ok",)]
        if not integrity_ok:
            raise RuntimeError(f"Restored DB failed PRAGMA integrity_check: {integrity}")

        post_counts = _row_counts(live_db)
        counts_match = post_counts == pre_counts
        if not counts_match:
            raise RuntimeError(f"Row count mismatch after restore: expected {pre_counts}, got {post_counts}")

        # 5. Verify deterministic model rollback: v2 -> v1
        active_after_restore = artifacts.active_version(model_path)
        active_id_before = _active_model_id(model_path)
        if active_after_restore != v2_dir or active_id_before != "dr-model-v2":
            raise RuntimeError(f"Expected restored active model v2 ({v2_dir.name}), got {active_after_restore}")

        # Re-activate v2 explicitly via atomic_write, verify, then roll back to v1 via atomic_write
        artifacts.atomic_write(model_path.with_suffix(".active"), v2_dir.name.encode("ascii"))
        if artifacts.active_version(model_path) != v2_dir:
            raise RuntimeError("Failed to activate model v2")

        artifacts.atomic_write(model_path.with_suffix(".active"), v1_dir.name.encode("ascii"))
        rolled_back_dir = artifacts.active_version(model_path)
        rolled_back_id = _active_model_id(model_path)
        rollback_ok = rolled_back_dir == v1_dir and rolled_back_id == "dr-model-v1"
        if not rollback_ok:
            raise RuntimeError(f"Rollback failed: expected {v1_dir.name}/dr-model-v1, got {rolled_back_dir}/{rolled_back_id}")

        return {
            "passed": True,
            "mode": "synthetic / isolated temporary SQLite & model artifact layout",
            "manifest_files_verified": len(loaded_manifest["files"]),
            "sha256_mismatches": sha256_mismatches,
            "corruption_simulated": corruption_detected,
            "integrity_check": "ok" if integrity_ok else "failed",
            "pre_backup_counts": pre_counts,
            "post_restore_counts": post_counts,
            "counts_match": counts_match,
            "model_rollback": {
                "v1_version": v1_dir.name,
                "v2_version": v2_dir.name,
                "restored_active_version": active_after_restore.name,
                "restored_active_model_id": active_id_before,
                "rolled_back_version": rolled_back_dir.name,
                "rolled_back_model_id": rolled_back_id,
                "ok": rollback_ok,
            },
        }
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=None, help="Optional directory for DR verification artifacts")
    args = parser.parse_args()
    result = verify_backup_and_rollback(args.work_dir)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
