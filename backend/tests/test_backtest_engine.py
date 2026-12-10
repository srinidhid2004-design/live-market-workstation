"""Independent hand expectations and prefix traps for simulated backtests."""

import copy
import unittest
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from unittest.mock import patch

from app.backtest_engine import BacktestEngine
from app.indicators import SmaCursor, calculate_sma
from app.paper_math import PaperMathError, fill


SETTINGS = {"short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4}
OHLC = [(12, 14, 11, 13), (12, 13, 9, 10), (9, 10, 6, 7), (8, 14, 7, 13),
    (14, 20, 13, 19), (8, 9, 6, 7), (6, 7, "0.5", 1), (12, 14, 11, 13),
    (14, 20, 13, 19), (18, 21, 17, 20), (18, 19, "0.5", 1)]


def fixture():
    begin = datetime(2026, 11, 9, 14, 30, tzinfo=timezone.utc)
    stamp = lambda value: value.isoformat(timespec="microseconds").replace("+00:00", "Z")
    return [{"candle_index": index, "timestamp_utc": stamp(begin + timedelta(minutes=index)),
        "end_time_utc": stamp(begin + timedelta(minutes=index + 1)),
        "available_at_utc": stamp(begin + timedelta(minutes=index + 1)),
        **{key + "_dec": str(value) for key, value in zip(("open", "high", "low", "close"), prices, strict=True)},
        "volume": None if index == 0 else 0, "is_complete": True} for index, prices in enumerate(OHLC)]


def run(rows, settings=None):
    engine = BacktestEngine(settings or SETTINGS)
    events = [engine.step(row) for row in rows]
    return events, engine.finish()


class BacktestEngineTests(unittest.TestCase):
    def test_every_reference_decision_fill_equity_and_final_fraction(self):
        events, final = run(fixture())
        self.assertEqual([row["equity"]["equity"] for row in events],
            [1000, 1000, 1000, 1000, 1000, 996, 972, 1016, 1016, 1024, 948])
        self.assertEqual([row["decision"]["short_sma"] for row in events],
            [None, Fraction(23, 2), Fraction(17, 2), 10, 16, 13, 4, 7, 16, Fraction(39, 2), Fraction(21, 2)])
        self.assertEqual([row["decision"]["long_sma"] for row in events],
            [None, None, 10, 10, 13, 13, 9, 7, 11, Fraction(52, 3), Fraction(40, 3)])
        self.assertEqual([(i + 1, row["decision"]["signal"]) for i, row in enumerate(events)
            if row["decision"]["signal"] in ("up", "down")], [(5, "up"), (7, "down"), (9, "up"), (11, "down")])
        orders = [row["new_order"] for row in events if row["new_order"]]
        fills = [row["fill"] for row in events if row["fill"]]
        self.assertEqual([(order["action"], order["requested_quantity"]) for order in orders],
            [("buy", 4), ("close", 4), ("buy", 4), ("close", 4)])
        self.assertEqual([(row["candle_index"] + 1, row["side"], row["price"]) for row in fills],
            [(6, "buy", 8), (8, "sell", 12), (10, "buy", 18)])
        self.assertEqual(final["summary"], {"final_cash": 944, "final_quantity": 4, "final_average_cost": 18,
            "realized_pnl": 16, "unrealized_pnl": -68, "final_equity": 948, "absolute_return": -52,
            "percentage_return": Fraction(-26, 5), "maximum_drawdown": Fraction(19, 256)})
        self.assertEqual(final["unfilled_order"]["status"], "unfilled")
        self.assertEqual(final["unfilled_order"]["reason_code"], "no_next_candle")
        for row in events:
            point = row["equity"]
            self.assertEqual(point["total_pnl"], point["equity"] - 1000)
            self.assertEqual(point["total_pnl"], point["realized_pnl"] + point["unrealized_pnl"])

    def test_batch_and_single_reveal_drivers_are_identical(self):
        expected, summary = run(fixture())
        engine = BacktestEngine(SETTINGS)
        actual = []
        for candle in iter(fixture()):
            actual.append(engine.step(candle))
        self.assertEqual(actual, expected)
        self.assertEqual(engine.finish(), summary)
        self.assertEqual(engine.finish(), summary)

    def test_appended_or_mutated_future_rows_cannot_change_any_earlier_evidence(self):
        rows = fixture()
        expected, _ = run(rows)
        for count in range(1, len(rows)):
            engine = BacktestEngine(SETTINGS)
            prior = [engine.step(row) for row in rows[:count]]
            changed = copy.deepcopy(rows[count:])
            for candle in changed:
                for key in ("open_dec", "high_dec", "low_dec", "close_dec"):
                    candle[key] = "999"
            self.assertEqual(prior, expected[:count])
            frozen = copy.deepcopy(prior)
            for candle in changed:
                engine.step(candle)
            self.assertEqual(prior, frozen)
        extended = fixture()
        last = dict(extended[-1])
        last.update(candle_index=11, timestamp_utc="2026-11-09T14:41:00.000000Z",
            end_time_utc="2026-11-09T14:42:00.000000Z", available_at_utc="2026-11-09T14:42:00.000000Z")
        more, _ = run([*extended, last])
        self.assertEqual(more[:11], expected)

    def test_future_dataset_is_unavailable_to_engine(self):
        class PrefixOnly:
            def __iter__(self):
                for row in fixture()[:5]:
                    yield row
                raise AssertionError("future candle requested")
        engine = BacktestEngine(SETTINGS)
        rows = iter(PrefixOnly())
        events = [engine.step(next(rows)) for _ in range(5)]
        self.assertEqual(events[-1]["decision"]["signal"], "up")
        self.assertIsNotNone(engine.pending)
        self.assertEqual(engine.state.quantity, 0)

    def test_pending_fill_uses_open_before_reading_new_high_low_or_close(self):
        engine = BacktestEngine(SETTINGS)
        rows = fixture()
        for row in rows[:5]:
            engine.step(row)
        reads = []
        class Watched(Mapping):
            def __getitem__(self, key):
                reads.append(key)
                return rows[5][key]
            def __iter__(self):
                return iter(rows[5])
            def __len__(self):
                return len(rows[5])
        def checked_fill(*args):
            self.assertFalse(set(reads) & {"high_dec", "low_dec", "close_dec"})
            return fill(*args)
        with patch("app.backtest_engine.fill", checked_fill):
            event = engine.step(Watched())
        self.assertEqual(event["fill"]["price"], 8)
        self.assertEqual(event["fill"]["signal_time_utc"], event["fill"]["execution_time_utc"])
        self.assertGreater(event["fill"]["execution_observed_at_utc"], event["fill"]["execution_time_utc"])

    def test_late_bar_availability_never_backdates_pending_execution(self):
        rows = fixture()
        rows[4]["available_at_utc"] = "2026-11-09T14:36:30.000000Z"
        events, _ = run(rows)
        self.assertIsNone(events[5]["fill"])
        self.assertIsNone(events[6]["fill"])
        self.assertEqual(events[6]["decision"]["reason_code"], "pending_order_exists")
        self.assertEqual(events[7]["fill"]["price"], 12)
        self.assertEqual(events[7]["fill"]["execution_time_utc"], "2026-11-09T14:37:00.000000Z")
        self.assertTrue(all(a["decision"]["signal_time_utc"] <= b["decision"]["signal_time_utc"]
            for a, b in zip(events, events[1:])))

    def test_signal_close_cannot_reject_affordable_next_open(self):
        rows = fixture()[:6]
        rows[5].update(open_dec="2", high_dec="9", low_dec="1")
        events, result = run(rows, {**SETTINGS, "initial_cash": "10"})
        self.assertIsNotNone(events[4]["new_order"])
        self.assertEqual(events[5]["fill"]["price"], 2)
        self.assertEqual(result["summary"]["final_cash"], 2)

    def test_unaffordable_next_open_rejects_whole_pending_order_without_mutation(self):
        rows = fixture()[:6]
        rows[5].update(open_dec="1000", high_dec="1000")
        events, result = run(rows)
        self.assertEqual(events[5]["resolved_order"]["status"], "rejected")
        self.assertEqual(events[5]["resolved_order"]["reason_code"], "insufficient_cash")
        self.assertIsNone(events[5]["fill"])
        self.assertEqual(result["summary"]["final_cash"], 1000)
        self.assertEqual(result["summary"]["final_quantity"], 0)
        self.assertEqual(events[5]["decision"]["information"]["position_version"], 0)

    def test_insufficient_history_and_final_signal_do_not_force_a_fill(self):
        events, result = run(fixture()[:2])
        self.assertTrue(all(row["decision"]["signal"] == "warmup" for row in events))
        self.assertTrue(all(row["new_order"] is None for row in events))
        self.assertEqual(result["summary"]["final_equity"], 1000)
        _, result = run(fixture()[:5])
        self.assertEqual(result["summary"]["final_quantity"], 0)
        self.assertIsNotNone(result["unfilled_order"])

    def test_invalid_settings_and_incomplete_or_disordered_candles_fail(self):
        for settings in ({"short_window": 0}, {"short_window": 3, "long_window": 3},
                {"entry_quantity": True}, {"initial_cash": "0"}, {"fee": "1"}):
            with self.subTest(settings=settings), self.assertRaises((ValueError, PaperMathError)):
                BacktestEngine({**SETTINGS, **settings})
        for changes in ({"is_complete": False}, {"candle_index": -1}, {"low_dec": "20"},
                {"available_at_utc": "2026-11-09T14:29:00.000000Z"}, {"volume": -1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                BacktestEngine(SETTINGS).step({**fixture()[0], **changes})
        engine = BacktestEngine(SETTINGS)
        engine.step(fixture()[0])
        with self.assertRaises(ValueError):
            engine.step(fixture()[0])
        with self.assertRaises(ValueError):
            BacktestEngine(SETTINGS).finish()

    def test_numeric_bound_rejects_without_an_invented_fill(self):
        rows = fixture()
        engine = BacktestEngine(SETTINGS)
        for row in rows[:5]:
            engine.step(row)
        invalid = {**rows[5], "open_dec": "1" + "0" * 128}
        with self.assertRaises(PaperMathError):
            engine.step(invalid)
        self.assertEqual(engine.state.quantity, 0)
        self.assertEqual(engine.state.cash, 1000)
        self.assertEqual(engine.position_version, 0)

    def test_shared_cursor_matches_chart_reference_and_forming_exclusion(self):
        cursor = SmaCursor(2, 3)
        rows = fixture()[:7]
        candles = [{"timestamp": row["timestamp_utc"], **{key: int(row[key + "_dec"]) if "." not in row[key + "_dec"]
            else float(row[key + "_dec"]) for key in ("open", "high", "low", "close")}, "volume": row["volume"]} for row in rows]
        metadata = [{"timestamp": row["timestamp_utc"], "coverage": "partial", "observed_minutes": 1,
            "expected_minutes": 2, "is_complete": index != 5} for index, row in enumerate(rows)]
        result = calculate_sma(candles, metadata, short_window=2, long_window=3)
        for row, details, actual in zip(rows, metadata, result["rows"], strict=True):
            expected = cursor.advance(Fraction(row["close_dec"]), is_complete=details["is_complete"])
            for key in ("short", "long"):
                exact = actual[key + "_exact"]
                value = None if exact is None else Fraction(int(exact["numerator"]), int(exact["denominator"]))
                self.assertEqual(value, expected[key])
            self.assertEqual(actual["crossover"], expected["crossover"])
            self.assertEqual(actual["side"], expected["side"])


if __name__ == "__main__":
    unittest.main()
