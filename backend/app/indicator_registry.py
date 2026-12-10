"""Expose exact completed-candle indicators through one calculation contract."""

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from typing import TypedDict

from .candles import CandleData
from .indicators import (
    MAX_WINDOW,
    ExactValue,
    IndicatorValidationError,
    SmaResult,
    _exact,
    _hash,
    _json,
    _snapshot,
    calculate_sma,
)
from .timeframes import INTERVAL_MINUTES, SYMBOL, CandleMetadata


TYPE_VERSION = 1
SETTINGS_VERSION = 1
CALCULATION_VERSION = 1
DATA_MODES = {"live", "recorded", "replay", "synthetic", "constructed", "historical", "backtest"}


class IndicatorRow(CandleMetadata):
    value: float | None
    exact: ExactValue | None
    completed_count: int
    required_count: int
    input_fingerprint: str


class IndicatorResult(TypedDict):
    type: str
    type_version: int
    settings_version: int
    calculation_version: int
    settings: dict[str, int]
    units: str
    required_count: int
    completed_count: int
    candle_fingerprint: str
    input_fingerprint: str
    context: dict[str, object]
    context_fingerprint: str
    rows: list[IndicatorRow]


def _sma_values(
    candles: Sequence[CandleData], metadata: Sequence[CandleMetadata], window: int,
) -> list[Fraction | None]:
    # The verified pair calculator supplies every single-window SMA, including 1 and 500.
    result = calculate_sma(candles, metadata, short_window=1, long_window=max(2, window))
    field = "short_exact" if window == 1 else "long_exact"
    values = []
    for row in result["rows"]:
        exact = row[field]
        values.append(None if exact is None else Fraction(int(exact["numerator"]), int(exact["denominator"])))
    return values


def _range_values(
    candles: Sequence[CandleData], metadata: Sequence[CandleMetadata], window: int,
) -> list[Fraction | None]:
    normalized, details, _ = _snapshot(candles, metadata)
    completed = []
    values = []
    for candle, row in zip(normalized, details, strict=True):
        value = None
        if row["is_complete"]:
            high, low = Fraction(candle["high"]), Fraction(candle["low"])
            if high < low:
                raise IndicatorValidationError("Candle high must be at least its low.")
            completed.append((high, low))
            if len(completed) >= window:
                active = completed[-window:]
                value = max(pair[0] for pair in active) - min(pair[1] for pair in active)
        values.append(value)
    return values


@dataclass(frozen=True)
class IndicatorType:
    name: str
    description: str
    inputs: tuple[str, ...]
    calculate: Callable[[Sequence[CandleData], Sequence[CandleMetadata], int], list[Fraction | None]]


REGISTRY = {
    "sma": IndicatorType(
        "Simple moving average", "Average of the last N completed closes.", ("close",), _sma_values,
    ),
    "rolling_range": IndicatorType(
        "Rolling price range", "Highest high minus lowest low over the last N completed candles.",
        ("high", "low"), _range_values,
    ),
}


def indicator_types() -> list[dict[str, object]]:
    """Return fresh, JSON-ready descriptors for the supported calculation types."""
    return [
        {
            "type": key, "name": item.name, "description": item.description,
            "type_version": TYPE_VERSION, "settings_version": SETTINGS_VERSION,
            "calculation_version": CALCULATION_VERSION, "units": "price",
            "inputs": list(item.inputs), "completed_only": True,
            "settings": {"window": {"type": "integer", "minimum": 1, "maximum": MAX_WINDOW, "default": 5}},
        }
        for key, item in REGISTRY.items()
    ]


def validate_settings(indicator_type: str, settings: Mapping[str, object]) -> dict[str, int]:
    if not isinstance(indicator_type, str) or indicator_type not in REGISTRY:
        raise IndicatorValidationError("Unsupported indicator type.")
    if not isinstance(settings, Mapping) or set(settings) != {"window"}:
        raise IndicatorValidationError("Indicator settings must contain exactly one window.")
    window = settings["window"]
    if type(window) is not int or not 1 <= window <= MAX_WINDOW:
        raise IndicatorValidationError("Indicator window must be a whole number from 1 through 500.")
    return {"window": window}


def _context(context: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(context, Mapping):
        raise IndicatorValidationError("An explicit indicator input context is required.")
    source = context.get("source")
    as_of = context.get("as_of")
    mode, interval = context.get("data_mode"), context.get("interval")
    if (not isinstance(source, str) or not 1 <= len(source) <= 64 or not source.isprintable()
            or source != source.strip() or not isinstance(mode, str) or mode not in DATA_MODES
            or context.get("symbol") != SYMBOL or not isinstance(interval, str) or interval not in INTERVAL_MINUTES
            or not isinstance(as_of, str) or len(as_of) > 40):
        raise IndicatorValidationError("Indicator input context is invalid.")
    try:
        if datetime.fromisoformat(as_of).utcoffset() != timedelta(0):
            raise ValueError
    except ValueError:
        raise IndicatorValidationError("Indicator evaluation time must be UTC.") from None
    serialized = _json(dict(context))
    if len(serialized.encode("utf-8")) > 16_384:
        raise IndicatorValidationError("Indicator input context exceeds the supported range.")
    return json.loads(serialized)


def _input_fingerprint(candles_hash: str, indicator_type: str, settings: dict[str, int]) -> str:
    return _hash({
        "candle_fingerprint": candles_hash, "type": indicator_type, "type_version": TYPE_VERSION,
        "settings_version": SETTINGS_VERSION, "calculation_version": CALCULATION_VERSION, "settings": settings,
    })


def _display(value: Fraction | None) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except OverflowError:
        raise IndicatorValidationError("Indicator value exceeds the supported range.") from None
    if not math.isfinite(result):
        raise IndicatorValidationError("Indicator value exceeds the supported range.")
    return result


def calculate_indicator(
    indicator_type: str, settings: Mapping[str, object], candles: Sequence[CandleData],
    metadata: Sequence[CandleMetadata], *, context: Mapping[str, object],
) -> IndicatorResult:
    """Calculate one configured series while preserving source and prefix evidence."""
    settings = validate_settings(indicator_type, settings)
    context = _context(context)
    normalized, details, _ = _snapshot(candles, metadata)
    values = REGISTRY[indicator_type].calculate(candles, metadata, settings["window"])
    completed = 0
    rows: list[IndicatorRow] = []
    prefix = hashlib.sha256()
    for candle, row, value in zip(normalized, details, values, strict=True):
        completed += int(row["is_complete"])
        prefix.update(_json({"candle": candle, "metadata": row}).encode("utf-8"))
        rows.append({
            **row, "value": _display(value), "exact": _exact(value),
            "completed_count": completed, "required_count": settings["window"],
            "input_fingerprint": _input_fingerprint(prefix.hexdigest(), indicator_type, settings),
        })
    candle_hash = _hash({"candles": normalized, "metadata": details})
    return {
        "type": indicator_type, "type_version": TYPE_VERSION, "settings_version": SETTINGS_VERSION,
        "calculation_version": CALCULATION_VERSION, "settings": settings, "units": "price",
        "required_count": settings["window"], "completed_count": completed,
        "candle_fingerprint": candle_hash,
        "input_fingerprint": _input_fingerprint(candle_hash, indicator_type, settings),
        "context": context, "context_fingerprint": _hash(context), "rows": rows,
    }


def calculate_sma_pair(
    candles: Sequence[CandleData], metadata: Sequence[CandleMetadata], *,
    short_window: int = 5, long_window: int = 20, context: Mapping[str, object] | None = None,
) -> SmaResult:
    """Keep the existing pair/crossover contract available through the registry module."""
    return calculate_sma(
        candles, metadata, short_window=short_window, long_window=long_window, context=context,
    )
