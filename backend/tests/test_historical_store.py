"""Trusted historical imports use disposable storage and never a provider call."""

import hashlib
import math
import shutil
import socket
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from app.backtest_store import BacktestConflict, BacktestStore, BacktestUnavailable, BacktestValidation
from app.historical_yahoo import HistoricalSnapshot, normalize_history
from app.migrations import migrate_database, validate_schema
from app.observations import ObservationStore
from app.timeframes import session_calendar
from tests.backtest_fixture import REFERENCE, dataset_payload


RETRIEVED = "2026-12-06T18:00:00.000000Z"
IMPORTED = datetime(2026, 12, 6, 18, 1, tzinfo=UTC)
REQUEST_ID = "350cba67-7147-47cd-aac3-363f0873bcd0"


def historical_payload():
    """The eleven-bar reference on real session bounds; all prices are injected."""
    calendar = session_calendar()
    sessions = calendar.sessions_in_range("2025-01-02", "2025-01-17")[:len(REFERENCE)]
    candles = []
    utc = lambda value: value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    for index, (session, prices) in enumerate(zip(sessions, REFERENCE, strict=True), 1):
        opened, closed = calendar.session_open_close(session)
        candles.append({"candle_index": index, "timestamp_utc": utc(opened.to_pydatetime()),
            "end_time_utc": utc(closed.to_pydatetime()), "available_at_utc": utc(closed.to_pydatetime()),
            **{key: str(number) for key, number in zip(("open", "high", "low", "close"), prices, strict=True)},
            "volume": None if index == 2 else 0 if index == 1 else 100, "is_complete": True})
    return {"origin_type": "historical_yahoo", "source_name": "yahoo_finance", "symbol": "AAPL",
        "interval": "1d", "requested_interval": "1d", "adjustment": "unadjusted",
        "source_timezone": "America/New_York", "normalized_timezone": "UTC",
        "requested_start_utc": "2025-01-01T05:00:00Z", "requested_end_utc": "2026-01-01T05:00:00Z",
        "metadata": {"description": "Injected historical store test; not real Yahoo evidence",
            "library_version": "1.8.0", "missing_bar_policy": "no_fabrication", "injected_fixture": True}, "candles": candles}


def snapshot(*, payload=None, request_id=REQUEST_ID, retrieved_at_utc=RETRIEVED):
    return HistoricalSnapshot(request_id=request_id, payload=payload or historical_payload(),
        retrieved_at_utc=retrieved_at_utc)


class HistoricalStoreTests(unittest.TestCase):
    def setUp(self):
        for name in ("connect", "connect_ex"):
            network = self.enterContext(patch.object(socket.socket, name, side_effect=AssertionError("Offline test.")))
            self.addCleanup(network.assert_not_called)
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.source, self.path = folder / "injected-source.sqlite", folder / "historical-copy.sqlite"
        ObservationStore(self.source)
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        shutil.copyfile(self.source, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.source_hash)
        migrate_database(self.path)
        self.store = BacktestStore(self.path, clock=lambda: IMPORTED)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.source_hash))

    def rows(self, table):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            return db.execute("SELECT * FROM " + table + " ORDER BY 1").fetchall()

    def request(self, dataset):
        return {"request_id": str(uuid4()), "dataset_id": dataset["dataset_id"],
            "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
            "short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4,
            "fee": "0", "slippage": "0"}

    def test_owned_snapshot_import_retains_original_retrieval_and_server_import_clock(self):
        selected = self.store.import_historical(snapshot())
        self.assertEqual(selected["origin_type"], "historical_yahoo")
        self.assertEqual(selected["source_name"], "yahoo_finance")
        self.assertEqual(selected["interval"], "1d")
        self.assertEqual(selected["adjustment"], "unadjusted")
        self.assertEqual(selected["source_timezone"], "America/New_York")
        self.assertEqual(selected["normalized_timezone"], "UTC")
        self.assertEqual(selected["retrieved_at_utc"], RETRIEVED)
        self.assertEqual(selected["imported_at_utc"], "2026-12-06T18:01:00.000000Z")
        self.assertEqual(selected["metadata"]["retrieved_at_utc"], RETRIEVED)
        self.assertEqual(selected["metadata"]["import_request_id"], REQUEST_ID)
        self.assertEqual(selected["candle_count"], 11)
        self.assertNotEqual(selected["requested_start_utc"], selected["actual_start_utc"])
        self.assertNotEqual(selected["requested_end_utc"], selected["actual_end_utc"])
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            self.assertEqual(validate_schema(db, versions=(2,)), 2)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT volume FROM historical_candles ORDER BY candle_index LIMIT 2").fetchall(), [(0,), (None,)])
        self.assertFalse(list(self.path.parent.glob(self.path.name + "-*")))

    def test_identical_snapshot_import_is_byte_preserving_after_restart_and_run_retry(self):
        envelope = snapshot()
        first = self.store.import_historical(envelope)
        before = self.path.read_bytes()
        self.assertEqual(BacktestStore(self.path).import_historical(envelope), first)
        self.assertEqual(self.path.read_bytes(), before)

        request = self.request(first)
        run = self.store.run(request)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["summary"]["display"]["final_equity"], "948.00")
        self.assertEqual(run["summary"]["display"]["maximum_drawdown"], "7.421875%")
        self.assertEqual((run["counts"]["orders"], run["counts"]["fills"]), (4, 3))
        before = self.path.read_bytes()
        restarted = BacktestStore(self.path)
        self.assertEqual(restarted.import_historical(envelope), first)
        self.assertEqual(restarted.run(request), run)
        self.assertEqual(restarted.get_run(run["run_id"]), run)
        self.assertEqual(self.path.read_bytes(), before)

    def test_injected_adapter_metadata_is_preserved_with_canonical_hashes(self):
        from tests.test_historical_yahoo import frame
        envelope = normalize_history(frame(), request_id=REQUEST_ID, retrieved_at=IMPORTED, injected=True)
        selected = self.store.import_historical(envelope)
        for key, value in envelope.payload["metadata"].items():
            self.assertEqual(selected["metadata"][key], value)
        self.assertEqual(selected["candle_count"], 3)
        self.assertEqual(selected["metadata"]["request_parameters"]["start"], "2025-01-01")
        self.assertEqual(len(selected["content_hash"]), 64)
        self.assertEqual(len(selected["provenance_hash"]), 64)
        before = self.path.read_bytes()
        self.assertEqual(BacktestStore(self.path).import_historical(envelope), selected)
        self.assertEqual(self.path.read_bytes(), before)

    def test_server_chart_drawdown_percent_matches_exact_rational_and_accessible_display(self):
        selected = self.store.import_historical(snapshot())
        run = self.store.run(self.request(selected))
        before = self.path.read_bytes()
        points = self.store.equity(run["run_id"])["items"]
        self.assertEqual(points[0]["chart_drawdown_value"], 0)
        self.assertEqual(points[-1]["chart_value"], 948)
        self.assertEqual(points[-1]["drawdown"], {"numerator": "19", "denominator": "256"})
        self.assertEqual(points[-1]["chart_drawdown_value"], 7.421875)
        self.assertEqual(points[-1]["display"]["drawdown"], "7.421875%")
        self.assertTrue(all(math.isfinite(point["chart_drawdown_value"])
            and 0 <= point["chart_drawdown_value"] <= 100 for point in points))
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_stored_drawdown_is_not_exposed_as_a_chart_coordinate(self):
        selected = self.store.import_historical(snapshot())
        run = self.store.run(self.request(selected))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE backtest_equity_points SET drawdown_num='2',drawdown_den='1'")
            db.commit()
        with self.assertRaises(BacktestUnavailable):
            self.store.equity(run["run_id"])

    def test_same_stable_import_identity_conflicts_on_changed_candles_metadata_or_retrieval(self):
        first = self.store.import_historical(snapshot())
        before = self.path.read_bytes()
        prices = historical_payload()
        prices["candles"][0]["close"] = "12"
        metadata = historical_payload()
        metadata["metadata"]["description"] = "Changed provenance"
        alternatives = [snapshot(payload=prices), snapshot(payload=metadata),
            snapshot(retrieved_at_utc="2026-12-06T18:00:01.000000Z")]
        for alternative in alternatives:
            with self.subTest(alternative=alternative.retrieved_at_utc), self.assertRaises(BacktestConflict) as error:
                self.store.import_historical(alternative)
            self.assertEqual(error.exception.code, "import_request_conflict")
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.datasets()["items"], [first])

    def test_distinct_retrieval_identity_has_distinct_provenance_with_same_candle_content(self):
        first = self.store.import_historical(snapshot())
        second = self.store.import_historical(snapshot(request_id=str(uuid4())))
        self.assertNotEqual(first["dataset_id"], second["dataset_id"])
        self.assertEqual(first["content_hash"], second["content_hash"])
        self.assertNotEqual(first["provenance_hash"], second["provenance_hash"])

    def test_concurrent_identical_imports_preserve_one_snapshot(self):
        envelope = snapshot()
        with ThreadPoolExecutor(max_workers=3) as workers:
            results = list(workers.map(lambda _: BacktestStore(self.path).import_historical(envelope), range(3)))
        self.assertEqual(results, [results[0]] * 3)
        self.assertEqual(len(self.rows("historical_datasets")), 1)
        self.assertEqual(len(self.rows("historical_candles")), 11)

    def test_raw_http_import_cannot_assert_yahoo_origin_and_invalid_envelopes_commit_nothing(self):
        before = self.path.read_bytes()
        with self.assertRaises(BacktestValidation):
            self.store.import_dataset(historical_payload())
        with self.assertRaises(BacktestValidation):
            self.store.import_historical(historical_payload())
        for key, value in (("symbol", "MSFT"), ("interval", "1m"), ("requested_interval", "1m"),
                ("origin_type", "constructed"), ("source_name", "other"), ("adjustment", "adjusted"),
                ("requested_start_utc", "2024-01-01T00:00:00Z")):
            payload = historical_payload()
            payload[key] = value
            with self.subTest(key=key), self.assertRaises(BacktestValidation):
                self.store.import_historical(snapshot(payload=payload))
        for key in ("import_request_id", "retrieved_at_utc"):
            payload = historical_payload()
            payload["metadata"][key] = "untrusted"
            with self.assertRaises(BacktestValidation):
                self.store.import_historical(snapshot(payload=payload))
        with self.assertRaises(BacktestValidation):
            self.store.import_historical(snapshot(retrieved_at_utc="2025-01-02T14:00:00.000000Z"))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.rows("historical_datasets"), [])
        self.assertEqual(self.store.import_dataset(dataset_payload())["origin_type"], "constructed")

    def test_import_failure_rolls_back_every_historical_row(self):
        before = self.path.read_bytes()
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("Injected import rollback.")):
            with self.assertRaises(RuntimeError):
                self.store.import_historical(snapshot())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.rows("historical_datasets"), [])
        self.assertEqual(self.rows("historical_candles"), [])

    def test_historical_run_revalidates_persisted_retrieval_identity_before_creating_run(self):
        selected = self.store.import_historical(snapshot())
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE historical_datasets SET retrieved_at_utc='2026-12-06T18:00:01.000000Z'")
            db.commit()
        with self.assertRaises(BacktestUnavailable):
            self.store.run(self.request(selected))
        self.assertEqual(self.rows("backtest_runs"), [])

    def test_historical_import_and_run_leave_manual_tables_and_original_source_unchanged(self):
        tables = ("observations", "indicator_configurations", "paper_accounts", "paper_positions", "paper_orders",
            "paper_fills", "paper_pnl_snapshots")
        before = {name: self.rows(name) for name in tables}
        selected = self.store.import_historical(snapshot())
        self.store.run(self.request(selected))
        self.assertEqual({name: self.rows(name) for name in tables}, before)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.source_hash)
