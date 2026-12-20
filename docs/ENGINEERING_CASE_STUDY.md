# Engineering Case Study: COD-Guard

**Pre-Dispatch Refusal-Risk Intelligence, Multilingual Buyer Verification & Outcome Learning for Pakistani Cash-on-Delivery E-Commerce**

> **Transparency Note:** All ML metrics cited below are measured on a **hash-locked synthetic benchmark** (`1,184` held-out orders) alongside public external studies. No live merchant savings, production uptime, or real-world fraud detection claims are made prior to consenting seller pilots.

---

## 1. Problem Framing: Pakistan COD Economics

Cash-on-Delivery dominates Pakistani e-commerce, turning every unverified or refused parcel into a **two-way logistics loss** (forward shipping + return fee + locked inventory).

In the **OrderNation *State of Online Shopping Pakistan 2026*** study (~170,000 orders at one large retailer across mixed measurement windows):
- **37.3%** of COD orders were cancelled.
- **19.4%** of shipped value returned to the seller.
- Roughly **49 of every 100 COD orders** (49–57 across windows) ended in cash collected.

Most confirmation tools stop at "send a WhatsApp message and click confirm." They do not score pre-dispatch risk, safely route ambiguous Roman Urdu/Urdu replies, freeze decision revisions against late async updates, or close the loop with settled courier outcomes.

COD-Guard models the full pre-dispatch loop:

```text
Storefront / DM / CSV
        │
        ▼
  Signed Intake (idempotent) ──► Risk Engine (rules + ML) ──► Decision Gate
                                        ▲                    (SHIP / VERIFY_FIRST / HOLD)
                                        │                           │
                                Retraining (versioned)              ▼
                                        ▲                 WhatsApp / Urdu Voice
                                        │                   (safe fallback)
                                        │                           │
                                  Courier Outcomes ◄─────── Dispatch & Delivery
                             (delivered/returned/refused)
```

---

## 2. Honest Benchmark Interpretation

Published from a deterministic, hash-locked split (`b03474a56979d6f86a0b1794ddaefcd2d4925ab63ea1f622942c3211854719b7`, see [BENCHMARK.md](BENCHMARK.md) and [EVAL_REPORT.md](EVAL_REPORT.md)):

- **Dataset:** `6,000` synthetic COD orders (`3,552` train / `1,184` validation / `1,184` locked test / `80` reserved demo). Generator targets ~51% non-collection (empirical `50.70%`).
- **Model:** `cg-0328b4106253` (`regularized_gradient_boosting`, v1), threshold `0.50` chosen on **validation only**.
- **Pre-reply held-out test metrics (`N = 1,184`, `AMBER`/`RED` = positive flag):**
  - Confusion matrix: `TP = 245`, `FP = 96`, `FN = 356`, `TN = 487`
  - **Precision:** `71.85%` | **Recall:** `40.77%`
  - **FPR:** `16.47%` (96/583 genuine orders flagged) | **FNR:** `59.23%` (356/601 failed orders passed)
- **Illustrative cost comparison (`C_FN = PKR 650`, `C_FP = PKR 450`):**
  - Ship everything: `PKR 390,650`
  - Two-signal rules only: `PKR 293,800`
  - Served policy (rules + ML): `PKR 274,600`
  - Block any adverse signal: `PKR 259,800` (`71.5%` FPR!)

### Why `AMBER`/`RED` Triggers Verification — Not Blind Cancellation
1. **A `16.47%` false-positive rate cannot safely auto-cancel genuine buyers.** Flagging triggers buyer *verification*, giving legitimate orders a fast recovery path via confirmation while keeping denial stops intact.
2. **Low recall (`40.77%`) is an intentional two-signal policy trade-off** designed to avoid blocking orders on a single weak signal (e.g., high cart value alone).
3. **Cost-sensitivity check ([COST_SENSITIVITY.md](COST_SENSITIVITY.md)):** Replacing the assumed `PKR 50` verification cost with live Meta Pakistan Utility pricing (`$0.0150` ≈ **PKR 4.15/message**) widens the verify-optimal band to `[22.19%, 98.46%]`. That **debunks** the naive pitch *"ML saves WhatsApp spend"* — the real job of the risk model is managing **buyer drop-off friction, dispatch delays, and human/IVR effort**.

---

## 3. Architecture & Reliability Design

### Signed Ingestion & Idempotency
- Shopify (`orders/create` + lifecycle updates) and WooCommerce connect via **HMAC-signed webhooks** with timestamp ordering so stale replays cannot reopen cancelled orders.
- Custom sites/ERPs integrate via `POST /v1/orders` with `Idempotency-Key` — exact replays return the original receipt; reusing a key with a modified payload returns HTTP `409`.
- Reproduced locally with `python scripts/replay_reliability.py` (duplicate webhook queueing `1 → 0`, invalid signature `401`, duplicate reply dedupe).

### Decision Revision Freezing & Conflict Detection
- Every decision stores a **monotonically increasing revision, timestamp, and actor**.
- A late async transcription or delayed callback **cannot silently overwrite a newer operator decision**.
- First settled courier outcome freezes the decision revision used for evaluation.
- Post-decision storefront edits or cancellations raise `storefront_conflict=true`, `needs_review=true`, and log a `storefront_dispatch_conflict` audit event.

### Scoped, Conditional Multilingual Reply Protection
Real Pakistani buyers mix English, Roman Urdu, and Urdu script — and frequently send conditional or partial-order answers. `backend/app/verification.py` and `backend/app/buyer_intent.py` enforce **exact normalized whole-order matching** rather than fragile keyword/substring matching:
- `"Confirm"`, `"Haan"`, `"Bhej dein"`, `"بھیج دیں"` → `CONFIRM` (`SHIP`)
- `"Cancel"`, `"Nahi"`, `"Order cancel kar dein"`, `"آرڈر کینسل کریں"` → `DENY` (`HOLD_CANCEL`)
- `"Confirm without the blue shirt"` (scoped), `"Cancel after 5pm"` (time-bound), `"No cancel"` / `"Confirm nahi, ruko"` (ambiguous/negated) → **`UNCLEAR` / `NEEDS_REVIEW`** routed to a human operator.

Offline Urdu voice transcription runs on CPU INT8 (`faster-whisper` `small`). On 12 held-out Google FLEURS Urdu read-speech clips, Whisper Small measured `31.38%` WER and abstained safely (`UNCLEAR`) on `12/12` clips ([VOICE_ACCURACY.md](VOICE_ACCURACY.md)). On synthetic short replies, WER remained high (`89.47%` Whisper Small vs `68.42%` Urdu Sukhan non-commercial eval — [ROUND9_VOICE.md](ROUND9_VOICE.md)), so voice transcripts **always require human operator review** before committing a decision.

### WhatsApp Timeout Reconciliation
- Outbound sends require explicit per-channel consent records (`evidence_reference`), never inferred from checkout.
- A provider timeout returns HTTP `502` and leaves the attempt **unconfirmed**. Retrying while delivery status is unknown is blocked so buyers never receive duplicate spam; a later signed delivery webhook reconciles against the original attempt.

---

## 4. Multi-Tenant Merchant Platform

Designed to graduate cleanly from the single-host SQLite pilot to multi-tenant SaaS ([MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md)):

- **PostgreSQL 17 Row-Level Security (RLS):** Runtime API and workers use an ordinary non-owner database role; each transaction sets the active tenant context so cross-tenant reads are structurally blocked at the database layer.
- **Authenticated PII Encryption (AES-256-GCM):** Buyer name, phone, city, attribution, reply text, and voice job payloads are encrypted at rest using a versioned JSON keyring (`COD_GUARD_DATA_KEYS`) supporting zero-downtime key rotation. Keys are backed up separately from DB snapshots.
- **Role-Based Access Control (RBAC):** Email-OTP authenticated browser sessions with three roles:
  - `owner`: full access, invitations, connections, retained-reply exports, privacy redactions.
  - `ops`: order triage, buyer contact, verification overrides, outcomes.
  - `packer`: strictly approved, conflict-free orders awaiting dispatch (`order`, `product`, `city`, `quantity` only — no raw phones/replies).
- **Phone Masking & Audit:** Default list/detail views mask Pakistani mobile numbers; explicit `reveal_phone=true` logs a `phone_read` audit event.
- **Celery + Redis 8 Workers:** Separated queues for `control` (`concurrency=1`), `voice` (`concurrency=2`), and `integrations` (`concurrency=2`), plus one `beat` scheduler. PostgreSQL acts as the durable job source with lease expiry and retry relay so lost Redis deliveries recover cleanly.
- **Shopify Privacy Compliance:** Dedicated signed webhooks for `customers/data_request`, `customers/redact`, and `shop/redact`.

---

## 5. Observability, Drift Monitoring & Disaster Recovery

- **Prometheus Metrics (`GET /metrics/prometheus`):** HTTP request counts/latency histograms, webhook intake events, verification lifecycle events, and risk prediction counts by band/version.
- **SLO Alerts (`GET /ops/alerts`):** Active threshold checks for `5xx_error_rate > 5%`, `http_p95_ms > 500`, `invalid_signature_spike >= 10`, `provider_timeout_rate > 20%`, readiness failures, and `queue_conflicts >= 10`.
- **Model Drift Monitoring (`GET /monitoring/model`):** Tracks order amount **PSI**, city **JSD**, risk-band **JSD**, missing-feature spikes, and outcome degradation.
- **Backup, Restore & Rollback:** Online SQLite snapshots (`scripts/backup_state.py`), automated restore checksum verification (`scripts/verify_backup_restore.py`), daily reply retention purges (`scripts/purge_replies.py`), and deterministic pointer-based model rollback validated by `/ready`.

---

## 6. Honest Boundaries: Verified vs. Pilot-Required

| Verified in Controlled Tests | Requires Consenting Merchant Pilots |
| --- | --- |
| Signed webhook idempotency & stale-timestamp ordering | Real merchant RTO baseline across multiple Pakistani sellers |
| Timeout ambiguity blocking duplicate WhatsApp sends | Live Meta WABA template approval (`UTILITY` vs `MARKETING` billing) |
| Exact whole-order multilingual reply safety & conflict flags | Real buyer drop-off from verification friction & response rates |
| PG17 RLS tenant isolation & AES-256-GCM keyring encryption | Noisy real-world Urdu COD voice notes (vs read-speech FLEURS) |
| RBAC separation (`owner`/`ops`/`packer`) & masked phones | Daraz buyer phone availability (currently score-and-queue only) |
| Prometheus metrics, SLO alerts, drift math & backup restore | Courier rider fake-attempt (`CNA`) rates & direct PostEx/Leopards APIs |
| Concurrent reliability benchmark (`scripts/benchmark_reliability.py`) | Paid cloud uptime, SLA, and measured PKR savings vs control group |
