"""Independent constructed P&L, correction, and archive/reset checks."""

import hashlib
import shutil
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.indicators import candle_fingerprint
from app.migrations import migrate_database
from app.observations import Observation, ObservationStore, UNIX_EPOCH
from app.paper_accounts import PaperConflict, PaperNotFound, PaperStore, PaperValidation, StreamSnapshot


START = datetime.fromisoformat("2026-11-09T14:30:00Z")


class PnlAccountTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.path = folder / "constructed-pnl.sqlite3"
        source_path = folder / "generated-v1.sqlite3"
        self.recorder = ObservationStore(source_path)
        self.record(99, 0, 1)
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        shutil.copyfile(source_path, self.path)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), source_hash)
        migrate_database(self.path)
        self.assertEqual(hashlib.sha256(source_path.read_bytes()).hexdigest(), source_hash)
        self.addCleanup(lambda: self.assertEqual(hashlib.sha256(source_path.read_bytes()).hexdigest(), source_hash))
        self.recorder = ObservationStore(self.path)
        self.store = PaperStore(self.path)
        self.snapshot = StreamSnapshot("constructed_test", "constructed", START + timedelta(seconds=1),
            observation_id=1, source_watermark=START, price=99, generation="constructed-pnl")
        self.account = self.store.create_account({"request_id": "pnl-account", "name": "Constructed P&L",
            "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"}, self.snapshot)

    def record(self, price, source, receipt, *, event=None, revision=None):
        return self.recorder.record(Observation(source_name="constructed_test", ticker="AAPL",
            source_timestamp=(START + timedelta(seconds=source) - UNIX_EPOCH) // timedelta(seconds=1),
            source_timestamp_unit="s", received_at=START + timedelta(seconds=receipt), price=price,
            verified_event_id=event, source_fields={"constructed_revision": revision} if revision is not None else {}))

    def reveal(self, price, source, receipt, *, event=None, revision=None):
        saved = self.record(price, source, receipt, event=event, revision=revision)
        row = self.store.read_observation(saved.observation_id)
        snap = replace(self.snapshot, observation_id=row.observation_id, evaluated_at=START + timedelta(seconds=receipt))
        result = self.store.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=snap)
        self.snapshot = replace(snap, price=price if row.revision_of is None else self.snapshot.price,
            source_watermark=datetime.fromisoformat(result["latest_executable_source_time_utc"]) if result["latest_executable_source_time_utc"] else None)
        return result

    def act(self, action, quantity=None, request_id=None, *, interval="1m"):
        account = self.store.get_account(self.account["account_id"])
        snap = replace(self.snapshot, interval=interval)
        body = {"action": action, "request_id": request_id or action, "context_id": account["context_id"],
            "symbol": "AAPL", "expected_position_version": account["position_version"],
            **self.store.basis(account["account_id"], snap)}
        if action in {"buy", "sell"}:
            body["quantity"] = quantity
        return self.store.action(account["account_id"], body, snap)

    def event(self, price, minute=0, *, complete=True, evaluated=None, interval="1m", metadata_changes=None):
        stamp = START + timedelta(minutes=minute)
        candle = {"timestamp": stamp.isoformat().replace("+00:00", "Z"),
            "open": price, "high": price, "low": price, "close": price, "volume": None}
        metadata = {"timestamp": candle["timestamp"], "coverage": "full", "observed_minutes": 1,
            "expected_minutes": 1, "is_complete": complete, **(metadata_changes or {})}
        snap = replace(self.snapshot, interval=interval,
            evaluated_at=evaluated or stamp + timedelta(minutes=1),
            evidence={"completed_candle_fingerprint": candle_fingerprint([candle], [metadata])})
        return candle, metadata, snap

    def mark(self, price, minute=0, **changes):
        candle, metadata, snap = self.event(price, minute, **changes)
        result = self.store.process_completed_candle(self.account["account_id"], self.account["context_id"], candle, metadata, snapshot=snap)
        self.snapshot = replace(self.snapshot, evaluated_at=snap.evaluated_at)
        return result

    def ledger(self):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            return {name: db.execute("SELECT * FROM " + name + " ORDER BY 1").fetchall() for name in (
                "observations", "paper_accounts", "paper_positions", "paper_orders", "paper_fills", "paper_pnl_snapshots", "sqlite_sequence")}

    def reset_body(self, **changes):
        return {"request_id": "reset-1", "confirm": "archive_and_create", "name": "New simulated account",
            "expected_state_version": self.store.get_account(self.account["account_id"])["state_version"], **changes}

    def five_rows(self):
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        self.reveal(110, 50, 51, event="mark-one")
        self.mark(110)
        self.act("sell", 1)
        self.reveal(110, 70, 71)
        self.reveal(95, 110, 111, event="mark-two")
        self.mark(95, 1)
        self.act("close")
        return self.reveal(105, 130, 131)

    def test_exact_five_event_oracle_api_and_restart(self):
        state = self.five_rows()
        self.assertEqual((state["cash_dec"], state["quantity"], state["average_cost"], state["position_version"], state["state_version"]),
            ("1025", 0, None, 3, 8))
        expected = [(600, 4, 100, 400, 0, 0, 1000, 0), (600, 4, 100, 440, 0, 40, 1040, 40),
            (710, 3, 100, 330, 10, 30, 1040, 40), (710, 3, 100, 285, 10, -15, 995, -5),
            (1025, 0, None, 0, 25, 0, 1025, 25)]
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            rows = db.execute("""SELECT cash_dec,position_quantity,average_cost_num,average_cost_den,market_value_dec,
                realized_pnl_num,realized_pnl_den,unrealized_pnl_num,unrealized_pnl_den,equity_dec,total_pnl_num,total_pnl_den
                FROM paper_pnl_snapshots ORDER BY snapshot_id""").fetchall()
            observed = [(Fraction(Decimal(r[0])), r[1], Fraction(int(r[2]), int(r[3])) if r[2] is not None else None,
                Fraction(Decimal(r[4])), Fraction(int(r[5]), int(r[6])), Fraction(int(r[7]), int(r[8])),
                Fraction(Decimal(r[9])), Fraction(int(r[10]), int(r[11]))) for r in rows]
            self.assertEqual(observed, expected)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM paper_orders").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM paper_fills").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT state_version_after FROM paper_fills ORDER BY fill_id").fetchall(), [(2,), (5,), (8,)])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        history = self.store.pnl(self.account["account_id"])["items"]
        self.assertEqual([row["event_type"] for row in history], ["fill", "completed_candle", "fill", "completed_candle", "fill"])
        self.assertEqual([row["valuation_time_utc"] for row in history if row["event_type"] == "completed_candle"],
            ["2026-11-09T14:31:00.000000Z", "2026-11-09T14:32:00.000000Z"])
        for row in history:
            self.assertTrue(row["simulated"])
            self.assertEqual(row["cash_display"], str(expected[int(row["snapshot_id"]) - 1][0]) + ".00")
            self.assertEqual(len(row["event_key"]), 64)
        self.assertEqual((state["valuation"]["market_value_dec"], state["valuation"]["equity_dec"], state["valuation"]["unrealized_pnl"], state["valuation"]["total_pnl"]),
            ("0", "1025", {"numerator": "0", "denominator": "1"}, {"numerator": "25", "denominator": "1"}))
        before = self.ledger()
        raw = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.store = PaperStore(self.path)
        self.assertEqual(self.store.get_account(self.account["account_id"]), state)
        self.assertEqual(self.store.pnl(self.account["account_id"])["items"], history)
        self.assertEqual(self.ledger(), before)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), raw)

    def test_forming_flat_and_duplicate_events_never_consume_versions(self):
        self.mark(99)
        self.assertEqual(self.store.pnl(self.account["account_id"])["items"], [])
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        self.mark(110, complete=False)
        self.assertEqual(self.store.get_account(self.account["account_id"])["state_version"], 2)
        first = self.mark(110)
        before = self.ledger()
        self.assertEqual(self.mark(110), first)
        self.assertEqual(self.ledger(), before)
        self.reveal(110, 70, 71)
        self.mark(110, evaluated=START + timedelta(seconds=80))
        self.assertEqual(len(self.store.pnl(self.account["account_id"])["items"]), 2)
        self.assertEqual(self.store.get_account(self.account["account_id"])["state_version"], 3)

    def test_latest_correction_and_content_return_append_but_older_correction_cannot_rewind(self):
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        self.reveal(110, 50, 51, event="latest")
        self.mark(110)
        self.reveal(111, 50, 70, event="latest")
        corrected = self.mark(111, evaluated=START + timedelta(seconds=70))
        self.assertEqual(corrected["valuation"]["market_value_dec"], "444")
        self.reveal(110, 50, 71, event="latest", revision="restored-A")
        restored = self.mark(110, evaluated=START + timedelta(seconds=71))
        self.assertEqual(restored["valuation"]["market_value_dec"], "440")
        rows = self.store.pnl(self.account["account_id"])["items"]
        self.assertEqual([row["valuation_price_dec"] for row in rows], ["100", "110", "111", "110"])
        self.assertEqual(len({row["event_key"] for row in rows}), 4)
        self.reveal(95, 110, 111)
        latest = self.mark(95, 1)
        before = self.ledger()
        self.reveal(112, 50, 132, event="latest")
        self.mark(112, evaluated=START + timedelta(seconds=132))
        after = self.ledger()
        self.assertEqual(after["paper_pnl_snapshots"], before["paper_pnl_snapshots"])
        self.assertEqual(self.store.get_account(self.account["account_id"])["valuation"], latest["valuation"])
        self.assertEqual(after["paper_fills"], before["paper_fills"])

    def test_global_latest_mark_never_rewinds_and_finances_use_current_position(self):
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        self.reveal(110, 50, 51)
        self.mark(110)
        self.act("sell", 1)
        result = self.reveal(110, 55, 70)
        self.assertEqual(result["valuation"]["valuation_time_utc"], "2026-11-09T14:31:00.000000Z")
        self.assertEqual((result["valuation"]["market_value_dec"], result["valuation"]["equity_dec"], result["valuation"]["unrealized_pnl"]),
            ("330", "1040", {"numerator": "30", "denominator": "1"}))
        self.assertEqual(result["valuation"]["interval"], "1m")
        before = self.ledger()
        self.mark(110, evaluated=START + timedelta(seconds=70))
        self.assertEqual(self.ledger(), before)
        self.act("buy", 1, "new-timeframe", interval="5m")
        state = self.store.get_account(self.account["account_id"])
        self.assertEqual(self.store.valuation_interval(self.account["account_id"]), "5m")
        self.assertEqual(state["valuation"]["valuation_interval"], "5m")
        self.assertEqual(state["valuation"]["interval"], "1m")
        self.assertEqual(PaperStore(self.path).valuation_interval(self.account["account_id"]), "5m")

    def test_flat_without_quote_is_known_and_open_without_mark_is_explicitly_unavailable(self):
        flat = self.store.get_account(self.account["account_id"])["valuation"]
        self.assertTrue(flat["available"])
        self.assertEqual((flat["market_value_dec"], flat["equity_dec"], flat["valuation_price_dec"], flat["valuation_time_utc"]), ("0", "1000", None, None))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE paper_accounts SET cash_dec='800'")
            db.execute("UPDATE paper_positions SET quantity=2,average_cost_num='100',average_cost_den='1'")
            db.commit()
        state = self.store.get_account(self.account["account_id"])
        self.assertEqual((state["cash_dec"], state["quantity"], state["average_cost"], state["realized_pnl"]),
            ("800", 2, {"numerator": "100", "denominator": "1"}, {"numerator": "0", "denominator": "1"}))
        self.assertFalse(state["valuation"]["available"])
        for field in ("market_value_dec", "equity_dec", "unrealized_pnl", "total_pnl", "valuation_price_dec", "valuation_time_utc"):
            self.assertIsNone(state["valuation"][field])

    def test_pnl_cursor_validation_and_reads_preserve_database(self):
        self.five_rows()
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        first = self.store.pnl(self.account["account_id"], limit=2)
        second = self.store.pnl(self.account["account_id"], limit=2, cursor=first["next_cursor"])
        third = self.store.pnl(self.account["account_id"], limit=2, cursor=second["next_cursor"])
        self.assertEqual([row["snapshot_id"] for page in (first, second, third) for row in page["items"]], ["1", "2", "3", "4", "5"])
        self.assertIsNone(third["next_cursor"])
        for limit in (0, 101, True, 1.5):
            with self.subTest(limit=limit), self.assertRaises(PaperValidation):
                self.store.pnl(self.account["account_id"], limit=limit)
        for cursor in ("0", "-1", "a", "99999999999999999999"):
            with self.subTest(cursor=cursor), self.assertRaises(PaperNotFound):
                self.store.pnl(self.account["account_id"], cursor=cursor)
        with self.assertRaises(PaperNotFound):
            self.store.pnl("999")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)

    def test_untrusted_future_or_mismatched_candles_cannot_mutate(self):
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        candle, meta, snap = self.event(110)
        future_id = self.record(120, 70, 71).observation_id
        before = self.ledger()
        bad = [replace(snap, evidence={}), replace(snap, source="other"), replace(snap, interval="5m"),
            replace(snap, observation_id=999), replace(snap, observation_id=future_id),
            replace(snap, evaluated_at=START + timedelta(seconds=59))]
        for snapshot in bad:
            with self.subTest(snapshot=snapshot), self.assertRaises(PaperConflict):
                self.store.process_completed_candle(self.account["account_id"], self.account["context_id"], candle, meta, snapshot=snapshot)
        with self.assertRaises(PaperValidation):
            self.store.process_completed_candle(self.account["account_id"], self.account["context_id"], candle, {**meta, "coverage": "invented"}, snapshot=snap)
        self.assertEqual(self.ledger(), before)

    def test_valuation_rollback_and_numeric_limit_are_all_or_nothing(self):
        self.act("buy", 4)
        self.reveal(100, 10, 11)
        before = self.ledger()
        def fail(_db, phase):
            if phase == "valuation":
                raise RuntimeError("Injected valuation rollback")
        with patch.object(self.store, "_before_commit", side_effect=fail), self.assertRaises(RuntimeError):
            self.mark(110)
        self.assertEqual(self.ledger(), before)
        with self.assertRaises(PaperConflict) as caught:
            self.mark(Decimal("9e127"))
        self.assertEqual(caught.exception.code, "numeric_limit")
        self.assertEqual(self.ledger(), before)

    def test_reset_preserves_five_rows_and_retries_survive_restart(self):
        self.five_rows()
        body = self.reset_body()
        before = self.ledger()
        result = self.store.reset(self.account["account_id"], body, self.snapshot)
        old = self.store.get_account(self.account["account_id"])
        new = result["account"]
        self.assertEqual((old["state"], old["state_version"], old["position_version"]), ("archived", 9, 3))
        self.assertEqual((new["state"], new["cash_dec"], new["quantity"], new["position_version"], new["state_version"]), ("active", "1000", 0, 0, 0))
        self.assertEqual(new["supersedes_account_id"], self.account["account_id"])
        self.assertNotEqual(new["context_id"], self.account["context_id"])
        self.assertEqual(self.store.pnl(new["account_id"])["items"], [])
        self.assertEqual(self.store.orders(new["account_id"])["items"], [])
        self.assertEqual(self.store.fills(new["account_id"])["items"], [])
        after = self.ledger()
        for table in ("observations", "paper_orders", "paper_fills", "paper_pnl_snapshots"):
            self.assertEqual(after[table], before[table])
        self.assertEqual(len(self.store.pnl(old["account_id"])["items"]), 5)
        self.store = PaperStore(self.path)
        self.assertEqual(self.store.reset(old["account_id"], body, None), result)
        self.assertEqual(self.store.by_creation_request(body["request_id"]), new)
        self.assertEqual(self.ledger(), after)
        with self.assertRaises(PaperConflict) as caught:
            self.store.reset(old["account_id"], {**body, "initial_cash": "1001"}, None)
        self.assertEqual(caught.exception.code, "request_conflict")
        with self.assertRaises(PaperConflict) as caught:
            self.store.reset(new["account_id"], body, None)
        self.assertEqual(caught.exception.code, "request_conflict")
        self.assertEqual(self.ledger(), after)

    def test_pending_reset_cancels_once_and_archived_actions_are_blocked(self):
        pending = self.act("buy", 4)
        body = self.reset_body()
        result = self.store.reset(self.account["account_id"], body, self.snapshot)
        old = self.store.get_account(self.account["account_id"])
        self.assertEqual((old["state_version"], old["position_version"]), (2, 0))
        self.assertEqual(self.store.orders(old["account_id"])["items"][0]["rejection_code"], "account_reset")
        self.assertEqual(self.store.orders(old["account_id"])["items"][0]["status"], "cancelled")
        self.assertEqual(self.store.fills(old["account_id"])["items"], [])
        self.assertEqual(self.store.pnl(old["account_id"])["items"], [])
        before = self.ledger()
        self.assertEqual(self.store.reset(old["account_id"], body, None), result)
        accepted = pending["order"]["basis_context"]["request_payload"]
        self.assertEqual(self.store.action(old["account_id"], accepted, None)["outcome"], "cancelled")
        for action in ("buy", "sell", "close", "hold", "wait"):
            value = {**accepted, "request_id": "archived-" + action, "action": action}
            if action in {"close", "hold", "wait"}:
                value.pop("quantity", None)
            with self.subTest(action=action), self.assertRaises(PaperConflict) as caught:
                self.store.action(old["account_id"], value, self.snapshot)
            self.assertEqual(caught.exception.code, "account_archived")
        self.assertEqual(self.ledger(), before)

    def test_reset_validation_staleness_and_request_domains_create_nothing(self):
        before = self.ledger()
        for changes in ({"confirm": False}, {"name": ""}, {"initial_cash": "0"}, {"initial_cash": 1000.5},
            {"expected_state_version": True}, {"expected_state_version": -1}, {"path": "not-accepted"}):
            with self.subTest(changes=changes), self.assertRaises(PaperValidation):
                self.store.reset(self.account["account_id"], self.reset_body(**changes), self.snapshot)
        with self.assertRaises(PaperConflict) as caught:
            self.store.reset(self.account["account_id"], self.reset_body(expected_state_version=1), self.snapshot)
        self.assertEqual(caught.exception.code, "stale_state_version")
        with self.assertRaises(PaperConflict) as caught:
            self.store.reset(self.account["account_id"], self.reset_body(request_id="pnl-account"), self.snapshot)
        self.assertEqual(caught.exception.code, "request_conflict")
        self.assertEqual(self.ledger(), before)
        self.act("buy", 4, "accepted-order")
        before = self.ledger()
        with self.assertRaises(PaperConflict) as caught:
            self.store.reset(self.account["account_id"], self.reset_body(request_id="accepted-order"), self.snapshot)
        self.assertEqual(caught.exception.code, "request_conflict")
        self.assertEqual(self.ledger(), before)

    def test_reset_rollback_preserves_old_account_pending_order_and_sequences(self):
        self.act("buy", 4)
        before = self.ledger()
        def fail(_db, phase):
            if phase == "reset":
                raise RuntimeError("Injected reset rollback")
        with patch.object(self.store, "_before_commit", side_effect=fail), self.assertRaises(RuntimeError):
            self.store.reset(self.account["account_id"], self.reset_body(), self.snapshot)
        self.assertEqual(self.ledger(), before)

    def test_concurrent_reset_and_capacity_guard_are_atomic(self):
        body = self.reset_body()
        def attempt(number):
            try:
                return self.store.reset(self.account["account_id"], {**body, "request_id": "reset-" + str(number)}, self.snapshot)
            except PaperConflict as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(attempt, (1, 2)))
        self.assertEqual(sum(isinstance(value, dict) for value in results), 1)
        new = next(value["account"] for value in results if isinstance(value, dict))
        self.assertEqual(len(self.ledger()["paper_accounts"]), 2)
        self.assertEqual(self.store.get_account(self.account["account_id"])["state_version"], 1)
        before = self.ledger()
        with patch("app.paper_accounts.MAX_ACCOUNTS_PER_SOURCE_MODE", 2):
            repeated = self.store.reset(self.account["account_id"], {**body, "request_id": new["creation_request_id"]}, None)
            self.assertEqual(repeated["account"], new)
        with patch("app.paper_accounts.MAX_ACCOUNTS_PER_SOURCE_MODE", 2), self.assertRaises(PaperConflict) as caught:
            self.store.reset(new["account_id"], {**body, "request_id": "over-cap"}, self.snapshot)
        self.assertEqual(caught.exception.code, "account_limit")
        self.assertEqual(self.ledger(), before)

    def test_reset_rebinds_a_retired_replay_prefix_but_preserves_immutable_selection(self):
        old_snapshot = replace(self.snapshot, data_mode="replay", replay_start=START,
            replay_end=START + timedelta(minutes=3), generation="retired-generation")
        old = self.store.create_account({"request_id": "replay-account", "name": "Constructed replay account",
            "source": old_snapshot.source, "data_mode": "replay", "symbol": "AAPL",
            "replay_start": START, "replay_end": START + timedelta(minutes=3)}, old_snapshot)
        body = {"action": "buy", "request_id": "replay-buy", "context_id": old["context_id"], "symbol": "AAPL",
            "expected_position_version": 0, "quantity": 4, **self.store.basis(old["account_id"], old_snapshot)}
        self.store.action(old["account_id"], body, old_snapshot)
        reset = {"request_id": "replay-reset", "confirm": "archive_and_create", "name": "New replay context", "expected_state_version": 1}
        new_snapshot = replace(old_snapshot, observation_id=None, source_watermark=None, price=None, generation="active-generation")
        before = self.ledger()
        with self.assertRaises(PaperConflict):
            self.store.reset(old["account_id"], reset, replace(new_snapshot, replay_end=START + timedelta(minutes=4)))
        self.assertEqual(self.ledger(), before)
        result = self.store.reset(old["account_id"], reset, new_snapshot)
        fresh = result["account"]
        self.assertEqual((fresh["data_mode"], fresh["source"], fresh["replay_start_utc"], fresh["replay_end_utc"]),
            ("replay", old["source"], old["replay_start_utc"], old["replay_end_utc"]))
        self.assertIsNone(fresh["last_processed_observation_id"])
        self.assertNotEqual(fresh["context_id"], old["context_id"])
        self.assertEqual(self.store.orders(old["account_id"])["items"][0]["status"], "cancelled")
        self.assertEqual(self.store.reset(old["account_id"], reset, None), result)

    def test_average_cost_reference_retains_110_after_partial_sale(self):
        self.act("buy", 2, "buy-one")
        self.reveal(100, 10, 11)
        self.act("buy", 2, "buy-two")
        self.reveal(120, 20, 21)
        self.act("sell", 1, "sell-one")
        result = self.reveal(130, 30, 31)
        self.assertEqual((result["quantity"], result["average_cost"], result["realized_pnl"]),
            (3, {"numerator": "110", "denominator": "1"}, {"numerator": "20", "denominator": "1"}))
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            prices = db.execute("SELECT side,quantity,price_dec FROM paper_fills ORDER BY fill_id").fetchall()
            cost = (2 * Fraction(Decimal(prices[0][2])) + 2 * Fraction(Decimal(prices[1][2]))) / 4
            realized = Fraction(Decimal(prices[2][2])) - cost
            self.assertEqual((cost, realized), (110, 20))

    def test_read_connection_enforces_query_only_and_holds_one_snapshot(self):
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.store._connection() as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertTrue(db.in_transaction)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE paper_accounts SET cash_dec='0'")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
