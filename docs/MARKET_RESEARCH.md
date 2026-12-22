# Would a merchant pay for COD-Guard?

Commercial assessment · 22 December 2026 · Pakistan first, international comparisons

**Decision — keep developing the product, but test one paid use case before building a broader shipping platform.** A merchant can already buy order confirmation, explanations, risk flags, courier booking and return reporting together. Our best opportunity is to help sellers who already verify buyers decide which orders need intervention, recover genuine orders and prove the financial difference against their existing process. No merchant result yet establishes that we can do this better.

[Local vendor pricing and evidence](MARKET_COMPETITORS.md) · [Editable offline calculator](../reports/commercial-readiness/merchant-economics.html) · [Current merchant architecture](MERCHANT_PLATFORM.md)

## Who is worth pursuing first?

Start with Pakistani Shopify stores dispatching roughly 1,000–5,000 COD parcels monthly, with an existing confirmation process, repeat products, traceable consignment numbers, courier statements and someone responsible for returns. This is a proposed screening range. Prioritize stores with a visible difference between confirmation and successful delivery. Find the operations lead who reviews failures, then the owner who pays freight and knows product margins. Start with one category and one common carrier across stores to keep comparisons meaningful.

Ask for four numbers before offering a trial. How many *confirmed* orders returned last month? What did those failures actually cost? How many successful orders needed a change of address, date or item? What would the seller stop paying for if they switched? If records cannot answer, start with reconciliation. Avoid sellers who already have very low losses, very low shipment volume or no usable labels.

[OrderNation's study](https://www.ordernation.com/blogs/research/state-of-online-shopping-pakistan-2026) reports 94.5% COD in about 170,000 orders from one retailer and 19.4% of shipped **value** returned in a separate shipment analysis. Its reported search versus social differences justify testing source-specific performance. They cannot establish national return rates, the rate for a new shop, or the number of customers who will pay us. For market sizing, build a verified list of qualifying stores. At PKR 3,000 monthly, 25 paying stores mean PKR 75,000 monthly revenue and 100 mean PKR 300,000 before costs. These are milestones, not a demand forecast.

## What merchants can already buy

Public pages and official marketplace listings, including indexed copies, were reviewed without signing up. Prices can change by region, plan, usage, taxes and provider contract. Product descriptions are vendor claims. They establish available positioning, not quality, market share or incremental savings. International products below are design benchmarks unless local availability is independently confirmed.

### Pakistan

| Buying decision | Evidence and price | Implication |
|---|---|---|
| Buy a similar promise cheaply | [COD Order Shield](https://digitalsilkroute.com/solutions/cod-shield) lists PKR 949/month, history scoring, Roman Urdu, confirmation, advance requests and booking. Check volume and extra fees. | Closest headline substitute. Ask the seller to run identical difficult replies through both tools. |
| Automate confirmation | [ConfirmFlow](https://confirmflow.pk/) lists PKR 3,000–8,000/month for the first four daily volume bands, with additional official messaging and call costs. [Shopify offer](https://apps.shopify.com/confirmflow-whatsapp) is separate. | Competing by offering WhatsApp plus calls is weak. |
| Pay for confirmation evidence | [OrderWitness](https://orderwitness.com/) advertises PKR 7,999 for 500 credits with risk holds and proof of buyer decisions. [PakkOrder](https://pakkorder.com/) lists PKR 5,999/1,000 orders for Woo/custom. | An audit trail and a buyer score are already marketed. Verify credit consumption before comparing monthly bills. |
| Bundle software with shipping | [OneShip pricing](https://www.oneship.ai/pricing) offers zero platform fee up to 50 orders/day on its courier accounts, or advertises Rs 15–20 per shipped order with own accounts. [Buyer history](https://www.oneship.ai/features/delivery-confidence) and [failed delivery actions](https://www.oneship.ai/features/shipper-advice-ndr) are advertised. | Compare the whole freight invoice, service levels and software fee. A free platform is a strong substitute for a small shop. |
| Consolidate logistics | [ShipFox](https://apps.shopify.com/shipfox) offers 50 free monthly dispatches, packing, booking and reconciliation. Its [risk engine](https://www.shipfox.pk/features/ai) advertises network history, city and product signals. | A carrier dashboard or shared score would take substantial distribution and data to match. |
| Reconcile and flag returns | [Parcelo](https://parcelo.pk/) offers free up to 300 parcels, Growth at USD 11.99/month for 2,000 and Pro at USD 19.99. [Return Guard](https://apps.shopify.com/return-guard) advertises 50 trial orders, city normalization and explainable scores. | A returns dashboard, invoice matching or typo correction alone is easy to substitute. |
| Keep the existing process | Staff use WhatsApp Business, calls, a spreadsheet and courier portals. | Compare with actual payroll, delays and missed sales. Minutes freed do not automatically reduce wages. |

Additional offers, uncertain names and plan differences are in the [Pakistan appendix](MARKET_COMPETITORS.md). An existing [CODGuard Shopify listing](https://apps.shopify.com/cod-guard) also occupies the obvious search term. Pick a distinctive commercial name before paying for distribution. This finding only concerns discoverability.

### International

| Market and source | What is already offered | Lesson for Pakistan |
|---|---|---|
| India · [GoKwik](https://www.gokwik.co/product/kwikcheckout?_gc=1) | Selective COD restrictions, fees, OTP and partial upfront payment by risk. | A risk decision can change what payment options are offered before purchase. Measure lost conversion as well as returns. |
| India · [Shiprocket Sense](https://www.shiprocket.in/sense/) and [failed delivery workflow](https://support.shiprocket.in/support/solutions/articles/43000664210-how-to-process-an-ndr-) | Address intelligence and risk APIs, corrections and reattempts after a failed delivery. | Distinguish a correctable delivery problem from refusal. A bad address is a recovery opportunity. |
| India · [Hillteck](https://apps.shopify.com/cod-order-verification) | Pay-as-you-go India pricing of USD 0.022 per IVR call and USD 0.0102–0.0375 per WhatsApp message, recharge from USD 30. | Automated calls are commodity functionality. Other countries have separate rates. |
| Shopify · [COD King](https://apps.shopify.com/cash-on-delivery-cod-order-confirmation) and [Releasit](https://apps.shopify.com/releasit-cod-order-form) | Free entry options, COD forms, verification and checkout conversion features. COD King supports deposits. Releasit offers upsells. | Competitors can fund verification with conversion gains. Track profit across every eligible order. |
| Bangladesh · [CODFlow](https://apps.shopify.com/codflow-2) | Checks phone-linked delivery history across local carriers before creating orders. | Courier partnerships can create a data advantage. Do not assume equivalent access or permission in Pakistan. |
| Saudi Arabia, Gulf and Egypt · [ArabyBot](https://apps.shopify.com/arabybot) | Dialect-aware WhatsApp conversations, COD buttons and shared inbox. | Regional language support is expected. Benchmark modifications, conditional replies and ambiguous speech. |
| Colombia · [Entregado](https://apps.shopify.com/entregado?locale=es) | Phone, address and merchant history, post-checkout confirmation, WhatsApp and risk holds. | Similar workflow exists outside South Asia. Local carrier access and tested outcomes matter more than the feature list. |

## What the software can defend today

| Capability | Current evidence | Assessment |
|---|---|---|
| Explainable order assessment | [Rules](../backend/app/risk_engine.py) and [feature gate](../backend/app/service.py#L99). [Shopify intake](../backend/app/shopify_routes.py#L115) lacks phone velocity and landmark signals. | Weaker than the enriched demo suggests. A synthetic short-address example scored 15 from Shopify fields and 40 with two extra signals. Both required verification. Measure how often a learned probability is available before marketing it. |
| Multilingual review | [Reply parser](../backend/app/verification.py) and [merchant voice review](../backend/app/merchant_verification.py#L491). A request to remove the cap correctly remains unresolved. | Useful safeguard. No evidence of superior language accuracy against competitors. Test genuine confirmations, item changes, date changes, corrections and uncertain audio independently. |
| Outcome quality | [Merchant training export](../backend/app/merchant_couriers.py#L180) requires corroborated refusals. [Seller training](MERCHANT_PLATFORM.md#couriers-and-training-inputs) stays in shadow. | Potential advantage in label quality. The refusal model cannot represent every reason a delivery failed. Keep separate outcomes for carrier failures and correctable addresses. |
| Operating workflow | Existing shipment linking, TCS polling and forwarded outcomes. [Prepaid and courier advice](DISPATCH_ADVICE.md) are experimental. | Behind vendors offering multi-carrier booking, deposits and reconciliation. Integrate with the seller's current tools first. |
| Financial proof | [Savings report](../backend/app/savings_report.py) deliberately leaves seller savings unknown. [Benchmark](BENCHMARK.md) has 40.77% recall and 16.47% false-positive rate on 1,184 synthetic orders. | Appropriate disclosure. No conversion from synthetic recall, flags or cancellations to actual money saved is valid. |

## How much could a seller keep?

**Net monthly gain = avoided failed-shipment expense + displaced spending + extra contribution from rescued deliveries − lost contribution from genuine sales − new communications − subscription − other incremental expenses.**

For each order count the economic change once. If a failure becomes a delivery, compare its full net contribution in each state. If a parcel is stopped before shipping, use only the expense actually avoided. Never book the retail price of a returned product as a saving. [Leopards Retail COD](https://ecom.leopardscourier.com/business/ecommerce-retail_cod) explicitly advertises zero return fees. Outbound costs may still apply. Use billed rates by carrier, route and weight. A pre-dispatch cancellation does not incur a return trip.

### Working assumptions for 1,000 shipments a month

Assume 200 returns in the current process, PKR 350 avoidable expense per failed dispatch, 250 contacts at PKR 5 each, PKR 3,000 subscription and two genuine sales lost at PKR 1,000 contribution each. No savings from staff, replaced software or recovered sales. These are illustrative inputs rather than observed prices, rates or predictions. The 20% count is independent of the OrderNation value figure. A 10% relative improvement means 20 fewer failures per original 1,000 shipments.

| Share of existing returns prevented | Avoided failures | Freight saved, PKR | Net monthly, PKR |
|---:|---:|---:|---:|
| 0% | 0 | 0 | −6,250 |
| 2% | 4 | 1,400 | −4,850 |
| 5% | 10 | 3,500 | −2,750 |
| 10% | 20 | 7,000 | +750 |
| 15% | 30 | 10,500 | +4,250 |
| 20% | 40 | 14,000 | +7,750 |
| 25% | 50 | 17,500 | +11,250 |

Break-even is 18 prevented failures, about 9% of existing returns. One more lost genuine sale turns the 10% case into a PKR 250 loss. The [walkthrough](../presentation/cod-guard-walkthrough.html#L122) assumes 25% prevention and deducts messaging alone, yielding PKR 16,250. Under the same effectiveness, the fee and lost margin lower that to PKR 11,250. Neither figure is proven.

### Which merchants can afford the software?

Holding the 10% improvement, volume and other costs constant, a seller avoiding PKR 200 per failure loses PKR 2,250. At PKR 350 the seller gains PKR 750. At PKR 600 they gain PKR 5,750. At PKR 350 the maximum fee before the seller breaks even is PKR 3,750. To leave half the pre-fee benefit with the seller, charge at most PKR 1,875. If an existing plan costing PKR 949 disappears, add 949 once, using **incremental** improvement over that tool. Equal outcomes and identical usage mean switching from 949 to 3,000 costs PKR 2,051 more. It would take six additional PKR 350 failures prevented to justify that premium.

| Normal shipments | Assumed monthly fee | Extra lost sales | Net at 10% improvement | Net at 20% improvement |
|---:|---:|---:|---:|---:|
| 500 | 1,500 | 1 | +375 | +3,875 |
| 1,000 | 3,000 | 2 | +750 | +7,750 |
| 5,000 | 8,000 | 10 | +10,750 | +45,750 |

All figures in PKR. The larger plan is a pricing test. Messaging, baseline failures and lost sales scale linearly here. Recalculate using actual statements and contact frequency. At 1,000 shipments with everyone contacted once, the 10% case becomes a PKR 3,000 loss. Measuring whether selective contact works is commercially essential.

## Can we afford to sell it?

The [internal operating model](OPERATING_COST_MODEL.md) is a planning budget. At 10,000 total monthly orders, infrastructure plus support alone is PKR 100,345. Ten shops paying PKR 3,000 each yield only 30,000. Even with communications passed through at cost, the shortfall is PKR 70,345 before acquisition and development. At 50,000 orders the modeled fixed allocation is 256,960, or PKR 5,139 per 1,000 orders. A PKR 3,000 plan still loses money under those assumptions.

**Do not set a permanent low price yet.** To keep a proposed 60% gross margin on PKR 3,000 of software revenue with messaging billed separately, direct monthly costs must fall to PKR 1,200 per store. Measure actual hosting, support minutes, onboarding amortization, payment fees and voice compute. Test shared infrastructure, optional voice processing and automated onboarding. Do not remove tenant isolation or recovery safeguards. If the budget cannot fall, seek higher-value stores or sell an audit service before committing to a subscription.

## Build and test in this order

1. **Weeks 1–2, explain the losses.** Import the seller's historical orders and carrier statements. Join by tenant, order and shipment. Report unmatched shipments, confirmed-but-returned orders, actual charges and missing features. Compute phone velocity from prior orders only. Make address uncertainty visible. Keep the original decision and feature timestamp. Historical losses establish opportunity, never prevention.
2. **Weeks 3–4, resolve one frequent cause.** Start with incomplete addresses if the evidence warrants it. Ask for a missing landmark or delivery date in the buyer's preferred language. Show the proposed change to staff, require approval, and synchronize the corrected address before release. Record abandonment, correction success and missed dispatch cutoffs. Avoid automatically clearing an order based on a generic yes if the material problem is unresolved.
3. **Weeks 5–6, make the comparison measurable.** Assign buyers consistently within each seller to current workflow or assisted workflow before intervention. Keep existing consent checks and seller override. Log exposures, billed messages, net contribution, intervention time, correction history and delivery outcome for both groups. Start with a shadow report to validate coverage, then test prospectively with consent. Never send traffic or change live orders without authorization.
4. **After settlement, price the proven result.** Compare contribution per 100 eligible orders, including cancelled, held and delayed orders. Reconcile fees, refunds and late corrections. Report uncertainty, unresolved shipments and differences by store. Require evidence that benefits survive fees, return delays and genuine-sale losses. Ask for a paid renewal at a pre-agreed price before expanding.

For scale, detecting a difference from 20% to 18% failure incidence with an equal split, two-sided 5% significance and 80% power takes roughly 6,040 independent orders **per arm** by a normal approximation. Repeat buyers, incomplete outcomes and store differences can increase the requirement. This is an illustration for a binary secondary metric. Size the primary profit test from observed contribution variance. A short trial can validate workflow and willingness to pay without proving a two-point reduction.

### Proposed commercial gates

* Interview ten qualifying merchants and ask for redacted examples of costly confirmed returns. Test whether three will provide usable records and whether at least two will commit to a paid extension if a written target is met. These are proposed targets. No outreach was performed.
* Before enabling live recommendations, aim for at least 95% of settled consignments matched to order records, disclose missing costs, and resolve any unexplained decision changes. Measure the learned-score coverage separately.
* Expand only if sellers retain a meaningful portion of verified incremental profit, dispatch speed and genuine delivery volume are protected, and direct costs fit the price. If returns mostly reflect courier failures, pivot to resolving failed delivery attempts. If data cannot demonstrate a gain, do not sell a savings guarantee.

**Defer** rebuilding a complete ERP, launching a cross-store blacklist, adding a generic AI chatbot and expanding abroad. The first defensible asset would be permissioned, time-stamped evidence of which intervention improves net contribution for which local orders, plus integration into the merchant's existing work.
