"""Disposable constructed backtests and an independent raw-SQL/Fraction oracle."""

import argparse
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from app.migrations import guard_writable_target, migrate_database, validate_schema
from app.observations import ObservationStore


START = datetime.fromisoformat("2026-11-09T14:30:00Z")
SOURCE = "constructed_backtest_test"
SOURCE_FILENAME = "constructed-source.sqlite"
REFERENCE = (
    (12, 14, 11, 13), (12, 13, 9, 10), (9, 10, 6, 7),
    (8, 14, 7, 13), (14, 20, 13, 19), (8, 9, 6, 7),
    (6, 7, "0.5", 1), (12, 14, 11, 13), (14, 20, 13, 19),
    (18, 21, 17, 20), (18, 19, "0.5", 1),
)


def utc(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def dataset_payload():
    """Return a fresh, explicitly constructed, public-safe eleven-candle input."""
    candles = []
    for index, (opened, high, low, close) in enumerate(REFERENCE, 1):
        timestamp = START + timedelta(minutes=index - 1)
        end = timestamp + timedelta(minutes=1)
        candles.append({"candle_index": index, "timestamp_utc": utc(timestamp),
            "end_time_utc": utc(end), "available_at_utc": utc(end),
            "open": str(opened), "high": str(high), "low": str(low), "close": str(close),
            "volume": None if index == 2 else 0 if index == 1 else 100,
            "is_complete": True})
    return {"origin_type": "constructed", "source_name": SOURCE, "symbol": "AAPL", "interval": "1m",
        "requested_interval": "1m", "adjustment": "unadjusted", "source_timezone": "UTC",
        "normalized_timezone": "UTC", "requested_start_utc": utc(START),
        "requested_end_utc": utc(START + timedelta(minutes=11)),
        "metadata": {"description": "Constructed 11-candle SMA reference", "missing_bar_policy": "no_fabrication"},
        "candles": candles}


def _owned_path(path):
    path = Path(path).resolve()
    backend = Path(__file__).resolve().parents[1]
    if (path.name != "constructed.sqlite" or path.parent.parent != backend
            or not path.parent.name.startswith(("backtest-smoke-", "backtest-probe-"))):
        raise ValueError("Choose an owned disposable backtest fixture directory.")
    return path


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def seed_backtest_fixture(path):
    """Create only a generated source and its explicitly migrated disposable copy."""
    path = _owned_path(path)
    source = path.with_name(SOURCE_FILENAME)
    if path.exists() or source.exists():
        raise ValueError("The disposable backtest fixture already exists.")
    source.touch(exist_ok=False)
    path.touch(exist_ok=False)
    source, path = guard_writable_target(source), guard_writable_target(path)
    ObservationStore(source)
    before = _hash(source)
    shutil.copyfile(source, path)
    assert _hash(path) == before
    migrate_database(path)
    assert _hash(source) == before


def _rational(row, prefix):
    numerator, denominator = row[prefix + "_num"], row[prefix + "_den"]
    return None if numerator is None else Fraction(int(numerator), int(denominator))


def _exact(value):
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def independent_run(run, candles, decisions, orders, fills, equity_points):
    """Derive every result from saved facts, without production strategy/math code."""
    cash = initial = Fraction(Decimal(run["initial_cash_dec"]))
    quantity, average, realized = 0, None, Fraction(0)
    short_window, long_window = run["short_window"], run["long_window"]
    prior_side = None
    pending = None
    closes, expected_equity, expected_orders, expected_fills, expected_decisions = [], [], [], [], []
    peak, maximum_drawdown = initial, Fraction(0)
    for candle, decision, point in zip(candles, decisions, equity_points, strict=True):
        index = candle["candle_index"]
        opened, close = (Fraction(Decimal(candle[key])) for key in ("open_dec", "close_dec"))
        if pending is not None and candle["timestamp_utc"] >= pending["signal_time_utc"]:
            assert index > pending["index"]
            amount = pending["quantity"]
            action = pending["action"]
            if action == "buy":
                assert cash >= amount * opened
                average = (quantity * (average or 0) + amount * opened) / (quantity + amount)
                cash -= amount * opened
                quantity += amount
            else:
                assert average is not None and quantity >= amount
                cash += amount * opened
                realized += amount * (opened - average)
                quantity -= amount
                if not quantity:
                    average = None
            expected_fills.append({"signal_candle": pending["index"], "execution_candle": index,
                "side": "buy" if action == "buy" else "sell", "quantity": amount, "price": str(opened),
                "signal_time_utc": pending["signal_time_utc"], "execution_time_utc": candle["timestamp_utc"],
                "execution_observed_at_utc": candle["available_at_utc"]})
            pending["status"] = "filled"
            pending = None
        market_value = quantity * close
        unrealized = quantity * (close - average) if quantity else Fraction(0)
        equity = cash + market_value
        peak = max(peak, equity)
        drawdown = (peak - equity) / peak
        maximum_drawdown = max(maximum_drawdown, drawdown)
        assert point["candle_index"] == index and point["candle_is_complete"] == 1
        assert Fraction(Decimal(point["cash_dec"])) == cash and point["quantity"] == quantity
        assert _rational(point, "average_cost") == average
        assert Fraction(Decimal(point["market_value_dec"])) == market_value
        assert Fraction(Decimal(point["equity_dec"])) == equity
        assert _rational(point, "realized_pnl") == realized
        assert _rational(point, "unrealized_pnl") == unrealized
        assert _rational(point, "total_pnl") == realized + unrealized == equity - initial
        assert Fraction(Decimal(point["peak_equity_dec"])) == peak
        assert _rational(point, "drawdown") == drawdown
        expected_equity.append(str(equity))
        closes.append(close)
        short = sum(closes[-short_window:], Fraction(0)) / short_window if len(closes) >= short_window else None
        long = sum(closes[-long_window:], Fraction(0)) / long_window if len(closes) >= long_window else None
        previous = prior_side
        signal = "warmup" if long is None else "none"
        if long is not None:
            current = "above" if short > long else "below" if short < long else prior_side
            if prior_side is not None and current != prior_side:
                signal = "up" if current == "above" else "down"
            prior_side = current
        action = "wait" if long is None else "hold" if quantity else "wait"
        if pending is None and signal == "up" and quantity == 0:
            action = "buy"
        elif pending is None and signal == "down" and quantity > 0:
            action = "close"
        assert decision["candle_index"] == decision["information_prefix_index"] == index
        assert _rational(decision, "short_sma") == short and _rational(decision, "long_sma") == long
        assert decision["previous_side"] == previous and decision["current_side"] == prior_side
        assert decision["signal"] == signal and decision["action"] == action
        assert decision["candle_fingerprint"] == candle["candle_fingerprint"]
        assert decision["signal_time_utc"] == candle["available_at_utc"]
        assert isinstance(decision["reason_code"], str) and decision["reason_code"]
        expected_decisions.append({"candle_index": index, "short_sma": _exact(short), "long_sma": _exact(long),
            "previous_side": previous, "current_side": prior_side, "signal": signal, "action": action})
        if action in {"buy", "close"}:
            pending = {"index": index, "action": action,
                "quantity": run["entry_quantity"] if action == "buy" else quantity,
                "signal_time_utc": candle["available_at_utc"], "status": "pending"}
            expected_orders.append(pending)
    if pending:
        pending["status"] = "unfilled"
        pending["reason"] = "no_next_candle"
    assert len(orders) == len(expected_orders) and len(fills) == len(expected_fills)
    for stored, expected in zip(orders, expected_orders, strict=True):
        assert (stored["submitted_after_candle_index"], stored["action"], stored["requested_quantity"], stored["status"]) == (
            expected["index"], expected["action"], expected["quantity"], expected["status"])
        if expected["status"] == "unfilled":
            assert stored["reason_code"] == "no_next_candle"
    for stored, expected in zip(fills, expected_fills, strict=True):
        assert stored["candle_index"] == expected["execution_candle"]
        assert (stored["side"], stored["quantity"], str(Fraction(Decimal(stored["price_dec"])))) == (
            expected["side"], expected["quantity"], expected["price"])
        for key in ("signal_time_utc", "execution_time_utc", "execution_observed_at_utc"):
            assert stored[key] == expected[key]
    absolute = equity - initial
    percent = absolute / initial * 100
    assert Fraction(Decimal(run["final_cash_dec"])) == cash and run["final_quantity"] == quantity
    assert _rational(run, "final_average_cost") == average
    assert _rational(run, "realized_pnl") == realized and _rational(run, "unrealized_pnl") == unrealized
    assert Fraction(Decimal(run["final_equity_dec"])) == equity
    assert _rational(run, "absolute_return") == absolute and _rational(run, "percentage_return") == percent
    assert _rational(run, "maximum_drawdown") == maximum_drawdown
    return {"run_id": str(run["run_id"]), "equity": expected_equity, "decisions": expected_decisions,
        "orders": expected_orders, "fills": expected_fills, "cash": str(cash), "quantity": quantity,
        "average_cost": str(average) if average is not None else None, "realized": str(realized),
        "unrealized": str(unrealized), "total": str(realized + unrealized), "equity_final": str(equity),
        "absolute_return": str(absolute), "percentage_return": _exact(percent), "maximum_drawdown": _exact(maximum_drawdown)}


def fixture_evidence(path):
    path = guard_writable_target(_owned_path(path))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        rows = lambda table, order: [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}")]
        tables = {table: rows(table, order) for table, order in (
            ("historical_datasets", "dataset_id"), ("historical_candles", "dataset_id,candle_index"),
            ("backtest_runs", "run_id"), ("backtest_decisions", "run_id,candle_index"),
            ("backtest_orders", "run_id,order_id"), ("backtest_fills", "run_id,fill_id"),
            ("backtest_equity_points", "run_id,candle_index"))}
        manual = {table: rows(table, "1") for table in ("observations", "indicator_configurations",
            "paper_accounts", "paper_positions", "paper_orders", "paper_fills", "paper_pnl_snapshots")}
        independent = []
        for run in tables["backtest_runs"]:
            if run["status"] != "completed":
                continue
            select = lambda key: [row for row in tables[key] if row["run_id"] == run["run_id"]]
            candles = [row for row in tables["historical_candles"] if row["dataset_id"] == run["dataset_id"]]
            independent.append(independent_run(run, candles, select("backtest_decisions"), select("backtest_orders"),
                select("backtest_fills"), select("backtest_equity_points")))
        result = {"schema_version": db.execute("PRAGMA user_version").fetchone()[0],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
            "sidecars": len(list(path.parent.glob(path.name + "-*"))), "tables": tables,
            "manual_counts": {key: len(value) for key, value in manual.items()}, "manual_sha256": _digest(manual),
            "independent": independent, "source_sha256": _hash(path.with_name(SOURCE_FILENAME)),
            "datasets_sha256": _digest({key: tables[key] for key in ("historical_datasets", "historical_candles")})}
    return {**result, "database_sha256": _hash(path)}


def create_backtest_test_app():
    """Enable only an owned disposable backtest copy and deny external sockets."""
    database = guard_writable_target(_owned_path(os.environ["BACKTEST_TEST_DB"]))
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as check:
        check.execute("PRAGMA query_only=ON")
        validate_schema(check, versions=(2,))
    from app.main import create_app

    app = create_app(database_path=database, backtest_database_path=database,
        clock=lambda: START + timedelta(days=1))
    network = {"external_network_attempts": 0}
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex
    original_lifespan = app.router.lifespan_context

    def permit_local(address):
        if isinstance(address, tuple) and address:
            if address[0] == "localhost":
                return
            try:
                if ipaddress.ip_address(address[0]).is_loopback:
                    return
            except ValueError:
                pass
        network["external_network_attempts"] += 1
        raise OSError("External network is disabled for this constructed check.")

    def local_connect(connection, address):
        permit_local(address)
        return original_connect(connection, address)

    def local_connect_ex(connection, address):
        permit_local(address)
        return original_connect_ex(connection, address)

    @asynccontextmanager
    async def guarded_lifespan(application):
        with patch.object(socket.socket, "connect", local_connect), patch.object(socket.socket, "connect_ex", local_connect_ex):
            async with original_lifespan(application):
                yield

    app.router.lifespan_context = guarded_lifespan

    @app.get("/api/backtest-fixture/network")
    async def network_evidence():
        return {**network, "source": SOURCE, "data_mode": "constructed", "live_feed": "off"}

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "inspect", "payload"))
    parser.add_argument("path", type=Path, nargs="?")
    args = parser.parse_args()
    if args.action == "payload":
        print(json.dumps(dataset_payload()))
        return
    if args.path is None:
        parser.error("An owned fixture path is required.")
    if args.action == "create":
        seed_backtest_fixture(args.path)
    print(json.dumps(fixture_evidence(args.path)))


if __name__ == "__main__":
    main()
