"""Opt-in synthetic Postgres drill. Requires a disposable local Docker cluster."""
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_merchant_platform as fixture


class Drill(fixture.MerchantPlatformTests):
    def runTest(self):
        owners = [self.client() for _ in range(4)]
        tenants = [self.signin(c, f"drill{i}@example.test", name=f"Shop {i}") for i, c in enumerate(owners)]
        keys = [self.machine_headers(c, "orders:write")[0] for c in owners]

        def submit(i):
            timings = []
            for n in range(10):
                payload = {"order_id": f"WEB-{n}", "customer_name": "Sample Buyer", "product": "Shirt",
                           "phone": "03001234567", "city": "Lahore", "amount_pkr": 2500, "items_count": 2}
                headers = keys[i] | {"Idempotency-Key": f"synthetic-{n}"}
                responses = []
                for expected in (201, 200):
                    start = perf_counter()
                    response = owners[i].post("/v1/orders", headers=headers, json=payload)
                    timings.append((perf_counter() - start) * 1000)
                    self.assertEqual(response.status_code, expected)
                    responses.append(response.json())
                self.assertEqual(*responses)
            return timings

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            times = sorted(x for group in pool.map(submit, range(4)) for x in group)
        duration = perf_counter() - start
        container = os.environ["COD_GUARD_DRILL_CONTAINER"]
        prefix = ["docker", "exec", "-i", container]
        target = self.database + "_restore"
        with psycopg.connect(self.admin_dsn, autocommit=True) as db:
            rows = db.execute("SELECT * FROM cod_guard.orders ORDER BY tenant_id,order_id").fetchall()
            self.assertEqual(len(rows), 40)
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))

        def cleanup_restore():
            with psycopg.connect(self.admin_dsn, autocommit=True) as db:
                db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target)))

        self.addCleanup(cleanup_restore)
        start = perf_counter()
        dump = subprocess.check_output(prefix + ["pg_dump", "-U", "postgres", "-Fc", self.database])
        subprocess.run(prefix + ["pg_restore", "-U", "postgres", "--exit-on-error", "-d", target],
                       input=dump, check=True)
        with psycopg.connect(make_conninfo(self.admin_dsn, dbname=target)) as db:
            self.assertEqual(rows, db.execute("SELECT * FROM cod_guard.orders ORDER BY tenant_id,order_id").fetchall())
        with patch.dict(os.environ, COD_GUARD_DATABASE_URL=make_conninfo(self.runtime_dsn, dbname=target)):
            for tenant in tenants:
                with fixture.tenant_connection(tenant) as db:
                    visible = db.execute("SELECT tenant_id FROM orders").fetchall()
                    self.assertEqual([r["tenant_id"] for r in visible], [tenant] * 10)
        print(f"80 requests, 40 rows, {80/duration:.2f} req/s, p95 {times[75]:.2f} ms, "
              f"dump + restore + checks {perf_counter()-start:.2f} s")


if __name__ == "__main__":
    if not os.getenv("COD_GUARD_TEST_ADMIN_DSN") or not os.getenv("COD_GUARD_DRILL_CONTAINER"):
        sys.exit("Set the disposable test DSN and container name first.")
    result = unittest.TextTestRunner().run(unittest.TestSuite([Drill()]))
    sys.exit(int(not result.wasSuccessful()))
