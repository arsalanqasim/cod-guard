# Risk operating points | synthetic orders only

Run `python scripts/risk_diagnostics.py` from the project root after installing requirements. The [machine-readable report](../reports/commercial-readiness/risk_diagnostics.json) includes a precision–recall curve at every distinct model score and calibration bins. This offline analysis leaves the active model, threshold and benchmark lock unchanged.

## Which errors matter more?

Hold the original validation-selected regularized gradient boosting model fixed. For each assumed error cost pair, choose a policy threshold on the 1,184 validation orders by minimizing FP × FP cost + FN × FN cost, breaking ties by combined error rates. Evaluate once per profile on the same 1,184 locked synthetic orders. A positive is a verification flag. Costs are scenario assumptions in PKR, not savings.

| FP / FN cost | Threshold | Precision | Recall | False flags | Missed failures |
|---|---:|---:|---:|---:|---:|
| 900 / 325 | 0.80 | 75.00% | 32.45% | 65 | 406 |
| 450 / 650 (current) | 0.50 | 71.85% | 40.77% | 96 | 356 |
| 225 / 1,300 | 0.25 | 67.42% | 44.76% | 130 | 332 |

The rules-only policy gets 74.90% precision and 32.28% recall. Compared with rules alone, the current policy catches 51 more failures at the expense of 31 additional false flags. Even the recall-oriented profile misses more than half of synthetic failures. Keep human review.

## Calibration and stress test

On raw probabilities before policy rules, average precision was 0.716 and Brier score was 0.207. The report groups predicted probabilities in fixed tenths and compares each nonempty bin with observed failure frequency. These are diagnostics, not evidence of calibration on merchant traffic.

Removing landmarks and capping address length at three words for every test row, without changing labels, raised the current policy false-positive rate from 16.47% to 34.13%. This artificial feature perturbation tests sensitivity only. Validate address capture before relying on a threshold.

## Service verification

The merchant-platform CI job uses disposable PostgreSQL and Redis with Celery. Four authenticated tenants submit concurrently for the same external order ID. The test requires four distinct job IDs, cross-tenant denial, and four completed confirmations. It uses mock transcription, one test worker and no buyer contact. This is an integration check, not a service throughput result. The 312-request benchmark remains isolated SQLite with a mocked transport.
