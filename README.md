# COD-Guard — Pre-Dispatch Intelligence for Cash-on-Delivery Orders

[![Verify COD-Guard](https://github.com/arsalanqasim/cod-guard/actions/workflows/verify.yml/badge.svg)](https://github.com/arsalanqasim/cod-guard/actions/workflows/verify.yml)

COD-Guard checks every cash-on-delivery order **before** it ships: it scores
the order's refusal risk, verifies risky orders with the buyer on WhatsApp,
and learns from what couriers actually deliver or return — so a seller stops
paying courier charges for orders that were never going to be collected.

Built for how Pakistan actually sells: one queue across **Shopify,
WooCommerce, Daraz, independent websites, and Instagram/WhatsApp DM orders**,
with buyer verification in English, Roman Urdu and Urdu script, including
Urdu voice notes.

> **Transparency.** COD-Guard publishes its evaluation instead of hiding
> it: the [public benchmark](docs/BENCHMARK.md) is generated from a
> hash-locked test split under a written metric protocol, with method and
> limitations attached. The bundled benchmark runs on a documented
> synthetic dataset. Merchant validation is planned. No merchant outcomes
> or savings have been measured.

**Commercial & Engineering Docs:**
[Interactive Sandbox](reports/commercial-readiness/sandbox.html) ([raw download](https://raw.githubusercontent.com/arsalanqasim/cod-guard/main/reports/commercial-readiness/sandbox.html)) ·
[Risk diagnostics](docs/RISK_DIAGNOSTICS.md) ·
[Engineering Case Study](docs/ENGINEERING_CASE_STUDY.md) ·
[Operating Cost Model](docs/OPERATING_COST_MODEL.md) ·
[Operator Runbook](docs/OPERATOR_RUNBOOK.md) ·
[Public Benchmark](docs/BENCHMARK.md)

## Replay an order locally

With Python 3.13 and the dependencies in requirements.txt installed, run
`python scripts/replay_reliability.py` from the repository root. The command
uses synthetic inputs, temporary SQLite storage and the in-process FastAPI
client. It ignores inherited COD_GUARD settings and replaces outbound WhatsApp
transport with a mock. No service credentials or trained model are needed.

| Event | Checked result |
| --- | --- |
| Submit the same signed Shopify creation twice | Queue counts of 1 then 0 and one stored order |
| Record synthetic consent, then simulate a provider timeout | HTTP 502 and an unconfirmed attempt |
| Retry while delivery is unknown | One total mock message submission |
| Submit an invalid delivery signature | HTTP 401 with unchanged state |
| Replay the signed delivery twice | Delivery reconciled against the original attempt |
| Replay the same buyer confirmation twice | One recorded CONFIRM reply |

The command prints a JSON summary and exits nonzero on a failed check.
Run `python -m unittest discover -s tests -p test_reliability_replay.py`
for the isolated regression test. This sequential replay exercises the
SQLite integration routes. Live delivery, concurrent workers, the PostgreSQL
merchant stack and commercial outcomes remain outside this test.

## Why it exists

In the OrderNation *State of Online Shopping Pakistan 2026* study
(~170,000 orders, one large retailer), 37.3% of COD orders were cancelled
and 19.4% of shipped value came back — roughly **49 of every 100 COD orders
ended in cash collected**. Sellers pay courier charges both ways on the
rest. Existing tools confirm orders; COD-Guard is built around the full
loop: **score → verify → decide → ship → learn from the outcome.**

## What makes it different

- **One queue for every channel.** Shopify and WooCommerce connect by
  signed webhooks; DM orders are pasted or sheet-imported with
  review-before-save; Daraz orders are scored and queued (buyer phone
  availability on Daraz is unverified, so Daraz buyers are not promised
  WhatsApp verification — see [the Daraz spike](docs/DARAZ_SPIKE.md)).
- **A closed courier-outcome loop.** Delivered / returned / refused
  outcomes — from courier feeds or CSV — retrain the model and re-score
  future orders. Tracking alone doesn't do this; learning does.
- **Published, reproducible accuracy.** The benchmark is generated from a
  hash-locked test split under a written [metric protocol](docs/METRIC_PROTOCOL.md).
  Error rates are published, not hidden behind marketing percentages.
- **Urdu voice-note verification.** Buyers reply the way they actually
  talk; voice notes are transcribed offline (Whisper) and understood
  alongside typed replies.
- **Decisions that can't be quietly reversed.** Only unambiguous
  whole-order replies commit. Scoped ("without the blue shirt"),
  conditional ("I would confirm"), or time-bound ("cancel after 5pm")
  replies go to a human. Every decision is frozen with revision, time
  and actor; a late voice result can never overwrite a newer decision.

## How it works

```text
orders ──► intake ──► risk scoring ──► decision gate ──► courier
(Shopify,    (one      (rules + ML,     (SHIP / HOLD /     │ delivered
 Woo, Daraz,  queue)    GREEN/AMBER/RED) VERIFY_FIRST)      │ returned
 DMs, CSV)        ▲            │              ▲            ▼
                  │            ▼              │        outcomes
                  └── model ◄── retraining ◄──┴──────────┘
                              (versioned, atomic publish)
```

Risky orders are verified on WhatsApp first (buttons, free text, or voice).
A confirmation can release a flagged order; a denial can stop a passed one.
The first recorded outcome freezes the current decision revision for
evaluation. Later corrections retain that revision.

## Measured performance (synthetic benchmark)

Baseline v1 uses a threshold of 0.50 on 1,184 held-out synthetic orders.
AMBER or RED counts as a flag before any reply.

**false-positive rate 16.47%** (96 of 583 genuine orders flagged),
**false-negative rate 59.23%** (356 of 601 failed orders passed).
Illustrative cost PKR 274,600 vs PKR 390,650 for shipping everything —
and PKR 259,800 for an aggressive block-on-any-signal policy, which the
served policy does **not** beat on raw cost. Low false positives *and*
low false negatives have **not** been established; verification, not
scoring alone, is where the design expects its gains, and the scenario
analysis in [the evaluation report](docs/EVAL_REPORT.md) says exactly
what is assumed. Failed labels mean non-collection, not proven fraud.

The generator targets 51% expected non-collection — the upper end of one
modelled scenario informed by the OrderNation funnel (49–57 collections
per 100 COD orders, one retailer, mixed measurement windows). Language
support means tested sample phrases in English, Roman Urdu and Urdu
script; coverage is unmeasured and known scope failures are handled by
routing to a human, not by guessing.

## Quick start (baseline & checks)

Windows PowerShell, Python 3.13:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe scripts/build_demo.py
```

On Linux, use `.venv/bin/python`. `build_demo.py` regenerates the
synthetic benchmark, trains the baseline model, seeds 80 demo orders
(reserved outside training/validation/test at baseline), and runs the
full check suite.

Voice (once, while online): `scripts/prepare_voice.py` caches Whisper
`small` weights under `data/whisper/`; inference then runs **offline**.
The bundled sample clip is general Urdu speech from Google FLEURS
(CC BY 4.0). See [the Urdu voice smoke test](docs/VOICE_TEST.md),
[Urdu voice accuracy](docs/VOICE_ACCURACY.md) for the read-speech
measurement, and [Round 9 Urdu voice](docs/ROUND9_VOICE.md) for the
short-reply evaluation.

## Hosting and API

The [merchant platform foundation](docs/MERCHANT_PLATFORM.md) covers
PostgreSQL migrations, browser sessions, merchant roles, and Redis-backed
voice workers. The single-host pilot setup is below.

Run `python scripts/run_host.py --bootstrap` from a clean checkout to
start the loopback API. Copy
[`.env.example`](.env.example) to configure tenant keys and connectors,
or build the API container from [`Dockerfile`](Dockerfile).
[Host setup, privacy and tenant configuration](docs/HOSTING.md) · [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md)

Operators can correct the latest classified reply and export versioned labels
for offline retraining. See [reply corrections and shadow evaluation](docs/REPLY_CORRECTIONS.md)
and the [Round 7 benchmark](docs/DECISION_MODEL_EVAL.md).

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Operator-key authenticated writes, tenant-scoped data, masked phone
numbers in list and detail views, authenticated CSV intake for shadow operation
([SHADOW_INTAKE.md](docs/SHADOW_INTAKE.md)), paginated queue (a 50-order
page over 10,000 stored orders loads in tens of milliseconds), and
`/health` vs `/ready` separation — readiness verifies the database, the
active model bundle, and that its evaluation artifacts match.

The real-data evaluation keeps model-first scoring in seller-specific
shadow mode. [Round 9 metrics](docs/ROUND9_EVAL.md) · [Cost-model sensitivity](docs/COST_SENSITIVITY.md) · [Data provenance](docs/DATA_SOURCES.md)

## Observability, drift & verification

Production readiness endpoints and verification commands are documented in the
[operator runbook](docs/OPERATOR_RUNBOOK.md):

| Endpoint / Script | Purpose |
| --- | --- |
| `GET /metrics/prometheus` | Prometheus counters & latency histograms (`cod_guard_http_requests_total`, `cod_guard_http_request_duration_ms`, `cod_guard_webhook_events_total`, `cod_guard_verification_events_total`, `cod_guard_risk_predictions_total`) |
| `GET /ops/alerts` | Five-minute per-process SLO checks with current readiness and queue state (`5xx_error_rate > 5%`, `http_p95_ms > 500`, `invalid_signature_spike >= 10`, `provider_timeout_rate > 20%`, readiness down, `queue_conflicts >= 10`) |
| `GET /monitoring/model` | Feature/prediction drift alerts (order amount PSI, city JSD, risk-band JSD, missing features, outcome degradation) |
| `python scripts/benchmark_reliability.py` | Runs concurrent load & safety invariant checks (concurrency `1 / 4 / 8`, duplicate sends, cross-tenant leaks) |
| `python scripts/verify_backup_restore.py` | Verifies backup/restore checksum integrity and post-restore readiness |
| `python scripts/build_cod_guard_sandbox.py` | Regenerates the self-contained [interactive sandbox](reports/commercial-readiness/sandbox.html) (embeds `reports/commercial-readiness/reliability_benchmark.json` when present) |

**Validation diagnostics.** See the risk diagnostics for cost profiles selected on validation data, a precision-recall curve, calibration and synthetic distribution shifts.

**Reliability checks.** The SQLite benchmark requires exactly one mock send for each of two eligible orders at each level. Five attempts per order compete in the burst. A sixth request for each order runs sequentially after contention clears, following the provider adapter’s busy-retry contract. The report records pre-retry and final mock counts separately. In the recorded eight-worker run, both eligible sends required a post-burst retry. Missing or extra sends, unexpected responses, incorrect order counts, isolation failures or HTTP 5xx errors fail the gate. A separate service-backed suite in `tests/test_merchant_platform.py` exercises concurrent tenants with PostgreSQL, Redis and Celery. The SQLite numbers below do not estimate service-backed throughput.

**Measured synthetic reliability benchmark** (`reports/commercial-readiness/reliability_benchmark.json`, isolated SQLite + mocked WhatsApp transport, `312` requests across concurrency `1 / 4 / 8`): peak **81.4 req/s** (`17.3 ms` / `41.4 ms` / `84.0 ms` p50), **`0` duplicate sends**, **`0` cross-tenant leaks**, and **`0` 5xx errors**. Disaster-recovery verification confirmed online backup/restore SHA-256 checksums, `PRAGMA integrity_check == ok`, and deterministic model rollback (`v2 → v1`).

## Channels and evidence

| Channel | Route | Doc |
| --- | --- | --- |
| WooCommerce | Signed webhooks + polling, outcome write-back, source reconciliation | [WOOCOMMERCE.md](docs/WOOCOMMERCE.md) |
| Shopify | Signed custom-app `orders/create` intake (no App Store flow yet) | [SHOPIFY.md](docs/SHOPIFY.md) |
| Daraz | Read-only spike client; score-and-queue only until a seller payload proves phone access | [DARAZ_SPIKE.md](docs/DARAZ_SPIKE.md) |
| Social / DM | Paste or sheet import, review-before-save, next-action advice & address review | [SOCIAL_INTAKE.md](docs/SOCIAL_INTAKE.md) |
| WhatsApp | Meta Cloud API, utility template, consent + opt-out, per-message cost accounting | [WHATSAPP_CLOUD.md](docs/WHATSAPP_CLOUD.md) |
| Couriers | CSV outcomes + read-only TCS adapter; shadow retraining | [COURIERS.md](docs/COURIERS.md) |
| Dispatch advice | Shadow prepaid offers, courier guidance, address clarification, and next-action recommendations | [DISPATCH_ADVICE.md](docs/DISPATCH_ADVICE.md) |
| Reputation network | Opt-in, hashed, governed, off by default, never affects dispatch | [NETWORK.md](docs/NETWORK.md) |

## PostgreSQL recovery and merchant setup

[Operational runbook](docs/OPERATIONS_DRILL.md) · [Reproducible drill](scripts/postgres_drill.py) · [Cost calculator](scripts/order_budget.py)

Four synthetic stores replayed 80 API requests into PostgreSQL 17. All 40 unique orders survived a dump and restore, and each restricted tenant saw only its own ten rows. This local TestClient run measured 26.94 requests/s and 191.49 ms p95. Dump, restore and checks took 1.77 s. The runbook covers opt-in API-to-Celery voice traces, a staging checklist and cost assumptions. Mocked WhatsApp tests cover consent withdrawal during an outage and replay after recovery.

## Status & roadmap

COD-Guard has completed local engineering, observability, concurrency, and
disaster-recovery readiness checks (`ruff`, isolated SQLite reliability
benchmark, backup/restore & rollback verification, and PostgreSQL 17 / Redis 8
CI). Live merchant acquisition and paid seller pilots are intentionally
deferred until reopened — no real-merchant savings or fraud detection rates are
claimed until measured on consenting pilot stores.
Also ahead: Daraz live intake (gated on a seller payload proving
buyer-phone access), Shopify App Store distribution, and the items
tracked in [the post-audit roadmap](docs/ROADMAP_POST_AUDIT.md).

Competitors in this space include ConfirmFlow, OrderWitness, Botaura
and DukaanFlow. COD-Guard claims no "first" — its case rests on the
published benchmark, the outcome learning loop, and covering the
channels above in one queue.
