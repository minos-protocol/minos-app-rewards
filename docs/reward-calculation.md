# Daily reward calculation

## Reward day and eligibility

A reward day runs from midnight to midnight in
`America/New_York` and follows daylight saving changes.

- **Credits.** Minos counts verified topics for the selected day. Repeat
  uploads retain the original credit. The default minimum is 15 credits.
- **With a coldkey.** Credits for the same payout coldkey are combined.
  The coldkey qualifies for one share when the total reaches the minimum.
- **Awaiting a coldkey.** An earning account that meets the minimum with
  credits recorded without an address qualifies for one held share.
  Accounts already represented by an eligible coldkey count through
  that coldkey.

The eligible recipient count includes each qualifying coldkey and each
qualifying account awaiting a coldkey.

## Estimate a share

### Method

1. Find finalized SN107 epoch blocks within the reward day.
2. Measure the treasury stake immediately before and after each epoch block.
3. Average the positive stake increases and multiply by 20 to project the
   daily pool.
4. Divide the projected pool by the eligible recipient count.

Minos uses a fixed 20-round projection. The count of observed epochs can
vary by date. [Bittensor epoch settlement][epochs]

The calculation rounds the pool and each share down to one billionth of an
alpha. Any remainder stays unallocated.

### Worked example

| Input or result | Synthetic value |
| --- | ---: |
| Positive epoch observations | 16 |
| Observed treasury stake increase | 12.345678912 α |
| Projected 20-round pool | 15.432098640 α |
| Eligible coldkeys | 5 |
| Eligible miners awaiting a coldkey | 2 |
| **Estimated reward per eligible miner** | **2.204585520 α** |

### Interpreting the estimate

- Stake movements in an epoch block can affect the measured increase.
- Pending verification can change the eligible count after the day closes.
- The summary reports confirmed payments separately from the estimate.

## Payout summary API

The summary uses the previous Eastern calendar date by default. Add the
`date` query parameter to look up a specific reward day.
[Open the payout summary][payout-summary]

```text
GET /v1/payouts/summary
GET /v1/payouts/summary?date=YYYY-MM-DD
```

### Eligibility and payment fields

- `date` is the reward day in Eastern time.
- `daily_minimum` is the verified credit threshold for that day.
- `eligible_payout_addresses` counts eligible payout coldkeys.
- `eligible_without_payout_address` counts eligible miners awaiting a coldkey.
- `eligible_recipients` gives the total shares used in the calculation.
- `paid_payout_addresses` counts addresses with a recorded payment for the day.
- `entries` contains day-specific display numbers and eligibility and
  payment flags.

### Estimate fields

The `reward_estimate` object includes two amounts in SN107 alpha.

- `projected_reward_pool_alpha` gives the projected 20-round pool.
- `estimated_reward_per_eligible_miner_alpha` gives one projected share.

If the day is still open or the chain observation is unavailable,
`reward_estimate` is `null`. If the eligible count is zero, the response
includes the pool when available and sets the per-miner amount to `null`.

## Reference calculation

The reference calculator accepts verified credit records and a pool amount
specified in the smallest payout unit.

```sh
python3 rewards.py \
  --date 2026-11-28 \
  --minimum-credits 3 \
  --pool-units 101 \
  examples/topics.json
```

The synthetic example has three eligible recipients. Each share is 33 units,
with two units left unallocated. [Example input][example-input] ·
[Expected report][example-report]

[epochs]: https://www.bittensor.com/docs/concepts/emissions#epochs
[payout-summary]: https://app.theminos.ai/v1/payouts/summary
[example-input]: ../examples/topics.json
[example-report]: ../examples/daily-rewards.json
