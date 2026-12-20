# COD-Guard Operating Cost Model (Modeled Scenarios)

> **Status: Modeled Planning Estimates — Not Measured Production Invoices.**  
> No paid cloud hosting bill, live Meta invoice, or merchant pilot savings have been measured yet. Every PKR figure below separates **benchmarked/published inputs** (such as Meta's October 2026 Pakistan WhatsApp list rate) from **estimated infrastructure, compute, and support assumptions**. Reconcile against actual vendor invoices and randomized merchant pilots before committing commercial pricing.

This document extends [COST_SENSITIVITY.md](COST_SENSITIVITY.md) into a full unit-economics model for **1,000 / 10,000 / 50,000 monthly Cash-on-Delivery (COD) orders** in Pakistan.

---

## 1. Cost Assumptions & Provenance

| Input | Baseline Value | Provenance | Sensitivity / Caveat |
| --- | ---: | --- | --- |
| USD / PKR FX rate | **PKR 276.7 / USD** | Referenced in [COST_SENSITIVITY.md](COST_SENSITIVITY.md) (Oct 2026) | Model shifts linearly with FX changes |
| WhatsApp Utility template (1 msg) | **$0.0150 (~PKR 4.15)** | Published Meta `+92` list rate effective 2026-10-01 ([WHATSAPP_CLOUD.md](WHATSAPP_CLOUD.md)) | Volume tiers exist; Meta may reclassify mixed promo copy as Marketing (`$0.0473` ≈ PKR 13.09, ~3.15×) |
| WhatsApp 3-message sequence | **$0.0450 (~PKR 12.45)** | 1 initial + 2 reminders at Utility rate | Reminders inside/outside 24h window are billed as Utility templates since 2026-10-01 |
| Two-way courier RTO cost | **PKR 350 / 475 / 600** | Scenario range (compare `C_FN = PKR 650` used in [EVAL_REPORT.md](EVAL_REPORT.md)) | Depends on city tier, weight slab, return fee waiver, and fuel surcharge |
| Urdu voice transcription (CPU) | **~PKR 0.60–1.50 / note** | **Estimated** (offline `faster-whisper` `small` CPU INT8; ~8–19s CPU/clip measured on [FLEURS](VOICE_ACCURACY.md)) | Assumes 10–15% of verified buyers send voice notes; scales with vCPU hourly cost |
| Infrastructure (estimated USD → PKR) | Tiered (see §2) | **Estimated** — unmeasured on a paid host ([HOSTING.md](HOSTING.md)) | Does not include operator on-call labor or custom ERP integrations |
| Support & onboarding overhead | Tiered (see §2) | **Estimated** internal planning budget | Covers seller setup, Meta template review, CSV/courier mapping, dispute triage |

---

## 2. Infrastructure Architecture & Monthly Cost Estimates

### Tier A — Single-Host Pilot (SQLite, Loopback/HTTPS Proxy)
Appropriate for **~1,000 orders/month** (single shadow pilot seller; see [HOSTING.md](HOSTING.md)).
- Compute: 2 vCPU / 4 GB RAM Linux VPS + local NVMe + reverse proxy (TLS): **~$24/mo (PKR 6,640)**
- Encrypted off-host SQLite snapshots & model artifact backups: **~$5/mo (PKR 1,385)**
- Monitoring / transactional email / DNS: **~$6/mo (PKR 1,660)**
- **Estimated Infra Total (1k tier): PKR 9,685 / mo** *(PKR 9.69 / order)*

### Tier B — Multi-Tenant Merchant Platform (Standard)
Appropriate for **~10,000 orders/month** (multiple sellers, PostgreSQL 17 RLS + Redis 8 + Celery workers; see [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md)).
- Managed PostgreSQL 17 (2 vCPU, 4 GB RAM, daily PITR snapshots): **~$60/mo (PKR 16,600)**
- Managed Redis 8 (TLS, broker + shared rate limiting): **~$20/mo (PKR 5,535)**
- API + Celery `control` / `integrations` workers (2 vCPU / 4 GB): **~$40/mo (PKR 11,070)**
- Dedicated Celery `voice` worker (4 vCPU / 8 GB, offline Whisper `small`): **~$55/mo (PKR 15,220)**
- Encrypted object backups, KMS/secret storage, logs, SMTP: **~$25/mo (PKR 6,920)**
- **Estimated Infra Total (10k tier): PKR 55,345 / mo** *(PKR 5.53 / order)*

### Tier C — Multi-Tenant Merchant Platform (High Volume)
Appropriate for **~50,000 orders/month** (redundant API, larger PG17, scaled voice & integration workers).
- Managed PostgreSQL 17 (4 vCPU, 16 GB RAM, HA standby + PITR): **~$180/mo (PKR 49,805)**
- Managed Redis 8 (HA, TLS): **~$45/mo (PKR 12,450)**
- 2× API + `control` / `integrations` worker nodes: **~$95/mo (PKR 26,285)**
- Scaled Celery `voice` worker pool (2× 4 vCPU / 8 GB): **~$110/mo (PKR 30,435)**
- Encrypted backups, observability storage, SMTP, load balancer: **~$65/mo (PKR 17,985)**
- **Estimated Infra Total (50k tier): PKR 136,960 / mo** *(PKR 2.74 / order)*

*(All hosting numbers above are estimated planning figures at PKR 276.7/USD, not contracted quotes.)*

---

## 3. Unit Economics by Volume & Verification Rate

Formula per month (single utility message `PKR 4.15` vs 3-message sequence `PKR 12.45` in parentheses):
- `WhatsApp_Cost = Orders × Verification_Rate × Cost_Per_Order_Sequence`
- `Voice_Cost = Orders × Verification_Rate × 0.12 (voice share assumption) × PKR 1.00 (est. compute)`
- `Support_Overhead = estimated monthly onboarding/support allocation (PKR 15,000 / 45,000 / 120,000)`

### Baseline Scenario: 1 Utility Message (`A = PKR 4.15`, FX PKR 276.7/USD)

| Monthly Orders | Verification Rate | Verified Orders | Infra (PKR) | WhatsApp (PKR) | Voice Est. (PKR) | Support Est. (PKR) | Total / Mo (PKR) | Cost / Order (PKR) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **1,000** | 30% | 300 | 9,685 | 1,245 | 36 | 15,000 | **25,966** | **25.97** |
| **1,000** | 50% | 500 | 9,685 | 2,075 | 60 | 15,000 | **26,820** | **26.82** |
| **1,000** | 80% | 800 | 9,685 | 3,320 | 96 | 15,000 | **28,101** | **28.10** |
| **10,000** | 30% | 3,000 | 55,345 | 12,450 | 360 | 45,000 | **113,155** | **11.32** |
| **10,000** | 50% | 5,000 | 55,345 | 20,750 | 600 | 45,000 | **121,695** | **12.17** |
| **10,000** | 80% | 8,000 | 55,345 | 33,200 | 960 | 45,000 | **134,505** | **13.45** |
| **50,000** | 30% | 15,000 | 136,960 | 62,250 | 1,800 | 120,000 | **321,010** | **6.42** |
| **50,000** | 50% | 25,000 | 136,960 | 103,750 | 3,000 | 120,000 | **363,710** | **7.27** |
| **50,000** | 80% | 40,000 | 136,960 | 166,000 | 4,800 | 120,000 | **427,760** | **8.56** |

### Sensitivity Check: 3-Message Utility Sequence (`PKR 12.45`) & Marketing Reclassification Risk (`PKR 13.09` / msg)

| Monthly Orders (50% Verified) | 1× Utility (`PKR 4.15`) Total / Order | 3× Utility (`PKR 12.45`) Total / Order | 1× Marketing Reclass (`PKR 13.09`) Total / Order |
| ---: | ---: | ---: | ---: |
| **1,000** | PKR 26,820 (26.82) | PKR 30,970 (30.97) | PKR 31,290 (31.29) |
| **10,000** | PKR 121,695 (12.17) | PKR 163,195 (16.32) | PKR 166,395 (16.64) |
| **50,000** | PKR 363,710 (7.27) | PKR 571,210 (11.42) | PKR 587,210 (11.74) |

*(Note: Optional outbound Twilio IVR voice calls for unresolved high-risk orders are excluded from the table above because carrier termination rates into Pakistan vary by contract and must be quoted separately before pilot use.)*

---

## 4. Break-Even RTO Reduction Analysis

Assuming every prevented RTO saves **one two-way courier charge** (conservatively ignoring inventory tie-up, packaging damage, and lost resale velocity).

$$\text{Break-even RTO reduction (pp)} = \frac{\text{All-in Cost per Order}}{\text{Two-Way Courier Cost per RTO}} \times 100$$

*(Example: If baseline RTO is 25%, a 2.5 percentage-point reduction lowers RTO from 25.0% to 22.5% — i.e., 25 fewer failed deliveries per 1,000 shipped orders.)*

### Required Percentage-Point RTO Reduction to Break Even (50% Verified, 1× Utility = PKR 4.15)

| Monthly Volume | All-In Cost / Order | At PKR 350 / RTO | At PKR 475 / RTO | At PKR 600 / RTO |
| ---: | ---: | ---: | ---: | ---: |
| **1,000** (Single-host pilot) | PKR 26.82 | **7.66 pp** (77 RTOs) | **5.65 pp** (56 RTOs) | **4.47 pp** (45 RTOs) |
| **10,000** (Multi-tenant std.) | PKR 12.17 | **3.48 pp** (348 RTOs) | **2.56 pp** (256 RTOs) | **2.03 pp** (203 RTOs) |
| **50,000** (Multi-tenant high) | PKR 7.27 | **2.08 pp** (1,039 RTOs) | **1.53 pp** (765 RTOs) | **1.21 pp** (606 RTOs) |

### Infra + Messaging Only (Excluding Support Allocation, 50% Verified, 1× Utility = PKR 4.15)

| Monthly Volume | Direct Cost / Order | At PKR 350 / RTO | At PKR 475 / RTO | At PKR 600 / RTO |
| ---: | ---: | ---: | ---: | ---: |
| **1,000** | PKR 11.82 | **3.38 pp** | **2.49 pp** | **1.97 pp** |
| **10,000** | PKR 7.67 | **2.19 pp** | **1.61 pp** | **1.28 pp** |
| **50,000** | PKR 4.87 | **1.39 pp** | **1.03 pp** | **0.81 pp** |

### Strategic Takeaway (Consistent with [COST_SENSITIVITY.md](COST_SENSITIVITY.md))
At live Pakistan Meta Utility rates (~PKR 4.15/message), **direct messaging cost is tiny compared to a PKR 350–600 courier loss**. Therefore:
- Claiming *"ML triage saves WhatsApp message spend"* is weak economics.
- The true commercial lever of selective risk scoring is **controlling buyer drop-off friction, dispatch delay, and human/IVR review effort** — letting low-risk orders ship unimpeded while reserving high-friction steps (reminders, calls, partial prepayment) for genuinely high-risk orders.

---

## 5. FX & Rate Sensitivity (10,000 Orders/Mo, 50% Verified, 1× Utility)

| Scenario | FX (PKR/USD) | Meta Rate | WhatsApp Cost / Mo | Total Cost / Mo | Cost / Order |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline Utility | 276.7 | $0.0150 | PKR 20,750 | PKR 121,695 | PKR 12.17 |
| PKR depreciation (+15%) | 318.2 | $0.0150 | PKR 23,865 | PKR 133,112* | PKR 13.31 |
| Marketing reclass risk | 276.7 | $0.0473 | PKR 65,440 | PKR 166,385 | PKR 16.64 |
| 3-message sequence | 276.7 | $0.0450 | PKR 62,250 | PKR 163,195 | PKR 16.32 |

*\*Assumes USD-denominated infra also scales +15% with PKR depreciation while PKR support stays fixed.*

---

## 6. Unverified Until Merchant Pilots

The following variables **cannot be proven from synthetic benchmarks or list pricing** and must be measured during consenting merchant pilots (ideally with a randomized holdout control group):

1. **Real merchant RTO baseline:** OrderNation's 2026 funnel (37.3% cancelled, 19.4% shipped value returned, ~49–57/100 collected) comes from **one large retailer across mixed windows**, not a representative sample of small/mid-size sellers.
2. **Buyer drop-off from verification friction:** What fraction of *genuine* Pakistani COD buyers cancel, ignore WhatsApp, or switch competitors simply because they were asked to confirm before dispatch.
3. **Actual WhatsApp response & confirmation rates:** Real click/reply rates across Karachi, Lahore, Islamabad, and Tier-2/3 cities (and whether bad-faith buyers still click "Confirm" then refuse at the door).
4. **Courier fake-attempt (`CNA` / "customer not available") rate:** How many RTOs are caused by courier rider behavior rather than buyer intent — pre-dispatch verification cannot prevent fake delivery attempts.
5. **Voice-note frequency & real-world WER:** The measured 31.38% Whisper Small WER is on clean Google FLEURS read speech, not noisy phone-recorded COD voice notes.
6. **Meta template reclassification & actual invoices:** Whether live order-verification templates remain classified as `UTILITY` ($0.0150) rather than `MARKETING` ($0.0473) on seller WABAs.
7. **Paid hosting & support load:** Real CPU/memory utilization, backup storage growth, and staff hours spent per onboarded merchant.
