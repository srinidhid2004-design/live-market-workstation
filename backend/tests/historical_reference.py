"""Independent, standard-library-only prefix and read-only SQLite audit.

This test oracle deliberately imports no application module. SMA windows are
summed afresh from the revealed closes and accounting is performed directly on
Fractions. It cannot retrieve a provider dataset or mutate a saved database.
"""

import copy
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path


ENGINE = "sma-next-open-v1"
MANUAL_TABLES = ("observations", "indicator_configurations", "paper_accounts", "paper_positions",
    "paper_orders", "paper_fills", "paper_pnl_snapshots")
RESULT_TABLES = ("historical_datasets", "historical_candles", "backtest_runs", "backtest_decisions",
    "backtest_orders", "backtest_fills", "backtest_equity_points")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _number(value):
    return value if isinstance(value, Fraction) else Fraction(Decimal(str(value)))


def _decimal(value):
    value = Decimal(str(value))
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if not value else text


def _utc(value):
    return datetime.fromisoformat(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _exact(value):
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def _rational(row, field):
    numerator, denominator = row[field + "_num"], row[field + "_den"]
    assert (numerator is None) == (denominator is None), field
    if numerator is None:
        return None
    value = Fraction(int(numerator), int(denominator))
    assert (str(value.numerator), str(value.denominator)) == (numerator, denominator), field
    return value


def _equal(actual, expected, field):
    assert actual == expected, f"Independent reference mismatch: {field}"


class PrefixReference:
    """Consume only one available completed candle at a time, without look-ahead."""

    def __init__(self, settings=None):
        settings = settings or {}
        self.short = settings.get("short_window", 5)
        self.long = settings.get("long_window", 20)
        self.initial = self.cash = _number(settings.get("initial_cash", settings.get("initial_cash_dec", "10000")))
        self.entry = settings.get("entry_quantity", 10)
        self.settings = {"short_window": self.short, "long_window": self.long,
            "initial_cash": _decimal(settings.get("initial_cash", settings.get("initial_cash_dec", "10000"))),
            "entry_quantity": self.entry, "fee": "0", "slippage": "0", "engine_version": ENGINE}
        assert 0 < self.short < self.long and self.cash > 0 and self.entry > 0
        assert not _number(settings.get("fee", settings.get("fee_dec", "0")))
        assert not _number(settings.get("slippage", settings.get("slippage_dec", "0")))
        self.settings_hash = _digest(self.settings)
        self.quantity, self.average, self.realized = 0, None, Fraction(0)
        self.side, self.pending, self.clock = None, None, None
        self.position_version = 0
        self.peak, self.maximum_drawdown = self.initial, Fraction(0)
        self.closes, self.events, self.orders = [], [], []
        self._prefix = hashlib.sha256()
        self._finished = None

    def _resolve(self, candle, index, opened, start, available):
        """Resolve from the opening fact before the current close is accessed."""
        if self.pending is None or index <= self.pending["submitted_after_candle_index"] or start < self.pending["signal_time_utc"]:
            return None, None
        order = self.pending
        amount = order["requested_quantity"]
        rejection = ("insufficient_cash" if self.cash < amount * opened else None) if order["action"] == "buy" else (
            "position_quantity_unavailable" if self.quantity < amount else None)
        order.update(status="rejected" if rejection else "filled", reason_code=rejection)
        resolved = {"order_index": order["order_index"], "status": order["status"], "reason_code": rejection}
        self.pending = None
        if rejection:
            return resolved, None
        if order["action"] == "buy":
            previous_cost = self.quantity * self.average if self.quantity else Fraction(0)
            self.cash -= amount * opened
            self.quantity += amount
            self.average = (previous_cost + amount * opened) / self.quantity
        else:
            self.cash += amount * opened
            self.realized += amount * (opened - self.average)
            self.quantity -= amount
            if not self.quantity:
                self.average = None
        self.position_version += 1
        execution = {"order_index": order["order_index"], "candle_index": index,
            "side": "buy" if order["action"] == "buy" else "sell", "quantity": amount,
            "price": opened, "fees": Fraction(0), "signal_time_utc": order["signal_time_utc"],
            "execution_time_utc": start, "execution_observed_at_utc": available,
            "cash_after": self.cash, "position_after": self.quantity,
            "average_cost_after": self.average, "realized_pnl_after": self.realized}
        return resolved, execution

    def step(self, candle):
        assert self._finished is None and candle["is_complete"] in (True, 1)
        index = candle["candle_index"]
        if self.events:
            assert index > self.events[-1]["decision"]["candle_index"]
        start, end, available = (_utc(candle[key]) for key in ("timestamp_utc", "end_time_utc", "available_at_utc"))
        assert start < end <= available
        opened = _number(candle["open_dec"])
        resolved, execution = self._resolve(candle, index, opened, start, available)
        # Only now reveal the current high, low, and close.
        normalized = {"candle_index": index, "timestamp_utc": start, "end_time_utc": end,
            "available_at_utc": available, **{key + "_dec": _decimal(candle[key + "_dec"])
                for key in ("open", "high", "low", "close")}, "volume": candle["volume"], "is_complete": True}
        close = _number(candle["close_dec"])
        assert 0 < _number(candle["low_dec"]) <= min(opened, close) <= max(opened, close) <= _number(candle["high_dec"])
        self._prefix.update(_json(normalized).encode("utf-8"))
        prefix = self._prefix.hexdigest()
        fingerprint = _digest(normalized)
        if "candle_fingerprint" in candle:
            _equal(candle["candle_fingerprint"], fingerprint, "candle fingerprint")
        self.clock = max(available, self.clock) if self.clock is not None else available
        self.closes.append(close)
        short = sum(self.closes[-self.short:], Fraction(0)) / self.short if len(self.closes) >= self.short else None
        long = sum(self.closes[-self.long:], Fraction(0)) / self.long if len(self.closes) >= self.long else None
        previous = self.side
        signal = "warmup" if long is None else "none"
        if long is not None:
            if short != long:
                self.side = "above" if short > long else "below"
            if previous is not None and self.side != previous:
                signal = "up" if self.side == "above" else "down"
        action, reason = ("hold", "no_signal") if self.quantity else ("wait", "no_signal")
        new_order = None
        if long is None:
            action, reason = "wait", "warmup"
        elif signal in ("up", "down"):
            if self.pending:
                action, reason = "skip", "pending_order_exists"
            elif signal == "up" and self.quantity:
                action, reason = "hold", "already_long"
            elif signal == "down" and not self.quantity:
                action, reason = "wait", "no_position"
            else:
                action, reason = ("buy", "upward_crossover") if signal == "up" else ("close", "downward_crossover")
                new_order = {"order_index": len(self.orders) + 1, "action": action,
                    "requested_quantity": self.entry if action == "buy" else self.quantity,
                    "signal_time_utc": self.clock, "submitted_after_candle_index": index}
                self.pending = {**new_order, "status": "pending", "reason_code": None}
                self.orders.append(self.pending)
        information = {"symbol": "AAPL", "data_mode": "backtest", "simulated": True, "engine_version": ENGINE,
            "information_prefix_index": index, "prefix_fingerprint": prefix, "settings": self.settings.copy(),
            "position_version": self.position_version, "cash_dec": str(self.cash), "position_quantity": self.quantity,
            "average_cost": _exact(self.average), "realized_pnl": _exact(self.realized),
            "candle_is_complete": True, "volume": candle["volume"], "available_at_utc": available}
        # Decimal text is part of the recorded evidence, while all arithmetic
        # above remains exact. Decimal expansion is calculated by long division.
        information["cash_dec"] = _fraction_decimal(self.cash)
        decision = {"candle_index": index, "signal_time_utc": self.clock, "information_prefix_index": index,
            "short_sma": short, "long_sma": long, "previous_side": previous, "current_side": self.side,
            "signal": signal, "action": action, "reason_code": reason, "candle_fingerprint": fingerprint,
            "settings_hash": self.settings_hash, "information": information}
        market = self.quantity * close
        unrealized = self.quantity * (close - self.average) if self.quantity else Fraction(0)
        equity = self.cash + market
        self.peak = max(self.peak, equity)
        drawdown = (self.peak - equity) / self.peak
        self.maximum_drawdown = max(self.maximum_drawdown, drawdown)
        point = {"candle_index": index, "event_key": _digest({"prefix": prefix, "settings_hash": self.settings_hash}),
            "valuation_time_utc": end, "valuation_price": close, "cash": self.cash, "quantity": self.quantity,
            "average_cost": self.average, "market_value": market, "equity": equity, "realized_pnl": self.realized,
            "unrealized_pnl": unrealized, "total_pnl": self.realized + unrealized,
            "peak_equity": self.peak, "drawdown": drawdown}
        event = {"decision": decision, "equity": point, "new_order": new_order,
            "resolved_order": resolved, "fill": execution}
        self.events.append(copy.deepcopy(event))
        return event

    def finish(self):
        if self._finished is None:
            assert self.events, "No completed candles"
            last = self.events[-1]["equity"]
            absolute = last["equity"] - self.initial
            summary = {"final_cash": self.cash, "final_quantity": self.quantity, "final_average_cost": self.average,
                "realized_pnl": self.realized, "unrealized_pnl": last["unrealized_pnl"], "final_equity": last["equity"],
                "absolute_return": absolute, "percentage_return": absolute / self.initial * 100,
                "maximum_drawdown": self.maximum_drawdown}
            if self.pending:
                self.pending.update(status="unfilled", reason_code="no_next_candle")
            self._finished = {"summary": summary, "unfilled_order": copy.deepcopy(self.pending)}
        return copy.deepcopy(self._finished)


def _fraction_decimal(value):
    sign = "-" if value < 0 else ""
    integer, remainder = divmod(abs(value.numerator), value.denominator)
    digits = []
    while remainder:
        assert len(digits) < 1024, "Expected a terminating decimal"
        digit, remainder = divmod(remainder * 10, value.denominator)
        digits.append(str(digit))
    return sign + str(integer) + ("." + "".join(digits) if digits else "")


def reference_run(candles, settings=None, *, finalize=True):
    reference = PrefixReference(settings)
    for candle in candles:
        reference.step(candle)
    result = reference.finish() if finalize else None
    return {"events": copy.deepcopy(reference.events), "orders": copy.deepcopy(reference.orders), "result": result}


def assert_saved_run(run, candles, decisions, orders, fills, equity_points):
    """Recalculate from candle facts, then compare every ordered saved result."""
    _equal(run["engine_version"], ENGINE, "engine version")
    for row in [*decisions, *orders, *fills, *equity_points]:
        _equal(row["run_id"], run["run_id"], "result run identity")
        if "dataset_id" in row:
            _equal(row["dataset_id"], run["dataset_id"], "result dataset identity")
    expected = reference_run(candles, run)
    events = expected["events"]
    _equal(len(decisions), len(events), "decision count")
    _equal(len(equity_points), len(events), "equity count")
    expected_fills = [row["fill"] for row in events if row["fill"] is not None]
    _equal(len(orders), len(expected["orders"]), "order count")
    _equal(len(fills), len(expected_fills), "fill count")
    for stored, event in zip(decisions, events, strict=True):
        wanted = event["decision"]
        for field in ("candle_index", "signal_time_utc", "information_prefix_index", "previous_side", "current_side",
                "signal", "action", "reason_code", "candle_fingerprint", "settings_hash"):
            _equal(stored[field], wanted[field], "decision " + field)
        for field in ("short_sma", "long_sma"):
            _equal(_rational(stored, field), wanted[field], field)
        _equal(json.loads(stored["information_json"]), wanted["information"], "decision evidence")
    for stored, event in zip(equity_points, events, strict=True):
        wanted = event["equity"]
        _equal(stored["candle_is_complete"], 1, "completed equity candle")
        for field in ("candle_index", "event_key", "valuation_time_utc", "quantity"):
            _equal(stored[field], wanted[field], "equity " + field)
        for field in ("valuation_price", "cash", "market_value", "equity", "peak_equity"):
            _equal(_number(stored[field + "_dec"]), wanted[field], field)
        for field in ("average_cost", "realized_pnl", "unrealized_pnl", "total_pnl", "drawdown"):
            _equal(_rational(stored, field), wanted[field], field)
    decision_ids = {row["candle_index"]: row["decision_id"] for row in decisions}
    order_ids = {}
    for stored, wanted in zip(orders, expected["orders"], strict=True):
        order_ids[wanted["order_index"]] = stored["order_id"]
        _equal(stored["decision_id"], decision_ids[wanted["submitted_after_candle_index"]], "order decision")
        _equal(stored["symbol"], "AAPL", "order symbol")
        for field in ("action", "requested_quantity", "signal_time_utc", "submitted_after_candle_index", "status", "reason_code"):
            _equal(stored[field], wanted[field], "order " + field)
    for stored, wanted in zip(fills, expected_fills, strict=True):
        _equal(stored["order_id"], order_ids[wanted["order_index"]], "fill order")
        for field in ("candle_index", "side", "quantity", "signal_time_utc", "execution_time_utc", "execution_observed_at_utc", "position_after"):
            _equal(stored[field], wanted[field], "fill " + field)
        for field in ("price", "fees", "cash_after"):
            _equal(_number(stored[field + "_dec"]), wanted[field], "fill " + field)
        for field in ("average_cost_after", "realized_pnl_after"):
            _equal(_rational(stored, field), wanted[field], "fill " + field)
    summary = expected["result"]["summary"]
    for field in ("final_cash", "final_equity"):
        _equal(_number(run[field + "_dec"]), summary[field], field)
    _equal(run["final_quantity"], summary["final_quantity"], "final quantity")
    for field in ("final_average_cost", "realized_pnl", "unrealized_pnl", "absolute_return", "percentage_return", "maximum_drawdown"):
        _equal(_rational(run, field), summary[field], field)
    last = events[-1]["equity"]
    return {"run_id": str(run["run_id"]), "dataset_id": str(run["dataset_id"]),
        "decisions": [{**{key: row["decision"][key] for key in ("candle_index", "signal", "action", "reason_code")},
            "short_sma": _exact(row["decision"]["short_sma"]), "long_sma": _exact(row["decision"]["long_sma"])} for row in events],
        "orders": copy.deepcopy(expected["orders"]),
        "fills": [{**{key: row[key] for key in ("order_index", "candle_index", "side", "quantity", "signal_time_utc", "execution_time_utc", "execution_observed_at_utc")},
            "price": str(row["price"])} for row in expected_fills],
        "equity": [str(row["equity"]["equity"]) for row in events],
        "signal_counts": dict(Counter(row["decision"]["signal"] for row in events)),
        "action_counts": dict(Counter(row["decision"]["action"] for row in events)),
        "cash": str(summary["final_cash"]), "quantity": summary["final_quantity"],
        "average_cost": None if summary["final_average_cost"] is None else str(summary["final_average_cost"]),
        "realized": str(summary["realized_pnl"]), "unrealized": str(summary["unrealized_pnl"]),
        "total": str(last["total_pnl"]), "equity_final": str(summary["final_equity"]),
        "absolute_return": str(summary["absolute_return"]), "percentage_return": _exact(summary["percentage_return"]),
        "maximum_drawdown": _exact(summary["maximum_drawdown"])}


def _assert_dataset_identity(dataset, candles):
    normalized = [{key: (bool(row[key]) if key == "is_complete" else row[key]) for key in (
        "candle_index", "timestamp_utc", "end_time_utc", "available_at_utc", "open_dec", "high_dec",
        "low_dec", "close_dec", "volume", "is_complete", "candle_fingerprint")} for row in candles]
    protocol_hash = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True,
        separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()
    for row in normalized:
        _equal(row["candle_fingerprint"], protocol_hash({key: value for key, value in row.items()
            if key != "candle_fingerprint"}), "stored candle fingerprint")
    _equal(dataset["candle_count"], len(candles), "dataset count")
    _equal(dataset["first_candle_utc"], candles[0]["timestamp_utc"], "first candle identity")
    _equal(dataset["last_candle_utc"], candles[-1]["timestamp_utc"], "last candle identity")
    _equal(dataset["content_hash"], protocol_hash(normalized), "dataset content identity")
    provenance = {key: dataset[key] for key in ("origin_type", "source_name", "symbol", "interval",
        "requested_interval", "adjustment", "source_timezone", "normalized_timezone",
        "requested_start_utc", "requested_end_utc")}
    provenance.update(metadata=json.loads(dataset["metadata_json"]),
        actual_start_utc=candles[0]["timestamp_utc"], actual_end_utc=candles[-1]["end_time_utc"])
    _equal(dataset["provenance_hash"], protocol_hash(provenance), "dataset provenance identity")


def reference_evidence(path):
    """Audit a quiescent v2 snapshot with immutable read-only SQLite access."""
    path = Path(path).resolve()
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        tables = {}
        for table in (*RESULT_TABLES, *MANUAL_TABLES):
            names = [row[1] for row in db.execute("PRAGMA table_info(" + table + ")")]
            tables[table] = [dict(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY " + ",".join(names))]
        for dataset in tables["historical_datasets"]:
            candles = sorted((row for row in tables["historical_candles"] if row["dataset_id"] == dataset["dataset_id"]),
                key=lambda row: row["candle_index"])
            _assert_dataset_identity(dataset, candles)
        independent = []
        for run in tables["backtest_runs"]:
            if run["status"] != "completed":
                continue
            select = lambda table: sorted((row for row in tables[table] if row["run_id"] == run["run_id"]),
                key=lambda row: row[{"backtest_decisions": "candle_index", "backtest_orders": "order_id",
                    "backtest_fills": "fill_id", "backtest_equity_points": "candle_index"}[table]])
            candles = sorted((row for row in tables["historical_candles"] if row["dataset_id"] == run["dataset_id"]), key=lambda row: row["candle_index"])
            independent.append(assert_saved_run(run, candles, select("backtest_decisions"), select("backtest_orders"),
                select("backtest_fills"), select("backtest_equity_points")))
        result = {"schema_version": db.execute("PRAGMA user_version").fetchone()[0],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
            "sidecars": len(list(path.parent.glob(path.name + "-*"))),
            "counts": {key: len(rows) for key, rows in tables.items()},
            "manual_counts": {key: len(tables[key]) for key in MANUAL_TABLES},
            "manual_sha256": _digest({key: tables[key] for key in MANUAL_TABLES}),
            "datasets_sha256": _digest({key: tables[key] for key in ("historical_datasets", "historical_candles")}),
            "dataset_identities": [{key: row[key] for key in ("dataset_id", "origin_type", "content_hash",
                "provenance_hash", "candle_count", "first_candle_utc", "last_candle_utc")} for row in tables["historical_datasets"]],
            "independent": independent}
    after = hashlib.sha256(path.read_bytes()).hexdigest()
    _equal(after, before, "read-only database hash")
    return {**result, "database_sha256": after}
