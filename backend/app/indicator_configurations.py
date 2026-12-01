"""Versioned indicator settings in an explicitly configured schema-v2 copy."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .indicator_registry import validate_settings
from .migrations import MigrationError, guard_writable_target, validate_schema


class ConfigurationValidationError(ValueError):
    """The submitted configuration is invalid."""


class ConfigurationNotFound(LookupError):
    """No configuration exists in the requested chart context."""


class ConfigurationConflict(RuntimeError):
    """A committed request or configuration version conflicts with this action."""

    def __init__(self, code: str = "configuration_conflict") -> None:
        self.code = code
        super().__init__(code)


class ConfigurationUnavailable(RuntimeError):
    """Explicit schema-v2 configuration storage is unavailable."""


SCOPE_FIELDS = frozenset({"chart_key", "source", "data_mode", "symbol", "interval"})
SAFE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
MODES = {"live", "recorded", "replay", "synthetic", "constructed", "historical", "backtest"}
INTERVALS = {"1m", "5m", "15m", "1h", "1d"}


def _id(value: object) -> str:
    if not isinstance(value, str) or SAFE_ID.fullmatch(value) is None:
        raise ConfigurationValidationError("Use a valid configuration request identity.")
    return value


def _name(value: object) -> str:
    if not isinstance(value, str):
        raise ConfigurationValidationError("Enter a printable configuration name of 1 to 64 characters.")
    name = value.strip()
    if not 1 <= len(name) <= 64 or not name.isprintable():
        raise ConfigurationValidationError("Enter a printable configuration name of 1 to 64 characters.")
    return name


def validate_scope(value: Mapping[str, object]) -> dict:
    if not isinstance(value, Mapping) or set(value) != SCOPE_FIELDS:
        raise ConfigurationValidationError("Choose a complete chart context.")
    scope = dict(value)
    _id(scope["chart_key"])
    source = scope["source"]
    if not isinstance(source, str) or not 1 <= len(source) <= 64 or source != source.strip() or not source.isprintable():
        raise ConfigurationValidationError("Choose a valid source.")
    if (not all(isinstance(scope[key], str) for key in ("data_mode", "symbol", "interval"))
            or scope["data_mode"] not in MODES or scope["symbol"] != "AAPL" or scope["interval"] not in INTERVALS):
        raise ConfigurationValidationError("Choose a supported chart context.")
    return scope


def _json(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _hash(value: dict) -> str:
    return hashlib.sha256(_json(value).encode("ascii")).hexdigest()


def _configuration_id(value: object) -> int:
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value) and int(value) <= 9223372036854775807:
        return int(value)
    if type(value) is int and 0 < value <= 9223372036854775807:
        return value
    raise ConfigurationNotFound("The configuration was not found.")


def _decode(row: sqlite3.Row) -> dict:
    return {
        "configuration_id": str(row["configuration_id"]),
        "configuration_key": row["configuration_key"], "configuration_version": row["configuration_version"],
        "supersedes_configuration_id": str(row["supersedes_configuration_id"]) if row["supersedes_configuration_id"] is not None else None,
        "is_current": bool(row["is_current"]), "enabled": bool(row["enabled"]),
        "request_id": row["request_id"], "name": row["name"], "indicator_type": row["indicator_type"],
        "settings": json.loads(row["settings_json"]), "settings_version": row["settings_version"],
        "source": row["source_name"], "data_mode": row["data_mode"], "chart_key": row["chart_key"],
        "symbol": row["symbol"], "interval": row["interval"], "created_at_utc": row["created_at_utc"],
    }


class ConfigurationStore:
    """Persist validated configuration versions, never initializing or migrating a file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path).resolve()
        with self._connection():
            pass

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            target = guard_writable_target(self.path)
            with target.open("rb") as stream:
                header = stream.read(20)
            if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\1\1":
                raise ConfigurationUnavailable("Configuration storage is unavailable.")
            with closing(sqlite3.connect(target.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True, autocommit=True, timeout=1)) as connection:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys=ON")
                if not write:
                    connection.execute("PRAGMA query_only=ON")
                validate_schema(connection, versions=(2,))
                yield connection
        except (sqlite3.Error, OSError, MigrationError) as error:
            raise ConfigurationUnavailable("Configuration storage is unavailable.") from error

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connection(write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                self._before_commit(connection)
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

    def _before_commit(self, connection: sqlite3.Connection) -> None:
        """Narrow transaction failure seam for offline rollback verification."""

    @staticmethod
    def _matches(row: sqlite3.Row, scope: dict) -> bool:
        return all(row["source_name" if key == "source" else key] == value for key, value in scope.items())

    def list(self, scope: Mapping[str, object], *, limit: int = 100) -> list[dict]:
        selection = validate_scope(scope)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ConfigurationValidationError("Choose a page size from 1 through 100.")
        with self._connection() as connection:
            rows = connection.execute("""SELECT * FROM indicator_configurations
                WHERE is_current=1 AND chart_key=:chart_key AND source_name=:source
                AND data_mode=:data_mode AND symbol=:symbol AND interval=:interval
                ORDER BY configuration_id LIMIT :limit""", {**selection, "limit": limit + 1}).fetchall()
            if len(rows) > limit:
                raise ConfigurationUnavailable("The selected configurations exceed the response budget.")
            return [_decode(row) for row in rows]

    def get(self, configuration_id: object, scope: Mapping[str, object] | None = None) -> dict:
        identity = _configuration_id(configuration_id)
        selection = validate_scope(scope) if scope is not None else None
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM indicator_configurations WHERE configuration_id=?", (identity,)).fetchone()
            if row is None or (selection is not None and not self._matches(row, selection)):
                raise ConfigurationNotFound("The configuration was not found.")
            return _decode(row)

    @staticmethod
    def _validate(payload: Mapping[str, object], *, update: bool = False) -> dict:
        required = SCOPE_FIELDS | {"request_id", "name", "settings", "enabled"} | ({"expected_version"} if update else {"indicator_type"})
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise ConfigurationValidationError("Use the supported configuration fields.")
        value = dict(payload)
        validate_scope({key: value[key] for key in SCOPE_FIELDS})
        value["request_id"] = _id(value["request_id"])
        value["name"] = _name(value["name"])
        if type(value["enabled"]) is not bool:
            raise ConfigurationValidationError("Choose a valid enabled state.")
        if update:
            if type(value["expected_version"]) is not int or not 1 <= value["expected_version"] <= 9223372036854775807:
                raise ConfigurationValidationError("Choose a valid expected configuration version.")
            if not isinstance(value["settings"], dict):
                raise ConfigurationValidationError("Choose valid indicator settings.")
        else:
            try:
                value["settings"] = validate_settings(value["indicator_type"], value["settings"])
            except (ValueError, TypeError) as error:
                raise ConfigurationValidationError("Choose a whole-number indicator window from 1 through 500.") from error
        return value

    @staticmethod
    def _repeat(connection: sqlite3.Connection, request_id: str, request_hash: str) -> dict | None:
        row = connection.execute("SELECT * FROM indicator_configurations WHERE request_id=?", (request_id,)).fetchone()
        if row is None:
            return None
        if row["request_hash"] != request_hash:
            raise ConfigurationConflict("request_conflict")
        return _decode(row)

    @staticmethod
    def _chart_context(connection: sqlite3.Connection, payload: dict) -> None:
        row = connection.execute("SELECT * FROM indicator_configurations WHERE chart_key=? LIMIT 1", (payload["chart_key"],)).fetchone()
        scope = {key: payload[key] for key in SCOPE_FIELDS}
        if row is not None and not ConfigurationStore._matches(row, scope):
            raise ConfigurationConflict("chart_context_conflict")

    @staticmethod
    def _duplicate_name(connection: sqlite3.Connection, payload: dict, *, excluding: int | None = None) -> None:
        found = connection.execute("""SELECT configuration_id FROM indicator_configurations
            WHERE chart_key=? AND name=? AND is_current=1 AND (? IS NULL OR configuration_id<>?)""",
            (payload["chart_key"], payload["name"], excluding, excluding)).fetchone()
        if found is not None:
            raise ConfigurationConflict("duplicate_name")

    @staticmethod
    def _insert(connection: sqlite3.Connection, payload: dict, request_hash: str, *, previous: sqlite3.Row | None = None) -> dict:
        values = {
            **payload, "source_name": payload["source"], "enabled": int(payload["enabled"]),
            "configuration_key": previous["configuration_key"] if previous else uuid4().hex,
            "configuration_version": previous["configuration_version"] + 1 if previous else 1,
            "supersedes_configuration_id": previous["configuration_id"] if previous else None,
            "indicator_type": previous["indicator_type"] if previous else payload["indicator_type"],
            "settings_json": _json(payload["settings"]), "request_hash": request_hash,
            "created_at_utc": datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        }
        row = connection.execute("""INSERT INTO indicator_configurations (
            configuration_key,configuration_version,supersedes_configuration_id,is_current,enabled,
            request_id,request_hash,chart_key,name,source_name,data_mode,symbol,interval,indicator_type,
            settings_version,settings_json,created_at_utc
            ) VALUES (:configuration_key,:configuration_version,:supersedes_configuration_id,1,:enabled,
            :request_id,:request_hash,:chart_key,:name,:source_name,:data_mode,:symbol,:interval,:indicator_type,
            1,:settings_json,:created_at_utc) RETURNING *""", values).fetchone()
        return _decode(row)

    def create(self, payload: Mapping[str, object]) -> dict:
        value = self._validate(payload)
        request_hash = _hash({"operation": "create", **value})
        with self._transaction() as connection:
            repeat = self._repeat(connection, value["request_id"], request_hash)
            if repeat is not None:
                return repeat
            self._chart_context(connection, value)
            self._duplicate_name(connection, value)
            if connection.execute("SELECT COUNT(*) FROM indicator_configurations WHERE chart_key=? AND is_current=1", (value["chart_key"],)).fetchone()[0] >= 100:
                raise ConfigurationConflict("configuration_limit")
            return self._insert(connection, value, request_hash)

    def update(self, configuration_id: object, payload: Mapping[str, object]) -> dict:
        identity = _configuration_id(configuration_id)
        value = self._validate(payload, update=True)
        # The target path and expected version are part of this immutable operation.
        try:
            request_hash = _hash({"operation": "update", "configuration_id": str(identity), **value})
        except (ValueError, TypeError, OverflowError) as error:
            raise ConfigurationValidationError("Choose valid indicator settings.") from error
        with self._transaction() as connection:
            repeat = self._repeat(connection, value["request_id"], request_hash)
            if repeat is not None:
                return repeat
            previous = connection.execute("SELECT * FROM indicator_configurations WHERE configuration_id=?", (identity,)).fetchone()
            scope = {key: value[key] for key in SCOPE_FIELDS}
            if previous is None or not self._matches(previous, scope):
                raise ConfigurationNotFound("The configuration was not found.")
            if not previous["is_current"] or previous["configuration_version"] != value["expected_version"]:
                raise ConfigurationConflict("stale_version")
            try:
                value["settings"] = validate_settings(previous["indicator_type"], value["settings"])
            except (ValueError, TypeError) as error:
                raise ConfigurationValidationError("Choose a whole-number indicator window from 1 through 500.") from error
            self._chart_context(connection, value)
            self._duplicate_name(connection, value, excluding=identity)
            connection.execute("UPDATE indicator_configurations SET is_current=0 WHERE configuration_id=?", (identity,))
            return self._insert(connection, value, request_hash, previous=previous)
