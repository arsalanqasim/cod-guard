# Merchant onboarding and operational checks

## Staging checklist

1. Follow [merchant setup](MERCHANT_PLATFORM.md) in a separate environment. Use an isolated inbox, disposable store, separate encryption keys and a restricted runtime role. Keep COD_GUARD_LIVE_BUYER_CONTACT=0.
2. Sign in via the inbox, create a store and invite a reviewer. Verify a reviewer cannot administer connections. Issue a scoped orders:write key and record its owner and rotation date.
3. Submit a synthetic order to /v1/orders. Expect 201, identical content and 200 on exact replay, and 409 if reusing the key with a changed payload. A second store must see 404 for the first store's private order. Revoke the test key and confirm further writes fail.
4. Run the service suite with disposable PostgreSQL and Redis, the restore drill below and the mocked WhatsApp outage tests. Stop on any unexpected authorization, duplicate send, missing row, or failed health check.
5. Before any live rollout, rehearse key restoration separately, reconcile provider charges, establish a recovery objective and test provider approval, opt-out and alert delivery in a sandbox. Require an operator to approve activation. These local tests cannot establish live availability or merchant savings.

## Repeat the PostgreSQL drill

Use a dedicated local PostgreSQL 17 Docker container with a loopback-only port. The admin DSN must point to the same disposable cluster as the container. Docker exec must allow the postgres user to run pg_dump and pg_restore inside it. The script creates fresh randomly named databases and a restricted role, captures email locally and disables buyer contact. Never provide an existing merchant cluster. The test suite and its dependencies must be installed.

Set COD_GUARD_TEST_ADMIN_DSN privately, set COD_GUARD_DRILL_CONTAINER to the container name, then run:

    python scripts/postgres_drill.py

Four independent signed-in clients issue ten synthetic orders each, reusing the same external IDs across stores. Every order is retried once. The drill compares every restored order column and checks row visibility through the runtime role. The dump stays in memory. Dispose of the container after the run, including after interruption.

Local Windows Docker Desktop result with FastAPI TestClient and PostgreSQL 17: 80 calls, 40 unique orders, 26.94 requests/s and nearest-rank p95 of 191.49 ms. A separate 1.77 seconds covered dump, restore into a second database and verification. This short run excludes network ingress, external messaging, cross-host recovery and key recovery. Treat timings as a single observation.

## Request and worker traces

Enable COD_GUARD_TRACE=1 on the API and workers and route the cod_guard.trace logger at INFO to a restricted log sink. Match the generated X-Trace-Id response header to the parent of voice.enqueued. Use its trace_id to find voice.started and voice.returned or voice.exception on the worker. A return means the handler returned normally. Inspect job status for the actual business result. Retries can produce multiple starts. The events exclude request bodies, paths, tenant IDs and raw job IDs. Disable tracing by default and limit retention.

## Cost planning

    python scripts/order_budget.py --orders 1000 --fixed 30 --messages 800 --rate 0.05

Illustrative output is 0.0700 currency units per order. Use one period and currency. Sum hosting, storage, monitoring and other fixed expenses and supply a blended rate per billed message. Divide fixed expenses plus message spend by unique orders, excluding retries from the order count. Reconcile input values with actual invoices before quoting any customer.
