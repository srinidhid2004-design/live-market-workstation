"""Explicit additive migrations for disposable or separately authorized database copies."""

import re
import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable

from .observations import CREATE_OBSERVATIONS, DEFAULT_DATABASE


class MigrationError(RuntimeError):
    """A database is not an eligible, validated migration target."""


def _unsigned(name: str) -> str:
    return f"length({name}) BETWEEN 1 AND 1024 AND {name} NOT GLOB '*[^0-9]*' AND ({name}='0' OR substr({name},1,1) BETWEEN '1' AND '9')"


def _integer(name: str) -> str:
    return f"(({_unsigned(name)}) OR (substr({name},1,1)='-' AND ({_unsigned(f'substr({name},2)')}) AND {name}<>'-0'))"


def _decimal(name: str, nullable: bool = False) -> str:
    predicate = f"length({name}) BETWEEN 1 AND 128 AND {name} NOT GLOB '*[^0-9.-]*' AND length({name})-length(replace({name},'.',''))<=1 AND instr(substr({name},2),'-')=0 AND {name} NOT IN ('-','.','-.') AND substr({name},1,1)<>'.' AND substr({name},-1,1)<>'.'"
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK ({predicate})"


def _rational(name: str, nullable: bool = False) -> list[str]:
    num, den = name + "_num", name + "_den"
    null = "NULL" if nullable else "NOT NULL"
    fields = [f"{num} TEXT {null}", f"{den} TEXT {null}"]
    if nullable:
        fields.append(f"CHECK (({num} IS NULL)=({den} IS NULL))")
    fields.extend([
        f"CHECK ({_integer(num)})",
        f"CHECK (({_unsigned(den)}) AND {den}<>'0')",
        f"CHECK ({num}<>'0' OR {den}='1')",
    ])
    return fields


def _utc(name: str, nullable: bool = False) -> str:
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK (length({name})=27 AND substr({name},-1)='Z')"


def _hash(name: str, nullable: bool = False) -> str:
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK (length({name})=64 AND {name} NOT GLOB '*[^0-9a-f]*')"


def _identity(name: str, nullable: bool = False) -> str:
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK (length({name}) BETWEEN 1 AND 64)"


def _table(name: str, fields: list[str]) -> str:
    # SQLite requires all column definitions before table constraints.
    columns = [field for field in fields if not field.startswith(("CHECK", "UNIQUE", "FOREIGN KEY", "PRIMARY KEY"))]
    constraints = [field for field in fields if field not in columns]
    return f"CREATE TABLE {name} (" + ",\n".join(columns + constraints) + ") STRICT"


SYMBOL = "symbol TEXT NOT NULL CHECK(symbol='AAPL')"
INTERVAL = "interval TEXT NOT NULL CHECK(interval IN ('1m','5m','15m','1h','1d'))"
V2_TABLES = (
    _table("indicator_configurations", [
        "configuration_id INTEGER PRIMARY KEY", _identity("configuration_key"),
        "configuration_version INTEGER NOT NULL CHECK(configuration_version>0)",
        "supersedes_configuration_id INTEGER NULL UNIQUE REFERENCES indicator_configurations(configuration_id)",
        "is_current INTEGER NOT NULL CHECK(is_current IN (0,1))", "enabled INTEGER NOT NULL CHECK(enabled IN (0,1))",
        "request_id TEXT NOT NULL UNIQUE CHECK(length(request_id) BETWEEN 1 AND 64)", _hash("request_hash"),
        _identity("chart_key"), "name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 64)", _identity("source_name"),
        "data_mode TEXT NOT NULL CHECK(data_mode IN ('live','recorded','replay','synthetic','constructed','historical','backtest'))",
        SYMBOL, INTERVAL, _identity("indicator_type"), "settings_version INTEGER NOT NULL CHECK(settings_version=1)",
        "settings_json TEXT NOT NULL CHECK(json_valid(settings_json) AND json_type(settings_json)='object')",
        _utc("created_at_utc"), "UNIQUE(configuration_key,configuration_version)",
    ]),
    _table("paper_accounts", [
        "account_id INTEGER PRIMARY KEY", "creation_request_id TEXT NOT NULL UNIQUE CHECK(length(creation_request_id) BETWEEN 1 AND 64)",
        _hash("creation_request_hash"), "name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 64)",
        "currency TEXT NOT NULL CHECK(currency='USD')", "state TEXT NOT NULL CHECK(state IN ('active','archived'))",
        "supersedes_account_id INTEGER NULL REFERENCES paper_accounts(account_id)", _utc("created_at_utc"), _utc("archived_at_utc", True),
        _identity("source_name"), SYMBOL, "data_mode TEXT NOT NULL CHECK(data_mode IN ('live','replay','constructed'))",
        "context_id TEXT NOT NULL UNIQUE CHECK(length(context_id) BETWEEN 1 AND 64)",
        _utc("replay_start_utc", True), _utc("replay_end_utc", True),
        "CHECK ((data_mode='replay' AND replay_start_utc IS NOT NULL AND replay_end_utc IS NOT NULL AND replay_end_utc>replay_start_utc) OR (data_mode<>'replay' AND replay_start_utc IS NULL AND replay_end_utc IS NULL))",
        _decimal("initial_cash_dec"), "CHECK(initial_cash_dec<>'0' AND substr(initial_cash_dec,1,1)<>'-')",
        _decimal("cash_dec"), "CHECK(substr(cash_dec,1,1)<>'-')", *_rational("realized_pnl"),
        "last_processed_observation_id INTEGER NULL REFERENCES observations(observation_id)",
        _utc("latest_executable_source_time_utc", True), _utc("evaluated_at_utc", True),
        "state_version INTEGER NOT NULL DEFAULT 0 CHECK(state_version>=0)", "UNIQUE(account_id,context_id)",
    ]),
    _table("paper_positions", [
        "account_id INTEGER PRIMARY KEY REFERENCES paper_accounts(account_id)",
        "position_version INTEGER NOT NULL DEFAULT 0 CHECK(position_version>=0)", SYMBOL,
        "quantity INTEGER NOT NULL CHECK(quantity BETWEEN 0 AND 1000000)", *_rational("average_cost", True),
        "last_fill_id INTEGER NULL", "FOREIGN KEY(account_id,last_fill_id) REFERENCES paper_fills(account_id,fill_id)",
        "CHECK ((quantity=0 AND average_cost_num IS NULL AND average_cost_den IS NULL) OR (quantity>0 AND average_cost_num IS NOT NULL AND average_cost_den IS NOT NULL))",
    ]),
    _table("paper_orders", [
        "order_id INTEGER PRIMARY KEY AUTOINCREMENT", "account_id INTEGER NOT NULL", _identity("context_id"),
        "FOREIGN KEY(account_id,context_id) REFERENCES paper_accounts(account_id,context_id)",
        _identity("request_id"), _hash("request_hash"), "UNIQUE(account_id,request_id)", SYMBOL,
        "action TEXT NOT NULL CHECK(action IN ('buy','sell','close'))",
        "requested_quantity INTEGER NOT NULL CHECK(requested_quantity BETWEEN 1 AND 1000000)",
        "expected_position_version INTEGER NOT NULL CHECK(expected_position_version>=0)",
        "basis_context_json TEXT NOT NULL CHECK(json_valid(basis_context_json) AND json_type(basis_context_json)='object')", _hash("basis_context_hash"),
        _utc("submitted_at_utc"), _utc("submitted_evaluation_time_utc"),
        "submitted_after_observation_id INTEGER NULL REFERENCES observations(observation_id)", _utc("submitted_source_watermark_utc", True),
        "status TEXT NOT NULL CHECK(status IN ('pending','filled','rejected','cancelled'))", _identity("rejection_code", True), _utc("resolved_at_utc", True),
        "UNIQUE(account_id,order_id)",
        "CHECK ((status='pending' AND rejection_code IS NULL AND resolved_at_utc IS NULL) OR (status='filled' AND rejection_code IS NULL AND resolved_at_utc IS NOT NULL) OR (status IN ('rejected','cancelled') AND rejection_code IS NOT NULL AND resolved_at_utc IS NOT NULL))",
    ]),
    _table("paper_fills", [
        "fill_id INTEGER PRIMARY KEY AUTOINCREMENT", "account_id INTEGER NOT NULL", "order_id INTEGER NOT NULL UNIQUE",
        "FOREIGN KEY(account_id,order_id) REFERENCES paper_orders(account_id,order_id)",
        "observation_id INTEGER NOT NULL REFERENCES observations(observation_id)", SYMBOL,
        "side TEXT NOT NULL CHECK(side IN ('buy','sell'))", "quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000)",
        _decimal("price_dec"), "CHECK(price_dec<>'0' AND substr(price_dec,1,1)<>'-')", _decimal("fees_dec"), "CHECK(fees_dec='0')",
        _utc("source_time_utc"), _utc("receipt_time_utc"), _utc("executed_at_utc"), _decimal("cash_delta_dec"), _decimal("cash_after_dec"),
        "position_after INTEGER NOT NULL CHECK(position_after>=0)", *_rational("average_cost_after", True), *_rational("realized_pnl_after"),
        "state_version_after INTEGER NOT NULL CHECK(state_version_after>0)",
        "position_version_before INTEGER NOT NULL CHECK(position_version_before>=0)",
        "position_version_after INTEGER NOT NULL CHECK(position_version_after=position_version_before+1)",
        "UNIQUE(account_id,position_version_after)", "UNIQUE(account_id,fill_id)", "UNIQUE(account_id,state_version_after)",
    ]),
    _table("paper_pnl_snapshots", [
        "snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT", "account_id INTEGER NOT NULL REFERENCES paper_accounts(account_id)", SYMBOL,
        _hash("event_key"), "event_type TEXT NOT NULL CHECK(event_type IN ('fill','completed_candle'))", "UNIQUE(account_id,event_key)",
        "fill_id INTEGER NULL", "FOREIGN KEY(account_id,fill_id) REFERENCES paper_fills(account_id,fill_id)",
        "observed_prefix_id INTEGER NULL REFERENCES observations(observation_id)", _utc("evaluation_time_utc"), _identity("valuation_source"), _utc("valuation_time_utc"),
        "interval TEXT NULL CHECK(interval IN ('1m','5m','15m','1h','1d'))", _utc("candle_timestamp_utc", True),
        "candle_is_complete INTEGER NULL CHECK(candle_is_complete IN (0,1))", _hash("candle_fingerprint", True),
        _decimal("valuation_price_dec"), "CHECK(valuation_price_dec<>'0' AND substr(valuation_price_dec,1,1)<>'-')",
        _decimal("cash_dec"), "position_quantity INTEGER NOT NULL CHECK(position_quantity>=0)", *_rational("average_cost", True),
        "position_version INTEGER NOT NULL CHECK(position_version>=0)", _decimal("market_value_dec"), _decimal("equity_dec"),
        *_rational("realized_pnl"), *_rational("unrealized_pnl"), *_rational("total_pnl"),
        "CHECK ((event_type='fill' AND fill_id IS NOT NULL AND observed_prefix_id IS NOT NULL) OR (event_type='completed_candle' AND fill_id IS NULL AND interval IS NOT NULL AND candle_timestamp_utc IS NOT NULL AND candle_is_complete=1 AND candle_fingerprint IS NOT NULL))",
    ]),
    _table("historical_datasets", [
        "dataset_id INTEGER PRIMARY KEY", "origin_type TEXT NOT NULL CHECK(origin_type IN ('constructed','historical_yahoo','recorded_snapshot'))",
        _identity("source_name"), SYMBOL, INTERVAL, _identity("requested_interval"),
        "adjustment TEXT NOT NULL CHECK(adjustment IN ('unadjusted','adjusted','not_applicable'))", _identity("source_timezone"),
        "normalized_timezone TEXT NOT NULL CHECK(normalized_timezone='UTC')", _utc("requested_start_utc"), _utc("requested_end_utc"),
        _utc("first_candle_utc"), _utc("last_candle_utc"), _utc("retrieved_at_utc", True), _utc("imported_at_utc"),
        "candle_count INTEGER NOT NULL CHECK(candle_count BETWEEN 1 AND 10000)", _hash("content_hash"), _hash("provenance_hash"),
        "UNIQUE(content_hash,provenance_hash)", "metadata_json TEXT NOT NULL CHECK(json_valid(metadata_json) AND json_type(metadata_json)='object')",
        "recorded_prefix_id INTEGER NULL REFERENCES observations(observation_id)",
    ]),
    _table("historical_candles", [
        "dataset_id INTEGER NOT NULL REFERENCES historical_datasets(dataset_id)", "candle_index INTEGER NOT NULL CHECK(candle_index>=0)",
        "PRIMARY KEY(dataset_id,candle_index)", _utc("timestamp_utc"), _utc("end_time_utc"), _utc("available_at_utc"),
        _decimal("open_dec"), _decimal("high_dec"), _decimal("low_dec"), _decimal("close_dec"),
        "CHECK(open_dec<>'0' AND high_dec<>'0' AND low_dec<>'0' AND close_dec<>'0' AND substr(open_dec,1,1)<>'-' AND substr(high_dec,1,1)<>'-' AND substr(low_dec,1,1)<>'-' AND substr(close_dec,1,1)<>'-')",
        "volume INTEGER NULL CHECK(volume>=0)", "is_complete INTEGER NOT NULL CHECK(is_complete IN (0,1))", _hash("candle_fingerprint"),
        "UNIQUE(dataset_id,timestamp_utc)", "CHECK(end_time_utc>timestamp_utc AND (is_complete=0 OR available_at_utc>=end_time_utc))",
    ]),
    _table("backtest_runs", [
        "run_id INTEGER PRIMARY KEY", "request_id TEXT NOT NULL UNIQUE CHECK(length(request_id) BETWEEN 1 AND 64)", _hash("request_hash"),
        "dataset_id INTEGER NOT NULL REFERENCES historical_datasets(dataset_id)", "UNIQUE(run_id,dataset_id)",
        "short_configuration_id INTEGER NULL REFERENCES indicator_configurations(configuration_id)",
        "long_configuration_id INTEGER NULL REFERENCES indicator_configurations(configuration_id)",
        "CHECK((short_configuration_id IS NULL)=(long_configuration_id IS NULL))",
        _identity("engine_version"), "status TEXT NOT NULL CHECK(status IN ('running','completed','failed'))",
        "short_window INTEGER NOT NULL CHECK(short_window BETWEEN 1 AND 499)",
        "long_window INTEGER NOT NULL CHECK(long_window>short_window AND long_window<=500)",
        _decimal("initial_cash_dec"), "CHECK(initial_cash_dec<>'0' AND substr(initial_cash_dec,1,1)<>'-')",
        "entry_quantity INTEGER NOT NULL CHECK(entry_quantity BETWEEN 1 AND 1000000)", "currency TEXT NOT NULL CHECK(currency='USD')",
        _decimal("fee_dec"), "CHECK(fee_dec='0')", _decimal("slippage_dec"), "CHECK(slippage_dec='0')", _utc("created_at_utc"), _utc("finished_at_utc", True), _identity("failure_code", True),
        _decimal("final_cash_dec", True), "final_quantity INTEGER NULL CHECK(final_quantity>=0)", *_rational("final_average_cost", True),
        *_rational("realized_pnl", True), *_rational("unrealized_pnl", True), _decimal("final_equity_dec", True),
        *_rational("absolute_return", True), *_rational("percentage_return", True), *_rational("maximum_drawdown", True),
    ]),
    _table("backtest_decisions", [
        "decision_id INTEGER PRIMARY KEY", "run_id INTEGER NOT NULL", "dataset_id INTEGER NOT NULL",
        "FOREIGN KEY(run_id,dataset_id) REFERENCES backtest_runs(run_id,dataset_id)", "candle_index INTEGER NOT NULL",
        "FOREIGN KEY(dataset_id,candle_index) REFERENCES historical_candles(dataset_id,candle_index)",
        _utc("signal_time_utc"), "information_prefix_index INTEGER NOT NULL CHECK(information_prefix_index=candle_index)",
        *_rational("short_sma", True), *_rational("long_sma", True),
        "previous_side TEXT NULL CHECK(previous_side IN ('below','above'))", "current_side TEXT NULL CHECK(current_side IN ('below','above'))",
        "signal TEXT NOT NULL CHECK(signal IN ('none','up','down','warmup'))", "action TEXT NOT NULL CHECK(action IN ('buy','close','hold','wait','skip'))", _identity("reason_code"),
        _hash("candle_fingerprint"), _hash("settings_hash"), "information_json TEXT NOT NULL CHECK(json_valid(information_json) AND json_type(information_json)='object')",
        "UNIQUE(run_id,candle_index)", "UNIQUE(run_id,decision_id)",
    ]),
    _table("backtest_orders", [
        "order_id INTEGER PRIMARY KEY AUTOINCREMENT", "run_id INTEGER NOT NULL", "decision_id INTEGER NOT NULL",
        "FOREIGN KEY(run_id,decision_id) REFERENCES backtest_decisions(run_id,decision_id)", SYMBOL,
        "action TEXT NOT NULL CHECK(action IN ('buy','close'))", "requested_quantity INTEGER NOT NULL CHECK(requested_quantity BETWEEN 1 AND 1000000)",
        _utc("signal_time_utc"), "submitted_after_candle_index INTEGER NOT NULL", "status TEXT NOT NULL CHECK(status IN ('pending','filled','rejected','unfilled'))", _identity("reason_code", True),
        "UNIQUE(run_id,decision_id)", "UNIQUE(run_id,order_id)",
    ]),
    _table("backtest_fills", [
        "fill_id INTEGER PRIMARY KEY AUTOINCREMENT", "run_id INTEGER NOT NULL", "order_id INTEGER NOT NULL UNIQUE", "dataset_id INTEGER NOT NULL",
        "FOREIGN KEY(run_id,order_id) REFERENCES backtest_orders(run_id,order_id)", "FOREIGN KEY(run_id,dataset_id) REFERENCES backtest_runs(run_id,dataset_id)",
        "candle_index INTEGER NOT NULL", "FOREIGN KEY(dataset_id,candle_index) REFERENCES historical_candles(dataset_id,candle_index)",
        "side TEXT NOT NULL CHECK(side IN ('buy','sell'))", "quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 1000000)",
        _decimal("price_dec"), "CHECK(price_dec<>'0' AND substr(price_dec,1,1)<>'-')", _decimal("fees_dec"), "CHECK(fees_dec='0')",
        _utc("signal_time_utc"), _utc("execution_time_utc"), _utc("execution_observed_at_utc"), _decimal("cash_after_dec"),
        "position_after INTEGER NOT NULL CHECK(position_after>=0)", *_rational("average_cost_after", True), *_rational("realized_pnl_after"),
        "UNIQUE(run_id,fill_id)",
    ]),
    _table("backtest_equity_points", [
        "run_id INTEGER NOT NULL", "dataset_id INTEGER NOT NULL", "candle_index INTEGER NOT NULL", "PRIMARY KEY(run_id,candle_index)",
        "FOREIGN KEY(run_id,dataset_id) REFERENCES backtest_runs(run_id,dataset_id)", "FOREIGN KEY(dataset_id,candle_index) REFERENCES historical_candles(dataset_id,candle_index)",
        _hash("event_key"), "UNIQUE(run_id,event_key)", _utc("valuation_time_utc"), _decimal("valuation_price_dec"),
        "CHECK(valuation_price_dec<>'0' AND substr(valuation_price_dec,1,1)<>'-')", "candle_is_complete INTEGER NOT NULL CHECK(candle_is_complete=1)",
        _decimal("cash_dec"), "quantity INTEGER NOT NULL CHECK(quantity>=0)", *_rational("average_cost", True), _decimal("market_value_dec"), _decimal("equity_dec"),
        *_rational("realized_pnl"), *_rational("unrealized_pnl"), *_rational("total_pnl"), _decimal("peak_equity_dec"), *_rational("drawdown"),
    ]),
)

V2_INDEXES = (
    "CREATE INDEX indicator_configurations_chart ON indicator_configurations(chart_key,configuration_id)",
    "CREATE UNIQUE INDEX indicator_configurations_current_key ON indicator_configurations(configuration_key) WHERE is_current=1",
    "CREATE UNIQUE INDEX indicator_configurations_current_name ON indicator_configurations(chart_key,name) WHERE is_current=1",
    "CREATE INDEX paper_accounts_state ON paper_accounts(state,account_id)",
    "CREATE INDEX paper_orders_status ON paper_orders(account_id,status,order_id)",
    "CREATE UNIQUE INDEX paper_orders_pending ON paper_orders(account_id) WHERE status='pending'",
    "CREATE INDEX paper_fills_account ON paper_fills(account_id,fill_id)",
    "CREATE INDEX paper_pnl_snapshots_account ON paper_pnl_snapshots(account_id,snapshot_id)",
    "CREATE INDEX historical_datasets_selection ON historical_datasets(symbol,interval,dataset_id)",
    "CREATE INDEX backtest_runs_created ON backtest_runs(created_at_utc,run_id)",
    "CREATE INDEX backtest_decisions_candle ON backtest_decisions(run_id,candle_index)",
    "CREATE INDEX backtest_orders_status ON backtest_orders(run_id,status,order_id)",
    "CREATE UNIQUE INDEX backtest_orders_pending ON backtest_orders(run_id) WHERE status='pending'",
    "CREATE INDEX backtest_fills_run ON backtest_fills(run_id,fill_id)",
)


def _signature(connection: sqlite3.Connection) -> tuple:
    return tuple((kind, name, table, re.sub(r"\s+", " ", sql).strip() if sql else None)
        for kind, name, table, sql in connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"))


@lru_cache(maxsize=2)
def expected_signature(version: int) -> tuple:
    if version not in (1, 2):
        raise MigrationError("The database schema is unsupported.")
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(CREATE_OBSERVATIONS)
        connection.execute("CREATE INDEX observations_source_time ON observations (source_time_utc, observation_id)")
        connection.execute("CREATE INDEX observations_event_versions ON observations (source_name, ticker, verified_event_id, observation_id) WHERE verified_event_id IS NOT NULL")
        if version == 2:
            for statement in (*V2_TABLES, *V2_INDEXES):
                connection.execute(statement)
        return _signature(connection)


def validate_schema(connection: sqlite3.Connection, *, versions: tuple[int, ...] = (1, 2)) -> int:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version not in versions or _signature(connection) != expected_signature(version):
        raise MigrationError("The database schema is unsupported or malformed.")
    return version


def guard_writable_target(path: Path, protected_paths: Iterable[Path] = ()) -> Path:
    candidate = Path(path).resolve()
    protected = [DEFAULT_DATABASE, *(Path(p) for p in protected_paths)]
    for folder in (DEFAULT_DATABASE.parent / "archive", DEFAULT_DATABASE.parent / "archives"):
        if candidate == folder.resolve() or candidate.is_relative_to(folder.resolve()):
            raise MigrationError("The protected recording or archive cannot be modified.")
        if folder.exists():
            protected.extend(p for p in folder.rglob("*") if p.is_file())
    for item in protected:
        target = item.resolve()
        if candidate == target or (target.is_dir() and candidate.is_relative_to(target)):
            raise MigrationError("The protected recording or archive cannot be modified.")
        if candidate.exists() and target.exists() and candidate.samefile(target):
            raise MigrationError("The protected recording or archive cannot be modified.")
    if not candidate.is_file():
        raise MigrationError("Choose an existing disposable database copy.")
    return candidate


def _rollback_header(path: Path) -> None:
    with path.open("rb") as stream:
        header = stream.read(20)
    if not header.startswith(b"SQLite format 3\0") or header[18:20] != b"\1\1":
        raise MigrationError("A rollback-journal database copy is required.")
    if any(path.parent.glob(path.name + "-*")):
        raise MigrationError("Close other database writers before migration.")


def migrate_database(path: Path, *, protected_paths: Iterable[Path] = (), fail_after: int | None = None, after_statement: Callable[[int], None] | None = None) -> bool:
    """Migrate one explicitly supplied eligible copy; return False for valid v2."""
    target = guard_writable_target(path, protected_paths)
    try:
        _rollback_header(target)
        # Reject malformed/unsupported input before opening a writable connection.
        with closing(sqlite3.connect(target.as_uri() + "?mode=ro&immutable=1", uri=True, autocommit=True)) as check:
            check.execute("PRAGMA foreign_keys=ON")
            check.execute("PRAGMA query_only=ON")
            version = validate_schema(check)
            if version == 2:
                return False
        with closing(sqlite3.connect(target.as_uri() + "?mode=rw", uri=True, autocommit=True, timeout=1)) as connection:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            try:
                validate_schema(connection, versions=(1,))
                for index, statement in enumerate((*V2_TABLES, *V2_INDEXES), 1):
                    connection.execute(statement)
                    if fail_after == index:
                        raise MigrationError("The disposable migration was interrupted.")
                    if after_statement:
                        after_statement(index)
                connection.execute("PRAGMA user_version=2")
                validate_schema(connection, versions=(2,))
                if connection.execute("PRAGMA foreign_key_check").fetchone():
                    raise MigrationError("The database contains invalid reference evidence.")
                connection.execute("COMMIT")
                return True
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
    except (sqlite3.Error, OSError) as error:
        raise MigrationError("The disposable database migration is unavailable.") from error
