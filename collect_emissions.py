"""Publish finalized daily SN107 observations for the Minos payout summary."""

import argparse
import asyncio
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from estimate_rewards import SUBNET, fetch_emission
from rewards import EASTERN


def publish(output, day, observed_units, observed_rounds):
    if type(observed_units) is not int or not 0 < observed_units < 2**64:
        raise ValueError("Invalid observed emission amount")
    if type(observed_rounds) is not int or not 0 < observed_rounds <= 128:
        raise ValueError("Invalid observed epoch count")
    observation = {
        "version": 1,
        "date": day.isoformat(),
        "netuid": SUBNET,
        "observed_units": observed_units,
        "observed_rounds": observed_rounds,
    }
    with NamedTemporaryFile(dir=output.parent, prefix=".emission-", mode="w", delete=False) as file:
        temp_path = Path(file.name)
        try:
            json.dump(observation, file, separators=(",", ":"))
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
            # Only a complete observation becomes visible, and concurrent runs keep the first one.
            os.link(temp_path, output)
        except FileExistsError:
            return False
        finally:
            temp_path.unlink()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    yesterday = datetime.now(EASTERN).date() - timedelta(days=1)
    parser.add_argument("--date", type=date.fromisoformat, default=yesterday)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--treasury-coldkey", default=os.environ.get("MINOS_TREASURY_COLDKEY"))
    parser.add_argument("--emission-source", default=os.environ.get("MINOS_EMISSION_SOURCE"))
    args = parser.parse_args()
    if args.date > yesterday:
        parser.error("Select a completed Eastern day")
    if not args.treasury_coldkey:
        parser.error("Supply the public treasury coldkey")
    if not args.output_dir.is_dir():
        parser.error("The observation directory must exist")
    output = args.output_dir / f"{args.date.isoformat()}.json"
    if output.exists():
        print(f"Daily observation already exists for {args.date}.")
        return
    try:
        observed = asyncio.run(asyncio.wait_for(
            fetch_emission(args.date, args.treasury_coldkey, args.emission_source), timeout=90,
        ))
        created = publish(output, args.date, *observed)
    except (ValueError, OSError, TimeoutError, RuntimeError) as exc:
        parser.exit(1, f"Cannot collect daily emission: {exc or type(exc).__name__}\n")
    status = "Published daily observation" if created else "Daily observation already exists"
    print(f"{status} for {args.date}.")


if __name__ == "__main__":
    main()
