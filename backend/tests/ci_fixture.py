"""Constructed clean-checkout smoke evidence; never reads private runtime data.

The verifier runs ``seed`` and ``inspect`` in separately owned Python processes
so persistence is checked after a genuine process restart. No provider is used.
"""

import argparse
import asyncio
import hashlib
import ipaddress
import json
import shutil
import socket
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from unittest.mock import patch

import httpx

from app.backtest_store import BacktestStore
from app.indicator_configurations import ConfigurationStore
from app.main import create_app
from app.migrations import migrate_database
from app.observations import ObservationStore
from app.paper_accounts import PaperStore, StreamSnapshot
from tests.backtest_fixture import START, dataset_payload, independent_run


PREFIX = "lmw-ci-smoke-"
SOURCE = "constructed_ci_smoke"
SCOPE = {"chart_key": "ci-clean-checkout", "source": SOURCE,
    "data_mode": "constructed", "symbol": "AAPL", "interval": "1m"}
MARKER = "ci-smoke-ownership.json"
SOURCE_FILE = "generated-source.sqlite3"
DATABASE_FILE = "simulated-copy.sqlite3"


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _owned_root(directory, *, creating=False):
    supplied = Path(directory).absolute()
    if supplied.is_symlink() or supplied.is_junction():
        raise ValueError("A CI smoke directory must not be a link or junction.")
    root = supplied.resolve()
    project = Path(__file__).resolve().parents[2]
    if (not root.name.startswith(PREFIX) or root.is_relative_to(project)
            or not root.is_relative_to(Path(gettempdir()).resolve())):
        raise ValueError("Use an owned disposable CI smoke directory.")
    if creating:
        if root.exists() and any(root.iterdir()):
            raise ValueError("The CI smoke directory must be empty.")
        root.mkdir(parents=False, exist_ok=True)
    elif not (root / MARKER).is_file():
        raise ValueError("The CI smoke ownership marker is absent.")
    return root


@contextmanager
def local_only():
    """A standalone smoke cannot accidentally open an external socket either."""
    attempts = {"external_network_attempts": 0}
    connect, connect_ex, resolve = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def permit(host):
        if isinstance(host, bytes):
            host = host.decode("ascii", errors="replace")
        if host == "localhost":
            return
        try:
            if ipaddress.ip_address(host).is_loopback:
                return
        except (ValueError, TypeError):
            pass
        attempts["external_network_attempts"] += 1
        raise OSError("CI smoke blocked an external network destination.")

    def guarded_connect(connection, address):
        permit(address[0] if isinstance(address, tuple) and address else None)
        return connect(connection, address)

    def guarded_connect_ex(connection, address):
        permit(address[0] if isinstance(address, tuple) and address else None)
        return connect_ex(connection, address)

    def guarded_resolve(host, *args, **kwargs):
        permit(host)
        return resolve(host, *args, **kwargs)

    with patch.object(socket.socket, "connect", guarded_connect), patch.object(
            socket.socket, "connect_ex", guarded_connect_ex), patch.object(socket, "getaddrinfo", guarded_resolve):
        yield attempts


async def default_smoke(directory):
    """Exercise ordinary provider-off startup with an explicitly absent archive."""
    missing = Path(directory) / "absent-replay.sqlite3"
    assert not missing.exists()
    app = create_app(database_path=missing)
    async with app.router.lifespan_context(app):
        assert app.state.market_feed.provider is None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                base_url="http://127.0.0.1:8000") as client:
            health = await client.get("/api/health")
            assert health.status_code == 200 and health.text == '{"status":"healthy"}'
            history = await client.get("/api/history", params={"symbol": "AAPL", "interval": "1m"})
            assert history.status_code == 200
            candles = history.json()["candles"]
            assert len(candles) == 3 and candles[1]["close"] == 101 and candles[1]["volume"] == 850
            coverage = await client.get("/api/replay/coverage")
            assert coverage.status_code == 200 and coverage.json() == {"available": True, "recordings": []}
    assert not missing.exists() and not list(Path(directory).glob(missing.name + "-*"))
    return {"synthetic_startup": "passed", "health": "passed", "synthetic_history": "passed",
        "missing_replay_database": "passed", "missing_database_created": False, "provider_created": False}


def seed(directory):
    root = _owned_root(directory, creating=True)
    source, database = root / SOURCE_FILE, root / DATABASE_FILE
    (root / MARKER).write_text(json.dumps({"format": "constructed-ci-smoke-v1"}) + "\n", encoding="utf-8")
    ObservationStore(source)
    source_hash = _hash(source)
    shutil.copyfile(source, database)
    assert _hash(database) == source_hash
    migrate_database(database)
    config = ConfigurationStore(database).create({"request_id": "ci-range-2", **SCOPE,
        "name": "Range 2", "indicator_type": "rolling_range", "settings": {"window": 2}, "enabled": True})
    snapshot = StreamSnapshot(SOURCE, "constructed", START + timedelta(days=1))
    account = PaperStore(database).create_account({"request_id": "ci-simulated-account", "name": "Simulated CI account",
        "initial_cash": "1000", "source": SOURCE, "data_mode": "constructed", "symbol": "AAPL"}, snapshot)
    store = BacktestStore(database)
    dataset = store.import_dataset(dataset_payload())
    run = store.run({"request_id": "109e246f-69f9-4e1c-b7cb-53449fed64c3", "dataset_id": dataset["dataset_id"],
        "content_hash": dataset["content_hash"], "provenance_hash": dataset["provenance_hash"],
        "short_window": 2, "long_window": 3, "initial_cash": "1000", "entry_quantity": 4,
        "fee": "0", "slippage": "0"})
    assert run["summary"]["display"]["final_equity"] == "948.00"
    manifest = {"format": "constructed-ci-smoke-v1", "source_sha256": source_hash,
        "database_sha256": _hash(database), "configuration_id": config["configuration_id"],
        "account_id": account["account_id"], "dataset_id": dataset["dataset_id"], "run_id": run["run_id"]}
    (root / MARKER).write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    assert _hash(source) == source_hash
    return {"outcome": "seeded", "data_mode": "constructed", "schema": 2,
        "configuration_count": 1, "account_cash": "1000", "backtest_equity": "948.00",
        "source_unchanged": True}


async def inspect(directory):
    root = _owned_root(directory)
    manifest = json.loads((root / MARKER).read_text(encoding="utf-8"))
    assert manifest["format"] == "constructed-ci-smoke-v1"
    source, database = root / SOURCE_FILE, root / DATABASE_FILE
    assert _hash(source) == manifest["source_sha256"] and _hash(database) == manifest["database_sha256"]
    configurations = ConfigurationStore(database).list(SCOPE)
    assert len(configurations) == 1 and configurations[0]["configuration_id"] == manifest["configuration_id"]
    assert configurations[0]["name"] == "Range 2" and configurations[0]["settings"] == {"window": 2}
    account = PaperStore(database).get_account(manifest["account_id"])
    assert (account["cash_dec"], account["quantity"], account["state_version"], account["position_version"]) == ("1000", 0, 0, 0)
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        rows = lambda table, order: [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}")]
        raw_run = rows("backtest_runs", "run_id")[0]
        reference = independent_run(raw_run, rows("historical_candles", "candle_index"),
            rows("backtest_decisions", "candle_index"), rows("backtest_orders", "order_id"),
            rows("backtest_fills", "fill_id"), rows("backtest_equity_points", "candle_index"))
        assert (reference["equity_final"], reference["total"], reference["quantity"]) == ("948", "-52", 4)
        assert [row["status"] for row in rows("backtest_orders", "order_id")] == ["filled", "filled", "filled", "unfilled"]
        assert db.execute("SELECT COUNT(*) FROM paper_orders").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM paper_fills").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM paper_pnl_snapshots").fetchone()[0] == 0
    app = create_app(database_path=database, configuration_database_path=database,
        paper_database_path=database, backtest_database_path=database)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
            saved = await client.get("/api/indicators/configurations", params=SCOPE)
            assert saved.status_code == 200 and saved.json()["configurations"][0]["settings"] == {"window": 2}
            restored = await client.get(f"/api/paper/accounts/{manifest['account_id']}")
            assert restored.status_code == 200 and restored.json()["cash_dec"] == "1000" and restored.json()["quantity"] == 0
            run = await client.get(f"/api/backtests/{manifest['run_id']}")
            assert run.status_code == 200 and run.json()["summary"]["display"]["final_equity"] == "948.00"
    assert _hash(database) == manifest["database_sha256"] and _hash(source) == manifest["source_sha256"]
    assert not list(root.glob(DATABASE_FILE + "-*"))
    return {"outcome": "verified", "data_mode": "constructed", "configuration_persistence": "passed",
        "simulated_account_persistence": "passed", "constructed_backtest": "passed",
        "independent_reference_match": True, "final_equity": "948.00", "total_pnl": "-52.00",
        "open_shares": 4, "unfilled_orders": 1, "database_unchanged_after_restart_reads": True,
        "source_unchanged": True, "schema": 2, "integrity": "ok", "foreign_key_violations": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("default", "seed", "inspect"))
    parser.add_argument("directory", nargs="?")
    args = parser.parse_args()
    try:
        with local_only() as network:
            if args.action == "default":
                if args.directory is not None:
                    raise ValueError("Default smoke owns its temporary directory.")
                with TemporaryDirectory(prefix=PREFIX) as directory:
                    result = asyncio.run(default_smoke(directory))
            elif args.directory is None:
                raise ValueError("Choose an owned disposable smoke directory.")
            elif args.action == "seed":
                result = seed(args.directory)
            else:
                result = asyncio.run(inspect(args.directory))
            assert network["external_network_attempts"] == 0
            print(json.dumps({**result, **network}, sort_keys=True))
    except Exception as error:
        print(json.dumps({"outcome": "failed", "error_category": type(error).__name__}, sort_keys=True))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
