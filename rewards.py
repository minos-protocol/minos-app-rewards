"""Calculate equal daily payout shares from an offline credit snapshot."""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
WORK_STATES = {"verified", "pending", "incomplete", "invalid", "duplicate"}
DEFAULT_MINIMUM_CREDITS = 15


def receipt_fields(row):
    if not isinstance(row, dict):
        raise ValueError("expected a JSON object")
    credit_id = row["topic_credit_id"]
    if not isinstance(credit_id, str) or not credit_id or credit_id != credit_id.strip():
        raise ValueError("topic_credit_id must be a nonempty server ID")

    # Accept exports made before the payout field was renamed.
    legacy_field = "payout_hotkey"
    if "payout_coldkey" in row:
        coldkey = row["payout_coldkey"]
        if legacy_field in row and row[legacy_field] != coldkey:
            raise ValueError("conflicting payout coldkey fields")
    elif legacy_field in row:
        coldkey = row[legacy_field]
    else:
        raise KeyError("payout_coldkey")
    if coldkey is not None and (
        not isinstance(coldkey, str) or not coldkey or coldkey != coldkey.strip()
    ):
        raise ValueError("payout_coldkey must be a nonempty address or null")

    user_id = row.get("user_id")
    if user_id is not None and (
        not isinstance(user_id, str) or not user_id or user_id != user_id.strip()
    ):
        raise ValueError("user_id must be a nonempty server account ID or null")

    status = row["work_status"]
    if not isinstance(status, str) or status not in WORK_STATES:
        raise ValueError("unknown work_status")
    raw = row["first_uploaded_at"]
    if not isinstance(raw, str):
        raise ValueError("first_uploaded_at must be an ISO timestamp with an offset")
    when = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
    if when.utcoffset() is None:
        raise ValueError("first_uploaded_at needs an explicit time zone")
    return credit_id, (when.astimezone(timezone.utc), coldkey, status, user_id)


def calculate(rows, day, minimum_credits, pool_units):
    if type(minimum_credits) is not int or minimum_credits < 1:
        raise ValueError("minimum credits must be a positive integer")
    if type(pool_units) is not int or pool_units < 0:
        raise ValueError("daily pool must be a nonnegative integer")
    seen = {}
    totals = Counter()
    no_coldkey = Counter()
    users_by_coldkey = defaultdict(set)
    for index, row in enumerate(rows, start=1):
        try:
            credit_id, fields = receipt_fields(row)
        except (KeyError, ValueError, OverflowError) as exc:
            raise ValueError(f"receipt {index}: {exc}") from exc
        if credit_id in seen:
            if seen[credit_id] != fields:
                raise ValueError(f"receipt {index}: conflicting records for the same credit ID")
            continue
        seen[credit_id] = fields
        uploaded, coldkey, status, user_id = fields
        if status != "verified" or uploaded.astimezone(EASTERN).date() != day:
            continue
        if coldkey is None:
            no_coldkey[user_id] += 1
        else:
            totals[coldkey] += 1
            users_by_coldkey[coldkey].add(user_id)

    eligible = sorted(coldkey for coldkey, credits in totals.items() if credits >= minimum_credits)
    covered_users = {user_id for key in eligible for user_id in users_by_coldkey[key]}
    unlinked_credits = no_coldkey.pop(None, 0)
    pending = sorted(user_id for user_id, credits in no_coldkey.items()
                     if credits >= minimum_credits and user_id not in covered_users)
    if pending and None in covered_users:
        raise ValueError("eligible coldkey credits need user_id to calculate pending payouts without duplicates")

    recipient_count = len(eligible) + len(pending)
    share = pool_units // recipient_count if recipient_count else 0
    allocated = recipient_count * share
    return {
        "reward_date": day.isoformat(),
        "timezone": EASTERN.key,
        "minimum_credits": minimum_credits,
        "daily_pool_units": pool_units,
        "eligible_coldkeys": len(eligible),
        "eligible_without_coldkey": len(pending),
        "eligible_recipients": recipient_count,
        "per_coldkey_units": share,
        "reserved_units": len(pending) * share,
        "allocated_units": allocated,
        "unallocated_units": pool_units - allocated,
        "verified_topics_without_coldkey": sum(no_coldkey.values()) + unlinked_credits,
        "verified_topics_without_coldkey_or_user_id": unlinked_credits,
        "eligible_miners": [
            {"payout_coldkey": key, "verified_topics": totals[key], "reward_units": share}
            for key in eligible
        ],
        "pending_manual_payouts": [
            {"user_id": user_id, "verified_topics": no_coldkey[user_id], "reward_units": share}
            for user_id in pending
        ],
        "below_threshold_miners": [
            {"payout_coldkey": key, "verified_topics": totals[key]}
            for key in sorted(totals) if totals[key] < minimum_credits
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, type=date.fromisoformat, help="Eastern reward date")
    threshold = parser.add_mutually_exclusive_group()
    threshold.add_argument("--minimum-credits", type=int, default=DEFAULT_MINIMUM_CREDITS,
                           help="minimum verified credits to qualify (default: %(default)s)")
    threshold.add_argument("--above", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--pool-units", required=True, type=int,
                        help="total reward emission across 20 rounds, in the smallest payout unit")
    parser.add_argument("snapshot", type=Path, help="JSON array from the trusted work ledger")
    args = parser.parse_args()
    try:
        rows = json.loads(args.snapshot.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise ValueError("expected an array of receipts")
        minimum_credits = args.above + 1 if args.above is not None else args.minimum_credits
        report = calculate(rows, args.date, minimum_credits, args.pool_units)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Cannot calculate rewards: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
