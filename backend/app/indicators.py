"""Calculate confirmed SMA evidence from one validated candle snapshot."""

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Literal, TypedDict

from .candles import CandleData
from .timeframes import CandleMetadata


MAX_WINDOW = 500
MAX_CANDLES = 10_000
CANDLE_FIELDS = {"timestamp", "open", "high", "low", "close", "volume"}
METADATA_FIELDS = {"timestamp", "coverage", "observed_minutes", "expected_minutes", "is_complete"}
Side = Literal["unset", "below", "above"]
Crossover = Literal["none", "upward", "downward"]


class IndicatorValidationError(ValueError):
    """The snapshot or windows do not satisfy the confirmed-indicator contract."""


class ExactValue(TypedDict):
    numerator: str
    denominator: str


class SmaRow(CandleMetadata):
    short_sma: float | None
    long_sma: float | None
    short_exact: ExactValue | None
    long_exact: ExactValue | None
    side: Side
    crossover: Crossover
    completed_count: int
    short_window: int
    long_window: int
    input_fingerprint: str


class SmaResult(TypedDict):
    short_window: int
    long_window: int
    completed_count: int
    candle_fingerprint: str
    input_fingerprint: str
    context_fingerprint: str
    rows: list[SmaRow]


def validate_windows(short_window: int, long_window: int) -> None:
    if any(type(window) is not int or not 1 <= window <= MAX_WINDOW for window in (short_window, long_window)):
        raise IndicatorValidationError("SMA windows must be whole numbers from 1 through 500.")
    if short_window >= long_window:
        raise IndicatorValidationError("The short SMA window must be smaller than the long window.")


def _decimal(value: object) -> Decimal:
    if type(value) not in (int, float, Decimal):
        raise IndicatorValidationError("Candle prices must be finite decimal numbers.")
    result = Decimal(str(value))
    if not result.is_finite() or not math.isfinite(float(result)):
        raise IndicatorValidationError("Candle prices must be finite decimal numbers.")
    if len(result.as_tuple().digits) > 1024 or abs(result.as_tuple().exponent) > 1024:
        raise IndicatorValidationError("Candle decimal precision exceeds the supported range.")
    return result


def _decimal_text(value: Decimal) -> str:
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _timestamp(value: object) -> tuple[datetime, str]:
    if not isinstance(value, str) or len(value) > 40:
        raise IndicatorValidationError("Candle timestamps must be ordered UTC minute starts.")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        raise IndicatorValidationError("Candle timestamps must be ordered UTC minute starts.") from None
    if stamp.utcoffset() != timedelta(0) or stamp.second or stamp.microsecond:
        raise IndicatorValidationError("Candle timestamps must be ordered UTC minute starts.")
    return stamp, stamp.isoformat(timespec="seconds").replace("+00:00", "Z")


def _hash(value: object) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _json(value: object) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise IndicatorValidationError("Indicator context must contain finite JSON values.") from None


def _snapshot(
    candles: Sequence[CandleData], metadata: Sequence[CandleMetadata],
) -> tuple[list[dict[str, object]], list[CandleMetadata], list[Fraction]]:
    if len(candles) != len(metadata) or len(candles) > MAX_CANDLES:
        raise IndicatorValidationError("Candle and metadata arrays must match and contain at most 10000 rows.")
    normalized = []
    normalized_metadata: list[CandleMetadata] = []
    closes = []
    previous = None
    for candle, details in zip(candles, metadata, strict=True):
        if not isinstance(candle, Mapping) or set(candle) != CANDLE_FIELDS:
            raise IndicatorValidationError("Candles must contain the six supported market fields.")
        if not isinstance(details, Mapping) or set(details) != METADATA_FIELDS:
            raise IndicatorValidationError("Candle metadata must contain the supported fields.")
        stamp, timestamp = _timestamp(candle["timestamp"])
        metadata_stamp, _ = _timestamp(details["timestamp"])
        if stamp != metadata_stamp or previous is not None and stamp <= previous:
            raise IndicatorValidationError("Candle and metadata timestamps must match in unique increasing order.")
        previous = stamp
        observed, expected = details["observed_minutes"], details["expected_minutes"]
        if (type(details["is_complete"]) is not bool or details["coverage"] not in ("full", "partial")
                or type(observed) is not int or type(expected) is not int or not 1 <= observed <= expected
                or (details["coverage"] == "full") != (observed == expected)):
            raise IndicatorValidationError("Candle completion and coverage metadata are invalid.")
        prices = {field: _decimal(candle[field]) for field in ("open", "high", "low", "close")}
        volume = candle["volume"]
        if volume is not None and (type(volume) is not int or volume < 0):
            raise IndicatorValidationError("Candle volume must be a nonnegative whole number or unavailable.")
        normalized.append({
            "timestamp": timestamp, **{field: _decimal_text(value) for field, value in prices.items()},
            "volume": str(volume) if volume is not None else None,
        })
        normalized_metadata.append({**details, "timestamp": timestamp})
        closes.append(Fraction(prices["close"]))
    return normalized, normalized_metadata, closes


def candle_fingerprint(candles: Sequence[CandleData], metadata: Sequence[CandleMetadata]) -> str:
    """Hash canonical normalized decimal strings and the matching metadata."""
    normalized, normalized_metadata, _ = _snapshot(candles, metadata)
    return _hash({"candles": normalized, "metadata": normalized_metadata})


def _input_fingerprint(snapshot_fingerprint: str, short_window: int, long_window: int) -> str:
    return _hash({
        "candle_fingerprint": snapshot_fingerprint, "short_window": short_window, "long_window": long_window,
    })


def _exact(value: Fraction | None) -> ExactValue | None:
    if value is None:
        return None
    return {"numerator": str(value.numerator), "denominator": str(value.denominator)}


class SmaCursor:
    """Advance the shared exact completed-close calculation one candle at a time.

    It owns no dataset or future rows. Both chart snapshots and sequential
    backtests use this state machine, including the equality/crossover policy.
    """

    def __init__(self, short_window: int = 5, long_window: int = 20):
        validate_windows(short_window, long_window)
        self.short_window = short_window
        self.long_window = long_window
        self._totals = [Fraction()]
        self.side: Side = "unset"

    def advance(self, close: Fraction, *, is_complete: bool = True) -> dict:
        if type(close) is not Fraction or type(is_complete) is not bool:
            raise IndicatorValidationError("The SMA cursor requires an exact close and completion flag.")
        short = long = None
        crossover: Crossover = "none"
        previous = self.side
        if is_complete:
            self._totals.append(self._totals[-1] + close)
            if len(self._totals) > self.short_window:
                short = (self._totals[-1] - self._totals[-self.short_window - 1]) / self.short_window
            if len(self._totals) > self.long_window:
                long = (self._totals[-1] - self._totals[-self.long_window - 1]) / self.long_window
                assert short is not None
                current: Side = "above" if short > long else "below" if short < long else self.side
                if self.side != "unset" and current != self.side:
                    crossover = "upward" if current == "above" else "downward"
                self.side = current
        return {"short": short, "long": long, "previous_side": previous,
            "side": self.side, "crossover": crossover, "completed_count": len(self._totals) - 1}


def calculate_sma(
    candles: Sequence[CandleData], metadata: Sequence[CandleMetadata], *,
    short_window: int = 5, long_window: int = 20, context: Mapping[str, object] | None = None,
) -> SmaResult:
    """Return exact comparisons and display values for completed candles only."""
    validate_windows(short_window, long_window)
    normalized, normalized_metadata, closes = _snapshot(candles, metadata)
    cursor = SmaCursor(short_window, long_window)
    rows: list[SmaRow] = []
    prefix = hashlib.sha256()
    for index, (details, close) in enumerate(zip(normalized_metadata, closes, strict=True)):
        result = cursor.advance(close, is_complete=details["is_complete"])
        short, long = result["short"], result["long"]
        prefix.update(_json({"candle": normalized[index], "metadata": details}).encode("utf-8"))
        rows.append({
            **details, "short_sma": float(short) if short is not None else None,
            "long_sma": float(long) if long is not None else None,
            "short_exact": _exact(short), "long_exact": _exact(long),
            "side": result["side"], "crossover": result["crossover"], "completed_count": result["completed_count"],
            "short_window": short_window, "long_window": long_window,
            "input_fingerprint": _input_fingerprint(prefix.hexdigest(), short_window, long_window),
        })
    snapshot_fingerprint = _hash({"candles": normalized, "metadata": normalized_metadata})
    return {
        "short_window": short_window, "long_window": long_window, "completed_count": len(cursor._totals) - 1,
        "candle_fingerprint": snapshot_fingerprint,
        "input_fingerprint": _input_fingerprint(snapshot_fingerprint, short_window, long_window),
        "context_fingerprint": _hash(dict(context or {})), "rows": rows,
    }
