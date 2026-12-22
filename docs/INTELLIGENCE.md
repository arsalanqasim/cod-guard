# Evidence behind a dispatch decision

The merchant order pane separates rule points, learned probability and input coverage under **Risk signals**. A missing input stays unknown. An order that lacks history may still need verification. A rule score of 40 is 40 points out of 100, and does not represent a 40% probability.

## What a storefront supplies

| Input | How it is derived | Limits |
|---|---|---|
| Mobile format | Normalize a Pakistani mobile number when present. | This checks formatting only. A withheld or absent number stays unknown. |
| Address | Count words and check for a recognized landmark phrase in the supplied address. | A missed landmark is possible. No street text is stored by this parser. Shopify protected fields must be enabled and available. |
| Purchase hour | Convert Shopify's offset-aware creation time or WooCommerce's GMT creation time to Pakistan time. | Missing, invalid and future times do not become the current hour. |
| Prior orders | For each normalized phone, count earlier purchases already observed by this merchant across Shopify and WooCommerce. Velocity includes the current order plus earlier purchases in the preceding 24 hours. | Requires PostgreSQL schema v4 or later, valid source time and a normalized mobile. A shared phone can represent several people. |
| Prior delivery or refusal | Require a linked consignment, matching courier evidence and a matching latest order outcome recorded before this purchase. A refusal also requires a corroboration record predating the purchase. | An ordinary return or failed attempt contributes no refusal. Corrections can affect future intake. |

Run the [merchant migration](MERCHANT_PLATFORM.md) before enabling the updated workers and API. History starts with eligible orders ingested after migration. It is indexed by a tenant-specific pseudonym derived with the configured authentication key. Changing that key breaks history continuity. Treat these identifiers as sensitive. A Shopify redaction removes that order's index entry. Replacing a phone invalidates its history link. A customer history count cannot prove the identity or intent of a buyer.

The order snapshot records the evidence available on first ingestion. Later orders do not retroactively refresh earlier counts. A delayed webhook may have incomplete history. Equal timestamps are excluded, and the pipeline does not reconstruct what another system knew historically. These counts are for live operations and must not be used as an unbiased retrospective evaluation. A current outcome corrected after purchase is conservatively excluded rather than reconstructing a superseded label.

## Reproduce the 40-point example

In an isolated test merchant, create three eligible orders with distinct creation times within 24 hours, in chronological order. Use the same synthetic phone, a daytime purchase, a low amount, the address “House 5” and no earlier deliveries. The third order gets 20 velocity points, 15 short-address points and 5 missing-landmark points. The two address checks form a single signal group. See `test_time_ordered_merchant_history_and_phone_change` in [the merchant suite](../tests/test_merchant_platform.py).

No independent fraud-history field is inferred from refusals. Standard storefront payloads therefore still lack at least one feature required by the bundled synthetic baseline. An unavailable probability is expected. **Never apply the synthetic benchmark's recall or cost estimates to storefront traffic.** Seller-specific models remain separate shadow candidates. A new production policy requires real time-ordered evaluation, adequate input coverage and comparison to the incumbent.

## Staff review

For unclear replies, **Buyer evidence** can show several advisory prompts for possible unauthorized orders, address changes, rescheduling, item changes, trust concerns and price questions. These are English, Roman Urdu and Urdu pattern matches. Staff must check the original message. No suggestion changes the basket, contact consent, shipping instructions or dispatch decision. Merchant voice transcripts still require review.

When [next-action advice](DISPATCH_ADVICE.md) is enabled and requests an address correction, save the change in the source store first. Use **Check a corrected address** to validate the address against the stored city and record a review. This action updates the address finding only. It does not write back to the store or release a hold.

## Structured Pakistani address parsing

`parse_pakistan_address(address, city="")` in [address_quality.py](../backend/app/address_quality.py) extracts normalized delivery fields across English, Roman Urdu, and Urdu script without modifying the existing `classify_address` contract:

- **Fields extracted:** `city`, `area` (canonical Pakistani neighborhood names such as `DHA`, `Gulshan-e-Iqbal`, `Bahria Town`, `Johar Town`, `Model Town`, `Clifton`, `Saddar`, `PECHS`, `North Nazimabad`, `Satellite Town`, `PWD`, `Scheme 33`, `Gulberg`, `Garden Town`, `Wapda Town`, `Cantt`, and Islamabad sectors `F-6`..`G-15`, `I-8`..`I-10`), `sector`, `phase`, `block`, `house`, `flat`, `street`, `landmark`, and `has_map_pin` (Google Maps / `maps.app.goo.gl` / `goo.gl/maps` / `geo:` URLs).
- **Diagnostics:** `completeness` (`complete`, `partial`, or `incomplete`), `issues` (reusing `classify_address` reason codes), `missing_fields`, and `recommended_action`.

## Time-ordered cohort diagnostics

`cohort_diagnostics(db, tenant, order)` in [storefront_features.py](../backend/app/storefront_features.py) computes strictly time-ordered (`h.placed_at < order_placed_at`), merchant-scoped priors on PostgreSQL using `merchant_feature_history`, `orders` (decrypting private fields via `open_order`), `merchant_shipments`, `outcomes`, and `courier_outcome_evidence`:

- `city_sample` and `city_delivery_rate` (`None` when `city_sample < 5`).
- `product_sample` and `product_return_rate` (`None` when `product_sample < 5`).
- `order_value_sample` and `order_value_ratio` against the merchant's prior median order amount (`None` when `order_value_sample < 5`).

Non-PostgreSQL connections (such as local SQLite tests) or orders without a placement timestamp safely return zero counts and `None` rates.

## Profit-aware action comparison

`GET /merchant/orders/{order_id}/profit-advice` in [decision_intelligence.py](../backend/app/decision_intelligence.py) is a read-only advisory endpoint (`Cache-Control: no-store`). It never modifies an order, decision, or store state, and never claims proven savings.

- **Cost defaults:** Uses the tenant's `merchant_cost_profiles` row when present, falling back to `default_cost_profile()` matching schema v5 defaults. All monetary values are integer paisa.
- **Evidence basis:** Reports `evidence_basis: "learned_model"` only when `assessment["ml_probability"]` is present. Otherwise it uses `evidence_basis: "heuristic_prior"`, deriving a bounded failure prior (`[0.08, 0.75]`) transparently from `rule_score` and explicitly labeling it as non-learned.
- **Actions compared:** `ship_now`, `whatsapp_verify`, `address_clarify`, `urdu_call`, `request_advance`, and `human_review`, returned sorted by `expected_contribution_paisa` descending alongside `intervention_cost_paisa`, `sample_size`, and modeled assumption notes.

## Statistical courier benchmarks

`GET /merchant/intelligence/couriers` (optional `?city=...`) in [courier_intelligence.py](../backend/app/courier_intelligence.py) aggregates tenant-scoped `courier_outcome_evidence` joined with latest `outcomes` and `orders` (decrypted via `open_order`), returning `Cache-Control: no-store`:

- Groups by normalized `(city_key, courier)` with counts for `shipments`, `delivered`, `returned`, and `refused`.
- Reports `delivery_rate` together with 95% Wilson score confidence interval bounds (`wilson_low`, `wilson_high`) via `wilson_interval(successes, total, z=1.96)`.
- Sets `low_sample: true` whenever `shipments < 20` so teams avoid drawing conclusions from small samples.
- Computes `avg_billed_freight_paisa` and `expected_contribution_paisa` when billed freight is present, sorting by `city` and then `expected_contribution_paisa` descending (or `delivery_rate` descending when freight is missing).

## Checks

Run `python -m unittest discover -s tests -p test_storefront_features.py` and `python -m unittest discover -s tests -p test_decision_intelligence.py` for parser, cohort fallback, profit-advice, and courier benchmark tests. Use disposable PostgreSQL and Redis as described in the [merchant integration guide](MERCHANT_PLATFORM.md) for history, replay, source correction and redaction tests.
