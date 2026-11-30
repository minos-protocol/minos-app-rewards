# Minos App Rewards

Daily reward eligibility and estimates for Minos App miners on Bittensor
subnet 107 (SN107). Amounts are denominated in SN107 alpha (α).

## Check a daily reward estimate

1. Open the payout summary for the latest completed day in US Eastern time.
   [View payout summary][payout-summary]
2. To check a specific day, append `?date=YYYY-MM-DD` to the URL.
3. In the `reward_estimate` section, read
   `estimated_reward_per_eligible_miner_alpha`.

The summary also shows the day's credit minimum, eligible recipient count,
and payment status.

## Eligibility at a glance

- **Daily minimum.** A verified topic earns one credit. Upload retries keep
  the same credit. The default minimum is **15 verified credits**.
- **Payout shares.** Each eligible coldkey receives one share. Eligible
  miners awaiting a coldkey count toward the split and have a share held
  for manual payout.
- **Reward estimate.** Minos divides the projected 20-round SN107 reward pool
  by the total number of eligible recipients.

[Read the calculation guide][calculation-guide] for the formula, a worked
example, and API fields.

## Reproduce an estimate

The estimator uses Python 3.12 and uv. [Bittensor SDK setup][sdk-quickstart]

```sh
uv venv --python 3.12
uv pip install bittensor==11.3.7
```

Replace `PUBLIC_SN107_TREASURY_ADDRESS` with the public treasury coldkey
address for SN107.

```sh
.venv/bin/python estimate_rewards.py \
  --treasury-coldkey PUBLIC_SN107_TREASURY_ADDRESS
```

- Use `--date YYYY-MM-DD` to select a completed Eastern day. The estimator
  defaults to yesterday.
- Use `--emission-source ADDRESS` if the treasury has multiple SN107
  staking positions.

The estimator reads eligibility from Minos and historical stake from
Bittensor's public mainnet archive. [Bittensor network endpoints][network-docs]

## Tools

- `estimate_rewards.py` calculates an estimate from public data.
- `collect_emissions.py` records aggregate SN107 stake observations by date.
- `rewards.py` calculates shares from verified credit records and a supplied
  pool. [Reference calculation][reference-calculation]

## Run the tests

```sh
python3 -m unittest -v
```

The tests use synthetic data and mocked network responses.

[payout-summary]: https://app.theminos.ai/v1/payouts/summary
[calculation-guide]: docs/reward-calculation.md
[reference-calculation]: docs/reward-calculation.md#reference-calculation
[sdk-quickstart]: https://www.bittensor.com/docs/quickstart
[network-docs]: https://www.bittensor.com/docs/concepts/network#networks-and-endpoints
