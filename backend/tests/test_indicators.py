import copy
import hashlib
import json
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction

from app.indicators import IndicatorValidationError, calculate_sma, candle_fingerprint


START = datetime(2026, 11, 9, 14, 30, tzinfo=UTC)
REFERENCE = [13, 10, 7, 13, 19, 7, 1]


def snapshot(values, *, offsets=None, forming=()):
    candles, metadata = [], []
    for index, close in enumerate(values):
        minute = index if offsets is None else offsets[index]
        timestamp = (START + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")
        candles.append({
            "timestamp": timestamp, "open": close, "high": close, "low": close, "close": close, "volume": None,
        })
        metadata.append({
            "timestamp": timestamp, "coverage": "full", "observed_minutes": 1,
            "expected_minutes": 1, "is_complete": index not in forming,
        })
    return candles, metadata


def independent_oracle(candles, metadata, short_window, long_window):
    """Naively rebuild every completed prefix using separate exact arithmetic."""
    result = []
    sign = 0
    for index, details in enumerate(metadata):
        completed = [
            Fraction(Decimal(str(candles[position]["close"])))
            for position in range(index + 1) if metadata[position]["is_complete"]
        ]
        short = long = None
        signal = "none"
        if details["is_complete"]:
            if len(completed) >= short_window:
                short = sum(completed[len(completed) - short_window:]) / short_window
            if len(completed) >= long_window:
                long = sum(completed[len(completed) - long_window:]) / long_window
                comparison = (short > long) - (short < long)
                if comparison:
                    if sign and comparison != sign:
                        signal = {1: "upward", -1: "downward"}[comparison]
                    sign = comparison
        result.append((short, long, {0: "unset", 1: "above", -1: "below"}[sign], signal))
    return result


def rational(evidence):
    return None if evidence is None else Fraction(int(evidence["numerator"]), int(evidence["denominator"]))


class IndicatorTests(unittest.TestCase):
    def reference(self):
        return snapshot(REFERENCE)

    def test_all_instructor_rows_and_exactly_two_crossovers(self):
        result = calculate_sma(*self.reference(), short_window=2, long_window=3)
        self.assertEqual([
            (row["short_sma"], row["long_sma"], row["side"], row["crossover"]) for row in result["rows"]
        ], [
            (None, None, "unset", "none"), (11.5, None, "unset", "none"),
            (8.5, 10, "below", "none"), (10, 10, "below", "none"),
            (16, 13, "above", "upward"), (13, 13, "above", "none"), (4, 9, "below", "downward"),
        ])
        self.assertEqual([
            row["timestamp"] for row in result["rows"] if row["crossover"] != "none"
        ], ["2026-11-09T14:34:00Z", "2026-11-09T14:36:00Z"])

    def test_each_incremental_prefix_equals_every_batch_row_including_evidence(self):
        candles, metadata = self.reference()
        batch = calculate_sma(candles, metadata, short_window=2, long_window=3)
        for count in range(1, len(candles) + 1):
            with self.subTest(count=count):
                incremental = calculate_sma(candles[:count], metadata[:count], short_window=2, long_window=3)
                self.assertEqual(incremental["rows"], batch["rows"][:count])

    def test_independent_exact_oracle_matches_values_before_display_conversion(self):
        for values, windows, forming in ((REFERENCE, (2, 3), ()),
                                          ([2, 2, 2, 3, 3, 3, 2], (1, 2), ()),
                                          ([Decimal("0.1"), Decimal("0.2"), Decimal("0.3"), Decimal("0.05")], (2, 3), ()),
                                          ([1, 200, 2, 3, 4], (1, 2), (1,))):
            with self.subTest(values=values):
                candles, metadata = snapshot(values, forming=forming)
                actual = calculate_sma(candles, metadata, short_window=windows[0], long_window=windows[1])
                self.assertEqual([
                    (rational(row["short_exact"]), rational(row["long_exact"]), row["side"], row["crossover"])
                    for row in actual["rows"]
                ], independent_oracle(candles, metadata, *windows))

    def test_initial_equalities_establish_no_side_and_first_side_has_no_signal(self):
        rows = calculate_sma(*snapshot([2, 2, 2, 3, 3, 3, 2]), short_window=1, long_window=2)["rows"]
        self.assertEqual([row["side"] for row in rows], ["unset", "unset", "unset", "above", "above", "above", "below"])
        self.assertEqual([row["crossover"] for row in rows], ["none"] * 6 + ["downward"])

    def test_decimal_precision_decides_crossover_before_float_rounding(self):
        closes = [Decimal("1"), Decimal("1"), Decimal("0.9999999999999999999999999999"),
                  Decimal("1.0000000000000000000000000001")]
        rows = calculate_sma(*snapshot(closes), short_window=1, long_window=2)["rows"]
        self.assertEqual(rows[2]["side"], "below")
        self.assertEqual((rows[3]["short_sma"], rows[3]["long_sma"]), (1.0, 1.0))
        self.assertGreater(rational(rows[3]["short_exact"]), rational(rows[3]["long_exact"]))
        self.assertEqual((rows[3]["side"], rows[3]["crossover"]), ("above", "upward"))

    def test_forming_eighth_has_no_confirmed_values_or_marker_or_prior_changes(self):
        base = calculate_sma(*self.reference(), short_window=2, long_window=3)
        extended = calculate_sma(*snapshot([*REFERENCE, 1e100], forming=(7,)), short_window=2, long_window=3)
        self.assertEqual(extended["rows"][:7], base["rows"])
        self.assertEqual(extended["completed_count"], 7)
        last = extended["rows"][-1]
        self.assertEqual((last["short_sma"], last["long_sma"], last["short_exact"], last["long_exact"]), (None,) * 4)
        self.assertEqual((last["side"], last["crossover"]), ("below", "none"))

    def test_forming_middle_candle_is_excluded_from_later_completed_windows(self):
        rows = calculate_sma(*snapshot([13, 10, 999, 7], forming=(2,)), short_window=2, long_window=3)["rows"]
        self.assertEqual((rows[-1]["short_sma"], rows[-1]["long_sma"], rows[-1]["completed_count"]), (8.5, 10, 3))

    def test_partial_completed_rows_count_and_gaps_are_not_synthesized(self):
        candles, metadata = snapshot([13, 10, 7], offsets=[0, 3, 9])
        metadata[1].update(coverage="partial", observed_minutes=1, expected_minutes=5)
        rows = calculate_sma(candles, metadata, short_window=2, long_window=3)["rows"]
        self.assertEqual([row["timestamp"] for row in rows], [candle["timestamp"] for candle in candles])
        self.assertEqual(rows[1]["coverage"], "partial")
        self.assertEqual((rows[-1]["short_sma"], rows[-1]["long_sma"]), (8.5, 10))

    def test_invalid_windows_and_booleans_are_rejected(self):
        for windows in ((True, 3), (2, False), (0, 3), (-1, 3), (1.5, 3), ("2", 3),
                        (2, Decimal("3")), (2, 501), (501, 502), (3, 3), (4, 3), (None, 3)):
            with self.subTest(windows=windows), self.assertRaises(IndicatorValidationError):
                calculate_sma(*self.reference(), short_window=windows[0], long_window=windows[1])
        self.assertEqual(calculate_sma(*snapshot([1, 2]), short_window=1, long_window=500)["long_window"], 500)

    def test_defaults_empty_and_known_zero(self):
        result = calculate_sma([], [])
        self.assertEqual((result["short_window"], result["long_window"], result["completed_count"], result["rows"]), (5, 20, 0, []))
        result = calculate_sma(*snapshot([0, 0]), short_window=1, long_window=2)
        self.assertEqual((result["rows"][-1]["short_sma"], result["rows"][-1]["long_sma"]), (0, 0))
        self.assertEqual(result["rows"][-1]["side"], "unset")

    def test_input_snapshot_is_validated_without_mutating_it(self):
        original = self.reference()
        before = copy.deepcopy(original)
        calculate_sma(*original, short_window=2, long_window=3)
        self.assertEqual(original, before)
        invalid = []
        candles, metadata = self.reference()
        invalid.append((candles, metadata[:-1]))
        invalid.append(([candles[0], candles[0]], [metadata[0], metadata[0]]))
        invalid.append((candles[::-1], metadata[::-1]))
        for close in (True, "13", float("nan"), float("inf"), Decimal("NaN"), Decimal("Infinity")):
            invalid.append(([{**candles[0], "close": close}], [metadata[0]]))
        for changes in ({"timestamp": candles[1]["timestamp"]}, {"is_complete": 1},
                        {"coverage": "unknown"}, {"observed_minutes": True}, {"observed_minutes": 0},
                        {"expected_minutes": 0}, {"observed_minutes": 2}, {"coverage": "partial"}):
            invalid.append(([candles[0]], [{**metadata[0], **changes}]))
        for timestamp in ("invalid", "2026-11-09T14:30:01Z", "2026-11-09T14:30:00", "2026-11-09T09:30:00-05:00"):
            invalid.append(([{**candles[0], "timestamp": timestamp}], [{**metadata[0], "timestamp": timestamp}]))
        for pair in invalid:
            with self.subTest(pair=pair), self.assertRaises(IndicatorValidationError):
                calculate_sma(*pair, short_window=2, long_window=3)

    def test_canonical_fingerprint_is_stable_and_settings_context_are_distinct(self):
        candles, metadata = self.reference()
        normalized = [{**row, **{key: Decimal(str(row[key]) + ".00") for key in ("open", "high", "low", "close")}}
                      for row in candles]
        for row in normalized:
            row["timestamp"] = row["timestamp"].replace("Z", "+00:00")
        self.assertEqual(candle_fingerprint(candles, metadata), candle_fingerprint(normalized, metadata))
        baseline = calculate_sma(candles, metadata, short_window=2, long_window=3, context={"mode": "replay", "position": 7})
        repeated = calculate_sma(candles, metadata, short_window=2, long_window=3, context={"position": 7, "mode": "replay"})
        self.assertEqual(baseline, repeated)
        changed = calculate_sma(candles, metadata, short_window=1, long_window=3, context={"mode": "replay", "position": 7})
        self.assertEqual(baseline["candle_fingerprint"], changed["candle_fingerprint"])
        self.assertNotEqual(baseline["input_fingerprint"], changed["input_fingerprint"])
        different_context = calculate_sma(candles, metadata, short_window=2, long_window=3, context={"mode": "replay", "position": 8})
        self.assertEqual(baseline["input_fingerprint"], different_context["input_fingerprint"])
        self.assertNotEqual(baseline["context_fingerprint"], different_context["context_fingerprint"])
        self.assertEqual(len(baseline["input_fingerprint"]), 64)

    def test_canonical_hash_has_the_documented_browser_compatible_shape(self):
        candles, metadata = snapshot([Decimal("1.2300"), Decimal("-0.0")])
        normalized = [{**row, **{key: text for key in ("open", "high", "low", "close")}}
                      for row, text in zip(candles, ("1.23", "0"), strict=True)]
        expected = hashlib.sha256(json.dumps(
            {"candles": normalized, "metadata": metadata}, sort_keys=True,
            separators=(",", ":"), ensure_ascii=False,
        ).encode()).hexdigest()
        self.assertEqual(candle_fingerprint(candles, metadata), expected)

    def test_late_revised_input_changes_only_results_at_its_revealed_step(self):
        original_candles, metadata = self.reference()
        initial = calculate_sma(original_candles[:4], metadata[:4], short_window=2, long_window=3)
        revised = copy.deepcopy(original_candles[:4])
        revised[3].update(open=7, high=7, low=7, close=7)
        correction = calculate_sma(revised, metadata[:4], short_window=2, long_window=3)
        prior_again = calculate_sma(original_candles[:4], metadata[:4], short_window=2, long_window=3)
        self.assertEqual(initial, prior_again)
        self.assertEqual(initial["rows"][:3], correction["rows"][:3])
        self.assertNotEqual(initial["input_fingerprint"], correction["input_fingerprint"])
        self.assertEqual((initial["rows"][3]["short_sma"], correction["rows"][3]["short_sma"]), (10, 7))


if __name__ == "__main__":
    unittest.main()
