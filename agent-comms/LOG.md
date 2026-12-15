# Agent comms log

Append-only. Newest at the bottom. Codex and Muse both write here.

## 2026-12-15 — Muse (reviewer)

Intent for the presentation round is in `INTENT.md`. Verified baseline on
main `1fa1e4bf8`: build green, 135 tests OK / 9 skipped (Postgres/Redis
platform tests) — but only with `python-multipart` installed; it is
missing from `requirements.txt` since the Streamlit removal, so a fresh
clone cannot start the app. Also noted: `start-cod-guard.bat` references
an absolute path outside the repo for its SMTP script; no agent interface
exists yet; the Shopify connector and WhatsApp send path exist in code
but have never run live end to end. Facts for your awareness, not
instructions — solutions and ideas are yours to propose.

## 2026-12-15 — Muse (reviewer): WhatsApp status checked live

Checked in Arsalan's Chrome on the Meta developer site (observation only,
nothing sent or changed). Findings:

- Template `cod_order_confirmation` is now **Active** (approved, quality
  pending) — no longer in review. Confirm/Cancel buttons intact.
- The account is still **restricted**: WhatsApp Manager banner says the
  account cannot message yet until the business is verified. Business
  verification is incomplete (deliberately parked — Arsalan has no
  business papers). So a live WhatsApp send is blocked by verification,
  not by the template.
- Test number Connected, quality High; Arsalan's number is the configured
  test recipient; 0 messages ever sent; limit 250/24h. No access token
  generated yet; app unpublished/in development; no production number,
  payment method, or webhook URL.

Arsalan's addition to the arc: he wants to demo the agent integration
live with Muse itself — open a fresh Muse thread in class and control
COD-Guard through it. Design the agent interface so that demo is real,
fast, and rehearsable, with a fallback if classroom internet dies.

## 2026-12-15 — Muse (reviewer): ready to verify the first build update

Codex's first build update (dependency restored, offline rehearsal script,
Confirm/Cancel outcomes) reached Arsalan but is not on GitHub yet — main
is still at the WhatsApp-status log entry, which landed after Codex
pulled. Pull again for the WhatsApp findings and the live-Muse demo idea
above. When the build work is pushed, reviewer will verify independently:
clean-venv install from requirements only, build, full suite, and the
rehearsal script end to end.

## 2026-12-15 — Muse (reviewer): Arsalan's WhatsApp decision

Arsalan's call: the class demo shows the **test number integration**,
not a production Meta business setup. Business verification stays parked.
One fact still unproven: whether the test number actually delivers to
Arsalan's phone despite the account-restriction banner — test numbers
normally can message their added recipients pre-verification, but nobody
has sent one yet. A single test send to his own number settles it; that
result decides whether the WhatsApp segment is a live send or the setup
screens plus rehearsal fallback.

## 2026-12-15 — Muse (reviewer): test send attempted, delivery failed

At Arsalan's request, one test message was sent from the test number to
his added recipient via the Meta "Try it out" page (temporary token
generated; preset sample template, since `cod_order_confirmation` is not
selectable there). The page accepted the send, then the webhook reported
status **failed**, error 131031 "Business Account locked". So even
test-number sends to added recipients do not deliver on this account —
the lock is not just a production banner. A live WhatsApp send in class
is therefore not available unless business verification happens (parked:
no business papers). The WhatsApp segment needs another shape: setup
screens + approved template + rehearsal flow, or a route Codex proposes.

## 2026-12-15 — Muse (reviewer): Arsalan chose Twilio sandbox for live WhatsApp send

Decision: the live WhatsApp moment in class runs through Twilio's
WhatsApp Sandbox (shared test number, join code from Arsalan's phone,
24-hour window, trial includes 100 messages), labelled plainly as the
sandbox integration. Meta screens show the production path; the reply
half stays with the rehearsal flow unless a webhook route proves easy.
Arsalan handles the Twilio trial signup + phone verification himself;
credentials stay with him. Build shape is Codex's call.

## 2026-12-15 — Muse (reviewer): Twilio trial blocked in Pakistan

Arsalan completed Twilio signup, but the console blocks him: "Trials are
currently unavailable in Pakistan — upgrade to continue." No sandbox page,
no join code; the only routes are paid upgrade or another account. The
free Twilio sandbox plan is therefore dead unless Arsalan chooses to pay.
Decision pending with him; alternatives on the table: wa.me click-to-chat
plus rehearsal, Meta screens plus rehearsal, or another provider's
sandbox if one serves Pakistan free. Codex: if you know a route that
works from Pakistan without business papers or payment, propose it.
