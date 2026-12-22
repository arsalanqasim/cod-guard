# COD-Guard Feature Status

This document is the single authoritative status reference for COD-Guard. It
separates the four operating modes so evaluators, merchants, and contributors
always know which capability is implemented, provider-gated, shadow-only,
experimental, or planned.

## Operating modes

| Mode | Purpose | Stack & entry point |
| --- | --- | --- |
| **Merchant Platform** (canonical) | Multi-merchant SaaS application with tenant isolation, staff roles, storefront integrations, Finance/Loss Audit, Intelligence, Buyer Desk, and failed-delivery recovery | FastAPI, PostgreSQL 17 (RLS, schema v5), Redis 8, Celery workers + Beat, React portal & `/buyer` · [`scripts/local_stack.py`](../scripts/local_stack.py) / [`start-cod-guard.bat`](../start-cod-guard.bat) · [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md) |
| **Single-Host Pilot** | Operator-provisioned single-tenant integration pilot | FastAPI, SQLite WAL, env-configured keys & connectors · [`scripts/run_host.py`](../scripts/run_host.py) · [HOSTING.md](HOSTING.md) |
| **Synthetic Exhibition Baseline** | Reproducible ML evaluation and deterministic demo dataset | 6,000 synthetic orders, hash-locked test split · [`scripts/build_demo.py`](../scripts/build_demo.py) · [BENCHMARK.md](BENCHMARK.md) |
| **Offline Interactive Presentation** | Self-contained walkthrough and merchant economics calculator | Single HTML files · [`presentation/cod-guard-walkthrough.html`](../presentation/cod-guard-walkthrough.html) · [`merchant-economics.html`](../reports/commercial-readiness/merchant-economics.html) |

## Capability status matrix

Status labels:
- **Implemented** — working code covered by automated tests in the stated mode.
- **Implemented (provider configuration required)** — working code verified against mocks/fixtures; requires merchant/provider credentials and live UAT before customer traffic.
- **Shadow mode** — runs alongside dispatch without automatically altering live decisions or publishing models.
- **Experimentally evaluated** — evaluated offline or in a disabled-by-default pilot; not active on live traffic.
- **Demonstration only** — synthetic data or simulated interaction only.
- **Planned** — not yet implemented.

### Protect (Order intake, risk, verification, and recovery)

| Capability | Status | Mode / Scope | Reference |
| --- | --- | --- | --- |
| Merchant accounts, email OTP sign-in, staff roles (`owner` / `ops` / `packer`), tenant RLS & field encryption | Implemented | Merchant Platform (PostgreSQL 17 + Redis 8) | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md) |
| Shopify OAuth, embedded App Bridge, optional GraphQL fulfillment holds, privacy webhooks (`data_request`, `redact`) | Implemented (provider configuration required) | Merchant Platform | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#shopify-and-woocommerce) |
| Shopify custom-app signed webhooks (`orders/create`, `updated`, `cancelled`, `paid`) | Implemented (provider configuration required) | Single-Host Pilot | [SHOPIFY.md](SHOPIFY.md) |
| WooCommerce authorization, webhooks, catch-up polling, optional holds & outcome write-back | Implemented (provider configuration required) | Merchant Platform & Single-Host Pilot | [WOOCOMMERCE.md](WOOCOMMERCE.md) |
| Custom site / ERP API (`POST /v1/orders` with `Idempotency-Key`) & signed outbound webhooks | Implemented | Merchant Platform | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#custom-sites-and-erps) |
| CSV import & Social DM review-before-save intake | Implemented | Merchant Platform & Single-Host Pilot | [SOCIAL_INTAKE.md](SOCIAL_INTAKE.md) |
| Daraz read-only spike client | Experimentally evaluated | Score-and-queue only; buyer phone access unverified | [DARAZ_SPIKE.md](DARAZ_SPIKE.md) |
| WhatsApp Cloud API verification (approved utility template, consent, opt-out, replay-safe webhooks) | Implemented (provider configuration required) | Merchant Platform & Single-Host Pilot | [WHATSAPP_CLOUD.md](WHATSAPP_CLOUD.md) |
| Twilio Urdu keypad confirmation calls (`1` confirm / `2` decline) | Implemented (provider configuration required) | Merchant Platform | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#buyer-contact) |
| Offline Urdu voice transcription (faster-whisper `small`, Celery voice worker) | Implemented | Always routes transcript to **staff review** in Merchant Platform | [VOICE_TEST.md](VOICE_TEST.md) |
| Multilingual reply classification & advisory review prompts (English, Roman Urdu, Urdu script) | Implemented | Deterministic rules; unclear/scoped/conditional replies route to human review | [INTELLIGENCE.md](INTELLIGENCE.md) |
| Address quality checks, Pakistani structured address parser & manual corrected-address review | Implemented | Roman Urdu/Urdu script, area/sector/phase/block/house/street/landmark & map-pin detection; Merchant Platform (`dispatch-address`) & Pilot | [INTELLIGENCE.md](INTELLIGENCE.md) |
| Failed-delivery recovery workflow (`POST /v1/courier-attempts`, `/merchant/orders/{id}/recovery`) | Implemented | Tracks reason, structured `failure_category` taxonomy, staff approval, and manual courier handoff separately; carrier/seller issues never become buyer refusals | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#couriers-and-training-inputs) |
| Courier outcome intake & statistical benchmarks (`/merchant/intelligence/couriers`) | Implemented (provider configuration required) | Wilson 95% intervals, average freight & low-sample (`<20`) warnings; direct PostEx/Leopards API adapters require merchant contracts | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#couriers-and-training-inputs), [INTELLIGENCE.md](INTELLIGENCE.md) |
| Live multi-courier shipment booking | Planned | Out of current scope | [COURIER_API_EVIDENCE.md](COURIER_API_EVIDENCE.md) |
| Risk-triggered Raast / wallet partial prepayment links | Shadow mode / Planned | Draft advice only; no live payment execution | [DISPATCH_ADVICE.md](DISPATCH_ADVICE.md) |

### Intelligence (Feature enrichment, ML, and financial truth)

| Capability | Status | Mode / Scope | Reference |
| --- | --- | --- | --- |
| Deterministic rule-based risk engine (0–100 points) | Implemented | All modes | [INTELLIGENCE.md](INTELLIGENCE.md) |
| Time-ordered merchant feature history (`merchant_feature_history`), cohort diagnostics & input coverage | Implemented | Merchant Platform (PostgreSQL schema v5); city/product/order-value priors return `None` when `<5` settled rows | [INTELLIGENCE.md](INTELLIGENCE.md) |
| Profit-aware action comparison (`GET /merchant/orders/{id}/profit-advice`) | Implemented (heuristic prior) | Compares 6 candidate actions in integer paisa; labels `heuristic_prior` vs `learned_model` transparently | [INTELLIGENCE.md](INTELLIGENCE.md) |
| Synthetic ML baseline v1 (6,000 synthetic orders, 1,184 locked test) | Demonstration only | Skipped when required storefront inputs are missing; **does not establish Shopify/WooCommerce accuracy** | [BENCHMARK.md](BENCHMARK.md), [EVAL_REPORT.md](EVAL_REPORT.md) |
| Seller-specific model training (`scripts/train_seller_risk.py`) | Shadow mode | Trained from corroborated seller outcomes; held-out shadow artifact only; never auto-promotes | [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md#couriers-and-training-inputs) |
| Dispatch advice (prepaid offer drafts, courier guidance, address clarification) | Shadow mode | Opt-in per tenant; never overrides recorded decision | [DISPATCH_ADVICE.md](DISPATCH_ADVICE.md) |
| Owner-only courier statement reconciliation (`POST /merchant/finance/reconcile`) | Implemented | In-memory CSV check; integer paisa accounting; excludes duplicates & mismatches | [FINANCE.md](FINANCE.md) |
| Persistent merchant cost profiles (`GET/PUT /merchant/finance/costs`) & ops usage (`GET /merchant/ops/usage`) | Implemented | Schema v5 RLS-isolated cost catalog, job queue status & illustrative tier usage | [FINANCE.md](FINANCE.md) |
| Standalone 90-day historical loss audit (`POST /merchant/finance/loss-audit`) | Implemented | Non-retained CSV audit separating observed loss, modeled opportunity & `null` measured improvement | [FINANCE.md](FINANCE.md) |
| Externally assigned trial comparison (contribution per 100 eligible orders) | Implemented | Owner-only; suppresses output if counts/arms mismatch or rows remain excluded | [FINANCE.md](FINANCE.md) |
| Monthly & per-order financial calculators (Portal Finance dialog & offline HTML) | Implemented | Hypothetical scenarios; never report proven savings | [FINANCE.md](FINANCE.md), [`merchant-economics.html`](../reports/commercial-readiness/merchant-economics.html) |
| Measured real-merchant incremental savings | Planned | `seller_savings_pkr` deliberately remains `null` until verified merchant trials complete | [MARKET_RESEARCH.md](MARKET_RESEARCH.md) |
| Learned multi-model intervention engine (8 separate predictive models) | Planned | Requires validated per-intervention real-world outcome data | [MARKET_RESEARCH.md](MARKET_RESEARCH.md) |

### Trust (Buyer Desk and reputation governance)

| Capability | Status | Mode / Scope | Reference |
| --- | --- | --- | --- |
| Buyer Desk (`/buyer`): opt-in Shopify & website URL lookup with transaction-backed report cards | Implemented | Shows verification level, observation days, corroborated deliveries, resolved/open complaints & graduated neutral notices; neutral for unknown/unlisted stores | [BUYER.md](BUYER.md) |
| Embeddable dynamic SVG trust badge (`GET /buyer/badge/{shop}.svg`) | Implemented | XSS-safe XML-escaped badge for active, published stores with `badge_enabled=true` | [BUYER.md](BUYER.md) |
| Expiring 48-hour private buyer order links, structured complaint categories & encrypted seller responses | Implemented | Same-origin capability links; encrypted notes & responses; private **Buyer requests** inbox; Shopify privacy redaction | [BUYER.md](BUYER.md) |
| Buyer note retention CLI (`backend/app/buyer_retention.py`) | Implemented | Manual/scheduled per tenant | [BUYER.md](BUYER.md) |
| Cross-merchant buyer outcome reputation network | Experimentally evaluated | Disabled by default; separate from `/buyer`; never affects dispatch | [NETWORK.md](NETWORK.md) |
| Public seller trust scores, public buyer reviews, independent business-document verification & dispute arbitration | Planned | Gated on real transaction evidence, moderation ops portal, appeals & legal review | [BUYER.md](BUYER.md), [MARKET_RESEARCH.md](MARKET_RESEARCH.md) |

### Operations, reliability, and commercial readiness

| Capability | Status | Mode / Scope | Reference |
| --- | --- | --- | --- |
| Portable Docker Compose local stack (Postgres 17, Redis 8, Mailpit, API, 3 Celery queues, Beat, React portal) | Implemented | Loopback-only synthetic development | [`compose.local.yml`](../compose.local.yml), [`scripts/local_stack.py`](../scripts/local_stack.py) |
| Prometheus metrics (`/metrics/prometheus`), SLO alerts (`/ops/alerts`), drift checks (`/monitoring/model`) | Implemented | Per-process observability | [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) |
| Backup/restore integrity checks, SQLite reliability benchmark & PostgreSQL drill | Implemented | Verified on synthetic workloads | [OPERATIONS_DRILL.md](OPERATIONS_DRILL.md), [RISK_DIAGNOSTICS.md](RISK_DIAGNOSTICS.md) |
| Shopify App Store distribution & live merchant pilot validation | Planned | Pending partner review and consenting pilot stores | [MARKET_RESEARCH.md](MARKET_RESEARCH.md) |
| Muse AI Agent MCP gateway (`scripts/cod_guard_mcp.py`, `agent:mcp` scope, `/v1/agent/*`) | Implemented (provider configuration required for live WhatsApp) | Two-tier guardrail: direct safe WhatsApp Q&A inside 24h window (blocks money/discounts/refunds/promises); single-use 5-min `approval_token` required for dispatch/money/state changes | [MCP_AGENT.md](MCP_AGENT.md) |
| Expanded buyer intent (`buyer_intent.py`), placeholder/blank/city-only address & Shopify basket rules | Implemented | Atomic `ON CONFLICT` verification queueing and address/delay auto-confirm guard; synthetic benchmark untouched | [INTELLIGENCE.md](INTELLIGENCE.md) |

## Historical and research documentation

These records are preserved for reproducibility and audit history. They do not describe current gaps where superseded by the Merchant Platform:

- [ROADMAP_POST_AUDIT.md](ROADMAP_POST_AUDIT.md) — Round 11 architectural snapshot (several items are now implemented in the Merchant Platform).
- [ROUND9_EVAL.md](ROUND9_EVAL.md), [ROUND9_VOICE.md](ROUND9_VOICE.md), [ROUND10_EVAL.md](ROUND10_EVAL.md), [ROUND10_RESEARCH.md](ROUND10_RESEARCH.md) — historical evaluation records.
- [DECISION_MODEL_EVAL.md](DECISION_MODEL_EVAL.md), [COST_SENSITIVITY.md](COST_SENSITIVITY.md), [DATA_SOURCES.md](DATA_SOURCES.md) — offline modeling and pricing analyses.
