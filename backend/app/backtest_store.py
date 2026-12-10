"""Immutable candle snapshots and a separate simulated-backtest ledger.

Storage is enabled only for an explicit, existing, validated disposable v2 copy.
This adapter never initializes/migrates storage or writes any manual account table.
"""

import hashlib
import json
import math
import re
import sqlite3
import threading
from collections.abc import Mapping
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .migrations import MigrationError, guard_writable_target, validate_schema
from .paper_math import (PaperMathError, decimal_text, fraction_value, initial_state,
    money_text, parse_decimal, rational_fields, validate_quantity)
from .timeframes import INTERVAL_MINUTES, aggregate_minutes


MAX_ID = 9_223_372_036_854_775_807
HEAD_FIELDS = frozenset({"origin_type", "source_name", "symbol", "interval", "requested_interval",
    "adjustment", "source_timezone", "normalized_timezone", "requested_start_utc", "requested_end_utc",
    "metadata", "candles"})
CANDLE_FIELDS = frozenset({"candle_index", "timestamp_utc", "end_time_utc", "available_at_utc",
    "open", "high", "low", "close", "volume", "is_complete"})
RUN_FIELDS = frozenset({"request_id", "dataset_id", "content_hash", "provenance_hash", "short_window",
    "long_window", "initial_cash", "entry_quantity", "fee", "slippage"})
_UNSAFE_KEY = re.compile(r"(?i)(?:password|passwd|secret|token|cookie|credential|authorization|api.?key|private.?key|(?:^|_)(?:path|url|sql|filename|database)(?:$|_))")
_UNSAFE_TEXT = re.compile(r"(?i)(?:[a-z]:[\\/]|(?:https?|file|sqlite)://|^[/\\]|\.(?:sqlite3?|db)(?:$|[?#])|\b(?:drop\s+table|insert\s+into|select\s+.+\s+from|pragma\s+))")
_SECRET_TEXT = re.compile(r"(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{35,}|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:authorization.{0,10}bearer\s+[A-Za-z0-9._-]{12,}))")


class BacktestValidation(ValueError):
    def __init__(self, code="invalid_request"):
        self.code = code
        super().__init__(code)


class BacktestConflict(RuntimeError):
    def __init__(self, code="request_conflict"):
        self.code = code
        super().__init__(code)


class BacktestNotFound(LookupError):
    pass


class BacktestUnavailable(RuntimeError):
    pass


def _json(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise BacktestValidation() from None


def _hash(value):
    return hashlib.sha256(_json(value).encode("ascii")).hexdigest()


def _utc(value):
    if type(value) is not str or len(value) > 40:
        raise BacktestValidation("invalid_time")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        raise BacktestValidation("invalid_time") from None
    if stamp.utcoffset() != timedelta(0):
        raise BacktestValidation("invalid_time")
    return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _now(clock):
    try:
        return _utc(clock().isoformat())
    except (AttributeError, BacktestValidation):
        raise BacktestUnavailable() from None


def _id(value, *, zero=False):
    if type(value) is int:
        result = value
    elif type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,18}", value):
        result = int(value)
    else:
        raise BacktestValidation("invalid_identifier")
    if not (0 if zero else 1) <= result <= MAX_ID:
        raise BacktestValidation("invalid_identifier")
    return result


def _uuid(value):
    if type(value) is not str or len(value) != 36:
        raise BacktestValidation("invalid_request_id")
    try:
        if str(UUID(value)) != value:
            raise ValueError
    except ValueError:
        raise BacktestValidation("invalid_request_id") from None
    return value


def _digest(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise BacktestValidation("invalid_fingerprint")
    return value


def _decimal(value, *, positive=False):
    try:
        number = parse_decimal(value)
        if positive and number <= 0:
            raise PaperMathError("invalid_price")
        return decimal_text(number)
    except PaperMathError:
        raise BacktestValidation("invalid_numeric") from None


def _metadata(value):
    nodes = 0
    def visit(item, depth):
        nonlocal nodes
        nodes += 1
        if nodes > 1024 or depth > 8:
            raise BacktestValidation("metadata_limit")
        if type(item) is dict:
            for key, child in item.items():
                if type(key) is not str or not 1 <= len(key) <= 64 or not key.isprintable() or _UNSAFE_KEY.search(key):
                    raise BacktestValidation("unsafe_metadata")
                visit(child, depth + 1)
        elif type(item) is list:
            for child in item:
                visit(child, depth + 1)
        elif type(item) is str:
            if len(item) > 512 or not item.isprintable() or _UNSAFE_TEXT.search(item) or _SECRET_TEXT.search(item):
                raise BacktestValidation("unsafe_metadata")
        elif item is None or type(item) is bool:
            return
        elif type(item) is int:
            if abs(item) > MAX_ID:
                raise BacktestValidation("metadata_limit")
        elif type(item) is float:
            if not math.isfinite(item):
                raise BacktestValidation("invalid_metadata")
        else:
            raise BacktestValidation("invalid_metadata")
    if type(value) is not dict:
        raise BacktestValidation("invalid_metadata")
    visit(value, 0)
    encoded = _json(value)
    if len(encoded.encode("ascii")) > 16_384:
        raise BacktestValidation("metadata_limit")
    return json.loads(encoded)


def _exact(value):
    return None if value is None else {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def _fraction(row, name):
    return fraction_value(row[name + "_num"], row[name + "_den"])


def _number_text(value):
    if value is None:
        return "Unavailable"
    try:
        return decimal_text(value)
    except PaperMathError:
        return str(value)


def _percent(value):
    try:
        return decimal_text(value) + "%"
    except PaperMathError:
        scaled, remainder = divmod(abs(value.numerator) * 1_000_000, value.denominator)
        if remainder * 2 > value.denominator or remainder * 2 == value.denominator and scaled % 2:
            scaled += 1
        whole, part = divmod(scaled, 1_000_000)
        text = f"{whole}.{part:06d}".rstrip("0").rstrip(".")
        return ("-" if value < 0 and scaled else "") + text + "%"


def _validate_dataset(payload, *, historical=False):
    """Validate every fact and canonical identity before an import transaction."""
    if not isinstance(payload, Mapping) or set(payload) != HEAD_FIELDS:
        raise BacktestValidation("invalid_dataset")
    value = dict(payload)
    if any(type(value[key]) is not str for key in ("origin_type", "symbol", "interval", "requested_interval", "adjustment", "normalized_timezone")):
        raise BacktestValidation("invalid_dataset")
    expected_origin = "historical_yahoo" if historical else "constructed"
    if value["origin_type"] != expected_origin or value["symbol"] != "AAPL":
        raise BacktestValidation("unsupported_dataset")
    if historical and (value["source_name"] != "yahoo_finance" or value["interval"] != "1d"
            or value["adjustment"] != "unadjusted"):
        raise BacktestValidation("unsupported_dataset")
    if value["interval"] not in INTERVAL_MINUTES or value["requested_interval"] != value["interval"]:
        raise BacktestValidation("unsupported_interval")
    source = value["source_name"]
    if (type(source) is not str or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,63}", source) is None
            or source != source.strip() or _UNSAFE_TEXT.search(source) or _SECRET_TEXT.search(source)):
        raise BacktestValidation("invalid_source")
    if value["adjustment"] not in {"unadjusted", "adjusted", "not_applicable"} or value["normalized_timezone"] != "UTC":
        raise BacktestValidation("invalid_provenance")
    timezone = value["source_timezone"]
    if type(timezone) is not str or len(timezone) > 64 or _UNSAFE_TEXT.search(timezone):
        raise BacktestValidation("invalid_timezone")
    try:
        ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise BacktestValidation("invalid_timezone") from None
    value["requested_start_utc"], value["requested_end_utc"] = _utc(value["requested_start_utc"]), _utc(value["requested_end_utc"])
    if value["requested_start_utc"] >= value["requested_end_utc"]:
        raise BacktestValidation("invalid_range")
    value["metadata"] = _metadata(value["metadata"])
    if historical:
        _uuid(value["metadata"].get("import_request_id"))
        retrieved = _utc(value["metadata"].get("retrieved_at_utc"))
        if (value["requested_start_utc"] != "2025-01-01T05:00:00.000000Z"
                or value["requested_end_utc"] != "2026-01-01T05:00:00.000000Z"):
            raise BacktestValidation("unsupported_range")
    if type(value["candles"]) is not list or not 1 <= len(value["candles"]) <= 10_000:
        raise BacktestValidation("invalid_candle_count")
    candles, previous_index, previous_stamp, previous_end = [], -1, None, None
    for item in value["candles"]:
        if not isinstance(item, Mapping) or set(item) != CANDLE_FIELDS:
            raise BacktestValidation("invalid_candle")
        if type(item["candle_index"]) is not int:
            raise BacktestValidation("invalid_candle_index")
        index = _id(item["candle_index"], zero=True)
        stamp, end, available = (_utc(item[key]) for key in ("timestamp_utc", "end_time_utc", "available_at_utc"))
        if index <= previous_index or previous_stamp is not None and stamp <= previous_stamp:
            raise BacktestValidation("unordered_candles")
        if end <= stamp or available < end or previous_end is not None and stamp < previous_end:
            raise BacktestValidation("invalid_candle_time")
        if stamp < value["requested_start_utc"] or end > value["requested_end_utc"]:
            raise BacktestValidation("candle_outside_range")
        if item["is_complete"] is not True:
            raise BacktestValidation("incomplete_candle")
        if historical and available > retrieved:
            raise BacktestValidation("incomplete_candle")
        prices = {key + "_dec": _decimal(item[key], positive=True) for key in ("open", "high", "low", "close")}
        exact = {key: parse_decimal(number) for key, number in prices.items()}
        if not exact["low_dec"] <= min(exact["open_dec"], exact["close_dec"]) <= max(exact["open_dec"], exact["close_dec"]) <= exact["high_dec"]:
            raise BacktestValidation("invalid_ohlc")
        volume = item["volume"]
        if volume is not None and (type(volume) is not int or not 0 <= volume <= MAX_ID):
            raise BacktestValidation("invalid_volume")
        # Reuse the existing exchange-aligned bucket calculation for bounds only.
        # The supplied historical OHLC facts are never reconstructed as minute data.
        try:
            result = aggregate_minutes([{"timestamp": stamp, "open": 1, "high": 1, "low": 1, "close": 1, "volume": None}],
                interval=value["interval"], as_of=datetime.fromisoformat(end))
            details = result["metadata"][0]
            expected_start = _utc(details["timestamp"])
            expected_end = _utc((datetime.fromisoformat(expected_start) + timedelta(minutes=details["expected_minutes"])).isoformat())
            if stamp != expected_start or end != expected_end:
                raise ValueError
        except (ValueError, IndexError, KeyError, OverflowError):
            raise BacktestValidation("unaligned_candle") from None
        normalized = {"candle_index": index, "timestamp_utc": stamp, "end_time_utc": end,
            "available_at_utc": available, **prices, "volume": volume, "is_complete": True}
        normalized["candle_fingerprint"] = _hash(normalized)
        candles.append(normalized)
        previous_index, previous_stamp, previous_end = index, stamp, end
    value["candles"] = candles
    value["content_hash"] = _hash(candles)
    value["provenance_hash"] = _hash({key: value[key] for key in HEAD_FIELDS - {"candles"}} | {
        "actual_start_utc": candles[0]["timestamp_utc"], "actual_end_utc": candles[-1]["end_time_utc"]})
    return value


def validate_dataset(payload):
    """The public raw-data importer accepts explicitly constructed facts only."""
    return _validate_dataset(payload)


class BacktestStore:
    def __init__(self, path, *, clock=lambda: datetime.now(UTC)):
        self.path, self.clock = Path(path).resolve(), clock
        self._run_lock = threading.RLock()
        with self._connection():
            pass

    @contextmanager
    def _connection(self, *, write=False):
        try:
            target = guard_writable_target(self.path)
            with target.open("rb") as stream:
                header = stream.read(20)
            if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\1\1":
                raise BacktestUnavailable()
            with closing(sqlite3.connect(target.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                    uri=True, autocommit=True, timeout=1)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                if not write:
                    db.execute("PRAGMA query_only=ON")
                validate_schema(db, versions=(2,))
                if not write:
                    db.execute("BEGIN")
                try:
                    yield db
                finally:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
        except (OSError, sqlite3.Error, MigrationError):
            raise BacktestUnavailable() from None

    @contextmanager
    def _transaction(self, phase):
        with self._connection(write=True) as db:
            db.execute("BEGIN IMMEDIATE")
            yield db
            self._before_commit(db, phase)
            db.execute("COMMIT")

    def _before_commit(self, db, phase):
        """Failure seam; the active transaction always rolls back on failure."""

    @staticmethod
    def _page(limit, cursor):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise BacktestValidation("invalid_limit")
        return limit, -1 if cursor is None else _id(cursor, zero=True)

    @staticmethod
    def _dataset(db, identity):
        row = db.execute("SELECT * FROM historical_datasets WHERE dataset_id=?", (identity,)).fetchone()
        if row is None:
            raise BacktestNotFound()
        result = dict(row)
        result["dataset_id"] = str(row["dataset_id"])
        try:
            result["metadata"] = _metadata(json.loads(result.pop("metadata_json")))
            if (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,63}", result["source_name"]) is None
                    or _UNSAFE_TEXT.search(result["source_name"]) or _SECRET_TEXT.search(result["source_name"])):
                raise BacktestValidation()
            if _UNSAFE_TEXT.search(result["source_timezone"]):
                raise BacktestValidation()
        except (ValueError, TypeError):
            raise BacktestUnavailable() from None
        result["actual_start_utc"] = row["first_candle_utc"]
        result["actual_end_utc"] = db.execute("SELECT MAX(end_time_utc) FROM historical_candles WHERE dataset_id=?", (identity,)).fetchone()[0]
        result["simulated"] = True
        return result

    def import_dataset(self, payload):
        return self._import_dataset(validate_dataset(payload))

    def import_historical(self, snapshot):
        """Import an owned, normalized adapter envelope; this is not an HTTP API.

        One immutable snapshot retains its stable request UUID on every retry.
        Retrieval time is original provenance; import time is this server's clock.
        """
        from .historical_yahoo import HistoricalSnapshot
        if type(snapshot) is not HistoricalSnapshot:
            raise BacktestValidation("invalid_historical_snapshot")
        payload = snapshot.payload
        if not isinstance(payload, Mapping) or not isinstance(payload.get("metadata"), Mapping):
            raise BacktestValidation("invalid_historical_snapshot")
        metadata = dict(payload["metadata"])
        if set(metadata) & {"import_request_id", "retrieved_at_utc"}:
            raise BacktestValidation("invalid_historical_snapshot")
        metadata.update(import_request_id=_uuid(snapshot.request_id), retrieved_at_utc=_utc(snapshot.retrieved_at_utc))
        value = _validate_dataset({**payload, "metadata": metadata}, historical=True)
        return self._import_dataset(value, retrieved_at_utc=metadata["retrieved_at_utc"])

    def _import_dataset(self, value, *, retrieved_at_utc=None):
        with self._transaction("import") as db:
            if value["origin_type"] == "historical_yahoo":
                previous = db.execute("""SELECT dataset_id,content_hash,provenance_hash FROM historical_datasets
                    WHERE origin_type='historical_yahoo' AND json_extract(metadata_json,'$.import_request_id')=?""",
                    (value["metadata"]["import_request_id"],)).fetchall()
                if len(previous) > 1:
                    raise BacktestUnavailable()
                if previous:
                    if (previous[0]["content_hash"] != value["content_hash"]
                            or previous[0]["provenance_hash"] != value["provenance_hash"]):
                        raise BacktestConflict("import_request_conflict")
                    return self._dataset(db, previous[0]["dataset_id"])
            row = db.execute("SELECT dataset_id FROM historical_datasets WHERE content_hash=? AND provenance_hash=?",
                (value["content_hash"], value["provenance_hash"])).fetchone()
            if row is not None:
                return self._dataset(db, row[0])
            fields = {key: value[key] for key in HEAD_FIELDS - {"candles", "metadata"}}
            fields.update(first_candle_utc=value["candles"][0]["timestamp_utc"], last_candle_utc=value["candles"][-1]["timestamp_utc"],
                retrieved_at_utc=retrieved_at_utc, imported_at_utc=_now(self.clock), candle_count=len(value["candles"]),
                content_hash=value["content_hash"], provenance_hash=value["provenance_hash"], metadata_json=_json(value["metadata"]), recorded_prefix_id=None)
            names = list(fields)
            identity = db.execute("INSERT INTO historical_datasets (" + ",".join(names) + ") VALUES (" + ",".join("?" for _ in names) + ")", tuple(fields.values())).lastrowid
            for candle in value["candles"]:
                record = {"dataset_id": identity, **candle, "is_complete": 1}
                names = list(record)
                db.execute("INSERT INTO historical_candles (" + ",".join(names) + ") VALUES (" + ",".join("?" for _ in names) + ")", tuple(record.values()))
            return self._dataset(db, identity)

    def datasets(self, *, limit=100, cursor=None):
        limit, cursor = self._page(limit, cursor)
        with self._connection() as db:
            rows = db.execute("SELECT dataset_id FROM historical_datasets WHERE dataset_id>? ORDER BY dataset_id LIMIT ?", (cursor, limit + 1)).fetchall()
            return {"available": True, "simulated": True, "items": [self._dataset(db, row[0]) for row in rows[:limit]],
                "next_cursor": str(rows[limit - 1][0]) if len(rows) > limit else None}

    @staticmethod
    def _run_dto(db, identity):
        row = db.execute("SELECT * FROM backtest_runs WHERE run_id=?", (identity,)).fetchone()
        if row is None:
            raise BacktestNotFound()
        value = {key: row[key] for key in ("request_id", "engine_version", "status", "created_at_utc", "finished_at_utc", "failure_code")}
        value.update(run_id=str(identity), dataset_id=str(row["dataset_id"]), simulated=True,
            dataset=BacktestStore._dataset(db, row["dataset_id"]),
            settings={key: row[key] for key in ("short_window", "long_window", "initial_cash_dec", "entry_quantity", "fee_dec", "slippage_dec", "currency")})
        count = lambda table: db.execute("SELECT COUNT(*) FROM " + table + " WHERE run_id=?", (identity,)).fetchone()[0]
        statuses = {r[0]: r[1] for r in db.execute("SELECT status,COUNT(*) FROM backtest_orders WHERE run_id=? GROUP BY status", (identity,))}
        value["counts"] = {"orders": sum(statuses.values()), "filled_orders": statuses.get("filled", 0),
            "rejected_orders": statuses.get("rejected", 0), "unfilled_orders": statuses.get("unfilled", 0),
            "fills": count("backtest_fills"), "decisions": count("backtest_decisions"), "equity_points": count("backtest_equity_points")}
        value["summary"] = None
        if row["status"] == "completed":
            rationals = {key: _fraction(row, key) for key in ("final_average_cost", "realized_pnl", "unrealized_pnl", "absolute_return", "percentage_return", "maximum_drawdown")}
            total = rationals["realized_pnl"] + rationals["unrealized_pnl"]
            value["summary"] = {key: row[key] for key in ("final_cash_dec", "final_quantity", "final_equity_dec")}
            value["summary"].update({key: _exact(number) for key, number in rationals.items()}, total_pnl=_exact(total),
                open_position=row["final_quantity"] > 0,
                display={"final_cash": money_text(parse_decimal(row["final_cash_dec"])),
                    "final_average_cost": _number_text(rationals["final_average_cost"]),
                    "final_equity": money_text(parse_decimal(row["final_equity_dec"])), "total_pnl": money_text(total),
                    **{key: money_text(rationals[key]) for key in ("realized_pnl", "unrealized_pnl", "absolute_return")},
                    "percentage_return": _percent(rationals["percentage_return"]),
                    "maximum_drawdown": _percent(rationals["maximum_drawdown"] * 100)})
        return value

    def get_run(self, run_id):
        identity = _id(run_id)
        with self._connection() as db:
            return self._run_dto(db, identity)

    def runs(self, *, limit=100, cursor=None, dataset_id=None, request_id=None):
        limit, cursor = self._page(limit, cursor)
        if dataset_id is not None:
            dataset_id = _id(dataset_id)
        if request_id is not None:
            request_id = _uuid(request_id)
        with self._connection() as db:
            rows = db.execute("""SELECT run_id FROM backtest_runs WHERE run_id>?
                AND (? IS NULL OR dataset_id=?) AND (? IS NULL OR request_id=?) ORDER BY run_id LIMIT ?""",
                (cursor, dataset_id, dataset_id, request_id, request_id, limit + 1)).fetchall()
            return {"available": True, "simulated": True, "items": [self._run_dto(db, row[0]) for row in rows[:limit]],
                "next_cursor": str(rows[limit - 1][0]) if len(rows) > limit else None}

    def _children(self, run_id, table, key, *, limit=100, cursor=None):
        identity, (limit, cursor) = _id(run_id), self._page(limit, cursor)
        with self._connection() as db:
            self._run_dto(db, identity)
            rows = db.execute("SELECT * FROM " + table + " WHERE run_id=? AND " + key + ">? ORDER BY " + key + " LIMIT ?", (identity, cursor, limit + 1)).fetchall()
            items = []
            for row in rows[:limit]:
                item = dict(row)
                for field in ("run_id", "dataset_id", "decision_id", "order_id", "fill_id"):
                    if field in item:
                        item[field] = str(item[field])
                if table == "backtest_decisions":
                    item["information"] = json.loads(item.pop("information_json"))
                    short_sma, long_sma = _fraction(row, "short_sma"), _fraction(row, "long_sma")
                    item["short_sma"], item["long_sma"] = _exact(short_sma), _exact(long_sma)
                    item["chart_short_sma"] = None if short_sma is None else float(short_sma)
                    item["chart_long_sma"] = None if long_sma is None else float(long_sma)
                    if any(value is not None and not math.isfinite(value)
                            for value in (item["chart_short_sma"], item["chart_long_sma"])):
                        raise BacktestUnavailable()
                    item["display"] = {key: _number_text(_fraction(row, key)) for key in ("short_sma", "long_sma")}
                elif table == "backtest_fills":
                    item["average_cost_after"] = _exact(_fraction(row, "average_cost_after"))
                    item["realized_pnl_after"] = _exact(_fraction(row, "realized_pnl_after"))
                    item["display"] = {"price": money_text(parse_decimal(row["price_dec"])), "cash_after": money_text(parse_decimal(row["cash_after_dec"])),
                        "average_cost_after": _number_text(_fraction(row, "average_cost_after")), "realized_pnl_after": money_text(_fraction(row, "realized_pnl_after"))}
                elif table == "backtest_equity_points":
                    numbers = {key: _fraction(row, key) for key in ("average_cost", "realized_pnl", "unrealized_pnl", "total_pnl", "drawdown")}
                    item.update({key: _exact(number) for key, number in numbers.items()})
                    item["chart_value"] = float(parse_decimal(row["equity_dec"]))
                    if not 0 <= numbers["drawdown"] <= 1:
                        raise BacktestUnavailable()
                    item["chart_drawdown_value"] = float(numbers["drawdown"] * 100)
                    if not math.isfinite(item["chart_drawdown_value"]):
                        raise BacktestUnavailable()
                    item["display"] = {key: money_text(parse_decimal(row[key + "_dec"])) for key in ("cash", "market_value", "equity", "peak_equity")}
                    item["display"].update(average_cost=_number_text(numbers["average_cost"]),
                        drawdown=_percent(numbers["drawdown"] * 100),
                        **{key: money_text(numbers[key]) for key in ("realized_pnl", "unrealized_pnl", "total_pnl")})
                items.append(item)
            return {"run_id": str(identity), "items": items, "next_cursor": str(rows[limit - 1][key]) if len(rows) > limit else None}

    def decisions(self, run_id, **page):
        return self._children(run_id, "backtest_decisions", "decision_id", **page)

    def candles(self, run_id, *, limit=100, cursor=None):
        """Return the immutable saved candles selected by a saved simulated run."""
        identity, (limit, cursor) = _id(run_id), self._page(limit, cursor)
        with self._connection() as db:
            run = self._run_dto(db, identity)
            dataset_id = _id(run["dataset_id"])
            rows = db.execute("""SELECT * FROM historical_candles WHERE dataset_id=?
                AND candle_index>? ORDER BY candle_index LIMIT ?""",
                (dataset_id, cursor, limit + 1)).fetchall()
            items = []
            for row in rows[:limit]:
                item = dict(row)
                item["run_id"] = str(identity)
                item["dataset_id"] = str(dataset_id)
                item["is_complete"] = row["is_complete"] == 1
                if not item["is_complete"]:
                    raise BacktestUnavailable()
                for name in ("open", "high", "low", "close"):
                    item["chart_" + name] = float(parse_decimal(row[name + "_dec"]))
                    if not math.isfinite(item["chart_" + name]):
                        raise BacktestUnavailable()
                items.append(item)
            return {"run_id": str(identity), "dataset_id": str(dataset_id), "items": items,
                "next_cursor": str(rows[limit - 1]["candle_index"]) if len(rows) > limit else None}

    def orders(self, run_id, **page):
        return self._children(run_id, "backtest_orders", "order_id", **page)

    def fills(self, run_id, **page):
        return self._children(run_id, "backtest_fills", "fill_id", **page)

    def equity(self, run_id, **page):
        return self._children(run_id, "backtest_equity_points", "candle_index", **page)

    @staticmethod
    def _insert(db, table, record):
        names = list(record)
        return db.execute("INSERT INTO " + table + " (" + ",".join(names) + ") VALUES (" + ",".join("?" for _ in names) + ")", tuple(record.values())).lastrowid

    @staticmethod
    def _run_payload(payload):
        if not isinstance(payload, Mapping) or set(payload) != RUN_FIELDS:
            raise BacktestValidation()
        value = dict(payload)
        value["request_id"] = _uuid(value["request_id"])
        value["dataset_id"] = str(_id(value["dataset_id"]))
        value["content_hash"], value["provenance_hash"] = _digest(value["content_hash"]), _digest(value["provenance_hash"])
        if type(value["initial_cash"]) not in (str, int):
            raise BacktestValidation("invalid_initial_cash")
        for key in ("initial_cash", "fee", "slippage"):
            value[key] = _decimal(value[key])
        return value

    @staticmethod
    def _settings(value):
        from .indicators import IndicatorValidationError, validate_windows
        try:
            validate_windows(value["short_window"], value["long_window"])
            initial_state(value["initial_cash"])
            validate_quantity(value["entry_quantity"])
        except (PaperMathError, IndicatorValidationError):
            raise BacktestValidation("invalid_settings") from None
        if value["fee"] != "0" or value["slippage"] != "0":
            raise BacktestValidation("unsupported_costs")
        return {key: value[key] for key in ("short_window", "long_window", "initial_cash", "entry_quantity", "fee", "slippage")}

    @staticmethod
    def _verified_candles(db, dataset_id, content_hash, provenance_hash):
        dataset = BacktestStore._dataset(db, dataset_id)
        if dataset["content_hash"] != content_hash or dataset["provenance_hash"] != provenance_hash:
            raise BacktestConflict("dataset_identity_conflict")
        rows = [dict(row) for row in db.execute("SELECT * FROM historical_candles WHERE dataset_id=? ORDER BY candle_index", (dataset_id,))]
        payload = {key: dataset[key] for key in HEAD_FIELDS - {"candles"}}
        payload["candles"] = [{key: (bool(row[key]) if key == "is_complete" else row[key]) for key in CANDLE_FIELDS - {"open", "high", "low", "close"}}
            | {key: row[key + "_dec"] for key in ("open", "high", "low", "close")} for row in rows]
        try:
            historical = dataset["origin_type"] == "historical_yahoo"
            verified = _validate_dataset(payload, historical=historical)
            if historical and dataset["retrieved_at_utc"] != verified["metadata"]["retrieved_at_utc"]:
                raise BacktestValidation()
        except BacktestValidation:
            raise BacktestUnavailable() from None
        if (verified["content_hash"] != content_hash or verified["provenance_hash"] != provenance_hash
                or dataset["candle_count"] != len(rows)
                or any(row["candle_fingerprint"] != candle["candle_fingerprint"] for row, candle in zip(rows, verified["candles"], strict=True))):
            raise BacktestUnavailable()
        return verified["candles"]

    def _persist_step(self, run_id, dataset_id, event, order_ids):
        """Commit only this revealed candle's complete evidence together."""
        with self._transaction("candle") as db:
            resolved = event.get("resolved_order")
            if resolved is not None:
                changed = db.execute("UPDATE backtest_orders SET status=?,reason_code=? WHERE run_id=? AND order_id=? AND status='pending'",
                    (resolved["status"], resolved.get("reason_code"), run_id, order_ids[resolved["order_index"]]))
                if changed.rowcount != 1:
                    raise BacktestUnavailable()
            fill = event.get("fill")
            if fill is not None:
                record = {key: fill[key] for key in ("candle_index", "side", "quantity", "signal_time_utc", "execution_time_utc", "execution_observed_at_utc", "position_after")}
                record.update(run_id=run_id, dataset_id=dataset_id, order_id=order_ids[fill["order_index"]],
                    **{key + "_dec": decimal_text(fill[key]) for key in ("price", "fees", "cash_after")},
                    **rational_fields("average_cost_after", fill["average_cost_after"]),
                    **rational_fields("realized_pnl_after", fill["realized_pnl_after"]))
                self._insert(db, "backtest_fills", record)
            point = event["equity"]
            record = {key: point[key] for key in ("candle_index", "event_key", "valuation_time_utc", "quantity")}
            record.update(run_id=run_id, dataset_id=dataset_id, candle_is_complete=1,
                **{key + "_dec": decimal_text(point[key]) for key in ("valuation_price", "cash", "market_value", "equity", "peak_equity")})
            for key in ("average_cost", "realized_pnl", "unrealized_pnl", "total_pnl", "drawdown"):
                record.update(rational_fields(key, point[key]))
            self._insert(db, "backtest_equity_points", record)
            decision = event["decision"]
            record = {key: decision[key] for key in ("candle_index", "signal_time_utc", "information_prefix_index",
                "previous_side", "current_side", "signal", "action", "reason_code", "candle_fingerprint", "settings_hash")}
            record.update(run_id=run_id, dataset_id=dataset_id, information_json=_json(decision["information"]),
                **rational_fields("short_sma", decision["short_sma"]), **rational_fields("long_sma", decision["long_sma"]))
            decision_id = self._insert(db, "backtest_decisions", record)
            order = event.get("new_order")
            if order is not None:
                record = {key: order[key] for key in ("action", "requested_quantity", "signal_time_utc", "submitted_after_candle_index")}
                record.update(run_id=run_id, decision_id=decision_id, symbol="AAPL", status="pending", reason_code=None)
                order_ids[order["order_index"]] = self._insert(db, "backtest_orders", record)

    def run(self, payload):
        from .backtest_engine import BacktestEngine, ENGINE_VERSION
        value = self._run_payload(payload)
        request_hash = _hash({"operation": "backtest", **value})
        with self._run_lock:
            with self._transaction("create_run") as db:
                repeat = db.execute("SELECT run_id,request_hash FROM backtest_runs WHERE request_id=?", (value["request_id"],)).fetchone()
                if repeat is not None:
                    if repeat["request_hash"] != request_hash:
                        raise BacktestConflict()
                    return self._run_dto(db, repeat["run_id"])
                settings = self._settings(value)
                candles = self._verified_candles(db, int(value["dataset_id"]), value["content_hash"], value["provenance_hash"])
                record = {"request_id": value["request_id"], "request_hash": request_hash, "dataset_id": int(value["dataset_id"]),
                    "engine_version": ENGINE_VERSION, "status": "running", "short_window": value["short_window"],
                    "long_window": value["long_window"], "initial_cash_dec": value["initial_cash"], "entry_quantity": value["entry_quantity"],
                    "currency": "USD", "fee_dec": "0", "slippage_dec": "0", "created_at_utc": _now(self.clock)}
                run_id = self._insert(db, "backtest_runs", record)
            try:
                engine = BacktestEngine(settings)
                order_ids = {}
                for candle in candles:
                    self._persist_step(run_id, int(value["dataset_id"]), engine.step(candle), order_ids)
                result = engine.finish()
                with self._transaction("finish") as db:
                    unfilled = result.get("unfilled_order")
                    if unfilled is not None:
                        changed = db.execute("UPDATE backtest_orders SET status='unfilled',reason_code='no_next_candle' WHERE run_id=? AND order_id=? AND status='pending'", (run_id, order_ids[unfilled["order_index"]]))
                        if changed.rowcount != 1:
                            raise BacktestUnavailable()
                    summary = result["summary"]
                    fields = {"status": "completed", "finished_at_utc": _now(self.clock), "failure_code": None,
                        "final_quantity": summary["final_quantity"],
                        **{key + "_dec": decimal_text(summary[key]) for key in ("final_cash", "final_equity")}}
                    for key in ("final_average_cost", "realized_pnl", "unrealized_pnl", "absolute_return", "percentage_return", "maximum_drawdown"):
                        fields.update(rational_fields(key, summary[key]))
                    db.execute("UPDATE backtest_runs SET " + ",".join(name + "=?" for name in fields) + " WHERE run_id=?", (*fields.values(), run_id))
            except Exception as error:
                # A failed candle rolled back above; only earlier valid complete
                # events remain. Never manufacture terminal metrics from them.
                code = "numeric_limit" if getattr(error, "code", None) == "numeric_limit" else "execution_failed"
                with self._transaction("failed") as db:
                    db.execute("UPDATE backtest_runs SET status='failed',failure_code=?,finished_at_utc=? WHERE run_id=?", (code, _now(self.clock), run_id))
            return self.get_run(str(run_id))
