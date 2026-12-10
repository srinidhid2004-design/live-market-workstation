"""Focused generated smoke-fixture checks; no private database inputs."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.ci_fixture import PREFIX, _owned_root, default_smoke, inspect, local_only, seed


class CiFixtureTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_synthetic_startup_does_not_create_missing_replay_storage(self):
        with TemporaryDirectory(prefix=PREFIX) as directory, local_only() as network:
            result = await default_smoke(directory)
            self.assertEqual(result["health"], "passed")
            self.assertEqual(result["missing_replay_database"], "passed")
            self.assertFalse(result["missing_database_created"])
            self.assertEqual(network["external_network_attempts"], 0)

    async def test_generated_copy_reopens_configuration_account_and_reference_backtest(self):
        with TemporaryDirectory(prefix=PREFIX) as directory, local_only() as network:
            seeded = seed(directory)
            self.assertEqual(seeded["backtest_equity"], "948.00")
            result = await inspect(directory)
            self.assertEqual(result["configuration_persistence"], "passed")
            self.assertEqual(result["simulated_account_persistence"], "passed")
            self.assertTrue(result["independent_reference_match"])
            self.assertTrue(result["database_unchanged_after_restart_reads"])
            self.assertEqual(network["external_network_attempts"], 0)

    async def test_nonowned_or_unmarked_directory_is_refused(self):
        with self.assertRaises(ValueError):
            _owned_root(Path(__file__).resolve().parents[1])
        with TemporaryDirectory(prefix=PREFIX) as directory:
            with self.assertRaises(ValueError):
                _owned_root(directory)
            with patch.object(Path, "is_symlink", return_value=True), self.assertRaises(ValueError):
                _owned_root(directory, creating=True)


if __name__ == "__main__":
    unittest.main()
