"""Constructed, independent accounting and SQLite atomicity checks."""

import hashlib
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.migrations import migrate_database
from app.observations import Observation, ObservationStore, UNIX_EPOCH
from app.paper_accounts import (
    PaperConflict, PaperNotFound, PaperStore, PaperUnavailable, PaperValidation, StreamSnapshot,
)


START = datetime.fromisoformat("2026-11-09T14:30:00Z")


class PaperAccountTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1])))
        self.path = self.folder / "constructed.sqlite3"
        self.recorder = ObservationStore(self.path)
        self.record(99, 0, 1)
        migrate_database(self.path)
        self.store = PaperStore(self.path)
        self.snapshot = StreamSnapshot("constructed_test", "constructed", START + timedelta(seconds=1),
            observation_id=1, source_watermark=START, price=99, generation="constructed-1")
        self.account = self.create()

    def record(self, price, source=10, receipt=11, *, event=None, ticker="AAPL", source_name="constructed_test"):
        value = self.recorder.record(Observation(source_name=source_name, ticker=ticker,
            source_timestamp=(START + timedelta(seconds=source) - UNIX_EPOCH) // timedelta(seconds=1),
            source_timestamp_unit="s", received_at=START + timedelta(seconds=receipt), price=price,
            verified_event_id=event))
        return value

    def create(self, **changes):
        payload = {"request_id": "account-1", "name": "Constructed simulated account", "initial_cash": "1000",
            "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL", **changes}
        return self.store.create_account(payload, self.snapshot)

    def body(self, action="buy", quantity=4, request_id="buy-1", account=None, snapshot=None):
        account = account or self.store.get_account(self.account["account_id"])
        snapshot = snapshot or self.snapshot
        value = {"action": action, "request_id": request_id, "context_id": account["context_id"],
            "symbol": "AAPL", "expected_position_version": account["position_version"],
            **self.store.basis(account["account_id"], snapshot)}
        if action in {"buy", "sell"}:
            value["quantity"] = quantity
        return value

    def act(self, action="buy", quantity=4, request_id="buy-1"):
        return self.store.action(self.account["account_id"], self.body(action, quantity, request_id), self.snapshot)

    def reveal(self, identity):
        row = self.store.read_observation(identity)
        snap = replace(self.snapshot, observation_id=identity, evaluated_at=datetime.fromisoformat(row.receipt_time_utc))
        result = self.store.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=snap)
        self.snapshot = replace(snap, source_watermark=datetime.fromisoformat(result["latest_executable_source_time_utc"]) if result["latest_executable_source_time_utc"] else None,
            price=row.price if result["latest_executable_source_time_utc"] == row.source_time_utc and row.revision_of is None else None)
        return result

    def account_rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return {name: db.execute("SELECT * FROM " + name + " ORDER BY 1").fetchall() for name in
                ("paper_accounts", "paper_positions", "paper_orders", "paper_fills", "paper_pnl_snapshots", "sqlite_sequence")}

    def counts(self):
        rows = self.account_rows()
        return tuple(len(rows[name]) for name in ("paper_orders", "paper_fills", "paper_pnl_snapshots"))

    def test_initial_account_and_creation_idempotency_are_atomic_exact_and_read_only(self):
        self.assertEqual((self.account["cash_dec"], self.account["quantity"], self.account["average_cost"],
            self.account["position_version"], self.account["state_version"], self.account["realized_pnl"]),
            ("1000", 0, None, 0, 0, {"numerator": "0", "denominator": "1"}))
        self.assertEqual(self.account["creation_request_id"], "account-1")
        before = self.account_rows()
        self.assertEqual(self.create(), self.account)
        self.assertEqual(self.store.by_creation_request("account-1"), self.account)
        with self.assertRaises(PaperConflict) as caught:
            self.create(initial_cash="1001")
        self.assertEqual(caught.exception.code, "request_conflict")
        self.assertEqual(self.account_rows(), before)
        raw = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.store.get_account(self.account["account_id"])
        self.store.list_accounts()
        self.store.orders(self.account["account_id"])
        self.store.fills(self.account["account_id"])
        self.store.basis(self.account["account_id"], self.snapshot)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), raw)

    def test_default_cash_and_creation_validation_preserve_existing_accounts(self):
        payload = {"request_id": "default", "name": "Default", "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"}
        self.assertEqual(self.store.create_account(payload, self.snapshot)["cash_dec"], "1000")
        before = self.account_rows()
        for change in ({"initial_cash": True}, {"initial_cash": 1000.1}, {"initial_cash": "0"}, {"initial_cash": "1000000001"},
                       {"initial_cash": "NaN"}, {"data_mode": []}, {"name": "\n"}, {"symbol": "MSFT"}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(PaperValidation):
                self.store.create_account({**payload, "request_id": "invalid", **change}, self.snapshot)
        self.assertEqual(self.account_rows(), before)

    def test_manual_sequence_matches_an_independent_fraction_oracle_and_versions(self):
        buy_body = self.body()
        pending = self.store.action(self.account["account_id"], buy_body, self.snapshot)
        self.assertEqual((pending["outcome"], pending["account"]["state_version"], pending["account"]["position_version"]), ("pending", 1, 0))
        self.assertEqual(self.counts(), (1, 0, 0))
        cash, quantity, cost, realized = Fraction(1000), 0, None, Fraction(0)
        expected = []
        for action, amount, price, second in (("buy", 4, 100, 10), ("sell", 1, 110, 20), ("close", 3, 105, 30)):
            if action != "buy":
                order = self.act(action, amount, action + "-1")["order"]
                self.assertEqual(order["requested_quantity"], amount)
            if action == "buy":
                cash -= amount * price
                cost, quantity = Fraction(price), amount
            else:
                cash += amount * price
                realized += amount * (price - cost)
                quantity -= amount
                if not quantity:
                    cost = None
            state = self.reveal(self.record(price, second, second + 1).observation_id)
            expected.append((str(cash.numerator), quantity, cost, realized))
            self.assertEqual(state["cash_dec"], str(cash.numerator))
            self.assertEqual(state["quantity"], quantity)
            self.assertEqual(state["realized_pnl"], {"numerator": str(realized.numerator), "denominator": str(realized.denominator)})
        self.assertEqual(expected, [("600", 4, Fraction(100), Fraction(0)), ("710", 3, Fraction(100), Fraction(10)), ("1025", 0, None, Fraction(25))])
        state = self.store.get_account(self.account["account_id"])
        self.assertEqual((state["state_version"], state["position_version"]), (6, 3))
        retry = self.store.action(self.account["account_id"], buy_body, None)
        self.assertEqual((retry["outcome"], retry["order"]["order_id"], retry["fill"]["observation_id"]), ("filled", pending["order"]["order_id"], "2"))
        rejection = self.act("sell", 1, "flat-sell")
        self.assertEqual((rejection["outcome"], rejection["order"]["rejection_code"]), ("rejected", "position_quantity_unavailable"))
        self.assertEqual((rejection["account"]["state_version"], rejection["account"]["position_version"], self.counts()), (7, 3, (4, 3, 3)))
        before = self.account_rows()
        for action in ("hold", "wait"):
            result = self.store.action(self.account["account_id"], {"action": action, "context_id": self.account["context_id"], "symbol": "AAPL"})
            self.assertEqual(result["outcome"], "unchanged")
        self.assertEqual(self.account_rows(), before)
        restart = PaperStore(self.path)
        self.assertEqual(restart.get_account(self.account["account_id"])["cash_dec"], "1025")
        self.assertEqual(restart.action(self.account["account_id"], buy_body, None)["order"], retry["order"])
        with closing(sqlite3.connect(self.path)) as db:
            joined = db.execute("""SELECT f.state_version_after,s.position_version FROM paper_fills f
                JOIN paper_pnl_snapshots s ON s.account_id=f.account_id AND s.fill_id=f.fill_id ORDER BY f.fill_id""").fetchall()
            self.assertEqual(joined, [(2, 1), (4, 2), (6, 3)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_repeating_average_cost_is_exact_and_partial_sale_preserves_it(self):
        for index, (action, quantity, price) in enumerate((("buy", 1, 100), ("buy", 2, 101), ("sell", 1, 102)), 1):
            self.act(action, quantity, "request-" + str(index))
            result = self.reveal(self.record(price, index * 10, index * 10 + 1).observation_id)
        self.assertEqual(result["average_cost"], {"numerator": "302", "denominator": "3"})
        self.assertEqual(result["realized_pnl"], {"numerator": "4", "denominator": "3"})
        self.assertEqual((result["cash_dec"], result["quantity"]), ("800", 2))

    def test_request_lookup_precedes_pending_stale_and_retired_context_checks(self):
        body = self.body()
        accepted = self.store.action(self.account["account_id"], body, self.snapshot)
        before = self.account_rows()
        self.assertEqual(self.store.action(self.account["account_id"], body, None)["order"], accepted["order"])
        with self.assertRaises(PaperConflict) as conflict:
            self.store.action(self.account["account_id"], {**body, "quantity": 5}, None)
        self.assertEqual(conflict.exception.code, "request_conflict")
        with self.assertRaises(PaperConflict) as conflict:
            self.store.action(self.account["account_id"], {**body, "request_id": "new"}, self.snapshot)
        self.assertEqual(conflict.exception.code, "pending_order_exists")
        self.assertEqual(self.account_rows(), before)
        self.reveal(self.record(100).observation_id)
        with self.assertRaises(PaperConflict) as conflict:
            self.store.action(self.account["account_id"], {**body, "request_id": "stale-new"}, self.snapshot)
        self.assertEqual(conflict.exception.code, "stale_position_version")

    def test_invalid_quantities_and_close_from_flat_create_no_order(self):
        before = self.account_rows()
        for quantity in (True, False, 0, -1, 1.5, "1", 1_000_001):
            with self.subTest(quantity=quantity), self.assertRaises(PaperValidation):
                self.store.action(self.account["account_id"], self.body(quantity=quantity), self.snapshot)
        with self.assertRaises(PaperValidation):
            self.store.action(self.account["account_id"], {**self.body("close"), "quantity": 1}, self.snapshot)
        with self.assertRaises(PaperConflict) as conflict:
            self.act("close")
        self.assertEqual(conflict.exception.code, "no_position")
        self.assertEqual(self.account_rows(), before)

    def test_concurrent_acceptance_and_identical_retries_create_one_order(self):
        bodies = [self.body(request_id="parallel-" + str(i)) for i in range(2)]
        def submit(body):
            try:
                return PaperStore(self.path).action(self.account["account_id"], body, self.snapshot)["outcome"]
            except PaperConflict as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(submit, bodies))
        self.assertEqual(sorted(outcomes), ["pending", "pending_order_exists"])
        self.assertEqual((self.counts(), self.store.get_account(self.account["account_id"])["state_version"]), ((1, 0, 0), 1))

    def test_account_resource_cap_is_atomic_and_preserves_identical_creation_retries(self):
        payloads = [{"request_id": "bounded-" + str(i), "name": "Bounded simulated account",
            "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"} for i in range(2)]
        def create(payload):
            try:
                return PaperStore(self.path).create_account(payload, self.snapshot)
            except PaperConflict as error:
                return error.code
        with patch("app.paper_accounts.MAX_ACCOUNTS_PER_SOURCE_MODE", 2):
            with ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = list(pool.map(create, payloads))
            self.assertEqual(sum(isinstance(result, dict) for result in outcomes), 1)
            self.assertEqual(outcomes.count("account_limit"), 1)
            created = next(result for result in outcomes if isinstance(result, dict))
            original = next(value for value in payloads if value["request_id"] == created["creation_request_id"])
            before = self.account_rows()
            self.assertEqual(self.store.create_account(original, None), created)
            self.assertEqual(self.create(), self.account)
            with self.assertRaises(PaperConflict) as conflict:
                self.create(request_id="one-too-many")
            self.assertEqual(conflict.exception.code, "account_limit")
            self.assertEqual(self.account_rows(), before)
            self.assertEqual((len(before["paper_accounts"]), len(before["paper_positions"])), (2, 2))

    def test_cash_rechecked_at_next_observation_and_oversell_is_rejected(self):
        self.act(quantity=10)
        result = self.reveal(self.record(110).observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"], result["state_version"], result["position_version"]), ("1000", 0, 2, 0))
        self.assertEqual(self.counts(), (1, 0, 0))
        self.assertEqual(self.store.orders(self.account["account_id"])["items"][0]["rejection_code"], "insufficient_cash")
        accepted_rejection = self.act(quantity=20, request_id="unaffordable")
        self.assertEqual(accepted_rejection["order"]["rejection_code"], "insufficient_cash")

    def test_close_quantity_is_fixed_and_smaller_holdings_reject_without_partial_fill(self):
        self.act(quantity=3)
        self.reveal(self.record(100).observation_id)
        close = self.act("close", request_id="close-fixed")
        self.assertEqual(close["order"]["requested_quantity"], 3)
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute("UPDATE paper_positions SET quantity=4 WHERE account_id=?", (int(self.account["account_id"]),))
        result = self.reveal(self.record(105, 20, 21).observation_id)
        self.assertEqual((result["quantity"], result["cash_dec"]), (1, "1015"))
        self.assertEqual(self.store.fills(self.account["account_id"])["items"][-1]["quantity"], 3)
        self.act("close", request_id="close-shrink")
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute("UPDATE paper_positions SET quantity=0,average_cost_num=NULL,average_cost_den=NULL WHERE account_id=?", (int(self.account["account_id"]),))
        result = self.reveal(self.record(106, 30, 31).observation_id)
        self.assertEqual(self.store.orders(self.account["account_id"])["items"][-1]["rejection_code"], "position_quantity_unavailable")
        self.assertEqual((result["cash_dec"], result["quantity"], self.counts()), ("1015", 0, (3, 2, 2)))

    def test_duplicate_event_and_equal_time_independent_receipt_order(self):
        self.act(quantity=1)
        identity = self.record(100, 0, 2).observation_id
        result = self.reveal(identity)
        self.assertEqual((result["cash_dec"], result["quantity"]), ("900", 1))
        before = self.account_rows()
        self.assertFalse(self.record(100, 0, 3).inserted)
        self.reveal(identity)
        self.assertEqual(self.account_rows(), before)
        self.act(quantity=1, request_id="second-buy")
        result = self.reveal(self.record(101, 0, 4).observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"], self.counts()), ("799", 2, (2, 2, 2)))

    def test_corrections_late_stale_and_future_events_advance_only_cursor(self):
        original = self.record(100, 10, 11, event="verified")
        self.reveal(original.observation_id)
        self.act(quantity=1)
        for args in ((101, 10, 12, "verified"), (102, 5, 13, None), (103, 20, 141, None), (104, 200, 145, None)):
            before = self.store.get_account(self.account["account_id"])
            row = self.record(args[0], args[1], args[2], event=args[3])
            result = self.reveal(row.observation_id)
            self.assertEqual(result["state_version"], before["state_version"])
            self.assertEqual(result["latest_executable_source_time_utc"], before["latest_executable_source_time_utc"])
            self.assertEqual(result["last_processed_observation_id"], str(row.observation_id))
            self.assertEqual(self.counts(), (1, 0, 0))
        result = self.reveal(self.record(105, 30, 146).observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"]), ("895", 1))

    def test_receipt_relative_freshness_boundary_not_current_wall_clock(self):
        self.act(quantity=1)
        result = self.reveal(self.record(100, 10, 130).observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"]), ("900", 1))
        self.act(quantity=1, request_id="next")
        result = self.reveal(self.record(101, 20, 141).observation_id)
        self.assertIsNotNone(result["pending_order"])

    def test_backward_receipt_clock_does_not_replace_authoritative_arrival_id(self):
        self.reveal(self.record(100, 5, 20).observation_id)
        accepted = self.act(quantity=1)
        row = self.store.read_observation(self.record(101, 6, 10).observation_id)
        self.assertLess(datetime.fromisoformat(row.receipt_time_utc),
            datetime.fromisoformat(accepted["order"]["submitted_at_utc"]))
        self.assertGreater(row.observation_id, int(accepted["order"]["submitted_after_observation_id"]))
        result = self.reveal(row.observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"], result["state_version"], result["position_version"]),
            ("899", 1, 2, 1))
        executed = self.store.fills(self.account["account_id"])["items"][0]
        self.assertEqual((executed["observation_id"], executed["source_time_utc"], executed["receipt_time_utc"]),
            (str(row.observation_id), row.source_time_utc, row.receipt_time_utc))
        before = self.account_rows()
        self.reveal(row.observation_id)
        self.assertEqual(self.account_rows(), before)

    def test_replay_uses_only_actual_revealed_prefix_and_no_wallclock_freshness(self):
        replay_snapshot = replace(self.snapshot, data_mode="replay", replay_start=START, replay_end=START + timedelta(hours=1))
        self.account = self.store.create_account({"request_id": "replay-account", "name": "Simulated replay", "initial_cash": "1000",
            "source": "constructed_test", "data_mode": "replay", "symbol": "AAPL", "replay_start": START.isoformat(),
            "replay_end": (START + timedelta(hours=1)).isoformat()}, replay_snapshot)
        self.snapshot = replay_snapshot
        self.act(quantity=1)
        future = self.record(100, 10, 250)
        row = self.store.read_observation(future.observation_id)
        before = self.account_rows()
        with patch.object(self.store, "_transaction", side_effect=AssertionError("A hidden row must not start SQL.")):
            with self.assertRaises(PaperConflict):
                self.store.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=self.snapshot)
        self.assertEqual(self.account_rows(), before)
        result = self.reveal(future.observation_id)
        self.assertEqual((result["cash_dec"], result["quantity"]), ("900", 1))

    def test_acceptance_and_fill_failure_roll_back_every_account_field_and_version(self):
        before = self.account_rows()
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("Injected acceptance failure")):
            with self.assertRaises(RuntimeError):
                self.act()
        self.assertEqual(self.account_rows(), before)
        self.act()
        row = self.store.read_observation(self.record(100).observation_id)
        before = self.account_rows()
        snapshot = replace(self.snapshot, observation_id=row.observation_id, evaluated_at=datetime.fromisoformat(row.receipt_time_utc))
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("Injected fill failure")):
            with self.assertRaises(RuntimeError):
                self.store.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=snapshot)
        self.assertEqual(self.account_rows(), before)
        self.assertEqual(self.store.read_observation(row.observation_id), row)

    def test_retired_replay_epoch_cannot_advance_cursor_or_fill_old_pending_order(self):
        snapshot = replace(self.snapshot, data_mode="replay", replay_start=START,
            replay_end=START + timedelta(hours=1), generation="replay-original")
        self.account = self.store.create_account({"request_id": "old-replay", "name": "Simulated replay",
            "source": "constructed_test", "data_mode": "replay", "symbol": "AAPL",
            "replay_start": START.isoformat(), "replay_end": (START + timedelta(hours=1)).isoformat()}, snapshot)
        self.snapshot = snapshot
        request = self.body(quantity=1)
        self.store.action(self.account["account_id"], request, snapshot)
        row = self.store.read_observation(self.record(100).observation_id)
        before = self.account_rows()
        next_epoch = replace(snapshot, generation="replay-new", observation_id=row.observation_id,
            evaluated_at=datetime.fromisoformat(row.receipt_time_utc))
        with self.assertRaises(PaperConflict) as conflict:
            self.store.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=next_epoch)
        self.assertEqual(conflict.exception.code, "context_unavailable")
        self.assertEqual(self.account_rows(), before)
        self.assertEqual(self.store.action(self.account["account_id"], request, None)["order"]["status"], "pending")

    def test_market_restart_epoch_can_process_an_existing_pending_order_once(self):
        self.act(quantity=1)
        row = self.store.read_observation(self.record(100).observation_id)
        snapshot = replace(self.snapshot, generation="new-server-instance", observation_id=row.observation_id,
            evaluated_at=datetime.fromisoformat(row.receipt_time_utc))
        restarted = PaperStore(self.path)
        state = restarted.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=snapshot)
        self.assertEqual((state["cash_dec"], state["quantity"], self.counts()), ("900", 1, (1, 1, 1)))
        before = self.account_rows()
        restarted.process_observation(self.account["account_id"], self.account["context_id"], row, snapshot=snapshot)
        self.assertEqual(self.account_rows(), before)

    def test_numeric_limit_failure_rolls_back_cursor_and_pending_order(self):
        self.act(quantity=1)
        row = self.store.read_observation(self.record(1e128).observation_id)
        before = self.account_rows()
        with self.assertRaises(PaperConflict) as conflict:
            self.store.process_observation(self.account["account_id"], self.account["context_id"], row,
                snapshot=replace(self.snapshot, observation_id=row.observation_id, evaluated_at=datetime.fromisoformat(row.receipt_time_utc)))
        self.assertEqual(conflict.exception.code, "numeric_limit")
        self.assertEqual(self.account_rows(), before)

    def test_new_action_in_retired_context_and_stale_basis_cannot_mutate(self):
        body = self.body()
        before = self.account_rows()
        with self.assertRaises(PaperConflict) as conflict:
            self.store.action(self.account["account_id"], body, None)
        self.assertEqual(conflict.exception.code, "context_unavailable")
        row = self.record(100)
        self.reveal(row.observation_id)
        with self.assertRaises(PaperConflict) as conflict:
            self.store.action(self.account["account_id"], body, self.snapshot)
        self.assertEqual(conflict.exception.code, "stale_evidence")
        self.assertEqual(self.counts(), (0, 0, 0))
        self.assertEqual(self.store.get_account(self.account["account_id"])["state_version"], 0)
        self.assertEqual(before["paper_fills"], [])

    def test_bounded_histories_context_identity_and_explicit_v2_storage(self):
        self.act()
        self.reveal(self.record(100).observation_id)
        self.assertEqual(len(self.store.orders(self.account["account_id"], limit=1)["items"]), 1)
        self.assertEqual(self.store.by_request(self.account["account_id"], "buy-1")["fill"]["observation_id"], "2")
        for limit in (0, 101, True):
            with self.subTest(limit=limit), self.assertRaises(PaperValidation):
                self.store.orders(self.account["account_id"], limit=limit)
        with self.assertRaises(PaperNotFound):
            self.store.get_account("unknown")
        with self.assertRaises(PaperNotFound):
            self.store.by_request(self.account["account_id"], "absent")
        missing = self.folder / "missing.sqlite3"
        with self.assertRaises(PaperUnavailable):
            PaperStore(missing)
        self.assertFalse(missing.exists())
        v1 = self.folder / "v1.sqlite3"
        ObservationStore(v1)
        before = hashlib.sha256(v1.read_bytes()).hexdigest()
        with self.assertRaises(PaperUnavailable):
            PaperStore(v1)
        self.assertEqual(hashlib.sha256(v1.read_bytes()).hexdigest(), before)

    def test_trusted_prefix_reader_cannot_load_later_persisted_rows(self):
        self.record(100)
        self.record(110, 20, 21)
        self.assertEqual([row.observation_id for row in self.store.read_prefix("constructed_test", 1)], [1])
        self.assertEqual(self.store.read_prefix("constructed_test", None), [])
        self.assertEqual([row.observation_id for row in self.store.read_prefix("constructed_test", 2)], [1, 2])

    def test_create_rollback_and_nonmutating_retry_after_context_retirement(self):
        before = self.account_rows()
        with patch.object(self.store, "_before_commit", side_effect=RuntimeError("Injected creation failure")):
            with self.assertRaises(RuntimeError):
                self.create(request_id="new-account")
        self.assertEqual(self.account_rows(), before)
        old = self.store.create_account({"request_id": "account-1", "name": "Constructed simulated account", "initial_cash": "1000",
            "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL"}, None)
        self.assertEqual(old["account_id"], self.account["account_id"])

    def test_a_changed_position_version_rejects_the_pending_fill_atomically(self):
        self.act(quantity=1)
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute("UPDATE paper_positions SET position_version=1 WHERE account_id=?", (int(self.account["account_id"]),))
        result = self.reveal(self.record(100).observation_id)
        self.assertEqual(self.store.orders(self.account["account_id"])["items"][0]["rejection_code"], "stale_position_version")
        self.assertEqual((result["cash_dec"], result["quantity"], result["position_version"], result["state_version"], self.counts()),
            ("1000", 0, 1, 2, (1, 0, 0)))


if __name__ == "__main__":
    unittest.main()
