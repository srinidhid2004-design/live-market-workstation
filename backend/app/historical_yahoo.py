"""Bounded, injectable normalization for one unadjusted AAPL daily snapshot.

This module opens no provider session, database, or network connection. A caller
owns the single retrieval operation and its 30-second process deadline. Tests
inject a frame. The existing immutable dataset service owns canonical hashes.
"""

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from numbers import Integral, Real
from types import MappingProxyType
from uuid import UUID
from zoneinfo import ZoneInfo

import pandas as pd

from .paper_math import PaperMathError, decimal_text, parse_decimal
from .timeframes import session_calendar


SYMBOL = "AAPL"
START = "2025-01-01"
END = "2026-01-01"
SOURCE_TIMEZONE = "America/New_York"
MAX_ROWS = 10_000
MAX_VOLUME = 9_223_372_036_854_775_807
REQUEST_PARAMETERS = MappingProxyType({
    "start": START, "end": END, "interval": "1d", "prepost": False,
    "actions": True, "auto_adjust": False, "back_adjust": False,
    "repair": False, "keepna": True, "rounding": False, "timeout": 10,
})


class HistoricalValidation(ValueError):
    """A fixed public code, never a provider exception or payload."""

    def __init__(self, code="invalid_historical_snapshot"):
        self.code = code
        super().__init__(code)


class HistoricalUnavailable(RuntimeError):
    def __init__(self, code="historical_retrieval_failed"):
        self.code = code
        super().__init__(code)


def _utc(value):
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise HistoricalValidation("invalid_retrieval_time")
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _request_id(value):
    if type(value) is not str:
        raise HistoricalValidation("invalid_request_id")
    try:
        if str(UUID(value)) != value:
            raise ValueError
    except ValueError:
        raise HistoricalValidation("invalid_request_id") from None
    return value


@dataclass(frozen=True, init=False)
class HistoricalSnapshot:
    """Deep-owned immutable envelope; each payload read is an independent copy."""

    request_id: str
    retrieved_at_utc: str
    _payload_json: str

    def __init__(self, request_id, payload, retrieved_at_utc):
        request_id = _request_id(request_id)
        try:
            stamp = datetime.fromisoformat(retrieved_at_utc)
            if _utc(stamp) != retrieved_at_utc:
                raise ValueError
            encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                ensure_ascii=True, allow_nan=False)
        except (ValueError, TypeError, OverflowError):
            raise HistoricalValidation() from None
        object.__setattr__(self, "request_id", request_id)
        object.__setattr__(self, "retrieved_at_utc", retrieved_at_utc)
        object.__setattr__(self, "_payload_json", encoded)

    @property
    def payload(self):
        return json.loads(self._payload_json)


def _decimal(value, *, positive=False):
    if isinstance(value, (bool, type(pd.NA))) or not isinstance(value, (str, Real)):
        raise HistoricalValidation("invalid_price")
    try:
        exact = parse_decimal(str(value))
        if positive and exact <= 0:
            raise PaperMathError("invalid_price")
        return decimal_text(exact)
    except PaperMathError:
        raise HistoricalValidation("invalid_price") from None


def _volume(value):
    if value is None or value is pd.NA:
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        raise HistoricalValidation("invalid_volume")
    if isinstance(value, Integral):
        if not 0 <= value <= MAX_VOLUME:
            raise HistoricalValidation("invalid_volume")
        return int(value)
    if math.isnan(value):
        return None
    if not math.isfinite(value) or value < 0 or value > MAX_VOLUME or int(value) != value:
        raise HistoricalValidation("invalid_volume")
    return int(value)


class QuoteEvidence:
    """Ephemeral facts captured before yfinance sorts/deduplicates/zero-fills.

    A worker may wrap yfinance.utils.parse_quotes with observe(argument), then
    call the original parser. Only timestamp/volume facts survive this method;
    no raw provider mapping, prices, response, cookie, or crumb is retained.
    """

    def __init__(self):
        self._sessions = {}

    def observe(self, data):
        try:
            stamps = data["timestamp"]
            volumes = data["indicators"]["quote"][0]["volume"]
            if (type(stamps) is not list or type(volumes) is not list
                    or not 1 <= len(stamps) <= MAX_ROWS or len(stamps) != len(volumes)):
                raise HistoricalValidation("invalid_provider_evidence")
            rows, previous = {}, None
            for stamp, raw_volume in zip(stamps, volumes, strict=True):
                if isinstance(stamp, bool) or not isinstance(stamp, Integral):
                    raise HistoricalValidation("invalid_provider_time")
                if previous is not None and stamp <= previous:
                    raise HistoricalValidation("unordered_provider_timestamps")
                instant = datetime.fromtimestamp(int(stamp), UTC)
                session = instant.astimezone(ZoneInfo(SOURCE_TIMEZONE)).date().isoformat()
                if session in rows:
                    raise HistoricalValidation("duplicate_provider_session")
                rows[session] = (_utc(instant), _volume(raw_volume))
                previous = stamp
        except (KeyError, IndexError, TypeError, ValueError, OverflowError, OSError):
            raise HistoricalValidation("invalid_provider_evidence") from None
        if self._sessions:
            raise HistoricalValidation("multiple_provider_quote_sets")
        self._sessions = rows

    def session(self, label):
        if label not in self._sessions:
            raise HistoricalValidation("missing_provider_evidence")
        return self._sessions[label]


def _outcomes(value):
    if value is None:
        return {"attempted": 0, "succeeded": 0, "failed": 0}
    if type(value) is not dict or set(value) - {"attempted", "succeeded", "failed"}:
        raise HistoricalValidation("invalid_request_counts")
    if any(type(item) is not int or not 0 <= item <= 100 for item in value.values()):
        raise HistoricalValidation("invalid_request_counts")
    result = {key: value.get(key, 0) for key in ("attempted", "succeeded", "failed")}
    if result["succeeded"] + result["failed"] > result["attempted"]:
        raise HistoricalValidation("invalid_request_counts")
    return result


def normalize_history(frame, *, request_id, retrieved_at, library_version="1.8.0",
        request_outcomes=None, injected=False, quote_evidence=None):
    """Validate returned daily facts and bind them to existing exchange sessions."""
    _request_id(request_id)
    retrieved = _utc(retrieved_at)
    if type(injected) is not bool or type(library_version) is not str or not library_version or len(library_version) > 32:
        raise HistoricalValidation("invalid_provenance")
    if (not isinstance(frame, pd.DataFrame) or not 1 <= len(frame) <= MAX_ROWS
            or not isinstance(frame.index, pd.DatetimeIndex)
            or not frame.columns.is_unique or not {"Open", "High", "Low", "Close", "Volume"} <= set(frame.columns)):
        raise HistoricalValidation("invalid_historical_rows")
    if frame.index.tz is None or str(frame.index.tz) != SOURCE_TIMEZONE:
        raise HistoricalValidation("invalid_source_timezone")
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing or frame.index.hasnans:
        raise HistoricalValidation("unordered_provider_timestamps")
    if quote_evidence is not None and not isinstance(quote_evidence, QuoteEvidence):
        raise HistoricalValidation("invalid_provider_evidence")
    calendar = session_calendar()
    expected = [stamp.date().isoformat() for stamp in calendar.sessions_in_range(START, "2025-12-31")]
    candles, dates, provider_times, actions = [], [], [], []
    action_columns = [name for name in ("Dividends", "Stock Splits") if name in frame.columns]
    for index, (stamp, row) in enumerate(frame.iterrows()):
        session = stamp.date().isoformat()
        if not START <= session < END:
            raise HistoricalValidation("candle_outside_range")
        if stamp.time() != datetime.min.time() or not calendar.is_session(session):
            raise HistoricalValidation("invalid_provider_session")
        opening, closing = calendar.session_open_close(session)
        start, end = _utc(opening.to_pydatetime()), _utc(closing.to_pydatetime())
        if end > retrieved:
            raise HistoricalValidation("incomplete_candle")
        prices = {key.lower(): _decimal(row[key], positive=True) for key in ("Open", "High", "Low", "Close")}
        exact = {key: parse_decimal(value) for key, value in prices.items()}
        if not exact["low"] <= min(exact["open"], exact["close"]) <= max(exact["open"], exact["close"]) <= exact["high"]:
            raise HistoricalValidation("invalid_ohlc")
        volume = _volume(row["Volume"])
        provider_time = _utc(stamp.to_pydatetime())
        if quote_evidence is not None:
            provider_time, volume = quote_evidence.session(session)
        elif not injected and volume == 0:
            # yfinance 1.8.0 replaces missing provider volume with zero. Without
            # pre-conversion evidence it cannot establish that zero is known.
            volume = None
        action = {"session_date": session}
        for name, key in (("Dividends", "dividend"), ("Stock Splits", "split")):
            if name in action_columns:
                number = _decimal(row[name])
                if parse_decimal(number) < 0:
                    raise HistoricalValidation("invalid_corporate_action")
                if number != "0":
                    action[key] = number
        if len(action) > 1:
            actions.append(action)
        candles.append({"candle_index": index, "timestamp_utc": start, "end_time_utc": end,
            "available_at_utc": end, **prices, "volume": volume, "is_complete": True})
        dates.append(session)
        provider_times.append(provider_time)
    metadata = {
        "library_name": "yfinance", "library_version": library_version,
        "request_parameters": dict(REQUEST_PARAMETERS), "top_level_operations": 1,
        "checkpoint_retries": 0, "top_level_deadline_seconds": 30,
        "observable_requests": _outcomes(request_outcomes),
        "request_count_scope": "Session request calls; internal redirects may not be individually observable",
        "currency": "USD", "calendar_requested": "XNAS", "calendar_resolved": calendar.name,
        "calendar_version": version("exchange_calendars"),
        "expected_sessions": len(expected), "observed_sessions": len(candles),
        "missing_sessions": [session for session in expected if session not in set(dates)],
        "missing_bar_policy": "Keep gaps; no synthetic candles or forward-filled prices",
        "actions_requested": True, "actions_columns_present": action_columns,
        "corporate_actions": actions,
        "corporate_action_policy": "No dividend credits or split-adjusted holdings",
        "static_snapshot": True,
        "snapshot_limitation": "Later vendor corrections may be present; not historical receipt reconstruction",
        "volume_policy": "Vendor daily interval shares; null remains unavailable; verified zero remains zero",
        "volume_evidence": "Injected original frame" if injected else (
            "Captured before library zero conversion" if quote_evidence is not None else "Unverified returned zero treated as unavailable"),
        "provider_timestamps_utc": provider_times,
        "provider_normalization": "Library sorts and deduplicates; original quote order checked when capture is available",
        "injected_fixture": injected,
    }
    payload = {"origin_type": "historical_yahoo", "source_name": "yahoo_finance", "symbol": SYMBOL,
        "interval": "1d", "requested_interval": "1d", "adjustment": "unadjusted",
        "source_timezone": SOURCE_TIMEZONE, "normalized_timezone": "UTC",
        "requested_start_utc": _utc(datetime(2025, 1, 1, tzinfo=ZoneInfo(SOURCE_TIMEZONE))),
        "requested_end_utc": _utc(datetime(2026, 1, 1, tzinfo=ZoneInfo(SOURCE_TIMEZONE))),
        "metadata": metadata, "candles": candles}
    return HistoricalSnapshot(request_id, payload, retrieved)


def fetch_snapshot(*, history, request_id, clock=lambda: datetime.now(UTC),
        library_version="1.8.0", request_outcomes=None, injected=False, quote_evidence=None):
    """Invoke the supplied history operation exactly once; never retry.

    The caller supplies an owned operation, not a symbol or arbitrary URL/path.
    Its containing process must enforce the separate 30-second total deadline.
    """
    _request_id(request_id)
    if not callable(history):
        raise HistoricalValidation("invalid_provider_operation")
    try:
        frame = history(**dict(REQUEST_PARAMETERS))
    except Exception:
        raise HistoricalUnavailable() from None
    return normalize_history(frame, request_id=request_id, retrieved_at=clock(),
        library_version=library_version, request_outcomes=request_outcomes() if callable(request_outcomes) else request_outcomes,
        injected=injected, quote_evidence=quote_evidence)
