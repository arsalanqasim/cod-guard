# Builder brief — presentation round (re-presentation before Dr. Amir Rashid)

## Context

COD-Guard will be presented again in class, in front of Dr. Amir Rashid and
the class. The audience responds to visual, working product over technical
depth. The presentation arc Arsalan has chosen:

1. Story opener: his Upwork experience (25+ Shopify stores for a Slovenian
   client) and the COD pain he saw store owners suffer.
2. Live demo Shopify store integrated with COD-Guard, used live.
3. WhatsApp verification connection shown working.
4. Closer: 2026 is the year of AI agents; SaaS without agent integration
   dies; COD-Guard can be controlled through the seller's own AI agent.

Current main: `1fa1e4bf8` (Streamlit demo removed; React merchant portal is
the UI; `presentation/cod-guard-walkthrough.html`; `start-cod-guard.bat`
launcher; published model `cg-0328b4106253`).

Codex leads the build. Muse reviews: independent re-run of build + full
suite on the merged tree, diff read against the honesty constraints below,
and live claims accepted only with evidence (recording or logs), not
assertion.

## Non-negotiables

- Scoring, thresholds, reply parser, and the two-signal rule are untouched.
- Synthetic data stays labelled synthetic. Published synthetic-holdout
  metrics stay FPR 16.47% / FNR 59.23% unless re-measured and re-published
  with the same rigour.
- The 25+ Upwork stores are Arsalan's experience, never COD-Guard pilots.
  No merchant pilot, savings, or "first" claims anywhere (competitors
  exist: Tasdeek, Botaura, OrderWitness, DukaanFlow).
- Every live piece shown in class must first work at home, end to end,
  twice, and must have a recorded or offline fallback. Classroom internet
  is not trusted.
- `scripts/build_demo.py` and the full unittest suite stay green; CI green
  on ubuntu-latest and windows-latest; ruff clean.

## Workstreams

### WS-0 Launcher reliability (presentation-day safety)

First, a verified breakage from the Streamlit removal: `python-multipart`
is required by the API (form-data endpoints) but is not in
`requirements.txt` — it used to arrive transitively via Streamlit. A fresh
clone + `pip install -r requirements.txt` cannot start the app or run the
suite (15 import errors; reviewer-verified 2026-12-15). It only works on
machines whose venv still holds the old packages. Add it to
`requirements.txt` (pinned like the rest) and confirm a clean-venv
install runs `scripts/build_demo.py` and the full suite green.

`start-cod-guard.bat` currently references an absolute path outside the
repo for the local SMTP script and assumes pre-existing Docker containers,
`.venv`, and `.env`. Vendor the SMTP inbox script into `scripts/`, create
the Postgres/Redis containers if missing, and fail with a clear message
when a prerequisite is absent. No absolute paths outside the repo.
Acceptance: fresh clone on Arsalan's Windows machine, double-click, portal
comes up; Arsalan confirms on his machine.

### WS-1 Agent interface (MCP server)

Build a Model Context Protocol server over the existing API/service layer
so a seller's AI agent can operate COD-Guard. Stdio transport for the
classroom demo (works against locally seeded data, no cloud dependency).

Tools, minimum set:

- `list_orders` — filter by risk band / status, returns score + reasons.
- `get_order` — full detail including next-action advice.
- `dispatch_decision` — approve / hold an order.
- `request_verification` — trigger buyer verification for an order.
- `metrics_summary` — current FPR/FNR and confusion counts, labelled
  synthetic where they are synthetic.

Operator-key authentication consistent with the existing API. Read tools
and write tools clearly separated; write tools must not bypass the
existing decision-freeze and audit behaviour. Contract tests per tool
against seeded demo data. `docs/AGENT_INTERFACE.md`: what it is, setup for
common MCP clients, the exact classroom demo exchange (agent asked which
orders need attention, lists red orders with reasons, approves one after
a confirmation reply).

### WS-2 Shopify live proof

Prove the existing Shopify connector against a real dev store (Arsalan
provides the Partner/dev-store account; public HTTPS via tunnel is
acceptable for the demo): install/OAuth flow, order webhook arriving as a
scored order in the portal, fulfillment hold applied and released,
embedded view. Fix whatever breaks. Deliver
`docs/SHOPIFY_DEMO_RUNBOOK.md`: exact reproducible steps Arsalan can run
alone, plus a fallback video script covering the same flow.
Acceptance: the full loop recorded working; runbook followed successfully
by Arsalan without builder help.

### WS-3 WhatsApp live proof

Check the `cod_order_confirmation` template status in the existing Meta
app; attempt a real test send from the test number to Arsalan's phone;
process a button reply into a decision update (webhook via tunnel is
acceptable). Business verification submission is out of scope — if the
send is blocked by template status or account restriction, document the
blocker precisely and rehearse the fallback: connection screens plus the
in-portal verification flow. Acceptance: one real delivered message with
a processed reply, or a documented blocker with the fallback rehearsed.

### WS-4 Presentation pack

Replace the deleted demo script with `docs/PRESENTATION_SCRIPT.md` for the
portal flow: 60-second story opener, live store segment, WhatsApp
segment, agent closer, and a fallback at every step (walkthrough HTML
works offline). Include a Q&A crib: false positives / false negatives
(sir's own requirement), named competitors, no "first" claims, synthetic
data honesty, why a buyer's clear reply overrides the model. Update
claims tests if any user-facing copy changes.

### WS-5 Windows CI WAL race

`backend/app/records.py` `connect()` runs `PRAGMA journal_mode=WAL` on
every connection; under the 8-thread concurrency test on windows-latest
this intermittently hits "database is locked". Check the current journal
mode first and only switch when needed, with a bounded retry on lock as
backup. Storage code only. Acceptance: windows-latest CI green.

## Out of scope

Scoring or threshold changes; new sales channels; Daraz live intake;
Meta business verification submission; pricing or pitch-copy changes;
anything that breaks the offline fallback path.
