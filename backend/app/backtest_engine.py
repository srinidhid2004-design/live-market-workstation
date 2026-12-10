"""Sequential, exact simulated SMA backtests with no provider or database I/O.

Only ``step`` reveals a candle. A pending order sees that later candle's open
before its high/low/close are read. Persistence belongs to the service adapter.
"""

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from fractions import Fraction

from .indicators import MAX_CANDLES, SmaCursor
from .paper_math import PaperMathError, decimal_text, fill, initial_state, parse_decimal, validate_quantity, valuation


ENGINE_VERSION = "sma-next-open-v1"


def _hash(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _time(value):
    if type(value) is not str or len(value) > 40:
        raise ValueError("invalid_candle")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid_candle") from None
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("invalid_candle")
    return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _exact(value):
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


class BacktestEngine:
    """One run-local state machine shared by batch and stepwise drivers."""

    def __init__(self, settings):
        if not isinstance(settings, Mapping):
            raise ValueError("invalid_settings")
        self.state = initial_state(settings.get("initial_cash", "10000"))
        self.initial_cash = self.state.cash
        self.entry_quantity = validate_quantity(settings.get("entry_quantity", 10))
        short, long = settings.get("short_window", 5), settings.get("long_window", 20)
        self.cursor = SmaCursor(short, long)
        if any(parse_decimal(settings.get(key, "0")) != 0 for key in ("fee", "slippage")):
            raise ValueError("unsupported_costs")
        self.settings = {"short_window": short, "long_window": long,
            "initial_cash": decimal_text(self.initial_cash), "entry_quantity": self.entry_quantity,
            "fee": "0", "slippage": "0", "engine_version": ENGINE_VERSION}
        self.settings_hash = _hash(self.settings)
        self.pending = None
        self.position_version = 0
        self._order_count = 0
        self._count = 0
        self._last_index = None
        self._last_start = None
        self._clock = None
        self._prefix = hashlib.sha256()
        self._last_value = None
        self._peak = self.initial_cash
        self._maximum_drawdown = Fraction(0)
        self._finished = None

    def step(self, candle):
        if self._finished is not None or self._count >= MAX_CANDLES or not isinstance(candle, Mapping):
            raise ValueError("invalid_candle")
        index = candle["candle_index"]
        if (type(index) is not int or index < 0 or self._last_index is not None and index <= self._last_index
                or candle["is_complete"] is not True):
            raise ValueError("invalid_candle")
        start, end, available = (_time(candle[key]) for key in ("timestamp_utc", "end_time_utc", "available_at_utc"))
        if end <= start or available < end or self._last_start is not None and start <= self._last_start:
            raise ValueError("invalid_candle")
        opening = parse_decimal(candle["open_dec"])
        if opening <= 0:
            raise ValueError("invalid_candle")

        # This branch has not read the new candle's high, low, or close. Cash
        # affordability is checked at this executable open, never at a signal's
        # earlier close. A delayed signal cannot backdate a fill to an old open.
        state = self.state
        resolved = execution = None
        if self.pending is not None and index > self.pending["submitted_after_candle_index"] and start >= self.pending["signal_time_utc"]:
            order = self.pending
            try:
                transition = fill(state, "buy" if order["action"] == "buy" else "sell", order["requested_quantity"], opening)
            except PaperMathError as error:
                if error.code not in ("insufficient_cash", "position_quantity_unavailable"):
                    raise
                resolved = {"order_index": order["order_index"], "status": "rejected", "reason_code": error.code}
            else:
                state = transition.state
                resolved = {"order_index": order["order_index"], "status": "filled", "reason_code": None}
                execution = {"order_index": order["order_index"], "candle_index": index,
                    "side": transition.side, "quantity": transition.quantity, "price": opening, "fees": Fraction(0),
                    "signal_time_utc": order["signal_time_utc"], "execution_time_utc": start,
                    "execution_observed_at_utc": available, "cash_after": state.cash, "position_after": state.quantity,
                    "average_cost_after": state.average_cost, "realized_pnl_after": state.realized_pnl}

        # Reveal and validate the rest of this completed candle only after the
        # pending execution transition has been computed from the open alone.
        high, low, close = (parse_decimal(candle[key + "_dec"]) for key in ("high", "low", "close"))
        volume = candle["volume"]
        if (min(high, low, close) <= 0 or low > min(opening, close) or high < max(opening, close)
                or volume is not None and (type(volume) is not int or volume < 0)):
            raise ValueError("invalid_candle")
        mark = valuation(state, close)
        clock = max(available, self._clock) if self._clock is not None else available
        normalized = {"candle_index": index, "timestamp_utc": start, "end_time_utc": end,
            "available_at_utc": available, **{key + "_dec": decimal_text(value) for key, value in
                (("open", opening), ("high", high), ("low", low), ("close", close))}, "volume": volume, "is_complete": True}
        self._prefix.update(_json(normalized).encode("utf-8"))
        candle_hash = candle.get("candle_fingerprint") or _hash(normalized)
        sma = self.cursor.advance(close)
        if execution is not None:
            self.position_version += 1
        if resolved is not None:
            self.pending = None
        signal = "warmup" if sma["long"] is None else {"none": "none", "upward": "up", "downward": "down"}[sma["crossover"]]
        action, reason = ("hold", "no_signal") if state.quantity else ("wait", "no_signal")
        new_order = None
        if signal == "warmup":
            action, reason = "wait", "warmup"
        elif signal in ("up", "down"):
            if self.pending is not None:
                action, reason = "skip", "pending_order_exists"
            elif signal == "up" and state.quantity:
                action, reason = "hold", "already_long"
            elif signal == "down" and not state.quantity:
                action, reason = "wait", "no_position"
            else:
                action, reason = ("buy", "upward_crossover") if signal == "up" else ("close", "downward_crossover")
                self._order_count += 1
                new_order = {"order_index": self._order_count, "action": action,
                    "requested_quantity": self.entry_quantity if action == "buy" else state.quantity,
                    "signal_time_utc": clock, "submitted_after_candle_index": index}
                self.pending = dict(new_order)

        information = {"symbol": "AAPL", "data_mode": "backtest", "simulated": True,
            "engine_version": ENGINE_VERSION, "information_prefix_index": index,
            "prefix_fingerprint": self._prefix.hexdigest(), "settings": dict(self.settings),
            "position_version": self.position_version, "cash_dec": decimal_text(state.cash),
            "position_quantity": state.quantity, "average_cost": _exact(state.average_cost),
            "realized_pnl": _exact(state.realized_pnl), "candle_is_complete": True,
            "volume": volume, "available_at_utc": available}
        decision = {"candle_index": index, "signal_time_utc": clock, "information_prefix_index": index,
            "short_sma": sma["short"], "long_sma": sma["long"],
            "previous_side": None if sma["previous_side"] == "unset" else sma["previous_side"],
            "current_side": None if sma["side"] == "unset" else sma["side"], "signal": signal,
            "action": action, "reason_code": reason, "candle_fingerprint": candle_hash,
            "settings_hash": self.settings_hash, "information": information}
        self._peak = max(self._peak, mark.equity)
        drawdown = (self._peak - mark.equity) / self._peak
        self._maximum_drawdown = max(self._maximum_drawdown, drawdown)
        equity = {"candle_index": index, "event_key": _hash({"prefix": self._prefix.hexdigest(), "settings_hash": self.settings_hash}),
            "valuation_time_utc": end, "valuation_price": close, "cash": state.cash,
            "quantity": state.quantity, "average_cost": state.average_cost, "market_value": mark.market_value,
            "equity": mark.equity, "realized_pnl": state.realized_pnl, "unrealized_pnl": mark.unrealized_pnl,
            "total_pnl": mark.total_pnl, "peak_equity": self._peak, "drawdown": drawdown}
        self.state, self._last_value = state, mark
        self._last_start, self._clock = start, clock
        self._last_index = index
        self._count += 1
        return {"decision": decision, "equity": equity, "new_order": new_order, "resolved_order": resolved, "fill": execution}

    def finish(self):
        if self._finished is not None:
            return self._finished
        if self._last_value is None:
            raise ValueError("empty_dataset")
        absolute = self._last_value.equity - self.initial_cash
        summary = {"final_cash": self.state.cash, "final_quantity": self.state.quantity,
            "final_average_cost": self.state.average_cost, "realized_pnl": self.state.realized_pnl,
            "unrealized_pnl": self._last_value.unrealized_pnl, "final_equity": self._last_value.equity,
            "absolute_return": absolute, "percentage_return": absolute / self.initial_cash * 100,
            "maximum_drawdown": self._maximum_drawdown}
        unfilled = None if self.pending is None else {**self.pending, "status": "unfilled", "reason_code": "no_next_candle"}
        self._finished = {"summary": summary, "unfilled_order": unfilled}
        return self._finished
