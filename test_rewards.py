from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import unittest

from rewards import calculate

ROOT = Path(__file__).resolve().parent
DAY = date(2026, 11, 28)


def topic(credit_id, key="miner-A", status="verified", when="2026-11-28T15:00:00Z", **extra):
    return dict(topic_credit_id=credit_id, payout_coldkey=key, work_status=status,
                first_uploaded_at=when, **extra)


class RewardTests(unittest.TestCase):
    def test_cli_reproduces_checked_in_example(self):
        command = [sys.executable, str(ROOT / "rewards.py"), "--date", DAY.isoformat(),
                   "--pool-units", "101", str(ROOT / "examples/topics.json")]
        expected = json.loads((ROOT / "examples/daily-rewards.json").read_text())
        for options in (["--minimum-credits", "3"], ["--above", "2"]):
            self.assertEqual(json.loads(subprocess.check_output(command + options, text=True)), expected)
        live_minimum = json.loads(subprocess.check_output(command, text=True))
        self.assertEqual(live_minimum["minimum_credits"], 15)
        self.assertEqual(live_minimum["eligible_coldkeys"], 0)

    def test_pooling_held_work_and_retry(self):
        held = topic("a", scientific_status="held")
        other = topic("b", scientific_status="pending")
        result = calculate([held, other, held.copy()], DAY, 2, 10)
        self.assertEqual(result["eligible_miners"], [
            {"payout_coldkey": "miner-A", "verified_topics": 2, "reward_units": 10}
        ])

    def test_inclusive_minimum_and_equal_shares(self):
        rows = [topic(str(i), key) for i, key in enumerate(["a", "b", "b", "c", "c", "c"])]
        result = calculate(rows, DAY, 2, 11)
        self.assertEqual([r["reward_units"] for r in result["eligible_miners"]], [5, 5])
        self.assertEqual(result["below_threshold_miners"], [{"payout_coldkey": "a", "verified_topics": 1}])
        self.assertEqual(result["allocated_units"] + result["unallocated_units"], 11)

    def test_ineligible_work_and_missing_address(self):
        rows = [topic(s, status=s) for s in ["invalid", "incomplete", "duplicate", "pending"]]
        result = calculate(rows + [topic("valid", None)], DAY, 1, 25)
        self.assertEqual(result["verified_topics_without_coldkey"], 1)
        self.assertEqual(result["verified_topics_without_coldkey_or_user_id"], 1)
        self.assertEqual(result["eligible_miners"], [])
        self.assertEqual(result["unallocated_units"], 25)

    def test_missing_coldkey_reserves_one_share_at_the_daily_minimum(self):
        keyed = [topic(f"a-{i}", user_id="A") for i in range(15)]
        unkeyed = [topic(f"b-{i}", None, user_id="B") for i in range(15)]
        below_minimum = [topic(f"c-{i}", None, user_id="C") for i in range(14)]
        result = calculate(keyed + unkeyed + below_minimum + [unkeyed[0]], DAY, 15, 101)

        self.assertEqual(result["eligible_coldkeys"], 1)
        self.assertEqual(result["eligible_without_coldkey"], 1)
        self.assertEqual(result["eligible_recipients"], 2)
        self.assertEqual(result["eligible_miners"][0]["reward_units"], 50)
        self.assertEqual(result["pending_manual_payouts"], [
            {"user_id": "B", "verified_topics": 15, "reward_units": 50}
        ])
        self.assertEqual(result["reserved_units"], 50)
        self.assertEqual(result["allocated_units"], 100)
        self.assertEqual(result["unallocated_units"], 1)

    def test_account_already_counted_under_coldkey_gets_no_second_share(self):
        rows = [
            topic("a", user_id="A"),
            topic("b", user_id="B"),
            topic("c", None, user_id="A"),
            topic("d", None, user_id="A"),
        ]
        result = calculate(rows, DAY, 2, 10)
        self.assertEqual(result["eligible_recipients"], 1)
        self.assertEqual(result["pending_manual_payouts"], [])
        self.assertEqual(result["reserved_units"], 0)

    def test_pending_only_day_reserves_the_full_pool(self):
        result = calculate([topic("a", None, user_id="A")], DAY, 1, 10)
        self.assertEqual(result["eligible_recipients"], 1)
        self.assertEqual(result["reserved_units"], 10)
        self.assertEqual(result["eligible_miners"], [])

    def test_pending_share_requires_ownership_to_deduplicate_keyed_credits(self):
        rows = [topic("a"), topic("b", None, user_id="B")]
        with self.assertRaisesRegex(ValueError, "eligible coldkey credits need user_id"):
            calculate(rows, DAY, 1, 10)

    def test_eastern_daily_boundary_including_dst(self):
        for day, start, prior in [
            (DAY, "2026-11-28T05:00:00Z", "2026-11-28T04:59:59Z"),
            (date(2026, 7, 1), "2026-07-01T04:00:00Z", "2026-07-01T03:59:59Z"),
        ]:
            with self.subTest(day=day):
                result = calculate([topic("in", when=start), topic("out", when=prior)], day, 1, 1)
                self.assertEqual(result["eligible_miners"][0]["verified_topics"], 1)

    def test_conflicting_credit_stops_report(self):
        for row in [topic("a", key="new"), topic("a", status="invalid"),
                    topic("a", when="2026-11-29T05:00:00Z"), topic("a", user_id="B")]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "conflicting records"):
                calculate([topic("a"), row], DAY, 1, 10)

    def test_legacy_export_and_new_field_share_a_credit_id(self):
        new = topic("a")
        legacy = new.copy()
        legacy["payout_hotkey"] = legacy.pop("payout_coldkey")
        report = calculate([legacy, new], DAY, 1, 10)
        self.assertEqual(report["eligible_miners"], [
            {"payout_coldkey": "miner-A", "verified_topics": 1, "reward_units": 10}
        ])
        with self.assertRaisesRegex(ValueError, "conflicting payout coldkey"):
            calculate([dict(new, payout_hotkey="miner-B")], DAY, 1, 10)

    def test_input_validation(self):
        for row in [topic(""), topic("a", status="typo"), topic("a", when="2026-11-28"),
                    topic("a", key=" "), topic("a", user_id=" "), {}]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                calculate([row], DAY, 1, 1)
        for minimum, pool in [(0, 1), (1, -1), (1, 1.5)]:
            with self.assertRaises(ValueError):
                calculate([], DAY, minimum, pool)

    def test_empty_and_zero_pool(self):
        self.assertEqual(calculate([], DAY, 1, 15)["unallocated_units"], 15)
        result = calculate([topic("a"), topic("b", "miner-B")], DAY, 1, 0)
        self.assertEqual(result["eligible_coldkeys"], 2)
        self.assertEqual(result["allocated_units"], 0)


if __name__ == "__main__":
    unittest.main()
