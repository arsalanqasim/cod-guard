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
