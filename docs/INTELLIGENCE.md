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

## Checks

Run `python -m unittest discover -s tests -p test_storefront_features.py` for parser and suggestion fixtures. Use disposable PostgreSQL and Redis as described in the [merchant integration guide](MERCHANT_PLATFORM.md) for history, replay, source correction and redaction tests.
