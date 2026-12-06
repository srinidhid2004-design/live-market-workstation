"""One exact, transactional service for explicitly simulated account actions.

Only trusted backend stream/replay coordinators construct StreamSnapshot objects
or call process_observation. Browser requests never choose execution row IDs.
"""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from .migrations import MigrationError, guard_writable_target, validate_schema
from .observations import StoredObservation, decode_stored_observation
from .indicators import candle_fingerprint
from .paper_math import (
    AccountState, PaperMathError, decimal_text, fill, fraction_value,
    initial_state, money_text, parse_decimal, rational_fields, validate_quantity, valuation,
)


MAX_VERSION = 9_223_372_036_854_775_807
MAX_ACCOUNTS_PER_SOURCE_MODE = 1000
SAFE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
HASH = re.compile(r"[a-f0-9]{64}")
INTERVALS = {"1m", "5m", "15m", "1h", "1d"}
MODES = {"live", "constructed", "replay"}
SIMULATED_LABEL = "Simulated account \u2014 no real orders"
FILL_RULE = "A simulated accepted order fills once at the next eligible observed price after submission, with zero fees."
PNL_LABEL = "Simulated P&L \u2014 no real orders"


class PaperValidation(ValueError):
    def __init__(self, code="invalid_request"):
        self.code = code
        super().__init__(code)


class PaperConflict(RuntimeError):
    def __init__(self, code="request_conflict"):
        self.code = code
        super().__init__(code)


class PaperNotFound(LookupError):
    pass


class PaperUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class StreamSnapshot:
    source: str
    data_mode: str
    evaluated_at: datetime
    symbol: str = "AAPL"
    interval: str = "1m"
    observation_id: int | None = None
    source_watermark: datetime | None = None
    price: object | None = None
    replay_start: datetime | None = None
    replay_end: datetime | None = None
    generation: str | int | None = None
    evidence: dict = field(default_factory=dict)


def _json(value):
    try:
        result = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise PaperValidation("invalid_basis") from None
    if len(result) > 16_384:
        raise PaperValidation("invalid_basis")
    return result


def _hash(value):
    return hashlib.sha256(_json(value).encode("ascii")).hexdigest()


def _identity(value):
    if not isinstance(value, str) or SAFE_ID.fullmatch(value) is None:
        raise PaperValidation()
    return value


def _opaque(value):
    if type(value) is int and 0 < value <= MAX_VERSION:
        return value
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) and int(value) <= MAX_VERSION:
        return int(value)
    raise PaperNotFound()


def _version(value):
    if type(value) is not int or not 0 <= value <= MAX_VERSION:
        raise PaperValidation("invalid_position_version")
    return value


def _time(value):
    try:
        result = datetime.fromisoformat(value) if isinstance(value, str) else value
        if not isinstance(result, datetime) or result.utcoffset() != timedelta(0):
            raise ValueError
        return result.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        raise PaperValidation("invalid_evaluation_time") from None


def _utc(value):
    return _time(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _pair(value):
    if value is None:
        return None
    fields = rational_fields("value", value)
    return {"numerator": fields["value_num"], "denominator": fields["value_den"]}


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 64 or not value.strip().isprintable():
        raise PaperValidation("invalid_name")
    return value.strip()


def _snapshot(value):
    if not isinstance(value, StreamSnapshot):
        raise PaperConflict("context_unavailable")
    if (not isinstance(value.source, str) or not 1 <= len(value.source) <= 64
            or value.source != value.source.strip() or not value.source.isprintable()
            or not isinstance(value.data_mode, str) or value.data_mode not in MODES
            or value.symbol != "AAPL" or not isinstance(value.interval, str) or value.interval not in INTERVALS):
        raise PaperConflict("context_unavailable")
    _time(value.evaluated_at)
    if value.observation_id is not None:
        _opaque(value.observation_id)
    if value.source_watermark is not None:
        _time(value.source_watermark)
    if value.data_mode == "replay":
        if value.replay_start is None or value.replay_end is None or _time(value.replay_end) <= _time(value.replay_start):
            raise PaperConflict("context_unavailable")
    elif value.replay_start is not None or value.replay_end is not None:
        raise PaperConflict("context_unavailable")
    _json(value.evidence)
    return value


def _insert(db, table, values):
    if table not in {"paper_accounts", "paper_positions", "paper_orders", "paper_fills", "paper_pnl_snapshots"}:
        raise PaperUnavailable()
    fields = ",".join(values)
    markers = ",".join(":" + key for key in values)
    return db.execute(f"INSERT INTO {table} ({fields}) VALUES ({markers})", values).lastrowid


def _next_version(value):
    if type(value) is not int or not 0 <= value < MAX_VERSION:
        raise PaperConflict("numeric_limit")
    return value + 1


class PaperStore:
    """Shared action, persistence and trusted-event boundary; never auto-migrates."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve()
        with self._connection():
            pass

    @contextmanager
    def _connection(self, *, write=False) -> Iterator[sqlite3.Connection]:
        try:
            path = guard_writable_target(self.path)
            with path.open("rb") as stream:
                header = stream.read(20)
            if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\1\1":
                raise PaperUnavailable()
            with closing(sqlite3.connect(path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                                         uri=True, autocommit=True, timeout=1)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                if not write:
                    db.execute("PRAGMA query_only=ON")
                    db.execute("BEGIN")
                try:
                    validate_schema(db, versions=(2,))
                    yield db
                finally:
                    if not write and db.in_transaction:
                        db.execute("ROLLBACK")
        except (sqlite3.Error, OSError, MigrationError) as error:
            raise PaperUnavailable() from error

    @contextmanager
    def _transaction(self, phase):
        with self._connection(write=True) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                self._before_commit(db, phase)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def _before_commit(self, db, phase):
        """Owned rollback seam used only by deterministic transaction tests."""

    @staticmethod
    def _rows(db, account_id):
        account = db.execute("SELECT * FROM paper_accounts WHERE account_id=?", (account_id,)).fetchone()
        if account is None:
            raise PaperNotFound()
        position = db.execute("SELECT * FROM paper_positions WHERE account_id=?", (account_id,)).fetchone()
        if position is None:
            raise PaperUnavailable()
        return account, position

    @staticmethod
    def _state(account, position):
        return AccountState(parse_decimal(account["cash_dec"]), position["quantity"],
            fraction_value(position["average_cost_num"], position["average_cost_den"]),
            fraction_value(account["realized_pnl_num"], account["realized_pnl_den"]))

    @staticmethod
    def _order(row):
        if row is None:
            return None
        result = dict(row)
        for field in ("order_id", "account_id", "submitted_after_observation_id"):
            result[field] = str(result[field]) if result[field] is not None else None
        result["basis_context"] = json.loads(result.pop("basis_context_json"))
        result["simulated"] = True
        return result

    @staticmethod
    def _fill(row):
        if row is None:
            return None
        result = dict(row)
        for field in ("fill_id", "account_id", "order_id", "observation_id"):
            result[field] = str(result[field])
        for field in ("average_cost_after", "realized_pnl_after"):
            result[field] = _pair(fraction_value(result.pop(field + "_num"), result.pop(field + "_den")))
        result["price_display"] = money_text(parse_decimal(result["price_dec"]))
        result["simulated"] = True
        return result

    def _account(self, db, account, position):
        state = self._state(account, position)
        pending = db.execute("SELECT * FROM paper_orders WHERE account_id=? AND status='pending'", (account["account_id"],)).fetchone()
        result = {key: account[key] for key in (
            "name", "currency", "state", "context_id", "creation_request_id", "data_mode", "symbol", "initial_cash_dec", "cash_dec",
            "created_at_utc", "archived_at_utc", "replay_start_utc", "replay_end_utc", "latest_executable_source_time_utc", "evaluated_at_utc", "state_version",
        )}
        result.update({"account_id": str(account["account_id"]), "source": account["source_name"],
            "quantity": position["quantity"], "position_version": position["position_version"],
            "average_cost": _pair(state.average_cost), "realized_pnl": _pair(state.realized_pnl),
            "cash_display": money_text(state.cash), "average_cost_display": money_text(state.average_cost) if state.average_cost is not None else None,
            "realized_pnl_display": money_text(state.realized_pnl),
            "last_processed_observation_id": str(account["last_processed_observation_id"]) if account["last_processed_observation_id"] is not None else None,
            "pending_order": self._order(pending), "pending_order_count": int(pending is not None),
            "simulated": True, "label": SIMULATED_LABEL, "fill_rule": FILL_RULE})
        result["supersedes_account_id"] = str(account["supersedes_account_id"]) if account["supersedes_account_id"] is not None else None
        result["valuation"] = self._current_valuation(db, account, position, state)
        return result

    @staticmethod
    def _valuation_interval(db, account_id):
        order = db.execute("SELECT basis_context_json,basis_context_hash FROM paper_orders WHERE account_id=? ORDER BY order_id DESC LIMIT 1", (account_id,)).fetchone()
        if order is not None:
            basis = json.loads(order["basis_context_json"])
            interval = basis.get("interval")
            if _hash(basis) != order["basis_context_hash"] or not isinstance(interval, str) or interval not in INTERVALS:
                raise PaperUnavailable()
            return interval
        row = db.execute("SELECT interval FROM paper_pnl_snapshots WHERE account_id=? AND event_type='completed_candle' ORDER BY snapshot_id DESC LIMIT 1", (account_id,)).fetchone()
        return row["interval"] if row is not None else "1m"

    def valuation_interval(self, account_id):
        with self._connection() as db:
            identity = _opaque(account_id)
            self._rows(db, identity)
            return self._valuation_interval(db, identity)

    @staticmethod
    def _latest_mark(db, account_id):
        return db.execute("""SELECT * FROM paper_pnl_snapshots WHERE account_id=?
            ORDER BY valuation_time_utc DESC,snapshot_id DESC LIMIT 1""", (account_id,)).fetchone()

    def _current_valuation(self, db, account, position, state):
        mark = self._latest_mark(db, account["account_id"])
        available = state.quantity == 0 or mark is not None
        result = {"available": available, "simulated": True, "label": PNL_LABEL,
            "interval": mark["interval"] if mark is not None else None,
            "valuation_interval": self._valuation_interval(db, account["account_id"]),
            "valuation_source": mark["valuation_source"] if mark is not None else None,
            "valuation_time_utc": mark["valuation_time_utc"] if mark is not None else None,
            "valuation_price_dec": mark["valuation_price_dec"] if mark is not None else None,
            "valuation_price_display": money_text(parse_decimal(mark["valuation_price_dec"])) if mark is not None else None,
            "market_value_dec": None, "equity_dec": None, "unrealized_pnl": None, "total_pnl": None,
            "market_value_display": None, "equity_display": None, "unrealized_pnl_display": None, "total_pnl_display": None}
        if not available:
            return result
        if state.quantity == 0:
            market_value, equity, unrealized, total = 0, state.cash, 0, state.realized_pnl
        else:
            computed = valuation(state, parse_decimal(mark["valuation_price_dec"]))
            market_value, equity, unrealized, total = computed.market_value, computed.equity, computed.unrealized_pnl, computed.total_pnl
        result.update({"market_value_dec": decimal_text(market_value), "equity_dec": decimal_text(equity),
            "unrealized_pnl": _pair(unrealized), "total_pnl": _pair(total),
            "market_value_display": money_text(market_value), "equity_display": money_text(equity),
            "unrealized_pnl_display": money_text(unrealized), "total_pnl_display": money_text(total)})
        return result

    @staticmethod
    def _pnl(row, account):
        result = dict(row)
        for field in ("snapshot_id", "account_id", "fill_id", "observed_prefix_id"):
            result[field] = str(result[field]) if result[field] is not None else None
        for field in ("average_cost", "realized_pnl", "unrealized_pnl", "total_pnl"):
            value = fraction_value(result.pop(field + "_num"), result.pop(field + "_den"))
            result[field] = _pair(value)
            result[field + "_display"] = money_text(value) if value is not None else None
        for field in ("valuation_price", "cash", "market_value", "equity"):
            result[field + "_display"] = money_text(parse_decimal(result[field + "_dec"]))
        result.update({"simulated": True, "label": PNL_LABEL, "source": account["source_name"],
            "data_mode": account["data_mode"], "context_id": account["context_id"]})
        return result

    @staticmethod
    def _scope(account, snapshot):
        snapshot = _snapshot(snapshot)
        if (account["source_name"] != snapshot.source or account["data_mode"] != snapshot.data_mode
                or account["symbol"] != snapshot.symbol
                or account["replay_start_utc"] != (_utc(snapshot.replay_start) if snapshot.replay_start else None)
                or account["replay_end_utc"] != (_utc(snapshot.replay_end) if snapshot.replay_end else None)):
            raise PaperConflict("context_unavailable")
        return snapshot

    @staticmethod
    def _basis(account, position, snapshot):
        snapshot = PaperStore._scope(account, snapshot)
        evidence = {"candle_fingerprint": None, "configuration_id": None, "configuration_version": None,
            "dataset_id": None, "dataset_fingerprint": None, "availability": "not_applicable", **snapshot.evidence}
        return {**evidence, "account_id": str(account["account_id"]), "context_id": account["context_id"],
            "position_version": position["position_version"], "source": snapshot.source, "data_mode": snapshot.data_mode,
            "symbol": snapshot.symbol, "interval": snapshot.interval, "generation": snapshot.generation,
            "evaluation_time": _utc(snapshot.evaluated_at),
            "observation_watermark": str(snapshot.observation_id) if snapshot.observation_id is not None else None,
            "source_time_watermark": _utc(snapshot.source_watermark) if snapshot.source_watermark else None,
            "replay_start": _utc(snapshot.replay_start) if snapshot.replay_start else None,
            "replay_end": _utc(snapshot.replay_end) if snapshot.replay_end else None}

    def basis(self, account_id, snapshot):
        with self._connection() as db:
            account, position = self._rows(db, _opaque(account_id))
            if account["state"] != "active":
                raise PaperConflict("account_archived")
            value = self._basis(account, position, snapshot)
            return {"basis_context": value, "basis_context_hash": _hash(value), "evaluation_time": value["evaluation_time"]}

    def create_account(self, payload: Mapping, snapshot: StreamSnapshot):
        required = {"request_id", "name", "source", "data_mode", "symbol"}
        if not isinstance(payload, Mapping) or not required <= payload.keys() or not set(payload) <= required | {"initial_cash", "replay_start", "replay_end"}:
            raise PaperValidation()
        value = dict(payload)
        value["request_id"] = _identity(value["request_id"])
        value["name"] = _name(value["name"])
        if type(value.get("initial_cash", "1000")) not in (str, int):
            raise PaperValidation("invalid_initial_cash")
        try:
            state = initial_state(value.get("initial_cash", "1000"))
        except PaperMathError as error:
            raise PaperValidation(error.code) from None
        value["initial_cash"] = decimal_text(state.cash)
        if (not isinstance(value["source"], str) or not 1 <= len(value["source"]) <= 64
                or not value["source"].isprintable() or value["source"] != value["source"].strip()
                or not isinstance(value["data_mode"], str) or value["data_mode"] not in MODES or value["symbol"] != "AAPL"):
            raise PaperValidation()
        if value["data_mode"] == "replay":
            if not {"replay_start", "replay_end"} <= value.keys():
                raise PaperValidation()
            value["replay_start"], value["replay_end"] = _utc(value["replay_start"]), _utc(value["replay_end"])
            if value["replay_end"] <= value["replay_start"]:
                raise PaperValidation()
        elif {"replay_start", "replay_end"} & value.keys():
            raise PaperValidation()
        request_hash = _hash(value)
        with self._transaction("create") as db:
            existing = db.execute("SELECT * FROM paper_accounts WHERE creation_request_id=?", (value["request_id"],)).fetchone()
            if existing is not None:
                if existing["creation_request_hash"] != request_hash:
                    raise PaperConflict("request_conflict")
                return self._account(db, *self._rows(db, existing["account_id"]))
            snapshot = _snapshot(snapshot)
            if (value["source"] != snapshot.source or value["data_mode"] != snapshot.data_mode
                    or value["symbol"] != snapshot.symbol
                    or value.get("replay_start") != (_utc(snapshot.replay_start) if snapshot.replay_start else None)
                    or value.get("replay_end") != (_utc(snapshot.replay_end) if snapshot.replay_end else None)):
                raise PaperConflict("context_unavailable")
            count = db.execute("SELECT count(*) FROM paper_accounts WHERE source_name=? AND data_mode=?",
                (value["source"], value["data_mode"])).fetchone()[0]
            if count >= MAX_ACCOUNTS_PER_SOURCE_MODE:
                raise PaperConflict("account_limit")
            identity = _insert(db, "paper_accounts", {
                "creation_request_id": value["request_id"], "creation_request_hash": request_hash, "name": value["name"],
                "currency": "USD", "state": "active", "supersedes_account_id": None,
                "created_at_utc": _utc(snapshot.evaluated_at), "archived_at_utc": None,
                "source_name": snapshot.source, "symbol": snapshot.symbol, "data_mode": snapshot.data_mode, "context_id": uuid4().hex,
                "replay_start_utc": _utc(snapshot.replay_start) if snapshot.replay_start else None,
                "replay_end_utc": _utc(snapshot.replay_end) if snapshot.replay_end else None,
                "initial_cash_dec": decimal_text(state.cash), "cash_dec": decimal_text(state.cash),
                **rational_fields("realized_pnl", state.realized_pnl),
                "last_processed_observation_id": snapshot.observation_id,
                "latest_executable_source_time_utc": _utc(snapshot.source_watermark) if snapshot.source_watermark else None,
                "evaluated_at_utc": _utc(snapshot.evaluated_at), "state_version": 0,
            })
            _insert(db, "paper_positions", {"account_id": identity, "position_version": 0, "symbol": "AAPL", "quantity": 0,
                **rational_fields("average_cost", None), "last_fill_id": None})
            return self._account(db, *self._rows(db, identity))

    def get_account(self, account_id):
        with self._connection() as db:
            return self._account(db, *self._rows(db, _opaque(account_id)))

    def by_creation_request(self, request_id):
        request_id = _identity(request_id)
        with self._connection() as db:
            row = db.execute("SELECT account_id FROM paper_accounts WHERE creation_request_id=?", (request_id,)).fetchone()
            if row is None:
                raise PaperNotFound()
            return self._account(db, *self._rows(db, row["account_id"]))

    def read_observation(self, observation_id):
        """Read one trusted coordinator-selected ID, never a browser-selected row."""
        identity = _opaque(observation_id)
        with self._connection() as db:
            row = db.execute("SELECT * FROM observations WHERE observation_id=?", (identity,)).fetchone()
            if row is None:
                raise PaperNotFound()
            return decode_stored_observation(row)

    def read_prefix(self, source, observation_id):
        """Restore only an authority-owned source prefix, never discover its max ID."""
        if not isinstance(source, str) or not 1 <= len(source) <= 64 or source != source.strip() or not source.isprintable():
            raise PaperValidation()
        if observation_id is None:
            return []
        identity = _opaque(observation_id)
        with self._connection() as db:
            rows = db.execute("""SELECT * FROM observations WHERE source_name=? AND ticker='AAPL'
                AND observation_id<=? ORDER BY observation_id""", (source, identity)).fetchall()
            return [decode_stored_observation(row) for row in rows]

    @staticmethod
    def _page(limit, cursor):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise PaperValidation()
        return limit, _opaque(cursor) if cursor is not None else 0

    def list_accounts(self, *, limit=100, cursor=None, source=None, data_mode=None):
        limit, after = self._page(limit, cursor)
        if source is not None and (not isinstance(source, str) or not 1 <= len(source) <= 64):
            raise PaperValidation()
        if data_mode is not None and (not isinstance(data_mode, str) or data_mode not in MODES):
            raise PaperValidation()
        with self._connection() as db:
            rows = db.execute("""SELECT account_id FROM paper_accounts WHERE account_id>?
                AND (? IS NULL OR source_name=?) AND (? IS NULL OR data_mode=?)
                ORDER BY account_id LIMIT ?""", (after, source, source, data_mode, data_mode, limit + 1)).fetchall()
            items = [self._account(db, *self._rows(db, row["account_id"])) for row in rows[:limit]]
            return {"items": items, "next_cursor": items[-1]["account_id"] if len(rows) > limit else None}

    def _history(self, table, account_id, limit, cursor):
        limit, after = self._page(limit, cursor)
        identity = _opaque(account_id)
        field = "order_id" if table == "paper_orders" else "fill_id"
        decoder = self._order if table == "paper_orders" else self._fill
        with self._connection() as db:
            self._rows(db, identity)
            rows = db.execute(f"SELECT * FROM {table} WHERE account_id=? AND {field}>? ORDER BY {field} LIMIT ?", (identity, after, limit + 1)).fetchall()
            items = [decoder(row) for row in rows[:limit]]
            return {"items": items, "next_cursor": items[-1][field] if len(rows) > limit else None}

    def orders(self, account_id, *, limit=100, cursor=None):
        return self._history("paper_orders", account_id, limit, cursor)

    def fills(self, account_id, *, limit=100, cursor=None):
        return self._history("paper_fills", account_id, limit, cursor)

    def pnl(self, account_id, *, limit=100, cursor=None):
        limit, after = self._page(limit, cursor)
        identity = _opaque(account_id)
        with self._connection() as db:
            account, _ = self._rows(db, identity)
            rows = db.execute("SELECT * FROM paper_pnl_snapshots WHERE account_id=? AND snapshot_id>? ORDER BY snapshot_id LIMIT ?",
                (identity, after, limit + 1)).fetchall()
            items = [self._pnl(row, account) for row in rows[:limit]]
            return {"items": items, "next_cursor": items[-1]["snapshot_id"] if len(rows) > limit else None}

    @staticmethod
    def _reset_payload(payload):
        if not isinstance(payload, Mapping):
            raise PaperValidation()
        if payload.get("confirm") != "archive_and_create":
            raise PaperValidation("confirmation_required")
        required = {"request_id", "confirm", "name", "expected_state_version"}
        if not required <= payload.keys() or not set(payload) <= required | {"initial_cash"}:
            raise PaperValidation()
        value = dict(payload)
        value["request_id"], value["name"] = _identity(value["request_id"]), _name(value["name"])
        expected = value["expected_state_version"]
        if type(expected) is not int or not 0 <= expected <= MAX_VERSION:
            raise PaperValidation("invalid_state_version")
        if type(value.get("initial_cash", "1000")) not in (str, int):
            raise PaperValidation("invalid_initial_cash")
        try:
            value["initial_cash"] = decimal_text(initial_state(value.get("initial_cash", "1000")).cash)
        except PaperMathError as error:
            raise PaperValidation(error.code) from None
        return value

    def reset(self, account_id, payload, snapshot=None):
        identity = _opaque(account_id)
        value = self._reset_payload(payload)
        request_hash = _hash({"kind": "paper_account_reset", "old_account_id": str(identity), "request": value})
        with self._transaction("reset") as db:
            account, _ = self._rows(db, identity)
            existing = db.execute("SELECT * FROM paper_accounts WHERE creation_request_id=?", (value["request_id"],)).fetchone()
            if existing is not None:
                if existing["creation_request_hash"] != request_hash or existing["supersedes_account_id"] != identity:
                    raise PaperConflict("request_conflict")
                return {"old_account_id": str(identity), "account": self._account(db, *self._rows(db, existing["account_id"]))}
            if db.execute("SELECT 1 FROM paper_orders WHERE account_id=? AND request_id=?", (identity, value["request_id"])).fetchone():
                raise PaperConflict("request_conflict")
            if account["state"] != "active":
                raise PaperConflict("account_archived")
            if account["state_version"] != value["expected_state_version"]:
                raise PaperConflict("stale_state_version")
            snapshot = self._scope(account, snapshot)
            count = db.execute("SELECT count(*) FROM paper_accounts WHERE source_name=? AND data_mode=?",
                (account["source_name"], account["data_mode"])).fetchone()[0]
            if count >= MAX_ACCOUNTS_PER_SOURCE_MODE:
                raise PaperConflict("account_limit")
            stamp, version = _utc(snapshot.evaluated_at), _next_version(account["state_version"])
            db.execute("UPDATE paper_orders SET status='cancelled',rejection_code='account_reset',resolved_at_utc=? WHERE account_id=? AND status='pending'", (stamp, identity))
            db.execute("UPDATE paper_accounts SET state='archived',archived_at_utc=?,evaluated_at_utc=?,state_version=? WHERE account_id=?", (stamp, stamp, version, identity))
            fresh = initial_state(value["initial_cash"])
            new_id = _insert(db, "paper_accounts", {
                "creation_request_id": value["request_id"], "creation_request_hash": request_hash, "name": value["name"],
                "currency": "USD", "state": "active", "supersedes_account_id": identity,
                "created_at_utc": stamp, "archived_at_utc": None, "source_name": account["source_name"], "symbol": "AAPL",
                "data_mode": account["data_mode"], "context_id": uuid4().hex,
                "replay_start_utc": account["replay_start_utc"], "replay_end_utc": account["replay_end_utc"],
                "initial_cash_dec": decimal_text(fresh.cash), "cash_dec": decimal_text(fresh.cash),
                **rational_fields("realized_pnl", fresh.realized_pnl), "last_processed_observation_id": snapshot.observation_id,
                "latest_executable_source_time_utc": _utc(snapshot.source_watermark) if snapshot.source_watermark else None,
                "evaluated_at_utc": stamp, "state_version": 0,
            })
            _insert(db, "paper_positions", {"account_id": new_id, "position_version": 0, "symbol": "AAPL", "quantity": 0,
                **rational_fields("average_cost", None), "last_fill_id": None})
            return {"old_account_id": str(identity), "account": self._account(db, *self._rows(db, new_id))}

    def by_request(self, account_id, request_id):
        identity, request_id = _opaque(account_id), _identity(request_id)
        with self._connection() as db:
            self._rows(db, identity)
            order = db.execute("SELECT * FROM paper_orders WHERE account_id=? AND request_id=?", (identity, request_id)).fetchone()
            if order is None:
                raise PaperNotFound()
            linked = db.execute("SELECT * FROM paper_fills WHERE order_id=?", (order["order_id"],)).fetchone()
            return {"order": self._order(order), "fill": self._fill(linked)}

    @staticmethod
    def _action_payload(payload):
        if (not isinstance(payload, Mapping) or not isinstance(payload.get("action"), str)
                or payload["action"] not in {"buy", "sell", "close", "hold", "wait"}):
            raise PaperValidation("invalid_action")
        value = dict(payload)
        action = value["action"]
        required = {"action", "context_id", "symbol"}
        optional = {"request_id", "expected_position_version", "evaluation_time", "basis_context", "basis_context_hash"}
        if action in {"buy", "sell", "close"}:
            required |= optional
            optional = set()
        if action in {"buy", "sell"}:
            required.add("quantity")
        if not required <= value.keys() or not set(value) <= required | optional:
            raise PaperValidation()
        _identity(value["context_id"])
        if value["symbol"] != "AAPL":
            raise PaperValidation()
        if "request_id" in value:
            _identity(value["request_id"])
        if "expected_position_version" in value:
            _version(value["expected_position_version"])
        if "quantity" in value:
            try:
                validate_quantity(value["quantity"])
            except PaperMathError as error:
                raise PaperValidation(error.code) from None
        if "evaluation_time" in value:
            value["evaluation_time"] = _utc(value["evaluation_time"])
        if "basis_context" in value:
            if not isinstance(value["basis_context"], dict):
                raise PaperValidation("invalid_basis")
            _json(value["basis_context"])
        if "basis_context_hash" in value and (not isinstance(value["basis_context_hash"], str)
                or HASH.fullmatch(value["basis_context_hash"]) is None
                or value["basis_context_hash"] != _hash(value.get("basis_context"))):
            raise PaperValidation("invalid_basis")
        return value

    def _outcome(self, db, identity, order):
        account, position = self._rows(db, identity)
        linked = db.execute("SELECT * FROM paper_fills WHERE order_id=?", (order["order_id"],)).fetchone()
        return {"outcome": order["status"], "order": self._order(order), "fill": self._fill(linked),
            "account": self._account(db, account, position)}

    def action(self, account_id, payload: Mapping, snapshot: StreamSnapshot | None = None):
        identity = _opaque(account_id)
        value = self._action_payload(payload)
        request_hash = _hash({"account_id": str(identity), "request": value})
        if value["action"] in {"hold", "wait"}:
            with self._connection() as db:
                account, position = self._rows(db, identity)
                if account["state"] != "active":
                    raise PaperConflict("account_archived")
                if value["context_id"] != account["context_id"]:
                    raise PaperConflict("context_unavailable")
                if "request_id" in value:
                    existing = db.execute("SELECT request_hash FROM paper_orders WHERE account_id=? AND request_id=?", (identity, value["request_id"])).fetchone()
                    if existing is not None:
                        raise PaperConflict("request_conflict")
                return {"outcome": "unchanged", "action": value["action"], "order": None, "fill": None,
                    "account": self._account(db, account, position)}
        with self._transaction("accept") as db:
            account, position = self._rows(db, identity)
            existing = db.execute("SELECT * FROM paper_orders WHERE account_id=? AND request_id=?", (identity, value["request_id"])).fetchone()
            if existing is not None:
                if existing["request_hash"] != request_hash:
                    raise PaperConflict("request_conflict")
                return self._outcome(db, identity, existing)
            if account["state"] != "active":
                raise PaperConflict("account_archived")
            if value["context_id"] != account["context_id"]:
                raise PaperConflict("context_unavailable")
            snapshot = self._scope(account, snapshot)
            if (account["last_processed_observation_id"] is not None
                    and (snapshot.observation_id is None or snapshot.observation_id < account["last_processed_observation_id"])):
                raise PaperConflict("context_unavailable")
            if value["expected_position_version"] != position["position_version"]:
                raise PaperConflict("stale_position_version")
            if db.execute("SELECT 1 FROM paper_orders WHERE account_id=? AND status='pending'", (identity,)).fetchone():
                raise PaperConflict("pending_order_exists")
            quantity = position["quantity"] if value["action"] == "close" else value["quantity"]
            if not quantity:
                raise PaperConflict("no_position")
            basis = value["basis_context"]
            expected = self._basis(account, position, snapshot)
            if (basis.get("evaluation_time") != value["evaluation_time"]
                    or _time(value["evaluation_time"]) > _time(snapshot.evaluated_at)
                    or {k: v for k, v in basis.items() if k != "evaluation_time"} != {k: v for k, v in expected.items() if k != "evaluation_time"}):
                raise PaperConflict("stale_evidence")
            if snapshot.data_mode == "replay" and value["evaluation_time"] != expected["evaluation_time"]:
                raise PaperConflict("stale_evidence")
            rejection = None
            state = self._state(account, position)
            if value["action"] in {"sell", "close"} and quantity > state.quantity:
                rejection = "position_quantity_unavailable"
            elif value["action"] == "buy":
                if state.quantity + quantity > 1_000_000:
                    raise PaperConflict("numeric_limit")
                if snapshot.price is not None:
                    try:
                        quote = parse_decimal(snapshot.price)
                        if quote > 0 and quantity * quote > state.cash:
                            rejection = "insufficient_cash"
                    except PaperMathError as error:
                        raise PaperConflict(error.code) from None
            state_version = _next_version(account["state_version"])
            stored_basis = {**basis, "request_payload": value,
                "captured_observation_watermark": str(snapshot.observation_id) if snapshot.observation_id is not None else None,
                "captured_source_time_watermark": _utc(snapshot.source_watermark) if snapshot.source_watermark else None}
            stamp = _utc(snapshot.evaluated_at)
            order_id = _insert(db, "paper_orders", {
                "account_id": identity, "context_id": account["context_id"], "request_id": value["request_id"], "request_hash": request_hash,
                "symbol": "AAPL", "action": value["action"], "requested_quantity": quantity,
                "expected_position_version": value["expected_position_version"],
                "basis_context_json": _json(stored_basis), "basis_context_hash": _hash(stored_basis),
                "submitted_at_utc": stamp, "submitted_evaluation_time_utc": value["evaluation_time"],
                "submitted_after_observation_id": snapshot.observation_id,
                "submitted_source_watermark_utc": _utc(snapshot.source_watermark) if snapshot.source_watermark else None,
                "status": "rejected" if rejection else "pending", "rejection_code": rejection,
                "resolved_at_utc": stamp if rejection else None,
            })
            captured_watermark = account["latest_executable_source_time_utc"]
            if snapshot.source_watermark is not None:
                captured_watermark = max(captured_watermark or "", _utc(snapshot.source_watermark))
            db.execute("""UPDATE paper_accounts SET state_version=?,last_processed_observation_id=?,
                latest_executable_source_time_utc=?,evaluated_at_utc=? WHERE account_id=?""",
                (state_version, snapshot.observation_id, captured_watermark, stamp, identity))
            order = db.execute("SELECT * FROM paper_orders WHERE order_id=?", (order_id,)).fetchone()
            return self._outcome(db, identity, order)

    def process_completed_candle(self, account_id, context_id, candle, metadata, *, snapshot):
        """Value one trusted latest completed candle without creating an order/fill."""
        identity, context_id = _opaque(account_id), _identity(context_id)
        snapshot = _snapshot(snapshot)
        try:
            fingerprint = candle_fingerprint([candle], [metadata])
            prices = {key: parse_decimal(candle[key]) for key in ("open", "high", "low", "close")}
            if (any(price <= 0 for price in prices.values()) or prices["low"] > min(prices.values())
                    or prices["high"] < max(prices.values())):
                raise ValueError
            minutes = metadata["expected_minutes"]
            if not 1 <= minutes <= {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "1d": 1440}[snapshot.interval]:
                raise ValueError
            candle_time = _time(candle["timestamp"])
            completed_at = candle_time + timedelta(minutes=minutes)
        except PaperMathError as error:
            if error.code == "numeric_limit":
                raise PaperConflict("numeric_limit") from None
            raise PaperValidation("invalid_candle") from None
        except (ValueError, TypeError, KeyError, OverflowError):
            raise PaperValidation("invalid_candle") from None
        if snapshot.evidence.get("completed_candle_fingerprint") != fingerprint:
            raise PaperConflict("stale_evidence")
        if metadata["is_complete"] and completed_at > _time(snapshot.evaluated_at):
            raise PaperConflict("stale_evidence")
        with self._transaction("valuation") as db:
            account, position = self._rows(db, identity)
            self._scope(account, snapshot)
            if account["context_id"] != context_id:
                raise PaperConflict("context_unavailable")
            if account["state"] != "active" or not position["quantity"] or not metadata["is_complete"]:
                return self._account(db, account, position)
            if snapshot.interval != self._valuation_interval(db, identity):
                raise PaperConflict("stale_evidence")
            prefix = snapshot.observation_id
            if prefix is None or prefix != account["last_processed_observation_id"]:
                raise PaperConflict("context_unavailable")
            revealed = db.execute("SELECT source_name,ticker,receipt_time_utc FROM observations WHERE observation_id=?", (prefix,)).fetchone()
            if revealed is None or revealed["source_name"] != account["source_name"] or revealed["ticker"] != "AAPL":
                raise PaperConflict("context_unavailable")
            if account["data_mode"] == "replay":
                if not account["replay_start_utc"] <= revealed["receipt_time_utc"] < account["replay_end_utc"]:
                    raise PaperConflict("context_unavailable")
                basis = db.execute("SELECT basis_context_json FROM paper_orders WHERE account_id=? ORDER BY order_id DESC LIMIT 1", (identity,)).fetchone()
                if basis is None or json.loads(basis["basis_context_json"]).get("generation") != snapshot.generation:
                    raise PaperConflict("context_unavailable")
            latest_fill = db.execute("SELECT observation_id FROM paper_fills WHERE fill_id=? AND account_id=?", (position["last_fill_id"], identity)).fetchone()
            if latest_fill is not None and latest_fill["observation_id"] > prefix:
                raise PaperConflict("context_unavailable")
            prior_candle = db.execute("""SELECT * FROM paper_pnl_snapshots WHERE account_id=? AND event_type='completed_candle'
                AND interval=? AND candle_timestamp_utc=? ORDER BY snapshot_id DESC LIMIT 1""",
                (identity, snapshot.interval, _utc(candle_time))).fetchone()
            if prior_candle is not None:
                if prior_candle["candle_fingerprint"] == fingerprint:
                    return self._account(db, account, position)
                if prior_candle["observed_prefix_id"] is not None and prefix <= prior_candle["observed_prefix_id"]:
                    raise PaperConflict("stale_evidence")
            event_key = _hash({"account_id": str(identity), "context_id": context_id, "source": account["source_name"],
                "data_mode": account["data_mode"], "symbol": "AAPL", "interval": snapshot.interval,
                "candle_timestamp": _utc(candle_time), "candle_fingerprint": fingerprint, "observed_prefix_id": str(prefix)})
            if db.execute("SELECT 1 FROM paper_pnl_snapshots WHERE account_id=? AND event_key=?", (identity, event_key)).fetchone():
                return self._account(db, account, position)
            latest = self._latest_mark(db, identity)
            if latest is not None and _utc(completed_at) < latest["valuation_time_utc"]:
                return self._account(db, account, position)
            current = self._state(account, position)
            try:
                computed = valuation(current, prices["close"])
            except PaperMathError as error:
                raise PaperConflict(error.code) from None
            version = _next_version(account["state_version"])
            _insert(db, "paper_pnl_snapshots", {
                "account_id": identity, "symbol": "AAPL", "event_key": event_key, "event_type": "completed_candle", "fill_id": None,
                "observed_prefix_id": prefix, "evaluation_time_utc": _utc(snapshot.evaluated_at), "valuation_source": account["source_name"],
                "valuation_time_utc": _utc(completed_at), "interval": snapshot.interval, "candle_timestamp_utc": _utc(candle_time),
                "candle_is_complete": 1, "candle_fingerprint": fingerprint, "valuation_price_dec": decimal_text(computed.price),
                "cash_dec": decimal_text(current.cash), "position_quantity": current.quantity, **rational_fields("average_cost", current.average_cost),
                "position_version": position["position_version"], "market_value_dec": decimal_text(computed.market_value),
                "equity_dec": decimal_text(computed.equity), **rational_fields("realized_pnl", current.realized_pnl),
                **rational_fields("unrealized_pnl", computed.unrealized_pnl), **rational_fields("total_pnl", computed.total_pnl),
            })
            db.execute("UPDATE paper_accounts SET evaluated_at_utc=?,state_version=? WHERE account_id=?", (_utc(snapshot.evaluated_at), version, identity))
            return self._account(db, *self._rows(db, identity))

    def process_observation(self, account_id, context_id, observation: StoredObservation, *, snapshot: StreamSnapshot, evaluated_at=None):
        """Apply exactly one backend-revealed row; never select a future prefix."""
        identity = _opaque(account_id)
        _identity(context_id)
        snapshot = _snapshot(snapshot)
        # This guard precedes even a SELECT of the supplied row's identity.
        if (not isinstance(observation, StoredObservation) or snapshot.observation_id != observation.observation_id
                or observation.source_name != snapshot.source or observation.ticker != snapshot.symbol):
            raise PaperConflict("context_unavailable")
        stamp = _utc(evaluated_at if evaluated_at is not None else snapshot.evaluated_at)
        with self._transaction("event") as db:
            account, position = self._rows(db, identity)
            self._scope(account, snapshot)
            if account["context_id"] != context_id:
                raise PaperConflict("context_unavailable")
            if account["state"] != "active":
                return self._account(db, account, position)
            previous = account["last_processed_observation_id"]
            if previous is not None and observation.observation_id <= previous:
                return self._account(db, account, position)
            row = db.execute("SELECT * FROM observations WHERE observation_id=?", (observation.observation_id,)).fetchone()
            if row is None or decode_stored_observation(row) != observation:
                raise PaperConflict("context_unavailable")
            source_time, receipt_time = _time(observation.source_time_utc), _time(observation.receipt_time_utc)
            if account["data_mode"] == "replay" and not _time(account["replay_start_utc"]) <= receipt_time < _time(account["replay_end_utc"]):
                raise PaperConflict("context_unavailable")
            try:
                price = parse_decimal(observation.price)
            except PaperMathError as error:
                raise PaperConflict(error.code) from None
            watermark = account["latest_executable_source_time_utc"]
            usable = observation.revision_of is None and price > 0
            if watermark and source_time < _time(watermark):
                usable = False
            if account["data_mode"] != "replay" and not timedelta(0) <= receipt_time - source_time <= timedelta(seconds=120):
                usable = False
            order = db.execute("SELECT * FROM paper_orders WHERE account_id=? AND status='pending'", (identity,)).fetchone()
            if order is not None and account["data_mode"] == "replay":
                accepted_basis = json.loads(order["basis_context_json"])
                if accepted_basis.get("generation") != snapshot.generation:
                    raise PaperConflict("context_unavailable")
            if usable and order is not None and order["submitted_source_watermark_utc"] and source_time < _time(order["submitted_source_watermark_utc"]):
                usable = False
            if usable:
                watermark = observation.source_time_utc
            rejection = None
            transition = None
            version = account["state_version"]
            if order is not None and usable and (order["submitted_after_observation_id"] is None or observation.observation_id > order["submitted_after_observation_id"]):
                if position["position_version"] != order["expected_position_version"]:
                    rejection = "stale_position_version"
                else:
                    basis = json.loads(order["basis_context_json"])
                    if (_hash(basis) != order["basis_context_hash"]
                            or _hash({"account_id": str(identity), "request": basis.get("request_payload")}) != order["request_hash"]
                            or order["context_id"] != context_id or order["symbol"] != "AAPL"):
                        raise PaperConflict("request_conflict")
                    try:
                        transition = fill(self._state(account, position), "buy" if order["action"] == "buy" else "sell", order["requested_quantity"], price)
                    except PaperMathError as error:
                        if error.code in {"insufficient_cash", "position_quantity_unavailable"}:
                            rejection = error.code
                        else:
                            raise PaperConflict("numeric_limit" if error.code == "invalid_quantity" else error.code) from None
                if rejection is not None or transition is not None:
                    version = _next_version(version)
            if transition is not None:
                position_version = _next_version(position["position_version"])
                after = transition.state
                fill_id = _insert(db, "paper_fills", {
                    "account_id": identity, "order_id": order["order_id"], "observation_id": observation.observation_id,
                    "symbol": "AAPL", "side": transition.side, "quantity": transition.quantity,
                    "price_dec": decimal_text(transition.price), "fees_dec": "0", "source_time_utc": observation.source_time_utc,
                    "receipt_time_utc": observation.receipt_time_utc, "executed_at_utc": stamp,
                    "cash_delta_dec": decimal_text(transition.cash_delta), "cash_after_dec": decimal_text(after.cash),
                    "position_after": after.quantity, **rational_fields("average_cost_after", after.average_cost),
                    **rational_fields("realized_pnl_after", after.realized_pnl), "state_version_after": version,
                    "position_version_before": position["position_version"], "position_version_after": position_version,
                })
                mark = transition.valuation
                _insert(db, "paper_pnl_snapshots", {
                    "account_id": identity, "symbol": "AAPL", "event_key": _hash({"account_id": identity, "fill_id": fill_id}),
                    "event_type": "fill", "fill_id": fill_id, "observed_prefix_id": observation.observation_id,
                    "evaluation_time_utc": stamp, "valuation_source": account["source_name"], "valuation_time_utc": observation.source_time_utc,
                    "interval": None, "candle_timestamp_utc": None, "candle_is_complete": None, "candle_fingerprint": None,
                    "valuation_price_dec": decimal_text(mark.price), "cash_dec": decimal_text(after.cash),
                    "position_quantity": after.quantity, **rational_fields("average_cost", after.average_cost),
                    "position_version": position_version, "market_value_dec": decimal_text(mark.market_value), "equity_dec": decimal_text(mark.equity),
                    **rational_fields("realized_pnl", after.realized_pnl), **rational_fields("unrealized_pnl", mark.unrealized_pnl),
                    **rational_fields("total_pnl", mark.total_pnl),
                })
                db.execute("""UPDATE paper_positions SET quantity=?,average_cost_num=?,average_cost_den=?,
                    last_fill_id=?,position_version=? WHERE account_id=?""", (after.quantity,
                    *rational_fields("average_cost", after.average_cost).values(), fill_id, position_version, identity))
                db.execute("UPDATE paper_accounts SET cash_dec=?,realized_pnl_num=?,realized_pnl_den=? WHERE account_id=?",
                    (decimal_text(after.cash), *rational_fields("realized_pnl", after.realized_pnl).values(), identity))
                db.execute("UPDATE paper_orders SET status='filled',resolved_at_utc=? WHERE order_id=?", (stamp, order["order_id"]))
            elif rejection is not None:
                db.execute("UPDATE paper_orders SET status='rejected',rejection_code=?,resolved_at_utc=? WHERE order_id=?", (rejection, stamp, order["order_id"]))
            db.execute("""UPDATE paper_accounts SET last_processed_observation_id=?,latest_executable_source_time_utc=?,
                evaluated_at_utc=?,state_version=? WHERE account_id=?""", (observation.observation_id, watermark, stamp, version, identity))
            return self._account(db, *self._rows(db, identity))


PaperAccountService = PaperStore
