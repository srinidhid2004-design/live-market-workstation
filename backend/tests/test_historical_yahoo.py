"""Offline adapter checks: injected frames only, never a provider constructor."""

import copy
import json
import unittest
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from unittest.mock import Mock, patch
from uuid import uuid4

import pandas as pd

from app.historical_yahoo import (HistoricalSnapshot, HistoricalUnavailable,
    HistoricalValidation, QuoteEvidence, REQUEST_PARAMETERS, fetch_snapshot,
    normalize_history)
from app.timeframes import session_calendar


def frame(dates=("2025-03-07", "2025-03-10", "2025-11-28")):
    return pd.DataFrame({"Open": ["100"] * len(dates), "High": ["110"] * len(dates),
        "Low": ["90"] * len(dates), "Close": ["105"] * len(dates),
        "Volume": [None, 0, 12][:len(dates)], "Dividends": [0] * len(dates),
        "Stock Splits": [0] * len(dates)},
        index=pd.DatetimeIndex(dates, tz="America/New_York"), dtype=object)


class HistoricalYahooTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("External calls prohibited")))
        self.request_id = str(uuid4())
        self.retrieved = datetime(2026, 1, 2, tzinfo=UTC)

    def normalize(self, value=None, **kwargs):
        return normalize_history(frame() if value is None else value,
            request_id=self.request_id, retrieved_at=self.retrieved, injected=True, **kwargs)

    def test_exact_request_calls_owned_provider_once_and_explicitly_unadjusted(self):
        provider = Mock(return_value=frame())
        snapshot = fetch_snapshot(history=provider, request_id=self.request_id,
            clock=lambda: self.retrieved, injected=True)
        provider.assert_called_once_with(**REQUEST_PARAMETERS)
        metadata = snapshot.payload["metadata"]
        self.assertFalse(metadata["request_parameters"]["auto_adjust"])
        self.assertFalse(metadata["request_parameters"]["back_adjust"])
        self.assertFalse(metadata["request_parameters"]["repair"])
        self.assertTrue(metadata["actions_requested"])
        self.assertEqual(metadata["checkpoint_retries"], 0)
        self.assertEqual(metadata["top_level_deadline_seconds"], 30)

    def test_provider_failure_is_fixed_safe_and_never_retried(self):
        provider = Mock(side_effect=RuntimeError("Sensitive transport text"))
        with self.assertRaisesRegex(HistoricalUnavailable, "^historical_retrieval_failed$"):
            fetch_snapshot(history=provider, request_id=self.request_id)
        self.assertEqual(provider.call_count, 1)

    def test_daily_timezone_dst_and_early_close_use_existing_calendar(self):
        snapshot = self.normalize()
        payload, candles = snapshot.payload, snapshot.payload["candles"]
        self.assertEqual(payload["source_timezone"], "America/New_York")
        self.assertEqual(payload["normalized_timezone"], "UTC")
        self.assertEqual(candles[0]["timestamp_utc"], "2025-03-07T14:30:00.000000Z")
        self.assertEqual(candles[1]["timestamp_utc"], "2025-03-10T13:30:00.000000Z")
        self.assertEqual(candles[2]["end_time_utc"], "2025-11-28T18:00:00.000000Z")
        self.assertEqual(candles[2]["available_at_utc"], candles[2]["end_time_utc"])
        self.assertTrue(all(candle["is_complete"] for candle in candles))
        self.assertEqual(payload["metadata"]["calendar_requested"], "XNAS")
        self.assertEqual(payload["metadata"]["calendar_resolved"], "XNYS")

    def test_requested_and_actual_ranges_remain_separate_and_gaps_are_not_filled(self):
        payload = self.normalize().payload
        self.assertEqual(payload["metadata"]["request_parameters"]["start"], "2025-01-01")
        self.assertEqual(payload["metadata"]["request_parameters"]["end"], "2026-01-01")
        self.assertTrue(payload["requested_start_utc"].startswith("2025-01-01"))
        self.assertTrue(payload["requested_end_utc"].startswith("2026-01-01"))
        self.assertEqual(len(payload["candles"]), 3)
        self.assertEqual(payload["metadata"]["observed_sessions"], 3)
        self.assertIn("2025-01-02", payload["metadata"]["missing_sessions"])
        self.assertNotIn("2025-01-01", payload["metadata"]["missing_sessions"])
        self.assertEqual(payload["metadata"]["expected_sessions"],
            len(session_calendar().sessions_in_range("2025-01-01", "2025-12-31")))
        self.assertIn("no synthetic", payload["metadata"]["missing_bar_policy"])

    def test_unknown_zero_and_known_volume_remain_distinct(self):
        self.assertEqual([c["volume"] for c in self.normalize().payload["candles"]], [None, 0, 12])
        conservative = normalize_history(frame(), request_id=self.request_id, retrieved_at=self.retrieved)
        self.assertEqual([c["volume"] for c in conservative.payload["candles"]], [None, None, 12])

    def test_actions_are_retained_without_adjusting_prices_or_holdings(self):
        value = frame()
        value.loc[value.index[1], "Dividends"] = "0.25"
        value.loc[value.index[2], "Stock Splits"] = "4"
        payload = self.normalize(value).payload
        self.assertEqual(payload["adjustment"], "unadjusted")
        self.assertEqual(payload["metadata"]["corporate_actions"], [
            {"session_date": "2025-03-10", "dividend": "0.25"},
            {"session_date": "2025-11-28", "split": "4"}])
        self.assertEqual(payload["candles"][2]["close"], "105")
        self.assertIn("No dividend", payload["metadata"]["corporate_action_policy"])
        self.assertTrue(payload["metadata"]["static_snapshot"])

    def test_missing_action_columns_are_explicit(self):
        payload = self.normalize(frame().drop(columns=["Dividends", "Stock Splits"])).payload
        self.assertEqual(payload["metadata"]["actions_columns_present"], [])
        self.assertEqual(payload["metadata"]["corporate_actions"], [])

    def test_empty_invalid_timezone_and_dates_are_rejected(self):
        values = [frame().iloc[:0], frame().tz_localize(None), frame().tz_convert("UTC"),
            frame(("2025-01-01",)), frame(("2024-12-31",)), frame(("2026-01-02",))]
        nonmidnight = frame(); nonmidnight.index += pd.Timedelta(hours=1); values.append(nonmidnight)
        for value in values:
            with self.subTest(index=list(value.index)), self.assertRaises(HistoricalValidation):
                self.normalize(value)

    def test_duplicate_and_unordered_returned_rows_are_rejected(self):
        for value in (pd.concat([frame().iloc[:1], frame()]), frame().iloc[::-1]):
            with self.subTest(index=list(value.index)), self.assertRaises(HistoricalValidation):
                self.normalize(value)

    def test_invalid_prices_ohlc_and_volume_are_rejected(self):
        for key, invalid in (("Open", 0), ("Close", -1), ("Open", True), ("Low", "NaN"),
                ("High", "Infinity"), ("Low", "106"), ("High", "99"),
                ("Volume", -1), ("Volume", True), ("Volume", 1.5),
                ("Volume", 10 ** 1000), ("Volume", float("inf"))):
            value = frame(); value.loc[value.index[0], key] = invalid
            with self.subTest(key=key, invalid=invalid), self.assertRaises(HistoricalValidation):
                self.normalize(value)

    def test_retrieval_time_cannot_precede_a_completed_bar(self):
        with self.assertRaisesRegex(HistoricalValidation, "incomplete_candle"):
            normalize_history(frame(), request_id=self.request_id,
                retrieved_at=datetime(2025, 3, 8, tzinfo=UTC), injected=True)
        with self.assertRaises(HistoricalValidation):
            normalize_history(frame(), request_id=self.request_id, retrieved_at=datetime(2026, 1, 2))

    def test_snapshot_is_immutable_and_returns_owned_copies(self):
        snapshot = self.normalize()
        first = snapshot.payload; first["candles"][0]["close"] = "999"
        self.assertEqual(snapshot.payload["candles"][0]["close"], "105")
        with self.assertRaises(FrozenInstanceError):
            snapshot.request_id = str(uuid4())
        with self.assertRaises(HistoricalValidation):
            HistoricalSnapshot("bad", {}, snapshot.retrieved_at_utc)

    def test_preconversion_evidence_preserves_unknown_and_known_zero(self):
        value = frame(); value["Volume"] = [0, 0, 12]
        evidence = QuoteEvidence()
        stamps = [int(pd.Timestamp(date, tz="America/New_York").timestamp())
            for date in ("2025-03-07", "2025-03-10", "2025-11-28")]
        raw = {"timestamp": stamps, "indicators": {"quote": [{"volume": [None, 0, 12]}]},
            "discarded": "Not retained"}
        evidence.observe(raw)
        raw["indicators"]["quote"][0]["volume"][0] = 999
        snapshot = normalize_history(value, request_id=self.request_id, retrieved_at=self.retrieved,
            quote_evidence=evidence)
        self.assertEqual([c["volume"] for c in snapshot.payload["candles"]], [None, 0, 12])
        self.assertNotIn("discarded", repr(evidence.__dict__))
        self.assertEqual(snapshot.payload["metadata"]["provider_timestamps_utc"][0], "2025-03-07T05:00:00.000000Z")

    def test_original_quote_duplicates_order_and_negative_volume_are_rejected(self):
        stamp = int(datetime(2025, 3, 7, 15, tzinfo=UTC).timestamp())
        for stamps, volumes in (([stamp, stamp], [1, 2]), ([stamp + 1, stamp], [1, 2]),
                ([stamp], [-1]), ([stamp], [])):
            with self.subTest(stamps=stamps), self.assertRaises(HistoricalValidation):
                QuoteEvidence().observe({"timestamp": stamps, "indicators": {"quote": [{"volume": volumes}]}})

    def test_snapshot_metadata_bounds_and_safe_request_counts(self):
        dates = [stamp.date().isoformat() for stamp in session_calendar().sessions_in_range("2025-01-01", "2025-12-31")]
        value = pd.DataFrame({name: [number] * len(dates) for name, number in
            (("Open", "100"), ("High", "110"), ("Low", "90"), ("Close", "105"), ("Volume", 0))},
            index=pd.DatetimeIndex(dates, tz="America/New_York"))
        payload = self.normalize(value, request_outcomes={"attempted": 3, "succeeded": 2, "failed": 1}).payload
        self.assertLess(len(json.dumps(payload["metadata"]).encode("ascii")), 16_384)
        self.assertEqual(payload["metadata"]["observable_requests"]["attempted"], 3)
        for invalid in ({"url": "unsafe"}, {"attempted": -1}, {"attempted": True}, {"attempted": 0, "succeeded": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(HistoricalValidation):
                self.normalize(request_outcomes=copy.deepcopy(invalid))


if __name__ == "__main__":
    unittest.main()
