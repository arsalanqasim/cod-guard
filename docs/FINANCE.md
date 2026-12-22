# Merchant finance and pilot comparisons

Open **Finance** in the dispatch queue as a store owner. The three views separate statement evidence, monthly projections and the expected contribution of an intervention. None changes an order, activates a model, contacts a buyer or charges a merchant. The application does not retain the uploaded CSV or save assumptions after the dialog closes.

## Reconcile a statement

Download the header from **Statement**. Use a normalized CSV export with one row per order, consolidating split invoice lines beforehand. Include the COD-Guard order ID. Do not upload customer names, addresses, phone numbers or full courier files with unrelated fields.

The following fictitious rows illustrate the format. They require corresponding linked orders in the selected store to reconcile.

~~~csv
order_id,courier,tracking,outcome,gross_cod,freight,expected_freight,goods_cost,other_cost,arm
A,tcs,TRACK1,delivered,2000.25,250,200,1000,5,control
B,tcs,TRACK2,returned,0,350,,0,5,assisted
C,,,cancelled,0,0,,0,2,assisted
~~~

Use UTF-8, the exact header order, at most 5,000 rows and 1 MiB. Amounts are nonnegative PKR with at most two decimal places. Enter known zeros explicitly. Missing cost and settlement values remain unresolved.

| Column | Interpretation |
|---|---|
| order_id | Internal ID in this store. A storefront order number may differ. |
| courier and tracking | Match the shipment link and courier evidence. Tracking is normalized to uppercase. |
| outcome | delivered, returned or refused must match the latest order outcome and courier evidence. Use pending until settled. Cancelled requires a storefront cancellation with no conflict, shipment or outcome, blank shipping references and zero freight. |
| gross_cod | Cash collected before freight and other deductions. Must match the order amount for delivery or zero otherwise. Net payouts require conversion using statement deductions before upload. Partial settlements, discounts after purchase and amount differences need separate review. |
| freight | Actual total billed outbound and return freight including applicable surcharges. A previously recorded courier fee must agree. |
| expected_freight | Optional contractual amount. Differences are highlighted. Matched totals always use actual freight. |
| goods_cost | Cost of goods consumed or lost. Use zero for fully restocked returns. |
| other_cost | Non-freight costs including packaging, payment fees, messages, refunds, staff expense and allocated subscriptions. Count each cost once. |
| arm | Leave blank for ordinary reconciliation. For a preassigned comparison use control or assisted. |

Duplicates exclude **every** occurrence of the same order or carrier/tracking pair. Missing links, inconsistent evidence, unknown or synthetic orders and incomplete costs also stay out of totals. Resolve exceptions against the source system and rerun the entire file. A matched row confirms consistency with the current store records. It does not independently verify the issuer or prove that a bank transfer cleared. Coverage is relative to submitted rows. Missing orders outside the file cannot be discovered from the file alone.

Matched contribution equals gross collections less freight, consumed goods and other entered costs. Failed freight covers returned and refused consignments only. Courier breakdowns describe outcomes and costs. Destinations, product mix and shipment selection can explain apparent differences between carriers.

The owner-only endpoint is POST /merchant/finance/reconcile with multipart fields file, control and assisted. Group counts default to zero. Monetary output uses integer paisa, except seller_savings_pkr, which deliberately remains null. The route uses the merchant session, portal origin protection, operator limits and a tenant-scoped database read. No migration is required.

## Compare an externally assigned trial

Before intervention, define eligibility, assign buyers consistently to the existing or assisted workflow, record the assignment and freeze both original counts. Keep repeated customers in one arm. Apply normal consent and staff safeguards. After settlement, include **all** eligible orders, even cancelled or pending ones. Allocate shared charges consistently to avoid hiding the cost of either process.

Enter both original counts and upload the full cohort. Any exclusion, missing arm or count mismatch suppresses comparison. Unresolved holds and cancellations that lack storefront evidence must remain unresolved. Do not remove them to obtain a result. Files cannot be split for this comparison.

For each arm the report multiplies contribution per eligible order by 100. The difference is assisted minus control, rounded to one paisa after subtraction. The software checks counts but cannot establish randomization, detect every omitted or substituted order, or account for repeat-customer correlation. Review uncertainty and imbalance separately before making commercial claims. This descriptive result does not establish savings.

## Explore a proposed change

**What if?** estimates monthly benefit from avoided failed shipments, less contact costs, software fees, additional expenses and margin lost on genuine sales. Use a contact cost inclusive of reminders and applicable call or messaging charges. The default example assumes 1,000 normal shipments, 20% returns, 10% relative prevention and PKR 350 per avoided failure. Subtracting PKR 1,250 in messaging, a PKR 3,000 fee and two lost margins of PKR 1,000 leaves PKR 750. Preventing 18 returns covers costs. One more lost sale makes this a PKR 250 loss.

**Per order** compares immediate dispatch against an illustrative intervention. Margin already deducts successful delivery costs. Multiply that margin by delivery probability, subtract failure expense weighted by the unsuccessful shipment probability, then deduct the incremental intervention expense on every eligible order. Under intervention, deliveries and stops are mutually exclusive shares of the entire group. Stops produce zero contribution before intervention expense. The remaining share fails after dispatch. Use actual order-specific costs and plausible probabilities. The form never derives probabilities from the rule score or treats a buyer cancellation as an avoided return.

See [commercial research](MARKET_RESEARCH.md), [operating budget](OPERATING_COST_MODEL.md) and [merchant platform](MERCHANT_PLATFORM.md). Pricing examples are hypotheses. Live billing, rate collection, bank integration, automatic trial allocation and learned intervention recommendations are outside this tool.

## Merchant cost profiles

Store owners can configure store-level unit economics under **Costs & usage** (backed by PostgreSQL table `merchant_cost_profiles`, schema v5). All monetary fields are stored as integer paisa, while the portal displays and accepts PKR values with up to two decimals.

- `GET /merchant/finance/costs` (owner read, `Cache-Control: no-store`): returns the saved cost profile or defaults with `configured: false`.
- `PUT /merchant/finance/costs` (owner write, `Cache-Control: no-store`): validates bounds, upserts the tenant's profile, and records an audit event `cost_profile_updated`.

| Field | Range | Default |
|---|---|---|
| `default_margin_pct` | `0`..`95` | `35.0` |
| `packaging_paisa` | `0`..`50_000_000` | `5000` (PKR 50) |
| `outbound_freight_paisa` | `0`..`50_000_000` | `25000` (PKR 250) |
| `return_freight_paisa` | `0`..`50_000_000` | `10000` (PKR 100) |
| `cod_fee_bps` | `0`..`1500` (basis points, 100 = 1%) | `200` (2%) |
| `message_cost_paisa` | `0`..`50_000_000` | `500` (PKR 5) |
| `call_cost_paisa` | `0`..`50_000_000` | `1500` (PKR 15) |
| `staff_review_paisa` | `0`..`50_000_000` | `2500` (PKR 25) |
| `monthly_subscription_paisa` | `0`..`50_000_000` | `300000` (PKR 3,000) |
| `courier_rates` | optional map of courier name to `{outbound_paisa, return_paisa}` (max 50 couriers) | `{}` |

## 90-day historical loss audit

The **Loss audit** tab lets a store owner upload a standalone UTF-8 CSV (up to 10,000 rows and 2 MiB) to inspect historical failed freight before or outside a live trial. Uploaded files are processed in memory and never retained on disk or in the database.

Endpoint: `POST /merchant/finance/loss-audit` (owner write, multipart field `file`, `Cache-Control: no-store`).

Exact header order:

~~~csv
order_id,order_date,city,product,courier,amount_pkr,outcome,billed_freight_pkr,address_issue,confirmed_before_ship
~~~

| Column | Accepted values |
|---|---|
| `order_id` | Non-empty order identifier. Every occurrence of a duplicate ID is excluded and listed in `observed.exceptions`. |
| `order_date` | Optional date string for reference. |
| `city`, `product`, `courier` | Optional labels (blank defaults to `Unspecified` / `unspecified` when grouped). Courier names are lowercased. |
| `amount_pkr`, `billed_freight_pkr` | Optional nonnegative PKR with at most two decimal places. |
| `outcome` | `delivered`, `returned`, `refused`, `cancelled`, or `pending`. |
| `address_issue`, `confirmed_before_ship` | `0`, `1`, `true`, `false`, `yes`, `no`, or blank (unknown). |

The response separates observed history from modeled gross freight opportunity:

- `observed`: order and outcome counts, `settled_shipments`, `return_rate_pct` (`null` when there are no settled shipments), `total_failed_freight_paisa`, `confirmed_but_returned`, `address_related_failures`, `top_loss_cities` (top 10 by failed freight), `top_loss_products` (top 10 by failed freight), `courier_breakdown` (`courier`, `shipments`, `delivered`, `failed`, `failed_freight_paisa`), and `exceptions` (duplicate IDs and invalid rows).
- `estimated_opportunity`: `prevention_10pct_paisa`, `prevention_15pct_paisa`, `prevention_20pct_paisa`, plus a note stating this models gross freight opportunity only and does not deduct messaging, software fees, or lost genuine sales.
- `measured_improvement`: always `null`.

## Operational usage and job queue health

`GET /merchant/ops/usage` (owner read, `Cache-Control: no-store`) reports tenant-scoped PostgreSQL counts and queue status:

- `counts`: `orders`, `verification_attempts`, `voice_jobs`, `buyer_links`, and `buyer_cases`.
- `integration_jobs`: grouped counts for `queued`, `running`, `done`, and `failed`.
- `estimated_direct_usage_paisa` and `usage_breakdown`: estimated direct messaging and voice usage calculated from `verification_attempts * message_cost_paisa + voice_jobs * call_cost_paisa` using the tenant's saved cost profile (or defaults).
- `tiers`: illustrative pricing hypotheses only (`Starter` 150,000 paisa / PKR 1,500, `Growth` 300,000 paisa / PKR 3,000, `Professional` 800,000 paisa / PKR 8,000), explicitly marked `illustrative: true`.
- `evidence_basis`: `heuristic_prior`.
