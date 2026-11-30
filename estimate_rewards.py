"""Estimate a completed Eastern day's SN107 reward from public data."""

import argparse
import asyncio
from datetime import date, datetime, time, timedelta
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from rewards import EASTERN

SUMMARY_URL = "https://app.theminos.ai/v1/payouts/summary"
ARCHIVE_URL = "wss://archive.chain.opentensor.ai:443"
SUBNET = 107
ESTIMATED_ROUNDS = 20
UNITS_PER_ALPHA = 10**9


def fetch_summary(day, missing_override=None):
    query = urlencode({"date": day.isoformat(), "limit": 1})
    try:
        with urlopen(f"{SUMMARY_URL}?{query}", timeout=10) as response:
            summary = json.load(response)
    except HTTPError as exc:
        raise ValueError(f"Minos summary returned HTTP {exc.code} for {day}") from None

    if not isinstance(summary, dict) or summary.get("date") != day.isoformat() or (
        summary.get("timezone") != EASTERN.key
    ):
        raise ValueError("Minos returned a summary for a different day or timezone")

    minimum = summary.get("daily_minimum")
    keyed = summary.get("eligible_payout_addresses")
    missing = summary.get("eligible_without_payout_address", missing_override)
    if missing is None:
        raise ValueError(
            "Minos did not report the count without a coldkey. "
            "Use --eligible-without-coldkey only with a verified count for this date."
        )
    total = summary.get("eligible_recipients", None)
    if type(minimum) is not int or minimum < 1 or any(
        type(value) is not int or value < 0 for value in (keyed, missing)
    ):
        raise ValueError("Minos returned invalid eligibility counts")
    if total is not None and (type(total) is not int or total != keyed + missing):
        raise ValueError("Minos eligibility totals do not match")
    return minimum, keyed, missing


async def block_before(chain, timestamp, tip, tip_time, target):
    """Find the last finalized block strictly before an Eastern midnight."""
    if target > tip_time:
        raise ValueError("The archive has not finalized the end of this reward day")
    distance = (tip_time - target) // 12_000 + 32
    low = max(1, tip - distance)
    low_time = await chain.query(timestamp, block=low)
    while low_time >= target:
        if low == 1:
            raise ValueError("Reward date predates the chain archive")
        distance *= 2
        low = max(1, tip - distance)
        low_time = await chain.query(timestamp, block=low)
    high = tip
    while high - low > 1:
        mid = (low + high) // 2
        if await chain.query(timestamp, block=mid) < target:
            low = mid
        else:
            high = mid
    return low


async def epoch_blocks(chain, last_epoch, start, end):
    """Walk historical epoch markers, including epochs delayed by the chain."""
    height = await chain.query(last_epoch, [SUBNET], block=end)
    blocks = []
    while height > start:
        if height > end or len(blocks) == 128:
            raise ValueError("Unexpected historical epoch markers for SN107")
        blocks.append(height)
        end = height - 1
        height = await chain.query(last_epoch, [SUBNET], block=end)
    return list(reversed(blocks))


async def fetch_emission(day, coldkey, source=None):
    try:
        import bittensor as bt
        from bittensor.sp_core import ss58_decode
    except ImportError:
        raise ValueError("Install the Bittensor SDK with: uv pip install bittensor==11.3.7") from None

    try:
        coldkey_bytes = bytes(ss58_decode(coldkey))
        if len(coldkey_bytes) != 32 or (source is not None and len(ss58_decode(source)) != 32):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Supply the treasury's public SS58 address and, if needed, its emission source") from None

    start, end = (
        int(datetime.combine(day + timedelta(days=offset), time.min, EASTERN).timestamp() * 1000)
        for offset in (0, 1)
    )
    storage = bt.storage.SubtensorModule
    async with bt.Subtensor(ARCHIVE_URL) as chain:
        tip = await chain.finalized_block()
        timestamp = bt.storage.Timestamp.Now
        tip_time = await chain.query(timestamp, block=tip)
        first, last = await asyncio.gather(
            block_before(chain, timestamp, tip, tip_time, start),
            block_before(chain, timestamp, tip, tip_time, end),
        )
        epochs = await epoch_blocks(chain, storage.LastEpochBlock, first, last)
        if not epochs:
            raise ValueError("No SN107 epochs were found for the selected day")

        if source is None:
            positions = await chain.staking.positions(coldkey, block=epochs[-1])
            sources = [p.hotkey for p in positions if p.netuid == SUBNET and p.stake.rao > 0]
            if len(sources) != 1:
                raise ValueError("The treasury needs one identifiable SN107 position or --emission-source")
            source = sources[0]

        capacity = asyncio.Semaphore(4)

        async def stake_change(block):
            async with capacity:
                owner, before, after = await asyncio.gather(
                    chain.query(storage.Owner, [source], block=block),
                    chain.staking.get(coldkey, source, SUBNET, block=block - 1),
                    chain.staking.get(coldkey, source, SUBNET, block=block),
                )
            amount = after.rao - before.rao
            if amount < 0 or (amount > 0 and bytes(ss58_decode(owner)) != coldkey_bytes):
                raise ValueError(f"Cannot attribute the treasury stake change at block {block}")
            return amount

        deltas = await asyncio.gather(*(stake_change(block) for block in epochs))
    credited = [amount for amount in deltas if amount > 0]
    if not credited:
        raise ValueError("No positive treasury stake change was observed on an SN107 epoch")
    return sum(credited), len(credited)


def alpha(units):
    return f"{units // UNITS_PER_ALPHA}.{units % UNITS_PER_ALPHA:09d}"


def estimate(day, minimum, keyed, missing, observed_units, observed_rounds):
    recipients = keyed + missing
    projected = observed_units * ESTIMATED_ROUNDS // observed_rounds
    return {
        "date": day.isoformat(),
        "timezone": EASTERN.key,
        "daily_minimum": minimum,
        "eligible_coldkeys": keyed,
        "eligible_without_coldkey": missing,
        "eligible_recipients": recipients,
        "observed_credit_rounds": observed_rounds,
        "observed_treasury_alpha": alpha(observed_units),
        "projected_rounds": ESTIMATED_ROUNDS,
        "projected_reward_pool_alpha": alpha(projected),
        "estimated_reward_per_eligible_miner_alpha": alpha(projected // recipients) if recipients else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    yesterday = datetime.now(EASTERN).date() - timedelta(days=1)
    parser.add_argument("--date", type=date.fromisoformat, default=yesterday, help="Eastern date, defaults to yesterday")
    parser.add_argument("--treasury-coldkey", required=True, help="public SN107 treasury address")
    parser.add_argument("--emission-source", help="public emission source when the treasury has several positions")
    parser.add_argument("--eligible-without-coldkey", type=int, help="verified count for older Minos summaries only")
    args = parser.parse_args()
    if args.date > yesterday:
        parser.error("Select a completed Eastern day")
    try:
        eligibility = fetch_summary(args.date, args.eligible_without_coldkey)
        emission = asyncio.run(asyncio.wait_for(
            fetch_emission(args.date, args.treasury_coldkey, args.emission_source), timeout=90,
        ))
        report = estimate(args.date, *eligibility, *emission)
    except (ValueError, OSError, TimeoutError, RuntimeError) as exc:
        parser.exit(1, f"Cannot estimate rewards: {exc or type(exc).__name__}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
