"""Independent exact-reference checks; no provider operation is permitted."""

import ast
import copy
import hashlib
import inspect
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from app.backtest_engine import BacktestEngine
from app.backtest_store import BacktestStore
from app.migrations import migrate_database
from app.observations import ObservationStore
from tests import historical_reference
from tests.backtest_fixture import dataset_payload, seed_backtest_fixture
from tests.historical_reference import PrefixReference, reference_evidence, reference_run


SETTINGS = {"short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4}
FIFTY_CLOSES = [100] * 20 + [98, 96, 94, 92, 90, 94, 98, 102, 106, 110,
    114, 118, 122, 126, 130, 125, 120, 115, 110, 105, 100, 95, 90, 85, 80, 85, 90, 95, 100, 105]


def engine_rows(payload=None):
    return [{**{key: value for key, value in row.items() if key not in ("open", "high", "low", "close")},
        **{key + "_dec": row[key] for key in ("open", "high", "low", "close")}}
        for row in (payload or dataset_payload())["candles"]]


def fifty_rows():
    """Logical prefix fixture, separate from exchange-calendar adapter evidence."""
    start = datetime(2025, 1, 2, 14, 30, tzinfo=UTC)
    stamp = lambda value: value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    return [{"candle_index": index, "timestamp_utc": stamp(start + timedelta(minutes=index)),
        "end_time_utc": stamp(start + timedelta(minutes=index + 1)),
        "available_at_utc": stamp(start + timedelta(minutes=index + 1)),
        "open_dec": str(close - 1), "high_dec": str(close + 2), "low_dec": str(close - 2),
        "close_dec": str(close), "volume": None if index == 0 else 0 if index == 1 else 100,
        "is_complete": True} for index, close in enumerate(FIFTY_CLOSES)]


class _OfflineCase(unittest.TestCase):
    def setUp(self):
        for target in ("socket.socket.connect", "socket.socket.connect_ex", "socket.getaddrinfo"):
            network = self.enterContext(patch(target, side_effect=AssertionError("No external operation is permitted in the independent check.")))
            self.addCleanup(network.assert_not_called)


class HistoricalPrefixReferenceTests(_OfflineCase):
    def test_reference_module_imports_only_standard_library(self):
        modules = {node.module.split(".")[0] for node in ast.walk(ast.parse(inspect.getsource(historical_reference)))
            if isinstance(node, ast.ImportFrom)}
        modules |= {alias.name.split(".")[0] for node in ast.walk(ast.parse(inspect.getsource(historical_reference)))
            if isinstance(node, ast.Import) for alias in node.names}
        self.assertEqual(modules, {"copy", "hashlib", "json", "sqlite3", "collections", "contextlib",
            "datetime", "decimal", "fractions", "pathlib"})

    def test_independent_eleven_row_control_includes_initial_peak_and_final_unfilled(self):
        rows = engine_rows()
        expected = reference_run(rows, SETTINGS)
        self.assertEqual([event["equity"]["equity"] for event in expected["events"]],
            [1000, 1000, 1000, 1000, 1000, 996, 972, 1016, 1016, 1024, 948])
        self.assertEqual(expected["result"]["summary"], {"final_cash": 944, "final_quantity": 4,
            "final_average_cost": 18, "realized_pnl": 16, "unrealized_pnl": -68, "final_equity": 948,
            "absolute_return": -52, "percentage_return": Fraction(-26, 5), "maximum_drawdown": Fraction(19, 256)})
        self.assertEqual(expected["orders"][-1]["status"], "unfilled")
        self.assertEqual(expected["orders"][-1]["reason_code"], "no_next_candle")
        self.compare_engine(rows, SETTINGS)

    def compare_engine(self, rows, settings=None):
        expected = reference_run(rows, settings)
        engine = BacktestEngine(settings or {})
        actual = [engine.step(row) for row in rows]
        self.assertEqual(actual, expected["events"])
        self.assertEqual(engine.finish(), expected["result"])
        return expected

    def test_five_twenty_independent_hand_calculation_and_every_event_match(self):
        expected = self.compare_engine(fifty_rows())
        events = expected["events"]
        self.assertEqual([(i + 1, event["decision"]["signal"]) for i, event in enumerate(events)
            if event["decision"]["signal"] in ("up", "down")], [(30, "up"), (42, "down")])
        self.assertEqual((events[29]["decision"]["short_sma"], events[29]["decision"]["long_sma"]), (102, 99))
        self.assertEqual((events[41]["decision"]["short_sma"], events[41]["decision"]["long_sma"]), (105, Fraction(1083, 10)))
        self.assertEqual([(i + 1, event["fill"]["side"], event["fill"]["price"]) for i, event in enumerate(events)
            if event["fill"]], [(31, "buy", 113), (43, "sell", 89)])
        self.assertEqual(expected["result"]["summary"], {"final_cash": 9760, "final_quantity": 0,
            "final_average_cost": None, "realized_pnl": -240, "unrealized_pnl": 0, "final_equity": 9760,
            "absolute_return": -240, "percentage_return": Fraction(-12, 5), "maximum_drawdown": Fraction(41, 1017)})
        self.assertEqual(events[34]["equity"]["peak_equity"], 10170)

    def test_five_twenty_terminal_pending_order_does_not_force_liquidation(self):
        pending_buy = self.compare_engine(fifty_rows()[:30])
        self.assertEqual(pending_buy["orders"][-1]["status"], "unfilled")
        self.assertEqual(pending_buy["result"]["summary"]["final_quantity"], 0)
        pending_close = self.compare_engine(fifty_rows()[:42])
        self.assertEqual(pending_close["orders"][-1]["action"], "close")
        self.assertEqual(pending_close["orders"][-1]["requested_quantity"], 10)
        self.assertEqual(pending_close["orders"][-1]["reason_code"], "no_next_candle")
        self.assertEqual(pending_close["result"]["summary"], {"final_cash": 8870, "final_quantity": 10,
            "final_average_cost": 113, "realized_pnl": 0, "unrealized_pnl": -180, "final_equity": 9820,
            "absolute_return": -180, "percentage_return": Fraction(-9, 5), "maximum_drawdown": Fraction(35, 1017)})

    def test_drawdown_peak_includes_initial_equity_before_first_fill(self):
        rows = fifty_rows()[:31]
        rows[-1].update(close_dec="100", low_dec="98", high_dec="115")
        expected = self.compare_engine(rows)
        self.assertEqual(expected["events"][-1]["equity"]["peak_equity"], 10000)
        self.assertEqual(expected["result"]["summary"]["final_equity"], 9870)
        self.assertEqual(expected["result"]["summary"]["maximum_drawdown"], Fraction(13, 1000))

    def test_batch_single_reveal_and_every_mutated_future_prefix_agree(self):
        rows = fifty_rows()
        batch = reference_run(rows)
        stepwise = PrefixReference()
        for row in rows:
            stepwise.step(row)
        self.assertEqual(stepwise.events, batch["events"])
        self.assertEqual(stepwise.finish(), batch["result"])
        for count in range(1, len(rows)):
            changed = copy.deepcopy(rows)
            for row in changed[count:]:
                for key in ("open_dec", "high_dec", "low_dec", "close_dec"):
                    row[key] = "999"
            mutated = self.compare_engine(changed)
            self.assertEqual(mutated["events"][:count], batch["events"][:count])
            # A prefix is compared before terminal finalization: a later append
            # may legitimately fill what was final/unfilled in a shorter run.
            prefix = reference_run(rows[:count], finalize=False)
            self.assertEqual(prefix["events"], batch["events"][:count])
        extra = copy.deepcopy(rows[-1])
        for key in ("timestamp_utc", "end_time_utc", "available_at_utc"):
            extra[key] = (datetime.fromisoformat(extra[key]) + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        extra["candle_index"] += 1
        appended = self.compare_engine([*rows, extra])
        self.assertEqual(appended["events"][:len(rows)], batch["events"])

    def test_reference_resolves_at_open_before_reading_the_new_close(self):
        rows = engine_rows()
        reference = PrefixReference(SETTINGS)
        for row in rows[:5]:
            reference.step(row)
        reads = []

        class Observed(Mapping):
            def __getitem__(self, key):
                reads.append(key)
                return rows[5][key]
            def __iter__(self):
                return iter(rows[5])
            def __len__(self):
                return len(rows[5])

        original = reference._resolve
        def resolve(*args):
            self.assertFalse(set(reads) & {"high_dec", "low_dec", "close_dec"})
            return original(*args)
        with patch.object(reference, "_resolve", side_effect=resolve):
            event = reference.step(Observed())
        self.assertEqual(event["fill"]["price"], 8)
        self.assertEqual(event["fill"]["signal_time_utc"], event["fill"]["execution_time_utc"])

    def test_delayed_availability_preserves_pending_and_later_identity(self):
        rows = engine_rows()
        rows[4]["available_at_utc"] = "2026-11-09T14:36:30.000000Z"
        expected = self.compare_engine(rows, SETTINGS)
        self.assertTrue(all(row["fill"] is None for row in expected["events"][5:7]))
        self.assertEqual(expected["events"][6]["decision"]["reason_code"], "pending_order_exists")
        self.assertEqual(expected["events"][7]["fill"]["price"], 12)

    def test_affordability_is_checked_only_at_later_open_and_rejects_whole_order(self):
        rows = engine_rows()[:6]
        rows[5].update(open_dec="2", low_dec="1")
        expected = self.compare_engine(rows, {**SETTINGS, "initial_cash": "10"})
        self.assertEqual(expected["events"][5]["fill"]["quantity"], 4)
        self.assertEqual(expected["result"]["summary"]["final_cash"], 2)
        rows[5].update(open_dec="1000", high_dec="1000")
        expected = self.compare_engine(rows, SETTINGS)
        self.assertEqual(expected["orders"][0]["status"], "rejected")
        self.assertEqual(expected["orders"][0]["reason_code"], "insufficient_cash")
        self.assertEqual(expected["result"]["summary"]["final_cash"], 1000)
        self.assertEqual(expected["result"]["summary"]["final_quantity"], 0)


class HistoricalFixtureImportTests(_OfflineCase):
    def test_fresh_fixture_inspection_avoids_calculation_and_server_dependencies(self):
        from tests.historical_fixture import inspect_fixture

        backend = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix="backtest-probe-", dir=backend) as directory:
            database = Path(directory) / "constructed.sqlite"
            source = database.with_name("constructed-source.sqlite")
            seed_backtest_fixture(database)
            store = BacktestStore(database)
            dataset = store.import_dataset(dataset_payload())
            store.run({"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
                "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
                **SETTINGS, "fee": "0", "slippage": "0"})
            expected = inspect_fixture(database)
            before = database.read_bytes(), source.read_bytes()
            code = """
import builtins,json,sys
from pathlib import Path
forbidden=('app.backtest_store','app.backtest_engine','app.timeframes','app.historical_yahoo','app.main','fastapi','pandas','exchange_calendars')
original=builtins.__import__
def guarded(name,*args,**kwargs):
 if any(name==prefix or name.startswith(prefix+'.') for prefix in forbidden):
  raise AssertionError('Inspection imported a calculation or server dependency.')
 return original(name,*args,**kwargs)
builtins.__import__=guarded
from tests.historical_fixture import inspect_fixture
evidence=inspect_fixture(Path(sys.argv[1]))
assert not any(name==prefix or name.startswith(prefix+'.') for name in sys.modules for prefix in forbidden)
print(json.dumps(evidence))
"""
            result = subprocess.run([sys.executable, "-B", "-c", code, str(database)],
                cwd=backend, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), expected)
            self.assertEqual((database.read_bytes(), source.read_bytes()), before)


class HistoricalSqlReferenceTests(_OfflineCase):
    def setUp(self):
        super().setUp()
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.source, self.path = self.folder / "constructed-source.sqlite", self.folder / "reference-copy.sqlite"
        ObservationStore(self.source)
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        shutil.copyfile(self.source, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.source_hash)
        migrate_database(self.path)
        self.store = BacktestStore(self.path)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.source_hash))

    def run_fixture(self):
        dataset = self.store.import_dataset(dataset_payload())
        request = {"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
            "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
            **SETTINGS, "fee": "0", "slippage": "0"}
        return request, self.store.run(request)

    def test_read_only_sql_oracle_verifies_every_row_restart_and_identical_retry(self):
        request, run = self.run_fixture()
        before = self.path.read_bytes()
        evidence = reference_evidence(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual((evidence["schema_version"], evidence["integrity"], evidence["foreign_key_errors"], evidence["sidecars"]), (2, "ok", 0, 0))
        independent = evidence["independent"][0]
        self.assertEqual((independent["cash"], independent["quantity"], independent["equity_final"]), ("944", 4, "948"))
        self.assertEqual(independent["maximum_drawdown"], {"numerator": "19", "denominator": "256"})
        self.assertEqual(BacktestStore(self.path).run(request), run)
        self.assertEqual(reference_evidence(self.path), evidence)
        self.assertEqual(self.path.read_bytes(), before)

    def test_oracle_detects_saved_calculation_tampering(self):
        self.run_fixture()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE backtest_equity_points SET cash_dec='999' WHERE candle_index=1")
            db.commit()
        with self.assertRaisesRegex(AssertionError, "Independent reference mismatch: cash"):
            reference_evidence(self.path)

    def test_historical_five_twenty_matches_reference_preserves_populated_manual_ledger_and_restarts(self):
        from dataclasses import replace
        from app.historical_yahoo import normalize_history
        from app.paper_accounts import PaperStore, StreamSnapshot
        from tests.historical_fixture import IMPORT_REQUEST, RETRIEVED, injected_frame
        from tests.paper_fixture import START, constructed_observation

        recorder = ObservationStore(self.path)
        recorder.record(constructed_observation(0, 99))
        paper = PaperStore(self.path)
        basis = StreamSnapshot("constructed_test", "constructed", START + timedelta(seconds=1),
            observation_id=1, source_watermark=START, price=99, generation="historical-reference-isolation")
        account = paper.create_account({"request_id": "historical-manual-account", "name": "Preserved simulated evidence",
            "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"}, basis)
        paper.action(account["account_id"], {"request_id": "historical-manual-buy", "action": "buy", "quantity": 4,
            "symbol": "AAPL", "context_id": account["context_id"], "expected_position_version": 0,
            **paper.basis(account["account_id"], basis)}, basis)
        saved = recorder.record(constructed_observation(1, 100))
        row = paper.read_observation(saved.observation_id)
        paper.process_observation(account["account_id"], account["context_id"], row,
            snapshot=replace(basis, observation_id=row.observation_id, evaluated_at=START + timedelta(seconds=11)))
        manual_before = reference_evidence(self.path)
        self.assertEqual(manual_before["manual_counts"]["paper_fills"], 1)
        self.assertEqual(manual_before["manual_counts"]["paper_pnl_snapshots"], 1)
        snapshot = normalize_history(injected_frame(), request_id=IMPORT_REQUEST,
            retrieved_at=RETRIEVED, library_version="1.8.0", injected=True)
        dataset = self.store.import_historical(snapshot)
        request = {"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
            "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
            "short_window": 5, "long_window": 20, "initial_cash": "10000", "entry_quantity": 10,
            "fee": "0", "slippage": "0"}
        run = self.store.run(request)
        self.assertEqual(run["status"], "completed")
        before_restart = self.path.read_bytes()
        evidence = reference_evidence(self.path)
        self.assertEqual(evidence["manual_sha256"], manual_before["manual_sha256"])
        self.assertEqual(evidence["manual_counts"], manual_before["manual_counts"])
        independent = evidence["independent"][0]
        self.assertEqual((independent["cash"], independent["quantity"], independent["average_cost"],
            independent["realized"], independent["unrealized"], independent["total"], independent["equity_final"]),
            ("9760", 0, None, "-240", "0", "-240", "9760"))
        self.assertEqual(independent["percentage_return"], {"numerator": "-12", "denominator": "5"})
        self.assertEqual(independent["maximum_drawdown"], {"numerator": "41", "denominator": "1017"})
        self.assertEqual(independent["signal_counts"], {"warmup": 19, "none": 29, "up": 1, "down": 1})
        self.assertEqual([(row["candle_index"], row["side"], row["price"]) for row in independent["fills"]],
            [(30, "buy", "113"), (42, "sell", "89")])
        restarted = BacktestStore(self.path)
        self.assertEqual(restarted.import_historical(snapshot), dataset)
        self.assertEqual(restarted.run(request), run)
        self.assertEqual(restarted.get_run(run["run_id"]), run)
        self.assertEqual(reference_evidence(self.path), evidence)
        self.assertEqual(self.path.read_bytes(), before_restart)


if __name__ == "__main__":
    unittest.main()
