"""Offline dataset/run persistence checks against disposable database copies."""

import copy
import hashlib
import json
import shutil
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from app.backtest_store import (BacktestConflict, BacktestNotFound, BacktestStore,
    BacktestUnavailable, BacktestValidation, validate_dataset)
from app.migrations import migrate_database
from app.observations import ObservationStore, DEFAULT_DATABASE
from tests.backtest_fixture import dataset_payload


class BacktestStoreTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.source, self.path = folder / "constructed-source.sqlite", folder / "constructed-copy.sqlite"
        ObservationStore(self.source)
        self.original_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        shutil.copyfile(self.source, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.original_hash)
        migrate_database(self.path)
        self.store = BacktestStore(self.path, clock=lambda: datetime(2026, 11, 9, 15, tzinfo=UTC))
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.original_hash))

    def counts(self):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            return {name: db.execute("SELECT COUNT(*) FROM " + name).fetchone()[0] for name in (
                "historical_datasets", "historical_candles", "backtest_runs", "backtest_decisions", "backtest_orders", "backtest_fills", "backtest_equity_points")}

    def request(self, dataset=None, **changes):
        dataset = dataset or self.store.import_dataset(dataset_payload())
        return {"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
            "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
            "short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4,
            "fee": "0", "slippage": "0", **changes}

    def test_import_is_immutable_canonical_and_idempotent_after_restart(self):
        payload = dataset_payload()
        first = self.store.import_dataset(payload)
        before = self.path.read_bytes()
        second = BacktestStore(self.path).import_dataset(copy.deepcopy(payload))
        self.assertEqual(first, second)
        self.assertEqual(self.path.read_bytes(), before)
        alternate = copy.deepcopy(payload)
        alternate["candles"][0]["open"] = "12.000"
        self.assertEqual(self.store.import_dataset(alternate), first)
        changed = copy.deepcopy(payload)
        changed["metadata"]["description"] = "Another constructed provenance"
        third = self.store.import_dataset(changed)
        self.assertEqual(third["content_hash"], first["content_hash"])
        self.assertNotEqual(third["provenance_hash"], first["provenance_hash"])
        self.assertEqual(self.counts()["historical_candles"], 22)
        self.assertEqual(first["origin_type"], "constructed")
        self.assertEqual(first["candle_count"], 11)
        self.assertEqual(first["actual_end_utc"], "2026-11-09T14:41:00.000000Z")

    def test_invalid_dataset_fields_commit_nothing(self):
        invalid = []
        for key, value in (("origin_type", "historical_yahoo"), ("symbol", "MSFT"), ("interval", "2m"),
                ("requested_interval", "5m"), ("normalized_timezone", "local"), ("source_timezone", "Invalid/Zone"),
                ("source_name", "https://invalid.test"), ("adjustment", "unknown"), ("candles", [])):
            p = dataset_payload(); p[key] = value; invalid.append(p)
        for key in ("path", "url", "sql", "database_filename", "imported_at_utc", "content_hash"):
            p = dataset_payload(); p[key] = "forbidden"; invalid.append(p)
        for value in ("not-time", "2026-11-09T14:30:00-05:00", "2026-11-09"):
            p = dataset_payload(); p["requested_start_utc"] = value; invalid.append(p)
        p = dataset_payload(); p["requested_end_utc"] = p["requested_start_utc"]; invalid.append(p)
        before = self.path.read_bytes()
        for payload in invalid:
            with self.subTest(payload=sorted(payload)), self.assertRaises(BacktestValidation):
                self.store.import_dataset(payload)
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.counts()["historical_datasets"], 0)

    def test_invalid_candle_order_prices_times_volume_and_completion(self):
        changes = [("open", 0), ("close", -1), ("high", "NaN"), ("low", "Infinity"),
            ("open", True), ("high", "11"), ("low", "15"), ("volume", -1), ("volume", True),
            ("volume", 1.5), ("volume", 2 ** 63), ("is_complete", False), ("is_complete", 1),
            ("candle_index", True), ("candle_index", "1"), ("candle_index", -1),
            ("end_time_utc", "2026-11-09T14:30:00Z"), ("end_time_utc", "2026-11-09T14:32:00Z"),
            ("available_at_utc", "2026-11-09T14:30:59Z"), ("timestamp_utc", "2026-11-09T14:30:01Z")]
        for key, value in changes:
            payload = dataset_payload(); payload["candles"][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(BacktestValidation):
                self.store.import_dataset(payload)
        for mutate in (lambda rows: rows.reverse(), lambda rows: rows.insert(1, copy.deepcopy(rows[0]))):
            payload = dataset_payload(); mutate(payload["candles"])
            with self.assertRaises(BacktestValidation):
                self.store.import_dataset(payload)
        self.assertEqual(self.counts()["historical_datasets"], 0)

    def test_metadata_and_snapshot_limits_are_bounded_and_public_safe(self):
        for metadata in ({"path": "private"}, {"note": "C:" + chr(92) + "Users" + chr(92) + "private"},
                {"url": "https://invalid.test"}, {"api_key": "test"}, {"note": "select x from y"},
                {"note": "x" * 513}, {"v": float("nan")}, {"v": [[[[[[[[[1]]]]]]]]]}, []):
            payload = dataset_payload(); payload["metadata"] = metadata
            with self.assertRaises(BacktestValidation):
                self.store.import_dataset(payload)
        payload = dataset_payload(); payload["candles"] = payload["candles"] * 910
        with self.assertRaises(BacktestValidation):
            self.store.import_dataset(payload)
        self.assertFalse(any(self.counts().values()))

    def test_import_failure_rolls_back_header_and_all_candles(self):
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("constructed rollback")):
            with self.assertRaises(RuntimeError):
                self.store.import_dataset(dataset_payload())
        self.assertFalse(any(self.counts().values()))

    def test_supported_intervals_reuse_exchange_bounds_including_early_close(self):
        for interval, end in (("1m", "14:31"), ("5m", "14:35"), ("15m", "14:45"), ("1h", "15:30"), ("1d", "21:00")):
            payload = dataset_payload()
            payload["interval"] = payload["requested_interval"] = interval
            payload["candles"] = payload["candles"][:1]
            finish = "2026-11-09T" + end + ":00Z"
            payload["requested_end_utc"] = finish
            payload["candles"][0].update(end_time_utc=finish, available_at_utc=finish)
            self.assertEqual(self.store.import_dataset(payload)["interval"], interval)
        payload = dataset_payload()
        payload["interval"] = payload["requested_interval"] = "1d"
        payload["candles"] = payload["candles"][:1]
        payload["requested_start_utc"], payload["requested_end_utc"] = "2026-11-27T14:30:00Z", "2026-11-27T18:00:00Z"
        payload["candles"][0].update(timestamp_utc=payload["requested_start_utc"], end_time_utc=payload["requested_end_utc"], available_at_utc=payload["requested_end_utc"])
        self.assertEqual(self.store.import_dataset(payload)["actual_end_utc"], "2026-11-27T18:00:00.000000Z")

    def test_storage_guards_never_create_or_migrate_original_missing_or_v1(self):
        with self.assertRaises(BacktestUnavailable):
            BacktestStore(DEFAULT_DATABASE)
        with self.assertRaises(BacktestUnavailable):
            BacktestStore(self.path.parent / "missing.sqlite")
        before = self.source.read_bytes()
        with self.assertRaises(BacktestUnavailable):
            BacktestStore(self.source)
        self.assertEqual(self.source.read_bytes(), before)

    def test_dataset_pagination_and_invalid_identifiers(self):
        first = self.store.import_dataset(dataset_payload())
        changed = dataset_payload(); changed["metadata"]["description"] = "Different constructed provenance"
        second = self.store.import_dataset(changed)
        page = self.store.datasets(limit=1)
        self.assertEqual([row["dataset_id"] for row in page["items"]], [first["dataset_id"]])
        self.assertEqual([row["dataset_id"] for row in self.store.datasets(limit=1, cursor=page["next_cursor"])["items"]], [second["dataset_id"]])
        for limit in (0, 101, True, 1.5):
            with self.assertRaises(BacktestValidation):
                self.store.datasets(limit=limit)
        for identity in ("../private", "1;SELECT", True, "01", 0):
            with self.assertRaises(BacktestValidation):
                self.store.get_run(identity)
        with self.assertRaises(BacktestNotFound):
            self.store.get_run("999")

    def test_exact_run_sql_reference_restart_and_identical_retry(self):
        request = self.request()
        run = self.store.run(request)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["summary"]["display"], {"final_cash": "944.00", "final_average_cost": "18",
            "realized_pnl": "16.00", "unrealized_pnl": "-68.00", "total_pnl": "-52.00", "final_equity": "948.00",
            "absolute_return": "-52.00", "percentage_return": "-5.2%", "maximum_drawdown": "7.421875%"})
        self.assertEqual(run["summary"]["final_quantity"], 4)
        self.assertEqual(run["counts"], {"orders": 4, "filled_orders": 3, "unfilled_orders": 1, "rejected_orders": 0,
            "fills": 3, "decisions": 11, "equity_points": 11})
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            self.assertEqual([Fraction(row[0]) for row in db.execute("SELECT equity_dec FROM backtest_equity_points ORDER BY candle_index")],
                [1000, 1000, 1000, 1000, 1000, 996, 972, 1016, 1016, 1024, 948])
            self.assertEqual(db.execute("SELECT candle_index,price_dec,quantity FROM backtest_fills ORDER BY fill_id").fetchall(), [(6, "8", 4), (8, "12", 4), (10, "18", 4)])
            self.assertEqual(db.execute("SELECT submitted_after_candle_index,status,reason_code FROM backtest_orders ORDER BY order_id").fetchall(),
                [(5, "filled", None), (7, "filled", None), (9, "filled", None), (11, "unfilled", "no_next_candle")])
            self.assertEqual(db.execute("SELECT maximum_drawdown_num,maximum_drawdown_den,percentage_return_num,percentage_return_den FROM backtest_runs").fetchone(), ("19", "256", "-26", "5"))
            self.assertEqual(db.execute("SELECT candle_index,information_prefix_index FROM backtest_decisions ORDER BY candle_index").fetchall(), [(i, i) for i in range(1, 12)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        before = self.path.read_bytes()
        restarted = BacktestStore(self.path)
        self.assertEqual(restarted.run(request), run)
        self.assertEqual(restarted.get_run(run["run_id"]), run)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(restarted.runs(request_id=request["request_id"])["items"], [run])

    def test_conflicting_retry_and_dataset_identity_change_nothing(self):
        request = self.request()
        run = self.store.run(request)
        before = self.path.read_bytes()
        for changes in ({"entry_quantity": 5}, {"short_window": 0}, {"initial_cash": "1001"}):
            with self.assertRaises(BacktestConflict):
                self.store.run({**request, **changes})
            self.assertEqual(self.path.read_bytes(), before)
        for key in ("content_hash", "provenance_hash"):
            with self.assertRaises(BacktestConflict):
                self.store.run({**request, "request_id": str(uuid4()), key: "0" * 64})
        self.assertEqual(self.store.get_run(run["run_id"]), run)
        self.assertEqual(self.counts()["backtest_runs"], 1)

    def test_invalid_settings_create_no_run_or_partial_rows(self):
        request = self.request()
        for changes in ({"short_window": True}, {"short_window": 0}, {"long_window": 501}, {"short_window": 3},
                {"entry_quantity": True}, {"entry_quantity": 1.5}, {"entry_quantity": 0}, {"entry_quantity": 1_000_001},
                {"initial_cash": "0"}, {"initial_cash": "1000000001"}, {"initial_cash": float("nan")},
                {"fee": "1"}, {"slippage": "0.01"}, {"fee": False}, {"request_id": "not-a-uuid"},
                {"dataset_id": "../private"}, {"dataset_id": True}, {"content_hash": "invalid"}, {"symbol": "MSFT"}):
            with self.subTest(changes=changes), self.assertRaises(BacktestValidation):
                self.store.run({**request, **changes})
        self.assertEqual(self.counts()["backtest_runs"], 0)

    def test_corrupted_immutable_dataset_is_refused_before_creating_run(self):
        request = self.request()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE historical_candles SET close_dec='12' WHERE candle_index=1")
            db.commit()
        with self.assertRaises(BacktestUnavailable):
            self.store.run(request)
        self.assertEqual(self.counts()["backtest_runs"], 0)

    def test_failed_candle_rolls_back_only_current_event_and_never_fabricates_metrics(self):
        request = self.request()
        events = 0
        def failure(db, phase):
            nonlocal events
            if phase == "candle":
                events += 1
                if events == 7:
                    raise RuntimeError("constructed interruption")
        with patch.object(self.store, "_before_commit", side_effect=failure):
            run = self.store.run(request)
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["failure_code"], "execution_failed")
        self.assertIsNone(run["summary"])
        self.assertEqual((run["counts"]["decisions"], run["counts"]["equity_points"], run["counts"]["fills"]), (6, 6, 1))
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT final_cash_dec,final_equity_dec,final_quantity,maximum_drawdown_num FROM backtest_runs").fetchone(), (None, None, None, None))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        before = self.path.read_bytes()
        self.assertEqual(BacktestStore(self.path).run(request), run)
        self.assertEqual(self.path.read_bytes(), before)

    def test_concurrent_identical_requests_create_one_complete_run(self):
        request = self.request()
        with ThreadPoolExecutor(max_workers=3) as pool:
            runs = list(pool.map(lambda _: self.store.run(request), range(3)))
        self.assertEqual(runs, [runs[0]] * 3)
        self.assertEqual(self.counts()["backtest_runs"], 1)
        self.assertEqual(self.counts()["backtest_fills"], 3)

    def test_all_histories_paginate_and_zero_based_equity_cursor_is_valid(self):
        dataset = dataset_payload()
        for candle in dataset["candles"]:
            candle["candle_index"] -= 1
        selected = self.store.import_dataset(dataset)
        run = self.store.run(self.request(selected))
        for name, count in (("candles", 11), ("decisions", 11), ("orders", 4), ("fills", 3), ("equity", 11)):
            items, cursor = [], None
            while True:
                page = getattr(self.store, name)(run["run_id"], limit=1, cursor=cursor)
                self.assertEqual(page["run_id"], run["run_id"])
                items.extend(page["items"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            self.assertEqual(len(items), count)
        candles = self.store.candles(run["run_id"])["items"]
        self.assertEqual(candles[-1]["candle_index"], 10)
        self.assertEqual(candles[0]["open_dec"], "12")
        self.assertEqual(candles[0]["chart_open"], 12.0)
        self.assertTrue(all(candle["is_complete"] for candle in candles))
        decisions = self.store.decisions(run["run_id"])["items"]
        self.assertIsNone(decisions[0]["chart_short_sma"])
        self.assertEqual(decisions[1]["chart_short_sma"], 11.5)
        self.assertEqual(self.store.equity(run["run_id"], limit=1)["next_cursor"], "0")
        self.assertEqual(self.store.runs(dataset_id=selected["dataset_id"])["items"], [run])
        self.assertEqual(self.store.runs(request_id=str(uuid4()))["items"], [])

    def test_insufficient_history_completes_with_only_warmup_and_zero_trades(self):
        payload = dataset_payload(); payload["candles"] = payload["candles"][:2]
        dataset = self.store.import_dataset(payload)
        run = self.store.run(self.request(dataset, short_window=5, long_window=20))
        self.assertEqual(run["status"], "completed")
        self.assertEqual((run["counts"]["fills"], run["counts"]["orders"]), (0, 0))
        self.assertTrue(all(row["signal"] == "warmup" for row in self.store.decisions(run["run_id"])["items"]))
        self.assertEqual(run["summary"]["display"]["final_equity"], "1000.00")
        self.assertEqual(run["summary"]["display"]["final_average_cost"], "Unavailable")

    def test_backtests_do_not_mutate_a_populated_manual_account_or_observations(self):
        from dataclasses import replace
        from app.paper_accounts import PaperStore, StreamSnapshot
        from tests.paper_fixture import START, constructed_observation
        from datetime import timedelta
        recorder = ObservationStore(self.path)
        recorder.record(constructed_observation(0, 99))
        paper = PaperStore(self.path)
        snapshot = StreamSnapshot("constructed_test", "constructed", START + timedelta(seconds=1),
            observation_id=1, source_watermark=START, price=99, generation="backtest-isolation")
        account = paper.create_account({"request_id": "manual-isolation", "name": "Preserved simulated account", "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"}, snapshot)
        body = {"request_id": "manual-buy", "action": "buy", "quantity": 4, "symbol": "AAPL", "context_id": account["context_id"], "expected_position_version": 0, **paper.basis(account["account_id"], snapshot)}
        paper.action(account["account_id"], body, snapshot)
        saved = recorder.record(constructed_observation(1, 100))
        row = paper.read_observation(saved.observation_id)
        paper.process_observation(account["account_id"], account["context_id"], row,
            snapshot=replace(snapshot, observation_id=row.observation_id, evaluated_at=START + timedelta(seconds=11)))
        def manual():
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA query_only=ON")
                return {name: db.execute("SELECT * FROM " + name + " ORDER BY 1").fetchall() for name in (
                    "observations", "indicator_configurations", "paper_accounts", "paper_positions", "paper_orders", "paper_fills", "paper_pnl_snapshots")}
        before = manual()
        self.assertEqual(len(before["paper_fills"]), 1)
        self.assertEqual(len(before["paper_pnl_snapshots"]), 1)
        request = self.request()
        self.store.run(request)
        self.assertEqual(manual(), before)
        BacktestStore(self.path).run(request)
        self.assertEqual(manual(), before)

    def test_only_the_later_open_determines_affordability(self):
        run = self.store.run(self.request(initial_cash="50"))
        self.assertEqual(run["status"], "completed")
        fills = self.store.fills(run["run_id"])["items"]
        self.assertEqual([(row["candle_index"], row["price_dec"]) for row in fills], [(6, "8"), (8, "12")])
        orders = self.store.orders(run["run_id"])["items"]
        self.assertEqual(orders[-1]["status"], "rejected")
        self.assertEqual(orders[-1]["reason_code"], "insufficient_cash")
        self.assertEqual(run["summary"]["final_cash_dec"], "66")
        self.assertEqual(run["summary"]["final_quantity"], 0)

    def test_delayed_signal_availability_cannot_backdate_execution(self):
        payload = dataset_payload()
        payload["candles"][4]["available_at_utc"] = "2026-11-09T14:35:00.000001Z"
        dataset = self.store.import_dataset(payload)
        run = self.store.run(self.request(dataset))
        self.assertEqual(run["status"], "completed")
        fills = self.store.fills(run["run_id"])["items"]
        self.assertEqual([(row["candle_index"], row["price_dec"]) for row in fills], [(7, "6"), (8, "12"), (10, "18")])
        self.assertGreaterEqual(fills[0]["execution_time_utc"], fills[0]["signal_time_utc"])
