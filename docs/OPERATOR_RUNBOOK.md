# COD-Guard Operator Runbook

Operational checklist, SLO alert playbooks, drift response, backup/restore verification, and merchant lifecycle procedures for COD-Guard.

Related references: [HOSTING.md](HOSTING.md) · [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md) · [WHATSAPP_CLOUD.md](WHATSAPP_CLOUD.md) · [SHADOW_INTAKE.md](SHADOW_INTAKE.md)

---

## 1. Staging Readiness Checklist

Complete every gate **before** connecting a live storefront or enabling `COD_GUARD_LIVE_BUYER_CONTACT=1`:

- [ ] **Secrets & isolation:** `COD_GUARD_AUTH_KEY` (≥43 random chars), `COD_GUARD_DATA_KEYS` (AES-256-GCM keyring), `COD_GUARD_OPERATORS`, SMTP credentials, and connector secrets injected via secret manager. No `.env` files, keys, or private CSVs committed to Git.
- [ ] **TLS & proxy hygiene:** HTTPS enforced on `COD_GUARD_PORTAL_ORIGINS` and `COD_GUARD_PUBLIC_API_BASE`. Uvicorn launched with `--no-access-log`. Reverse proxy strips/redacts `Authorization`, request bodies, and query strings (Meta webhook `hub.verify_token` travels in query string).
- [ ] **Database & RLS:** PostgreSQL 17 provisioned with `python scripts/platform_database.py --runtime-role <runtime-login>` using `COD_GUARD_MIGRATION_DATABASE_URL`. Runtime API/worker processes use the **ordinary non-owner login** (`COD_GUARD_DATABASE_URL`) so Row-Level Security (RLS) is enforced. Confirm TLS on remote DB connections.
- [ ] **Encrypted PII at rest:** Sample row inspection verifies ciphertext (not plaintext) for buyer name, phone, city, attribution, reply text, and voice job payloads. Confirm `COD_GUARD_DATA_KEYS` keyring backup is stored **separately** from database snapshots.
- [ ] **Redis & workers:** Authenticated, TLS-protected Redis (`COD_GUARD_REDIS_URL`). Dedicated Celery workers running (`control` concurrency=1, `voice` concurrency=2, `integrations` concurrency=2) and **exactly one** `beat` instance. Offline Whisper cache verified under `data/whisper/`.
- [ ] **Health & readiness probes:** `GET /health` returns `200` (process liveness) and `GET /ready` returns `200` (DB readable, active model valid, evaluation JSON + rendered Markdown match). Confirm anonymous `GET /orders` returns `401`.
- [ ] **Backup & restore drill:** Run `python scripts/verify_backup_restore.py` and verify checksum parity and post-restore readiness.
- [ ] **CI green:** Full unit test suite, merchant platform PG+Redis integration suite (`tests/test_merchant_platform.py`), replay test (`scripts/replay_reliability.py`), and `ruff` checks pass on the deploy commit.
- [ ] **Live contact gate default-off:** Keep `COD_GUARD_LIVE_BUYER_CONTACT` unset/`0` and `business_verified: false` until Meta template approval, webhook signatures, and opt-in capture are tested in a sandbox/test WABA.

---

## 2. Observability Endpoints & Key Metrics

### `GET /metrics/prometheus`
Exposes Prometheus-format counters and latency histograms for scraping:

| Metric | Type | Operational Use |
| --- | --- | --- |
| `cod_guard_http_requests_total` | Counter | Track request volume and HTTP status codes (2xx/4xx/5xx) |
| `cod_guard_http_request_duration_ms` | Histogram / Summary | Compute API p50/p95/p99 latency and SLA burn |
| `cod_guard_webhook_events_total` | Counter | Monitor Shopify, WooCommerce, WhatsApp, and courier callback intake & signature rejections |
| `cod_guard_verification_events_total` | Counter | Track outbound prompts, timeouts, confirmations, denials, and `UNCLEAR` review fallbacks |
| `cod_guard_risk_predictions_total` | Counter | Monitor prediction throughput across `GREEN` / `AMBER` / `RED` bands and model versions |

### `GET /ops/alerts`
The current API process evaluates HTTP errors, histogram p95, signature failures and provider timeouts over the most recent 300 one-second buckets, including the current second. Old events expire even when traffic stops. Restarting the process clears the window. Readiness and the requesting tenant’s queue conflict count are current checks. Prometheus counters remain cumulative. For a fleet-wide view, aggregate counter changes across workers in Prometheus.

Active alert conditions:

| Alert Trigger | Threshold | Severity | Immediate Action |
| --- | --- | --- | --- |
| `5xx_error_rate` | `> 5%` | Page | Check API error logs (without PII), DB connectivity, and recent deploy; roll back if correlated with release. |
| `http_p95_ms` | `> 500` ms | Warn/Page | Inspect slow SQL queries, PG connection saturation, lock contention, or CPU throttling; check `GET /metrics/prometheus`. |
| `invalid_signature_spike` | `>= 10` | Warn | Verify whether a merchant rotated Shopify/WooCommerce/Meta webhook secrets, or if traffic is spoofed/replayed; never disable signature checks. |
| `provider_timeout_rate` | `> 20%` | Page | Pause outbound retries for impacted sender; verify Meta Graph API / Twilio / courier uptime. **Never blindly resend unknown WhatsApp attempts** — wait for signed status callback reconciliation. |
| Readiness down (`/ready != 200`) | Any `503` | Page | Read failure code: `state_unavailable` (DB unreachable), `model_unavailable` (missing/corrupt active pointer), or `evaluation_unavailable` (evaluation JSON/Markdown mismatch). Remove instance from load balancer until resolved. |
| `queue_conflicts` | `>= 10` | Warn | Inspect `storefront_dispatch_conflict` audit events and orders with `storefront_conflict=true`; confirm whether storefront edits/cancellations arrived after explicit decisions or if webhook ordering lagged. |

### `GET /monitoring/model`
Evaluates feature drift, prediction distribution shifts, missingness, and outcome degradation relative to the active model's reference baseline:

| Drift Signal | Metric | Meaning & Playbook |
| --- | --- | --- |
| Order amount drift | **PSI** (Population Stability Index) | High PSI means AOV/price distribution shifted (e.g., seasonal sale, new product tier, currency inflation). Verify intake unit consistency (PKR vs paisa/USD). |
| City distribution drift | **JSD** (Jensen-Shannon Divergence) | Indicates geographic expansion or new ad campaign targeting different city tiers. Check city normalization before retraining. |
| Risk-band drift | **JSD** | Large shift in `GREEN`/`AMBER`/`RED` proportions suggests upstream feature bugs, fraud spike, or policy mismatch. Audit recent sample decisions. |
| Missing features | Missing-rate increase | Missing risk features force orders into `AMBER` verification (safe fallback). Inspect storefront mapper (Shopify/WooCommerce/ERP fields) for dropped columns. |
| Outcome degradation | Precision / Recall / Failure-rate shift | Wait for settled courier outcomes (avoid censoring bias on in-transit orders). Keep `serving_policy` guarded; evaluate candidate retrain offline via `scripts/train_seller_risk.py` in shadow mode before promoting. |

---

## 3. Worker Lease Expiry & Queue Backlog Recovery

1. **Check worker health & queues:** Confirm all Celery workers (`control`, `voice`, `integrations`) and single `beat` process are running and connected to Redis.
2. **Inspect stuck jobs / lease expiries:** Query PostgreSQL job tables for aged queued jobs or rows hitting repeated lease expiry. (Voice uploads automatically clear raw audio on completion and expire old results.)
3. **Relay recovery:** Lost Redis deliveries are re-enqueued by the PostgreSQL relay loop — verify `control` worker (`concurrency=1`) is alive and not deadlocked.
4. **Prevent duplicate side effects:** Integration workers check consent, current buyer phone, storefront state, and decision revision before sending. Uncertain outbound sends are surfaced for human review and **not** automatically retried.
5. **Voice worker backlog:** If Whisper CPU saturation slows `voice` queue, scale `voice` worker replicas (keep `control` at `concurrency=1` and `beat` at `1` instance). Do not lower operator timeout gates in a way that drops transcripts silently.
6. **Stuck jobs after outage:** Once Redis/DB recovers, confirm queued backlog drains without elevated `provider_timeout_rate` or `queue_conflicts`. Document incident window and any manually reconciled orders.

---

## 4. Operational Procedures

### 4.1 Backup & Restore Verification

- **SQLite single-host online snapshot:**
  ```powershell
  python scripts/backup_state.py <path/to/state.sqlite3> <path/to/new-snapshot.sqlite3>
  ```
  Uses SQLite's online backup API and runs `PRAGMA integrity_check` before accepting the snapshot. Store model version directories alongside state snapshots.
- **Automated restore & checksum drill:**
  ```powershell
  python scripts/verify_backup_restore.py
  ```
  Run on staging before launch and after schema/storage upgrades.
- **PostgreSQL merchant platform backups:**
  - Take automated encrypted PG snapshots with PITR enabled.
  - Back up `COD_GUARD_DATA_KEYS` and `COD_GUARD_AUTH_KEY` in a **separate** secret vault — losing historical keys makes restored ciphertext unreadable.
  - Rehearse full restore into an isolated database, confirm row counts, phone masking, ciphertext-at-rest, and `/ready` = `200`.

### 4.2 Model Version Rollback Procedure

1. Identify the last known-good version directory under `data/model.versions/` (or configured `COD_GUARD_DATA_DIR/model.versions/`).
2. Verify that the target version directory contains its model bundle, matching evaluation JSON, and rendered Markdown (required by `/ready`).
3. Atomically switch the active model pointer (`model.active`) back to the prior version ID (preserving the rolled-back version for post-mortem inspection).
4. Restart or reload the API process if required by deployment topology, then verify:
   - `GET /ready` returns `200` (not `evaluation_unavailable` or `model_unavailable`).
   - `GET /metrics/prometheus` shows `cod_guard_risk_predictions_total` emitting the rolled-back model version.
   - `GET /monitoring/model` loads without schema mismatch.
5. Record the rollback reason, affected time window, and decision revisions scored by the reverted model.

### 4.3 PII Key Rotation (`COD_GUARD_DATA_KEYS`)

`COD_GUARD_DATA_KEYS` uses a JSON keyring for AES-256-GCM authenticated encryption:
```json
{"active":"v2","keys":{"v1":"<old-base64-32-bytes>","v2":"<new-base64-32-bytes>"}}
```
1. Generate a new 32-byte random key and Base64-encode it.
2. Add the new ID (e.g., `v2`) alongside existing keys (`v1`) in the secret manager, keeping `active: "v1"` briefly while rolling secrets if needed.
3. Set `active: "v2"` and perform a rolling restart of all API processes and Celery workers so every writer uses `v2`.
4. **Never delete `v1`** while any live row or retained backup snapshot still references `v1` ciphertext.
5. Verify a new write encrypts under `v2`, an old record still decrypts under `v1`, and the updated keyring is backed up separately from database snapshots.
6. Only retire `v1` after all rows have been re-encrypted and every backup referencing `v1` has aged out of retention.

### 4.4 Reply Retention Purge

Run daily (cron / scheduled task) to remove expired raw buyer reply bodies and voice transcripts while retaining decisions and audit metadata:

```powershell
# SQLite / single-host (uses COD_GUARD_REPLY_RETENTION_DAYS, default 30)
python scripts/purge_replies.py --days 30 --state <path/to/state.json>

# PostgreSQL multi-tenant (tenant ID required)
python scripts/purge_replies.py --days 30 --tenant <tenant-id>
```
Verify the `purge_replies` audit entry is recorded for each processed tenant. Apply equivalent retention windows to SQLite snapshots, exported reply CSVs, and PG backups.

### 4.5 Merchant Onboarding Checklist

1. Create/verify owner account via email OTP (`POST /auth/email/start` → `POST /auth/email/complete` with `store_name`).
2. Invite staff with least-privilege roles (`ops` for queue/verification, `packer` for approved conflict-free dispatch only).
3. Connect storefront in **Connections** (Shopify OAuth/App Bridge or WooCommerce REST + webhooks, or issue scoped ERP `orders:write` key).
4. Start in **shadow / advisory mode** first — do not enable fulfillment holds until hold/release behavior is verified on test orders.
5. Verify courier tracking links (TCS token or normalized `POST /v1/courier-events` with `courier:write` key).
6. For live WhatsApp: confirm Meta Business verification, `APPROVED` + `UTILITY` template match, signed quick-reply button round-trip, and explicit buyer opt-in capture before setting `business_verified: true` and `COD_GUARD_LIVE_BUYER_CONTACT=1`.
7. Document merchant escalation contact and scheduled `purge_replies.py` retention job.

### 4.6 Clean Disconnect Checklist

1. Disable live buyer contact for the tenant (`business_verified: false` / revoke sender).
2. Disable storefront fulfillment holds **only after** reviewing and resolving every open COD-Guard-placed hold so genuine orders are not stranded.
3. Revoke API keys (`orders:write`, `courier:write`), webhook destinations, and OAuth tokens.
4. Confirm pending Celery jobs for the tenant are drained or cancelled.
5. Export any merchant-authorized historical records/audit logs before archival or deletion.

### 4.7 Shopify Privacy Redaction Checklist

Subscribe all three mandatory webhooks to `<public API base>/providers/shopify/privacy`:

- **`customers/data_request`:**
  1. Confirm HMAC signature verification passed (recorded by webhook handler).
  2. Owner downloads the verified request data export from the portal.
  3. Deliver to merchant/buyer per store privacy process and mark the request complete in COD-Guard.
- **`customers/redact`:**
  1. Verify integration worker redacted linked orders for the specified customer.
  2. Flag any retained offline exports, CSV imports, or backup snapshots for expiry handling per the store's privacy policy.
  3. Record completion audit status.
- **`shop/redact`:**
  1. Confirm integration worker removed order records for the uninstalled store.
  2. Confirm webhook subscriptions, tokens, and active fulfillment holds are cleared.
  3. Note encrypted backup retention expiry schedule so removed store data ages out without restoration leaks.
