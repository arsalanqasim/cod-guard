# COD-Guard — Pre-Dispatch Intelligence, Order Economics & Buyer Trust for COD

[![Verify COD-Guard](https://github.com/arsalanqasim/cod-guard/actions/workflows/verify.yml/badge.svg)](https://github.com/arsalanqasim/cod-guard/actions/workflows/verify.yml)

COD-Guard is a pre-dispatch decision-support platform for cash-on-delivery (COD)
merchants in Pakistan. It brings incoming orders into one queue, evaluates risk
with transparent rule points and input-coverage diagnostics, helps staff verify
uncertain orders through multilingual communication, tracks delivery outcomes
and statement reconciliation, and gives buyers a private self-service desk and
opt-in Shopify connection lookup.

The platform is organized around three pillars:

- **Protect** — Order risk assessment, Pakistani structured address parsing
  (English, Roman Urdu & Urdu script), WhatsApp/call verification, offline Urdu
  voice transcription with staff review, and failed-delivery recovery workflows
  with structured failure categories.
- **Intelligence** — Time-ordered storefront feature history, cohort diagnostics
  and missing-input reporting, profit-aware heuristic action comparison,
  statistical courier benchmarks (Wilson 95% intervals), owner-only courier
  statement reconciliation, standalone 90-day historical loss audits, persistent
  cost profiles, operational usage metrics, and trial cohort comparisons.
- **Trust** — A buyer-facing desk at `/buyer` for opt-in `myshopify.com` and
  website URL store lookups with transaction-backed report cards, embeddable
  SVG trust badges, and expiring 48-hour private order links with structured
  complaint categories and encrypted seller responses.
- **Muse AI Agent (MCP)** — Connect **Muse** from your phone via the scoped
  MCP gateway ([`scripts/cod_guard_mcp.py`](scripts/cod_guard_mcp.py),
  [`MCP_AGENT.md`](docs/MCP_AGENT.md)) for queue summaries, order/profit
  inspection, direct guarded Urdu/Roman Urdu/English WhatsApp Q&A inside Meta's
  24-hour window, and explicit single-use `approval_token` confirmation for any
  money, discount, refund, dispatch, or order-state action.

> **Transparency.** The [public benchmark](docs/BENCHMARK.md) is generated from
> a hash-locked synthetic test split under a written
> [metric protocol](docs/METRIC_PROTOCOL.md). Synthetic results do **not**
> establish Shopify, WooCommerce, Daraz, or live merchant performance. No
> real-merchant outcomes or savings have been measured. See
> [FEATURE_STATUS.md](docs/FEATURE_STATUS.md) for the exact status of every
> capability across operating modes.

**Start exploring:**
[Offline Walkthrough](presentation/cod-guard-walkthrough.html) ·
[Merchant Economics Calculator](reports/commercial-readiness/merchant-economics.html) ·
[Feature Status](docs/FEATURE_STATUS.md) ·
[Market Research](docs/MARKET_RESEARCH.md) ·
[Competitor Appendix](docs/MARKET_COMPETITORS.md) ·
[Interactive Sandbox](reports/commercial-readiness/sandbox.html) ([raw download](https://raw.githubusercontent.com/arsalanqasim/cod-guard/main/reports/commercial-readiness/sandbox.html))

## Operating modes

COD-Guard keeps its commercial architecture and its evaluation environments
explicitly separated:

| Mode | Purpose | Entry point & docs |
| --- | --- | --- |
| **Merchant Platform** (canonical) | Multi-merchant SaaS foundation: FastAPI, PostgreSQL 17 (RLS, schema v5), Redis 8, Celery workers + Beat, React portal & `/buyer` | `python scripts/local_stack.py up` or `start-cod-guard.bat` · [MERCHANT_PLATFORM.md](docs/MERCHANT_PLATFORM.md) |
| **Single-Host Pilot** | Operator-provisioned single-tenant SQLite integration pilot | `python scripts/run_host.py --bootstrap` · [HOSTING.md](docs/HOSTING.md) |
| **Synthetic Exhibition Baseline** | Deterministic 6,000-order benchmark & baseline model v1 | `python scripts/build_demo.py` · [BENCHMARK.md](docs/BENCHMARK.md) |
| **Offline Presentation** | Self-contained interactive product walkthrough & economics calculator | [`presentation/cod-guard-walkthrough.html`](presentation/cod-guard-walkthrough.html) |

## Why it exists

In the OrderNation *State of Online Shopping Pakistan 2026* study (~170,000
placed orders and ~127,000 shipment outcomes across two measurement windows at
one retailer), 37.3% of COD orders were cancelled and 19.4% of shipped value
came back — leaving roughly **49–57 cash collections per 100 COD orders**
depending on the modeled window. Sellers pay courier freight on failed trips.
COD-Guard supports the full operational loop while keeping the merchant
responsible for dispatch decisions:

```text
intake ──► feature coverage ──► rules (+ ML if complete) ──► verify / review ──► courier & recovery
   ▲                                                                                   │
   │                                                                           outcome + statement
   │                                                                                   ▼
   └──── shadow seller model (evaluated offline, never auto-promoted) ◄── corroborated records
```

## Key capabilities & honest boundaries

- **Multi-channel intake in one queue.** Merchant Platform supports Shopify
  OAuth (with optional GraphQL fulfillment holds and privacy webhooks),
  WooCommerce authorization/webhooks/polling, custom ERP `POST /v1/orders` with
  `Idempotency-Key`, and CSV/Social DM imports. Daraz remains a read-only spike
  until buyer-phone access is verified ([DARAZ_SPIKE.md](docs/DARAZ_SPIKE.md)).
- **Explainable risk, Pakistani address parsing & profit-aware comparison.**
  The order pane separates deterministic **rule points** (`0–100`), **learned ML
  probability** (skipped whenever required features are missing — standard
  storefront payloads lack at least one synthetic-only input), time-ordered
  merchant history (`merchant_feature_history`), structured Pakistani address
  fields (area, sector, phase, block, house, street, landmark, map pin), and
  expected contribution per action (`GET /merchant/orders/{id}/profit-advice`,
  explicitly tagged `heuristic_prior` vs `learned_model`). See
  [INTELLIGENCE.md](docs/INTELLIGENCE.md).
- **Controlled verification & Urdu voice review.** WhatsApp Cloud API utility
  templates and Twilio Urdu keypad calls require provider setup and recorded
  buyer consent. Deterministic rules commit only unambiguous whole-order text
  or button replies; scoped, conditional, or time-bound replies go to staff.
  Offline Whisper transcribes Urdu audio notes, and **merchant voice
  transcripts always require staff review** before any decision changes.
- **Failed-delivery recovery & courier intelligence.** Unsuccessful courier
  attempts (`POST /v1/courier-attempts`) record structured `failure_category`
  taxonomy separately from buyer refusal labels. Staff track reason, approval,
  and manual courier handoff, while `GET /merchant/intelligence/couriers`
  reports historical delivery rates, Wilson 95% intervals, average freight, and
  low-sample (`<20`) warnings.
- **Financial truth before savings claims.** Owners can save persistent cost
  profiles (`GET/PUT /merchant/finance/costs`), run standalone 90-day
  historical loss audits (`POST /merchant/finance/loss-audit`), reconcile
  normalized courier statement CSVs against linked orders, inspect tenant
  operational usage (`GET /merchant/ops/usage`), compare externally assigned
  trial groups (contribution per 100 eligible orders), and model monthly or
  per-order economics. Real `seller_savings_pkr` and `measured_improvement`
  deliberately stay `null` until measured on consenting pilot stores. See
  [FINANCE.md](docs/FINANCE.md).
- **Buyer Desk (`/buyer`) & embeddable trust badges.** Buyers can look up an
  opted-in `myshopify.com` or website URL to see verification level, observation
  window, corroborated deliveries, resolved/open complaints, and graduated
  neutral notices (neutral result for unknown/unlisted stores). Participating
  stores can enable an XSS-safe dynamic badge (`GET /buyer/badge/{shop}.svg`).
  Expiring 48-hour private order links support structured complaint categories
  and encrypted seller responses. Arbitrary trust scores, public reviews, and
  independent business-document verification remain planned pending evidence,
  moderation, and legal review. See [BUYER.md](docs/BUYER.md).
- **Shadow seller-specific model training.** COD-Guard records courier
  outcomes, prepares eligible seller-specific training data (with
  staff-corroborated refusals), and evaluates updated risk models in **shadow
  mode** via `scripts/train_seller_risk.py` before any deployment decision.
  Serving continues to use the established policy. The synthetic demo
  retraining route is separate and restricted to the demo tenant.
- **Frozen, auditable decisions.** Every decision records its actor, timestamp,
  and decision revision. The first recorded outcome freezes that decision
  revision for evaluation; late voice jobs or concurrent updates cannot quietly
  reverse a newer decision.

## Quick start

### 1. Local Merchant Platform (Docker Desktop — synthetic data only)

Requires Docker Desktop and Python 3.13. On Windows, run `start-cod-guard.bat`
or execute directly from any OS:

```powershell
.\.venv\Scripts\python.exe scripts/local_stack.py up
```

This boots an isolated Compose project (`compose.local.yml`) with PostgreSQL
17, Redis 8, Mailpit local SMTP inbox, FastAPI API, `control`/`voice`/`integrations`
Celery workers, Celery Beat, and the React portal:

- Merchant portal: `http://localhost:5173/`
- Buyer desk: `http://localhost:5173/buyer`
- Local email inbox (sign-in OTP codes): `http://localhost:8025/`
- API docs: `http://localhost:8000/docs`

Stop with `python scripts/local_stack.py stop`. This stack uses synthetic data
only and never loads an operator `.env` file.

### 2. Synthetic baseline & unit checks

Windows PowerShell, Python 3.13 (use `.venv/bin/python` on Linux):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe scripts/build_demo.py
```

`build_demo.py` regenerates the synthetic benchmark, trains baseline v1, seeds
80 reserved demo orders, and runs the standard unit discovery suite.
Service-backed tests in `tests/test_merchant_platform.py` require disposable
PostgreSQL and Redis environment variables (`COD_GUARD_TEST_ADMIN_DSN`,
`COD_GUARD_TEST_REDIS_URL`); real Whisper transcription checks require cached
model weights from `scripts/prepare_voice.py` (see [VOICE_TEST.md](docs/VOICE_TEST.md)).

### 3. Single-sequence reliability replay (no services needed)

Run `python scripts/replay_reliability.py` to exercise signed Shopify duplicate
intake, synthetic consent, provider timeout recovery (HTTP 502 with 1 total mock
send), invalid signature rejection (HTTP 401), delivery reconciliation, and
duplicate buyer confirmation handling against temporary SQLite storage.

## Measured performance (synthetic benchmark)

Baseline v1 uses a threshold of 0.50 on 1,184 held-out synthetic orders.
AMBER or RED counts as a flag before any reply.

- **Precision:** 71.85%
- **Recall:** 40.77% (**false-negative rate 59.23%**, 356 of 601 failed orders passed)
- **False-positive rate:** 16.47% (96 of 583 genuine orders flagged)
- **Illustrative cost:** PKR 274,600 vs PKR 390,650 for shipping everything —
  and PKR 259,800 for an aggressive block-on-any-signal policy (which flags
  71.5% of genuine orders).

Low false positives *and* low false negatives have **not** been established;
selective verification and human review carry the design rather than scoring
alone. The failed label means non-collection, not proven fraud. See
[EVAL_REPORT.md](docs/EVAL_REPORT.md) and [RISK_DIAGNOSTICS.md](docs/RISK_DIAGNOSTICS.md).

## Observability, recovery & benchmarks

| Endpoint / Script | Purpose |
| --- | --- |
| `GET /metrics/prometheus` | Prometheus counters and latency histograms |
| `GET /ops/alerts` | Five-minute per-process SLO checks (`5xx_error_rate`, `http_p95_ms`, signature spikes, timeouts, readiness, queue conflicts) |
| `GET /monitoring/model` | Feature/prediction drift alerts (PSI, JSD, missing features, outcome degradation) |
| `python scripts/benchmark_reliability.py` | SQLite concurrency (`1 / 4 / 8`) & safety invariants (exact mock sends, zero leaks, zero 5xx) |
| `python scripts/verify_backup_restore.py` | Backup/restore SHA-256 integrity & deterministic model rollback |
| `python scripts/postgres_drill.py` | PostgreSQL 17 dump, restore, and tenant RLS verification drill |

**Measured synthetic SQLite reliability benchmark**
(`reports/commercial-readiness/reliability_benchmark.json`, mocked WhatsApp,
312 requests across concurrency `1 / 4 / 8`): peak **81.4 req/s**
(`17.3 / 41.4 / 84.0 ms` p50), **0 duplicate sends**, **0 cross-tenant leaks**,
and **0 5xx errors**. Separate PostgreSQL 17 drill
([OPERATIONS_DRILL.md](docs/OPERATIONS_DRILL.md)): 80 requests across 4
synthetic stores, 40 unique orders survived dump/restore with tenant isolation
verified (26.94 req/s, 191.49 ms p95, 1.77 s dump/restore/check).

## Documentation index

| Area | Guide |
| --- | --- |
| Authoritative status across modes | [FEATURE_STATUS.md](docs/FEATURE_STATUS.md) |
| Merchant Platform (PostgreSQL, Redis, Celery, React) | [MERCHANT_PLATFORM.md](docs/MERCHANT_PLATFORM.md) |
| Risk signals, history enrichment & review prompts | [INTELLIGENCE.md](docs/INTELLIGENCE.md) |
| Statement reconciliation, trial comparison & calculators | [FINANCE.md](docs/FINANCE.md) |
| Buyer Desk (`/buyer`), links, complaints & lookup | [BUYER.md](docs/BUYER.md) |
| Muse AI Agent (MCP) & WhatsApp guardrails | [MCP_AGENT.md](docs/MCP_AGENT.md) |
| Single-host SQLite pilot & privacy boundaries | [HOSTING.md](docs/HOSTING.md) · [SHADOW_INTAKE.md](docs/SHADOW_INTAKE.md) |
| Shopify (pilot custom-app webhooks vs Merchant OAuth) | [SHOPIFY.md](docs/SHOPIFY.md) · [MERCHANT_PLATFORM.md](docs/MERCHANT_PLATFORM.md#shopify-and-woocommerce) |
| WooCommerce | [WOOCOMMERCE.md](docs/WOOCOMMERCE.md) |
| Daraz read-only spike | [DARAZ_SPIKE.md](docs/DARAZ_SPIKE.md) |
| Social / DM intake | [SOCIAL_INTAKE.md](docs/SOCIAL_INTAKE.md) |
| WhatsApp Cloud API | [WHATSAPP_CLOUD.md](docs/WHATSAPP_CLOUD.md) |
| Couriers (pilot TCS refresh vs Merchant polling/events) | [COURIERS.md](docs/COURIERS.md) · [COURIER_API_EVIDENCE.md](docs/COURIER_API_EVIDENCE.md) |
| Dispatch advice (shadow) | [DISPATCH_ADVICE.md](docs/DISPATCH_ADVICE.md) |
| Experimental opt-in buyer-outcome network (off by default) | [NETWORK.md](docs/NETWORK.md) |
| Operations, drills & cost model | [OPERATOR_RUNBOOK.md](docs/OPERATOR_RUNBOOK.md) · [OPERATIONS_DRILL.md](docs/OPERATIONS_DRILL.md) · [OPERATING_COST_MODEL.md](docs/OPERATING_COST_MODEL.md) |
| Market research & competitors | [MARKET_RESEARCH.md](docs/MARKET_RESEARCH.md) · [MARKET_COMPETITORS.md](docs/MARKET_COMPETITORS.md) |
| Historical research & Round 11 roadmap | [ROADMAP_POST_AUDIT.md](docs/ROADMAP_POST_AUDIT.md) · [ROUND9_EVAL.md](docs/ROUND9_EVAL.md) · [ROUND10_EVAL.md](docs/ROUND10_EVAL.md) |

## Commercial context

Pakistani and international COD tools already cover basic WhatsApp confirmation
and risk scoring — including COD Order Shield (advertised at PKR 949/month),
ConfirmFlow, OrderWitness, PakkOrder, OneShip, ShipFox, Parcelo, Return Guard,
GoKwik, and Shiprocket Sense. See [MARKET_RESEARCH.md](docs/MARKET_RESEARCH.md)
and [MARKET_COMPETITORS.md](docs/MARKET_COMPETITORS.md) for pricing,
break-even economics, and COD-Guard's proposed commercial strategy across
Protect, Intelligence, and Trust. Live merchant validation, pricing tests,
public seller reputation, and Shopify App Store distribution remain ahead.

See [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md).
