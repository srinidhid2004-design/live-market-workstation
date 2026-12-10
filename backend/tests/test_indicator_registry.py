import copy
import hashlib
import json
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from unittest.mock import patch

from app.indicator_registry import calculate_indicator, calculate_sma_pair, indicator_types, validate_settings
from app.indicators import IndicatorValidationError, calculate_sma


START = datetime(2026, 11, 9, 14, 30, tzinfo=UTC)
CONTEXT = {
    "source": "constructed_test", "data_mode": "constructed", "symbol": "AAPL", "interval": "1m",
    "as_of": "2026-11-09T14:40:00Z", "generation": 1, "replay": None,
}


def snapshot(pairs=((12, 9), (15, 10), (13, 11)), *, forming=(), offsets=None):
    candles, metadata = [], []
    for index, (high, low) in enumerate(pairs):
        timestamp = (START + timedelta(minutes=index if offsets is None else offsets[index])).isoformat().replace("+00:00", "Z")
        candles.append({
            "timestamp": timestamp, "open": low, "high": high, "low": low, "close": high, "volume": None,
        })
        metadata.append({
            "timestamp": timestamp, "coverage": "full", "is_complete": index not in forming,
            "observed_minutes": 1, "expected_minutes": 1,
        })
    return candles, metadata


def rational(value):
    return None if value is None else Fraction(int(value["numerator"]), int(value["denominator"]))


def independent_oracle(kind, window, candles, metadata):
    """Calculate each output from its independently rebuilt completed prefix."""
    values = []
    for current, details in enumerate(metadata):
        eligible = [position for position in range(current + 1) if metadata[position]["is_complete"]]
        value = None
        if details["is_complete"] and len(eligible) >= window:
            positions = eligible[len(eligible) - window:]
            if kind == "sma":
                value = sum(Fraction(Decimal(str(candles[position]["close"]))) for position in positions) / window
            else:
                highest = max(Decimal(str(candles[position]["high"])) for position in positions)
                lowest = min(Decimal(str(candles[position]["low"])) for position in positions)
                value = Fraction(highest) - Fraction(lowest)
        values.append(value)
    return values


class IndicatorRegistryTests(unittest.TestCase):
    def calculate(self, kind="rolling_range", window=2, data=None, context=None):
        candles, metadata = data or snapshot()
        return calculate_indicator(kind, {"window": window}, candles, metadata, context=context or CONTEXT)

    def test_discovery_describes_both_types_and_fresh_metadata(self):
        types = indicator_types()
        self.assertEqual([item["type"] for item in types], ["sma", "rolling_range"])
        for item in types:
            self.assertEqual((item["units"], item["type_version"], item["settings_version"], item["calculation_version"]), ("price", 1, 1, 1))
            self.assertIs(item["completed_only"], True)
            self.assertEqual(item["settings"], {"window": {"type": "integer", "minimum": 1, "maximum": 500, "default": 5}})
        types[0]["settings"]["window"]["maximum"] = 1
        self.assertEqual(indicator_types()[0]["settings"]["window"]["maximum"], 500)

    def test_every_required_rolling_range_value_and_warmup(self):
        for window, expected in ((1, [3, 5, 2]), (2, [None, 6, 5]), (3, [None, None, 6])):
            with self.subTest(window=window):
                result = self.calculate(window=window)
                self.assertEqual([row["value"] for row in result["rows"]], expected)
                self.assertEqual([rational(row["exact"]) for row in result["rows"]], expected)
                self.assertEqual((result["required_count"], result["completed_count"]), (window, 3))

    def test_every_prefix_exactly_matches_batch_rows_and_independent_oracle(self):
        candles, metadata = snapshot([
            (Decimal("1.000000000000000000000000001"), Decimal("0.1")),
            (Decimal("1.2"), Decimal("0.2")), (Decimal("1.1"), Decimal("0.3")),
            (Decimal("1000"), Decimal("0")), (Decimal("1.3"), Decimal("0.4")),
        ], forming=(3,))
        for kind in ("sma", "rolling_range"):
            for window in (1, 2, 3):
                with self.subTest(kind=kind, window=window):
                    batch = self.calculate(kind, window, (candles, metadata))
                    self.assertEqual([rational(row["exact"]) for row in batch["rows"]], independent_oracle(kind, window, candles, metadata))
                    for count in range(1, len(candles) + 1):
                        prefix = self.calculate(kind, window, (candles[:count], metadata[:count]))
                        self.assertEqual(prefix["rows"], batch["rows"][:count])

    def test_single_sma_reuses_exact_verified_pair_including_window_boundaries(self):
        candles, metadata = snapshot([(value, value) for value in (13, 10, 7, 13, 19, 7, 1)])
        pair = calculate_sma(candles, metadata, short_window=2, long_window=3)
        for window, field in ((2, "short_exact"), (3, "long_exact")):
            scalar = self.calculate("sma", window, (candles, metadata))
            self.assertEqual([row["exact"] for row in scalar["rows"]], [row[field] for row in pair["rows"]])
        self.assertEqual([row["value"] for row in self.calculate("sma", 1, (candles, metadata))["rows"]], [13, 10, 7, 13, 19, 7, 1])
        self.assertTrue(all(row["value"] is None for row in self.calculate("sma", 500, (candles, metadata))["rows"]))
        with patch("app.indicator_registry.calculate_sma", wraps=calculate_sma) as shared:
            self.calculate("sma", 3, (candles, metadata))
        shared.assert_called_once()

    def test_pair_adapter_preserves_defaults_equalities_crossovers_and_evidence(self):
        candles, metadata = snapshot([(value, value) for value in (13, 10, 7, 13, 19, 7, 1)])
        for settings in ({}, {"short_window": 2, "long_window": 3}):
            with self.subTest(settings=settings):
                self.assertEqual(
                    calculate_sma_pair(candles, metadata, context=CONTEXT, **settings),
                    calculate_sma(candles, metadata, context=CONTEXT, **settings),
                )
        pair = calculate_sma_pair(candles, metadata, short_window=2, long_window=3)
        self.assertEqual([row["side"] for row in pair["rows"]], ["unset", "unset", "below", "below", "above", "above", "below"])
        self.assertEqual([row["crossover"] for row in pair["rows"]], ["none"] * 4 + ["upward", "none", "downward"])

    def test_forming_rows_have_no_value_and_partial_completed_gaps_count(self):
        candles, metadata = snapshot([(12, 9), (1000, 0), (15, 10), (13, 11)], forming=(1,), offsets=[0, 2, 4, 9])
        metadata[2].update(coverage="partial", expected_minutes=5)
        result = self.calculate(data=(candles, metadata))
        self.assertEqual([row["value"] for row in result["rows"]], [None, None, 6, 5])
        self.assertEqual([row["completed_count"] for row in result["rows"]], [1, 1, 2, 3])
        self.assertEqual(result["rows"][2]["coverage"], "partial")
        self.assertEqual([row["timestamp"] for row in result["rows"]], [row["timestamp"] for row in candles])

    def test_exact_decimal_range_precedes_display_and_known_zero_is_preserved(self):
        result = self.calculate(window=1, data=snapshot([
            (Decimal("1.0000000000000000000000000001"), Decimal("1")), (2, 2),
        ]))
        self.assertEqual(rational(result["rows"][0]["exact"]), Fraction(1, 10**28))
        self.assertEqual(result["rows"][1]["value"], 0)
        self.assertEqual(result["rows"][1]["exact"], {"numerator": "0", "denominator": "1"})

    def test_type_and_settings_validation_rejects_extra_fields_and_nonintegers(self):
        for kind in ("unknown", "", True, None, ["sma"]):
            with self.subTest(kind=kind), self.assertRaises(IndicatorValidationError):
                validate_settings(kind, {"window": 2})
        for settings in ({}, {"window": 2, "other": 1}, {"window": True}, {"window": False},
                         {"window": 0}, {"window": -1}, {"window": 501}, {"window": 2.0},
                         {"window": 1.5}, {"window": float("nan")}, {"window": float("inf")},
                         {"window": "2"}, {"window": Decimal("2")}, [], None):
            with self.subTest(settings=settings), self.assertRaises(IndicatorValidationError):
                validate_settings("rolling_range", settings)

    def test_explicit_context_is_validated_and_inputs_are_not_mutated(self):
        data = snapshot()
        before = copy.deepcopy((data, CONTEXT))
        result = self.calculate(data=data)
        self.assertEqual((data, CONTEXT), before)
        result["context"]["generation"] = 5
        self.assertEqual(CONTEXT["generation"], 1)
        for field, value in (("source", ""), ("source", "bad\nsource"), ("data_mode", []),
                             ("symbol", "MSFT"), ("interval", "10m"), ("interval", []),
                             ("as_of", "2026-11-09T09:40:00-05:00"), ("as_of", "invalid")):
            with self.subTest(field=field, value=value), self.assertRaises(IndicatorValidationError):
                self.calculate(context={**CONTEXT, field: value})

    def test_canonical_input_and_context_fingerprints_match_published_shape(self):
        result = self.calculate()
        identity = {
            "candle_fingerprint": result["candle_fingerprint"], "type": "rolling_range", "type_version": 1,
            "settings_version": 1, "calculation_version": 1, "settings": {"window": 2},
        }
        canonical = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        self.assertEqual(result["input_fingerprint"], canonical(identity))
        self.assertEqual(result["context_fingerprint"], canonical(CONTEXT))
        changed_window = self.calculate(window=3)
        self.assertEqual(result["candle_fingerprint"], changed_window["candle_fingerprint"])
        self.assertNotEqual(result["input_fingerprint"], changed_window["input_fingerprint"])
        moved_context = self.calculate(context={**CONTEXT, "generation": 2})
        self.assertEqual(result["input_fingerprint"], moved_context["input_fingerprint"])
        self.assertNotEqual(result["context_fingerprint"], moved_context["context_fingerprint"])

    def test_revised_high_changes_only_the_snapshot_in_which_it_is_revealed(self):
        candles, metadata = snapshot()
        before = self.calculate(data=(candles, metadata))
        correction = copy.deepcopy(candles)
        correction[2]["high"] = 20
        after = self.calculate(data=(correction, metadata))
        self.assertEqual(before["rows"][:2], after["rows"][:2])
        self.assertEqual((before["rows"][2]["value"], after["rows"][2]["value"]), (5, 10))
        self.assertNotEqual(before["input_fingerprint"], after["input_fingerprint"])
        self.assertEqual(before, self.calculate(data=(candles, metadata)))

    def test_invalid_snapshots_and_nonfinite_outputs_fail_safely(self):
        candles, metadata = snapshot()
        invalid = [
            (candles, metadata[:-1]), ([candles[0], candles[0]], [metadata[0], metadata[0]]),
            (candles[::-1], metadata[::-1]), ([{**candles[0], "high": 8}], [metadata[0]]),
            ([{**candles[0], "high": float("inf")}], [metadata[0]]),
            ([{**candles[0], "high": 1.7e308, "low": -1.7e308}], [metadata[0]]),
        ]
        for pair in invalid:
            with self.subTest(pair=pair), self.assertRaises(IndicatorValidationError):
                self.calculate(window=1, data=pair)


if __name__ == "__main__":
    unittest.main()
