from datetime import date
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from collect_emissions import publish
from estimate_rewards import block_before, epoch_blocks, estimate, fetch_summary

DAY = date(2026, 1, 15)
SUMMARY = {
    "date": DAY.isoformat(),
    "timezone": "America/New_York",
    "daily_minimum": 15,
    "eligible_payout_addresses": 5,
}


class EstimateTests(unittest.TestCase):
    def test_publish_finalized_observation_without_identifiers_or_overwrite(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / f"{DAY}.json"
            self.assertTrue(publish(output, DAY, 12_345_678_912, 16))
            self.assertFalse(publish(output, DAY, 54, 6))
            self.assertEqual(json.loads(output.read_text()), {
                "version": 1,
                "date": DAY.isoformat(),
                "netuid": 107,
                "observed_units": 12_345_678_912,
                "observed_rounds": 16,
            })
            self.assertEqual(list(Path(directory).iterdir()), [output])

    def summary_result(self, response, override=None):
        with patch("estimate_rewards.urlopen", return_value=BytesIO(json.dumps(response).encode())) as request:
            result = fetch_summary(DAY, override)
        self.assertIn(f"date={DAY.isoformat()}", request.call_args.args[0])
        return result

    def test_fetch_complete_summary_and_project_synthetic_example(self):
        summary = dict(SUMMARY, eligible_without_payout_address=2, eligible_recipients=7)
        report = estimate(DAY, *self.summary_result(summary), 12_345_678_912, 16)
        self.assertEqual(report["eligible_recipients"], 7)
        self.assertEqual(report["observed_treasury_alpha"], "12.345678912")
        self.assertEqual(report["projected_reward_pool_alpha"], "15.432098640")
        self.assertEqual(report["estimated_reward_per_eligible_miner_alpha"], "2.204585520")

    def test_old_summary_requires_a_verified_missing_address_count(self):
        with self.assertRaisesRegex(ValueError, "did not report"):
            self.summary_result(SUMMARY)
        self.assertEqual(self.summary_result(SUMMARY, override=2), (15, 5, 2))

    def test_wrong_day_and_inconsistent_totals_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "different day"):
            self.summary_result(dict(SUMMARY, date="2026-01-14"), override=2)
        with self.assertRaisesRegex(ValueError, "totals do not match"):
            self.summary_result(dict(SUMMARY, eligible_without_payout_address=2, eligible_recipients=5))


class ArchiveBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_block_exactly_at_boundary_is_excluded(self):
        class Chain:
            async def query(self, timestamp, *, block):
                return block * 12_000

        result = await block_before(Chain(), "timestamp", 9000, 108_000_000, 36_000_000)
        self.assertEqual(result, 2999)

    async def test_epoch_walk_handles_irregular_spacing(self):
        class Chain:
            async def query(self, marker, params, *, block):
                return max(height for height in (50, 90, 100, 340, 510) if height <= block)

        result = await epoch_blocks(Chain(), "epoch", 90, 530)
        self.assertEqual(result, [100, 340, 510])
